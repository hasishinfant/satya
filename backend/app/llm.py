"""Thin Groq client (OpenAI-compatible REST) with token + cost tracking.

If GROQ_API_KEY is not set, `available()` is False and agents fall back to a
deterministic offline mode so the pipeline still runs end to end.
"""
import json
import os
import threading
import time

import httpx


def _load_dotenv():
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


class CostMeter:
    def __init__(self):
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.usd = 0.0
        self.seconds = 0.0

    _lock = threading.Lock()

    def add(self, model, usage, seconds):
        with self._lock:
            self._add(model, usage, seconds)

    def _add(self, model, usage, seconds):
        tin = usage.get("prompt_tokens", 0)
        tout = usage.get("completion_tokens", 0)
        pin, pout = PRICES.get(model, (0.59, 0.79))
        self.calls += 1
        self.tokens_in += tin
        self.tokens_out += tout
        self.usd += tin / 1e6 * pin + tout / 1e6 * pout
        self.seconds += seconds

    def as_dict(self):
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


def _body(model, system, user, temperature):
    body = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    if model.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = os.getenv("GROQ_REASONING_EFFORT", "low")
    elif "qwen3" in model:
        body["reasoning_effort"] = "none"
    return body


def chat_json(system: str, user: str, meter: CostMeter, big=True, temperature=0.2, model=None) -> dict:
    """Call Groq and return a JSON object. On rate limits it fails over to another model
    (each model has its own per-minute token budget) instead of waiting. Raises if all fail.
    The returned dict has "_model" set to the model that actually answered."""
    first = model or (BIG_MODEL if big else SMALL_MODEL)
    chain = [first] + [m for m in FALLBACK_ORDER if m != first]
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    last_err = None
    min_wait = None
    chain = chain + [first]  # final retry on the first model after waiting out the limit
    for idx, m in enumerate(chain):
        if idx == len(chain) - 1:
            if min_wait is None:
                break
            time.sleep(min(min_wait, 25))
        temp = temperature
        for attempt in range(2):
            t0 = time.time()
            try:
                r = httpx.post(GROQ_URL, json=_body(m, system, user, temp), headers=headers, timeout=60)
                if r.status_code == 429:
                    last_err = f"{m} rate limited"
                    try:
                        wait = float(r.headers.get("retry-after", 0))
                    except ValueError:
                        wait = 0
                    min_wait = wait if min_wait is None else min(min_wait, wait)
                    if wait <= 4 and attempt == 0:
                        time.sleep(max(wait, 1))
                        continue
                    break  # fail over to the next model
                if r.status_code == 400 and "json_validate_failed" in r.text:
                    last_err = f"{m} returned invalid JSON"
                    temp = 0.0
                    continue
                if r.status_code in (401, 403):
                    raise PermissionError(f"Groq {r.status_code}: check GROQ_API_KEY")
                if 400 <= r.status_code < 500:
                    last_err = f"{m}: HTTP {r.status_code} {r.text[:120]}"
                    break
                r.raise_for_status()
                data = r.json()
                meter.add(m, data.get("usage", {}), time.time() - t0)
                out = json.loads(data["choices"][0]["message"]["content"])
                if isinstance(out, list):  # some models wrap the object in a list
                    out = out[0] if len(out) == 1 and isinstance(out[0], dict) else {"arguments": out}
                if not isinstance(out, dict):
                    raise ValueError("model did not return a JSON object")
                out["_model"] = m
                return out
            except PermissionError:
                raise
            except Exception as e:  # network / parse errors: retry once, then next model
                last_err = f"{m}: {e}"
                time.sleep(0.5)
    raise RuntimeError(f"All models failed: {last_err}")


def prompt_guard_score(text: str, meter: CostMeter) -> float:
    """Meta Prompt Guard 2 (86M) on Groq: probability that text is a prompt-injection/jailbreak.

    The model has a short context window, so long text is scored in windows and the max is returned.
    """
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    windows = [text[i:i + 1500] for i in range(0, min(len(text), 9000), 1200)] or [""]
    best = 0.0
    for w in windows:
        t0 = time.time()
        r = httpx.post(GROQ_URL, headers=headers, timeout=20,
                       json={"model": GUARD_MODEL, "messages": [{"role": "user", "content": w}]})
        r.raise_for_status()
        data = r.json()
        meter.add(GUARD_MODEL, data.get("usage", {}), time.time() - t0)
        try:
            best = max(best, float(data["choices"][0]["message"]["content"].strip()))
        except ValueError:
            pass
    return best
