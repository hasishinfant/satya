"""Writes frontend/src/test/fixture.json: real API responses (fake market data, no LLM) for the UI unit tests.

Run from the repo root after changing what the API returns:  python backend/tests/make_ui_fixture.py
"""

import json
import os
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).parent)]
os.environ.pop("GROQ_API_KEY", None)
os.environ["ANALYZE_PER_MINUTE"] = os.environ["WRITES_PER_MINUTE"] = "1000"

from conftest import PAGES, fake_research  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import data, llm, main  # noqa: E402

data.research = fake_research
data.search_news = lambda *a, **k: []
data.page_text = lambda url: (200, PAGES[url]) if url in PAGES else (404, "")
llm.available = lambda: False
OUT = Path(__file__).resolve().parents[2] / "frontend" / "src" / "test" / "fixture.json"


def main_() -> None:
    c = TestClient(main.app)
    samples = c.get("/api/samples").json()["samples"]
    feed = []
    for n, s in enumerate(samples, 1):  # every quick test: real news, poisoned documents, rumours
        r = c.post("/api/feed", json={**s, "ticker": s.get("ticker") or "TEST.NS"})
        if r.status_code == 200:
            feed.append({**r.json(), "id": f"F{n}"})
    first = c.post("/api/analyze", json={"ticker": "TEST"}).json()
    lines = c.post("/api/analyze/stream", json={"ticker": "TEST"}).text.splitlines()
    stages = [e for e in map(json.loads, filter(None, lines)) if e["type"] == "stage"]
    second = c.post("/api/analyze", json={"ticker": "TEST", "feed": feed, "memo": first["memo"]}).json()
    portfolio = c.post("/api/portfolio", json={"positions": [first["position"], second["position"]]}).json()
    fixture = {
        "universe": c.get("/api/universe").json(),
        "calibration": c.get("/api/calibration").json(),
        "samples": {"samples": samples},
        "stages": stages,
        "first": first,
        "rerun": second,
        "portfolio": portfolio,
    }
    OUT.write_text(json.dumps(fixture, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} kB)")


if __name__ == "__main__":
    main_()
