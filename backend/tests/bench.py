"""Measure the code-path costs quoted in the README. Offline: fake market data, no network, no LLM.

Run from the repo root:  python backend/tests/bench.py
Model calls and the market download are not included; they depend on Groq and Yahoo, not on this code.
"""

import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).parent)]
os.environ.pop("GROQ_API_KEY", None)

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from conftest import PAGES, fake_research  # noqa: E402

from app import citations, data, gatekeeper, llm, main, pipeline, risk  # noqa: E402

data.research = fake_research
data.search_news = lambda *a, **k: []
data.page_text = lambda url: (200, PAGES[url]) if url in PAGES else (404, "")
llm.available = lambda: False


def ms(fn, n=30):
    fn()  # warm up
    times = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000)
    return statistics.median(times)


def feed(n):
    kinds = [s for s in main.SAMPLES] + [
        {
            "title": f"Bank credit grew {i}% in the quarter",
            "body": "Steady demand.",
            "source": "Reuters",
            "url": "https://www.reuters.com/x",
            "ticker": "MARKET",
        }
        for i in range(n)
    ]
    return [
        {
            "id": f"F{i + 1}",
            **{k: s.get(k, "") for k in ("title", "body", "source", "url")},
            "ticker": "MARKET",
            "added_at": "2026-12-09T00:00:00+00:00",
        }
        for i, s in enumerate(kinds[:n])
    ]


def main_():
    cold = []
    for _ in range(5):
        t0 = time.perf_counter()
        subprocess.run([sys.executable, "-c", "import app.main"], cwd=ROOT, check=True)
        cold.append((time.perf_counter() - t0) * 1000)

    run_empty = ms(lambda: pipeline.run_analysis("RELIANCE"))
    run_full = ms(lambda: pipeline.run_analysis("RELIANCE", feed=feed(main.MAX_FEED_ITEMS)))

    ev = [
        {
            "id": f"E{i}",
            "kind": "news",
            "source": "Reuters",
            "url": "https://www.reuters.com/a",
            "tier": 2,
            "published": "",
            "origin": "researcher",
            "text": f"Bank credit grew {i}% as deposits rose in the quarter.",
        }
        for i in range(50)
    ]
    screen = ms(lambda: gatekeeper.screen(ev, ["test bank"], online=False))

    by_id = {e["id"]: e for e in ev}
    claims = [
        {
            "claim": f"Credit grew {i}%",
            "evidence_id": f"E{i}",
            "quote": f"Bank credit grew {i}% as deposits rose in the quarter",
        }
        for i in range(50)
    ]
    verify = ms(lambda: citations.verify(claims, by_id))

    rng = np.random.default_rng(3)
    days = pd.bdate_range("2026-06-01", periods=120)
    pos = {
        f"S{i}.NS": {
            "prob": 0.6,
            "direction": "outperform",
            "sector": f"Sector {i % 4}",
            "vol": 0.25,
            "beta": 1.0,
            "price": 1000.0,
            "edge": True,
            "returns": pd.Series(rng.normal(0, 0.015, 120), index=days),
        }
        for i in range(10)
    }
    bench = pd.Series(rng.normal(0, 0.01, 120), index=days)
    book = ms(lambda: risk.build(pos, bench))

    print(f"cold start (import the API)       {statistics.median(cold):7.0f} ms  (median of 5 fresh processes)")
    print(f"pipeline, no feed (code only)     {run_empty:7.1f} ms")
    print(f"pipeline, {main.MAX_FEED_ITEMS} feed items (max)     {run_full:7.1f} ms")
    print(f"gatekeeper screen, 50 items       {screen:7.1f} ms")
    print(f"citation check, 50 claims         {verify:7.1f} ms")
    print(f"portfolio + VaR + stress, 10 pos  {book:7.1f} ms")


if __name__ == "__main__":
    main_()
