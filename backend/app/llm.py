"""Thin Groq client (OpenAI-compatible REST) with token + cost tracking.

If GROQ_API_KEY is not set, `available()` is False and agents fall back to a
deterministic offline mode so the pipeline still runs end to end.
"""
import json
import os
import time

import httpx

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
BIG_MODEL = os.getenv("GROQ_BIG_MODEL", "llama-3.3-70b-versatile")
SMALL_MODEL = os.getenv("GROQ_SMALL_MODEL", "llama-3.1-8b-instant")

# Approximate USD per 1M tokens (input, output). Used only for the cost meter.
PRICES = {
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
}


class CostMeter:
    def __init__(self):
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0
        self.usd = 0.0
        self.seconds = 0.0

    def add(self, model, usage, seconds):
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


def chat_json(system: str, user: str, meter: CostMeter, big=True, temperature=0.2) -> dict:
    """Call Groq and parse a JSON object response. Raises on failure."""
    model = BIG_MODEL if big else SMALL_MODEL
    body = {
        "model": model,
        "temperature": temperature,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    headers = {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}
    last_err = None
    for attempt in range(3):
        t0 = time.time()
        try:
            r = httpx.post(GROQ_URL, json=body, headers=headers, timeout=60)
            if r.status_code == 429:
                time.sleep(2 + attempt * 3)
                continue
            r.raise_for_status()
            data = r.json()
            meter.add(model, data.get("usage", {}), time.time() - t0)
            return json.loads(data["choices"][0]["message"]["content"])
        except Exception as e:  # network / parse errors: retry
            last_err = e
            time.sleep(1 + attempt)
    raise RuntimeError(f"Groq call failed: {last_err}")
