"""Researcher: Yahoo Finance and Google News parsing, price statistics and the evidence built from them,
with a fake yfinance module and a fake news feed (no network)."""

import sys
import types

import httpx
import numpy as np
import pandas as pd
import pytest

from app import data, llm

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Infosys wins a large deal - Reuters</title><link>https://news.google.com/a</link>
<source url="https://www.reuters.com">Reuters</source><pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Infosys shares jump on buzz - Some Blog</title><link>https://news.google.com/b</link>
<source url="https://someblog.example">Some Blog</source><pubDate>Tue, 08 Dec 2026 11:00:00 GMT</pubDate></item>
</channel></rss>"""


@pytest.fixture
def feed(monkeypatch):
    """Serve `feed["text"]` with `feed["status"]` for every Google News request."""
    state = {"text": RSS, "status": 200}
    monkeypatch.setattr(
        llm,
        "HTTP",
        httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(state["status"], text=state["text"]))),
    )
    return state


def _close(n: int, daily: float) -> pd.DataFrame:
    days = np.arange(n)
    return pd.DataFrame(
        {"Close": 100 * (1 + daily) ** days * (1 + 0.01 * np.sin(days))}, index=pd.bdate_range("2026-06-01", periods=n)
    )


class FakeTicker:
    """Enough of yfinance.Ticker for research(). Symbols starting with NOPE have no prices;
    BROKEN ones fail on every optional source."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.broken = symbol.startswith("BROKEN")

    def history(self, period: str, auto_adjust: bool) -> pd.DataFrame:
        if self.symbol.startswith("NOPE"):
            return pd.DataFrame()
        return _close(130, 0.001 if self.symbol == "^NSEI" else 0.002)

    def _optional(self, value):
        if self.broken:
            raise RuntimeError("Yahoo returned 404")
        return value

    @property
    def info(self) -> dict:
        return self._optional(
            {
                "longName": "Infosys Limited",
                "sector": "Technology",
                "industry": "IT Services",
                "trailingPE": 24.5,
                "returnOnEquity": 0.31,
                "dividendYield": float("nan"),
            }
        )

    @property
    def quarterly_income_stmt(self) -> pd.DataFrame:
        cols = [pd.Timestamp("2026-09-30"), pd.Timestamp("2026-06-30")]
        return self._optional(
            pd.DataFrame(
                {cols[0]: [41000e7, 7000e7], cols[1]: [40000e7, 6800e7]}, index=["Total Revenue", "Net Income"]
            )
        )

    @property
    def news(self) -> list:
        return self._optional(
            [
                {
                    "content": {
                        "title": "Infosys raises revenue guidance",
                        "summary": "Outlook lifted.",
                        "provider": {"displayName": "Economic Times"},
                        "canonicalUrl": {"url": "https://economictimes.indiatimes.com/x"},
                        "pubDate": "2026-12-08T09:00:00Z",
                    }
                },
                {"content": {"title": ""}},  # untitled items are skipped
            ]
        )


@pytest.fixture
def yahoo(monkeypatch, feed):
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=FakeTicker))
    monkeypatch.setattr(data, "_CACHE", {})


def by_kind(res: dict, kind: str) -> list[dict]:
    return [e for e in res["evidence"] if e["kind"] == kind]


def test_research_builds_cited_evidence_from_every_source(yahoo):
    res = data.research("infy")
    assert res["meta"] == {**res["meta"], "ticker": "INFY.NS", "name": "Infosys Limited", "sector": "Technology"}
    kinds = [e["kind"] for e in res["evidence"]]
    assert kinds[:5] == ["price", "benchmark", "risk", "fundamentals", "filing"]
    assert kinds[-1] == "sentiment" and kinds.count("news") == 3  # 1 Yahoo + 2 Google headlines
    assert [e["id"] for e in res["evidence"]] == [f"E{i}" for i in range(1, len(kinds) + 1)]

    fundamentals = by_kind(res, "fundamentals")[0]["text"]
    assert "trailing P/E is 24.50" in fundamentals and "return on equity is 31.0%" in fundamentals
    assert "dividend" not in fundamentals  # NaN values are never published
    filing = by_kind(res, "filing")[0]["text"]
    assert "quarter ended 2026-09-30" in filing and "(+2.5%)" in filing

    assert "outperformed" in by_kind(res, "benchmark")[0]["text"]
    assert res["stats"]["beta"] is not None and res["stats"]["r3m"] > res["stats"]["idx_r3m"]


def test_news_gets_its_tier_from_the_outlet(yahoo):
    tiers = {e["source"]: e["tier"] for e in by_kind(data.research("INFY"), "news")}
    assert tiers == {"Economic Times": 2, "Reuters": 2, "Some Blog": 3}


def test_research_is_cached(yahoo):
    assert data.research("INFY") is data.research("INFY.NS")


def test_unknown_symbol_raises_a_clear_error(yahoo):
    with pytest.raises(ValueError, match="No price data"):
        data.research("NOPE")


def test_optional_sources_failing_never_break_research(yahoo):
    res = data.research("BROKEN")
    assert res["meta"]["name"] == "BROKEN.NS"  # no company info: fall back to the symbol
    kinds = {e["kind"] for e in res["evidence"]}
    assert {"price", "benchmark", "risk", "sentiment"} <= kinds
    assert not kinds & {"fundamentals", "filing"}


def test_google_news_strips_the_outlet_suffix_and_respects_the_limit(feed):
    items = data._google_news("Infosys")
    assert items[0]["title"] == "Infosys wins a large deal"
    assert (items[0]["source"], items[0]["source_url"]) == ("Reuters", "https://www.reuters.com")
    assert len(data._google_news("Infosys", limit=1)) == 1


@pytest.mark.parametrize(
    "status, text",
    [
        (200, "<rss><channel><item>"),  # truncated feed
        (200, '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "boom">]><rss>&a;</rss>'),  # entity expansion attack
        (503, "unavailable"),
    ],
)
def test_bad_or_hostile_feeds_return_no_news(feed, status, text):
    feed.update(status=status, text=text)
    assert data._google_news("Infosys") == []


def test_price_stats_without_an_index_leave_beta_unknown():
    stats = data._price_stats(_close(130, 0.002), None)
    assert stats["beta"] is None and stats["idx_r3m"] is None
    assert stats["r6m"] > 0 and stats["mdd"] <= 0 and len(stats["series"]) == 120


def test_headline_sentiment_ignores_mixed_headlines():
    assert data.headline_sentiment(["Profit surge", "Shares plunge", "Surge then plunge", "Board meets"]) == (1, 1)
