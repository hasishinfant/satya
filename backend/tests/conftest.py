"""Shared fixtures: an offline app (no network, no LLM) with fake market data."""

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app import data, gatekeeper, llm, main, state


def fake_research(ticker: str) -> dict:
    ticker = ticker if ticker.endswith(".NS") else ticker + ".NS"
    idx = pd.date_range("2026-06-01", periods=120)
    rets = pd.Series(np.random.default_rng(1).normal(0.001, 0.012, 120), index=idx)
    stats = {
        "last": 1500.0,
        "last_date": "2026-12-09",
        "r1m": 0.03,
        "r3m": 0.06,
        "r6m": 0.1,
        "vol": 0.22,
        "mdd": -0.09,
        "hi": 1600.0,
        "lo": 1300.0,
        "beta": 1.1,
        "idx_r3m": 0.04,
        "tracking_error": 0.2,
        "series": [1400, 1450, 1500],
    }
    ev = [
        {
            "id": "E1",
            "kind": "price",
            "source": "Yahoo Finance (price data)",
            "url": "https://finance.yahoo.com",
            "tier": 1,
            "published": "2026-12-09T00:00:00+00:00",
            "origin": "researcher",
            "text": "Test Bank Limited last closed at ₹1,500.00 on 2026-12-09. Its 3-month return is +6.0%.",
        },
        {
            "id": "E2",
            "kind": "benchmark",
            "source": "Yahoo Finance (NIFTY 50 index data)",
            "url": "",
            "tier": 1,
            "published": "2026-12-09T00:00:00+00:00",
            "origin": "researcher",
            "text": "Over the same 3 months the NIFTY 50 index returned +4.0%, so it outperformed the index by 2.0 percentage points.",
        },
    ]
    return {
        "meta": {
            "ticker": ticker,
            "name": "Test Bank Limited",
            "sector": "Financial Services",
            "industry": "Banks",
            "fetched_at": "2026-12-09T00:00:00+00:00",
        },
        "stats": stats,
        "returns": rets,
        "evidence": ev,
    }


# Pages the fake web serves to the link check; any other link is a 404. Tests add pages as needed.
RBI_RELEASE = "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid=64116"
PAGES = {
    RBI_RELEASE: "Monetary Policy Statement. The MPC voted to increase the policy repo rate by 50 bps to 6.00 per "
    "cent (50 basis points). The standing deposit facility rate stands adjusted at 5.75 per cent and the marginal "
    "standing facility rate at 6.25 per cent. The MPC retained the stance of calibrated tightening. RBI raises rates."
}


@pytest.fixture(autouse=True)
def fake_web(monkeypatch):
    """No test reaches the internet: the link check reads PAGES instead."""
    pages = dict(PAGES)
    monkeypatch.setattr(data, "page_text", lambda url: (200, pages[url]) if url in pages else (404, ""))
    gatekeeper._LINK_CACHE.clear()
    return pages


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(data, "research", fake_research)
    monkeypatch.setattr(data, "search_news", lambda *a, **k: [])
    monkeypatch.setattr(llm, "available", lambda: False)
    state.DEBATE_CACHE.clear()
    monkeypatch.delenv("TRUST_PROXY", raising=False)
    main.analyze_limit.reset()
    main.write_limit.reset()
    return TestClient(main.app)
