"""Thin Groq client (OpenAI-compatible REST) with token + cost tracking.

If GROQ_API_KEY is not set, `available()` is False and agents fall back to a
deterministic offline mode so the pipeline still runs end to end.
"""

import json
import os
import threading
import time
from typing import Any

import httpx


def _load_dotenv() -> None:
    """Read backend/.env (git-ignored) for local runs. Real env vars take precedence."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

# One pooled, thread-safe client for every outbound call: keeps TLS connections open
# across the ~6 model calls of a run and the parallel news fetches, instead of a new
# handshake per request.
HTTP = httpx.Client(limits=httpx.Limits(max_connections=20, max_keepalive_connections=10))
BIG_MODEL = os.getenv("GROQ_BIG_MODEL", "openai/gpt-oss-120b")
SMALL_MODEL = os.getenv("GROQ_SMALL_MODEL", "openai/gpt-oss-20b")
GUARD_MODEL = os.getenv("GROQ_GUARD_MODEL", "meta-llama/llama-prompt-guard-2-86m")
# Each debater runs on a different model family: genuinely different "views", and the
# load is spread across separate per-model rate-limit buckets.
ROLE_MODELS = {
    "bull": os.getenv("GROQ_BULL_MODEL", "qwen/qwen3.8-27b"),
    "bear": os.getenv("GROQ_BEAR_MODEL", "openai/gpt-oss-20b"),
    "skeptic": os.getenv("GROQ_SKEPTIC_MODEL", "openai/gpt-oss-120b"),
}

# Approximate USD per 1M tokens (input, output). Used only for the cost meter.
PRICES = {
    "openai/gpt-oss-120b": (0.15, 0.60),
    "openai/gpt-oss-20b": (0.075, 0.30),
    "meta-llama/llama-prompt-guard-2-86m": (0.04, 0.04),
    "qwen/qwen3.8-27b": (0.29, 0.59),
}


# Every LLM call in one run shares this budget, so a run under rate limits degrades to the rule-based
# fallbacks instead of hitting the host's hard time limit (60 s on Vercel). It is counted from the start of
# the request, data download included, so 48 s leaves 12 s for the last step and the response.
RUN_BUDGET_SECONDS = float(os.getenv("LLM_BUDGET_SECONDS", "48"))


class BudgetExceeded(RuntimeError):
    pass


# Everything a model call can raise: network and HTTP errors, the run's time budget and quota exhaustion
# (RuntimeError), a missing key (PermissionError, KeyError) and a malformed answer (ValueError, TypeError,
# AttributeError). Callers catch exactly this and fall back to rule-based output; a real bug still surfaces.
CALL_ERRORS = (httpx.HTTPError, RuntimeError, OSError, ValueError, KeyError, TypeError, AttributeError)


class CostMeter:
    def __init__(self, budget: float = RUN_BUDGET_SECONDS, start: float | None = None) -> None:
        self.deadline = (start or time.time()) + budget
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.usd = 0.0
        self.seconds = 0.0

    _lock = threading.Lock()

    def remaining(self) -> float:
        return self.deadline - time.time()

    def check(self, need: float = 3.0) -> float:
        """Seconds left for one more call; raises when the run's LLM budget is used up."""
        left = self.remaining()
        if left < need:
            raise BudgetExceeded("LLM time budget for this run used up (rate limits); using rule-based fallback")
        return left

    def add(self, model: str, usage: dict, seconds: float) -> None:
        with self._lock:
            self._add(model, usage, seconds)

    def _add(self, model: str, usage: dict, seconds: float) -> None:
        tin = usage.get("prompt_tokens", 0)
        tout = usage.get("completion_tokens", 0)
        pin, pout = PRICES.get(model, (0.59, 0.79))
        self.calls += 1
        self.tokens_in += tin
        self.tokens_out += tout
        self.usd += tin / 1e6 * pin + tout / 1e6 * pout
        self.seconds += seconds

    def as_dict(self) -> dict[str, float]:
        return {
            "llm_calls": self.calls,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "est_cost_usd": round(self.usd, 5),
            "llm_seconds": round(self.seconds, 2),
        }


def available() -> bool:
    return bool(os.getenv("GROQ_API_KEY"))


FALLBACK_ORDER = ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]
# Small jobs (explainer, support checks) fail over to Qwen before the big model, so a spent small-model quota
# does not drain the big model's quota that the judge needs.
SMALL_FALLBACK_ORDER = ["openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"]


MAX_OUTPUT_TOKENS = int(os.getenv("GROQ_MAX_OUTPUT_TOKENS", "1500"))
# Reasoning effort for gpt-oss models. Most calls stay "low" to protect the free-tier quota; the judge, which
# weighs every argument into the forecast, gets "medium" (roughly twice its tokens, a few seconds more).
REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "low")
JUDGE_REASONING = os.getenv("GROQ_JUDGE_REASONING", "medium")
# A model that answered "try again in N minutes" (its daily token quota is spent) is skipped until then,
# so calls go straight to a model that still has quota instead of spending the run's time budget.
_EXHAUSTED: dict[str, float] = {}
EXHAUSTED_AFTER = 90  # seconds: a longer retry-after means a daily/hourly quota, not a per-minute burst


def _usable(model: str) -> bool:
    return _EXHAUSTED.get(model, 0) <= time.time()


def _body(model: str, system: str, user: str, temperature: float, reasoning: str | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        # Bounds the daily-quota cost of a rambling answer. Reasoning tokens count toward it, so deeper
        # reasoning gets twice the room; otherwise the answer would be cut off mid-JSON.
        "max_completion_tokens": MAX_OUTPUT_TOKENS * (2 if reasoning in ("medium", "high") else 1),
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = reasoning or REASONING_EFFORT
    elif "qwen3" in model:
        body["reasoning_effort"] = "none"
    return body


def _parse(data: dict, model: str) -> dict:
    out: Any = json.loads(data["choices"][0]["message"]["content"])
    if isinstance(out, list):  # some models wrap the object in a list
        out = out[0] if len(out) == 1 and isinstance(out[0], dict) else {"arguments": out}
    if not isinstance(out, dict):
        raise ValueError("model did not return a JSON object")
    out["_model"] = model
    return out


def _attempt(
    model: str, system: str, user: str, temperature: float, meter: CostMeter, reasoning: str | None = None
) -> tuple[str, Any]:
    """One HTTP call. Returns ("ok", dict) | ("rate", seconds) | ("json", msg) | ("next", msg) | ("retry", msg)."""
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    t0 = time.time()
    try:
        r = HTTP.post(
            GROQ_URL,
            json=_body(model, system, user, temperature, reasoning),
            headers=headers,
            timeout=min(60.0, meter.check()),
        )
    except httpx.HTTPError as e:
        return "retry", f"{model}: {e}"
    if r.status_code == 429:
        try:
            return "rate", float(r.headers.get("retry-after", 0))
        except ValueError:
            return "rate", 0.0
    if r.status_code == 400 and "json_validate_failed" in r.text:
        return "json", f"{model} returned invalid JSON"
    if r.status_code in (401, 403):
        raise PermissionError(f"Groq {r.status_code}: check GROQ_API_KEY")
    if r.status_code >= 400:
        return ("next" if r.status_code < 500 else "retry"), f"{model}: HTTP {r.status_code} {r.text[:120]}"
    data = r.json()
    meter.add(model, data.get("usage", {}), time.time() - t0)
    try:
        return "ok", _parse(data, model)
    except ValueError as e:  # includes json.JSONDecodeError
        return "json", f"{model}: {e}"


def _try_model(
    m: str, system: str, user: str, temperature: float, meter: CostMeter, reasoning: str | None = None
) -> tuple[dict | None, str | None, float | None]:
    """Up to two attempts on one model. Returns (answer, last error, rate-limit wait in seconds or None)."""
    temp, err, wait = temperature, None, None
    for attempt in range(2):
        meter.check()
        kind, val = _attempt(m, system, user, temp, meter, reasoning)
        if kind == "ok":
            return val, None, None
        if kind == "rate":
            err = f"{m} rate limited"
            if val > EXHAUSTED_AFTER:  # daily quota spent: skip this model until it resets
                _EXHAUSTED[m] = time.time() + val
                break
            wait = val if wait is None else min(wait, val)
            if val <= 4 and attempt == 0 and meter.remaining() > val + 6:
                time.sleep(max(val, 1))
                continue
            break
        err = val
        if kind == "next":
            break
        temp = 0.0 if kind == "json" else temp
        time.sleep(0.5 if kind == "retry" else 0)
    return None, err, wait


def chat_json(  # noqa: PLR0913 - the one public entry point; every option after `meter` has a default
    system: str,
    user: str,
    meter: CostMeter,
    big: bool = True,
    temperature: float = 0.2,
    model: str | None = None,
    reasoning: str | None = None,
) -> dict:
    """Call Groq and return a JSON object (with "_model" = the model that answered).

    Each model has its own per-minute token budget, so on a rate limit the call fails over to the
    next model instead of waiting. If every model is limited, it waits once and retries the first.
    """
    first = model or (BIG_MODEL if big else SMALL_MODEL)
    order = FALLBACK_ORDER if big else SMALL_FALLBACK_ORDER
    chain = [m for m in [first] + [m for m in order if m != first] if _usable(m)]
    if not chain:
        raise BudgetExceeded("every model's free-tier quota is used up for now; using rule-based fallback")
    last_err, min_wait = None, None
    for m in chain:
        answer, err, wait = _try_model(m, system, user, temperature, meter, reasoning)
        if answer is not None:
            return answer
        last_err = err
        if wait is not None:
            min_wait = wait if min_wait is None else min(min_wait, wait)
    # Everything was rate limited: wait out the shortest limit once, if the run's budget allows it.
    retry = next((m for m in chain if _usable(m)), None)
    if retry and min_wait is not None and meter.remaining() > min(min_wait, 25) + 8:
        time.sleep(min(min_wait, 25))
        kind, val = _attempt(retry, system, user, temperature, meter, reasoning)
        if kind == "ok":
            return val
    raise RuntimeError(f"All models failed: {last_err}")


def prompt_guard_score(text: str, meter: CostMeter) -> float:
    """Meta Prompt Guard 2 (86M) on Groq: probability that text is a prompt-injection/jailbreak.

    The model has a short context window, so long text is scored in windows and the max is returned.
    """
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    windows = [text[i : i + 1500] for i in range(0, min(len(text), 9000), 1200)] or [""]
    best = 0.0
    for w in windows:
        t0 = time.time()
        r = HTTP.post(
            GROQ_URL,
            headers=headers,
            timeout=min(20.0, meter.check()),
            json={"model": GUARD_MODEL, "messages": [{"role": "user", "content": w}]},
        )
        r.raise_for_status()
        data = r.json()
        meter.add(GUARD_MODEL, data.get("usage", {}), time.time() - t0)
        try:
            best = max(best, float(data["choices"][0]["message"]["content"].strip()))
        except ValueError:
            pass
    return best
