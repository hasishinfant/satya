"""Researcher: pulls live Indian market data and turns it into citable evidence chunks.

Sources:
  * yfinance (Yahoo Finance) - prices, NIFTY 50 benchmark, fundamentals,
    quarterly financial statements, company news
  * Google News RSS (India edition) - recent headlines
Every chunk carries id, source, url, tier, timestamp and text so that every
claim downstream can be traced back to a passage.
"""

import logging
import math
import re
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast
from urllib.parse import quote_plus, urljoin, urlparse

import httpx
import numpy as np
import pandas as pd
from defusedxml import ElementTree as ET  # RSS is untrusted XML

from . import llm

log = logging.getLogger(__name__)

if TYPE_CHECKING:
    import yfinance as yf

INDEX = "^NSEI"
_CACHE: dict[
    str, tuple[float, dict]
] = {}  # shortcut: per-process, ticker -> (fetched_at, research), cleared at 200 entries
CACHE_SECONDS = 600

T1_DOMAINS = ("nseindia.com", "bseindia.com", "rbi.org.in", "sebi.gov.in", "pib.gov.in", "mca.gov.in")
T2_DOMAINS = (
    "reuters.com",
    "bloomberg.com",
    "economictimes.indiatimes.com",
    "livemint.com",
    "business-standard.com",
    "moneycontrol.com",
    "thehindubusinessline.com",
    "financialexpress.com",
    "cnbctv18.com",
    "ndtvprofit.com",
    "ft.com",
    "wsj.com",
    "thehindu.com",
    "indianexpress.com",
    "hindustantimes.com",
    "yahoo.com",
    "zeebiz.com",
    "businesstoday.in",
    "timesofindia.indiatimes.com",
)
T2_NAMES = (
    "reuters",
    "bloomberg",
    "economic times",
    "mint",
    "business standard",
    "moneycontrol",
    "businessline",
    "financial express",
    "cnbc",
    "ndtv profit",
    "financial times",
    "the hindu",
    "indian express",
    "hindustan times",
    "business today",
    "zee business",
    "times of india",
)
T1_NAMES = ("nse", "bse", "rbi", "reserve bank of india", "sebi", "pib", "company filing")


def _on(host: str, domain: str) -> bool:
    """The host is this domain or one of its subdomains: never fakerbi.org.in or reuters.com.evil.net."""
    return host == domain or host.endswith("." + domain)


def tier_for(source: str = "", url: str = "", trust_name: bool = True) -> int:
    """1 = official / exchange / raw market data, 2 = established outlet, 3 = everything else.
    trust_name=False for anything a user submits: a typed source name proves nothing, only the link's domain counts."""
    host = (urlparse(url).hostname or "").lower() if url else ""
    s = (source or "").lower().strip() if trust_name else ""
    if any(_on(host, d) for d in T1_DOMAINS) or s in T1_NAMES:
        return 1
    if any(_on(host, d) for d in T2_DOMAINS) or (s and any(n in s for n in T2_NAMES)):
        return 2
    return 3


def now() -> str:
    """Current UTC time as an ISO-8601 string: the one timestamp format used everywhere."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def _pct(x: float) -> str:
    return f"{x * 100:+.1f}%"


def _fmt_num(x: float | None) -> str | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    if abs(x) >= 1e7:
        return f"₹{x / 1e7:,.0f} crore"
    return f"{x:,.2f}"


def _price_stats(hist: pd.DataFrame, idx_hist: pd.DataFrame | None) -> dict:
    close = cast(pd.Series, hist["Close"]).dropna()  # one column, so a Series (the stubs allow a frame)
    rets: pd.Series = close.pct_change().dropna()
    c, r = close.to_numpy(dtype=float), rets.to_numpy(dtype=float)
    stats: dict = {
        "last": float(c[-1]),
        "last_date": pd.Timestamp(close.index[-1]).strftime("%Y-%m-%d"),
        "r1m": float(c[-1] / c[-22] - 1) if len(c) > 22 else 0.0,
        "r3m": float(c[-1] / c[-63] - 1) if len(c) > 63 else 0.0,
        "r6m": float(c[-1] / c[0] - 1),
        "vol": float(np.std(r, ddof=1) * np.sqrt(252)),
        "mdd": float((c / np.maximum.accumulate(c) - 1).min()),
        "hi": float(c.max()),
        "lo": float(c.min()),
        "series": [round(float(v), 2) for v in c[-120:]],
        "returns": rets,
    }
    # None means "unknown": never publish a placeholder as if it were a measured fact.
    beta = i3m = irets = None
    if idx_hist is not None and len(idx_hist) > 30:
        ic = cast(pd.Series, idx_hist["Close"]).dropna()
        irets = ic.pct_change().dropna()
        joined = rets.to_frame("s").join(irets.to_frame("i"), how="inner").dropna()
        js, ji = joined["s"].to_numpy(dtype=float), joined["i"].to_numpy(dtype=float)
        if len(joined) > 30 and np.var(ji, ddof=1) > 0:
            beta = float(np.cov(js, ji)[0, 1] / np.var(ji, ddof=1))
            stats["tracking_error"] = float(np.std(js - ji, ddof=1) * np.sqrt(252))
        icv = ic.to_numpy(dtype=float)
        if len(icv) > 63:
            i3m = float(icv[-1] / icv[-63] - 1)
    stats["beta"] = beta
    stats["idx_r3m"] = i3m
    stats["idx_returns"] = irets
    return stats


def _google_news(query: str, limit: int = 8) -> list[dict]:
    url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        r = llm.HTTP.get(url, timeout=10, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        root = ET.fromstring(r.text)
    except (httpx.HTTPError, ET.ParseError, ValueError) as e:  # network or malformed/unsafe feed: research continues
        log.warning("Google News fetch failed for %r: %s", query, e)
        return []
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        src_el = item.find("source")
        source = src_el.text.strip() if src_el is not None and src_el.text else ""
        src_url = src_el.get("url", "") if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        out.append(
            {
                "title": title,
                "url": item.findtext("link") or "",
                "source": source,
                "source_url": src_url,
                "published": item.findtext("pubDate") or "",
            }
        )
        if len(out) >= limit:
            break
    return out


PAGE_MAX_BYTES = 2_000_000
_SCRIPT_STYLE = re.compile(r"<(script|style|noscript)\b.*?</\1\s*>", re.I | re.S)
_TAG = re.compile(r"<[^>]+>")


def page_text(url: str) -> tuple[int, str]:
    """(HTTP status, visible text) of a page on a tier-1/2 domain; status 0 when it could not be opened.

    Only allow-listed news and official domains are ever fetched, and every redirect must stay on one,
    so a submitted link cannot make the server call an internal or arbitrary address."""
    for _ in range(4):  # the page plus up to three redirects
        parts = urlparse(url)
        if parts.scheme not in ("http", "https") or tier_for(url=url, trust_name=False) > 2:
            return 0, ""
        try:
            with llm.HTTP.stream("GET", url, timeout=8, headers={"User-Agent": "Mozilla/5.0"}) as r:
                if r.is_redirect and "location" in r.headers:
                    url = urljoin(url, r.headers["location"])
                    continue
                body = bytearray()
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > PAGE_MAX_BYTES:
                        break
                html = bytes(body[:PAGE_MAX_BYTES]).decode(r.encoding or "utf-8", errors="replace")
                return r.status_code, re.sub(r"\s+", " ", _TAG.sub(" ", _SCRIPT_STYLE.sub(" ", html))).strip()
        except (httpx.HTTPError, ValueError) as e:  # unreachable is reported, never trusted
            log.warning("link check failed for %s: %s", url, e)
            return 0, ""
    return 0, ""


def search_news(query: str, limit: int = 10) -> list[dict]:
    """Used by the gatekeeper to look for independent corroboration of a claim."""
    return _google_news(query, limit)


def _yf_news(tk: "yf.Ticker", limit: int = 8) -> list[dict]:
    out = []
    try:
        items = tk.news or []
    except Exception as e:  # yfinance raises many unrelated types; news is optional, so log it and go on
        log.warning("yfinance news failed: %s", e, exc_info=True)
        return out
    for it in items[:limit]:
        c = it.get("content", it)
        title = c.get("title") or ""
        summary = c.get("summary") or c.get("description") or ""
        prov = c.get("provider") or {}
        source = prov.get("displayName") if isinstance(prov, dict) else (it.get("publisher") or "")
        url = ""
        cu = c.get("canonicalUrl") or c.get("clickThroughUrl")
        if isinstance(cu, dict):
            url = cu.get("url", "")
        url = url or it.get("link", "")
        pub = c.get("pubDate") or ""
        if title:
            out.append(
                {"title": title, "summary": summary, "source": source or "Yahoo Finance", "url": url, "published": pub}
            )
    return out


POS_WORDS = (
    "beat",
    "surge",
    "jump",
    "record",
    "growth",
    "upgrade",
    "gain",
    "rally",
    "profit rises",
    "strong",
    "expands",
    "wins",
    "order",
    "bullish",
    "outperform",
    "rises",
    "higher",
)
NEG_WORDS = (
    "miss",
    "fall",
    "drop",
    "plunge",
    "downgrade",
    "loss",
    "weak",
    "probe",
    "fraud",
    "decline",
    "cut",
    "slump",
    "bearish",
    "concern",
    "lower",
    "slides",
    "penalty",
)


def headline_sentiment(titles: list[str]) -> tuple[int, int]:
    pos = neg = 0
    for t in titles:
        tl = t.lower()
        p = any(w in tl for w in POS_WORDS)
        n = any(w in tl for w in NEG_WORDS)
        pos += p and not n
        neg += n and not p
    return pos, neg


class _Evidence(list):
    """Evidence chunks with sequential ids (E1, E2, ...)."""

    def add(
        self, kind: str, source: str, url: str, text: str, tier: int | None = None, published: str | None = None
    ) -> None:
        self.append(
            {
                "id": f"E{len(self) + 1}",
                "kind": kind,
                "source": source,
                "url": url,
                "tier": tier if tier is not None else tier_for(source, url),
                "published": published or now(),
                "text": text,
                "origin": "researcher",
            }
        )


FUNDAMENTALS = [
    ("trailingPE", "trailing P/E", False),
    ("priceToBook", "price-to-book", False),
    ("returnOnEquity", "return on equity", True),
    ("profitMargins", "profit margin", True),
    ("revenueGrowth", "revenue growth (YoY)", True),
    ("earningsGrowth", "earnings growth (YoY)", True),
    ("debtToEquity", "debt-to-equity", False),
    ("dividendYield", "dividend yield", False),
]


def _fundamentals_text(info: dict, name: str, sector: str) -> str | None:
    parts = []
    for key, label, pct in FUNDAMENTALS:
        v = info.get(key)
        if isinstance(v, (int, float)) and not math.isnan(v):
            parts.append(f"{label} is {v * 100:.1f}%" if pct else f"{label} is {v:.2f}")
    return f"For {name} ({sector} sector): " + "; ".join(parts) + "." if parts else None


def _filings_text(q: pd.DataFrame | None) -> str | None:
    """Quarter-on-quarter changes from the latest quarterly income statement."""
    if q is None or q.empty or q.shape[1] < 2:
        return None
    cols = list(q.columns[:2])
    lines = []
    for row in ("Total Revenue", "Net Income", "Operating Income"):
        if row not in q.index:
            continue
        a, b = q.loc[row, cols[0]], q.loc[row, cols[1]]
        if a == a and b == b and b:  # skip NaN and zero
            lines.append(
                f"{row.lower()} was {_fmt_num(float(a))} versus {_fmt_num(float(b))} "
                f"in the previous quarter ({(a / b - 1) * 100:+.1f}%)"
            )
    if not lines:
        return None
    return f"In the quarter ended {cols[0].strftime('%Y-%m-%d')}, " + "; ".join(lines) + "."


def _safe[T](label: str, fn: Callable[[], T], default: T | None = None) -> T | None:
    """Optional data sources must never break research; log and continue."""
    try:
        return fn()
    except Exception as e:  # yfinance raises many unrelated exception types
        log.warning("%s failed: %s", label, e, exc_info=True)
        return default


def _dedupe_news(items: list[dict], limit: int = 12) -> list[dict]:
    seen, out = set(), []
    for n in items:
        key = n["title"].lower()[:60]
        if n["title"] and key not in seen:
            seen.add(key)
            out.append(n)
        if len(out) >= limit:
            break
    return out


def research(ticker: str) -> dict:
    """Return {'meta', 'stats', 'returns', 'evidence'} for an NSE ticker. Cached for 10 minutes."""
    ticker = ticker.upper().strip()
    if not ticker.endswith((".NS", ".BO")) and not ticker.startswith("^"):
        ticker += ".NS"
    hit = _CACHE.get(ticker)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]

    hist, idx_hist, info, q, news = _fetch(ticker)
    meta = {
        "ticker": ticker,
        "name": info.get("longName") or info.get("shortName") or ticker,
        "sector": info.get("sector") or "Unknown",
        "industry": info.get("industry"),
        "fetched_at": now(),
    }
    st = _price_stats(hist, idx_hist)
    ev = _Evidence()
    _market_evidence(ev, meta, st, info, q)
    _news_evidence(ev, meta["name"], news)

    result = {
        "meta": meta,
        "stats": {k: v for k, v in st.items() if k not in ("returns", "idx_returns")},
        "returns": st["returns"],
        "idx_returns": st["idx_returns"],
        "evidence": list(ev),
    }
    if len(_CACHE) >= 200:
        _CACHE.clear()
    _CACHE[ticker] = (time.time(), result)
    return result


def _fetch(ticker: str) -> tuple:
    """Download prices, the NIFTY 50, fundamentals, results and news in parallel."""
    import yfinance as yf  # heavy import: loaded only when a run needs market data, not on every cold start

    tk = yf.Ticker(ticker)
    with ThreadPoolExecutor(max_workers=5) as ex:  # independent network calls in parallel
        f_hist = ex.submit(tk.history, period="6mo", auto_adjust=True)
        f_idx = ex.submit(_safe, "NIFTY history", lambda: yf.Ticker(INDEX).history(period="6mo", auto_adjust=True))
        f_info = ex.submit(_safe, "yfinance info", lambda: tk.info or {}, {})
        f_q = ex.submit(_safe, "quarterly statements", lambda: tk.quarterly_income_stmt)
        f_news = ex.submit(_yf_news, tk)
        hist, idx_hist, q, news = f_hist.result(), f_idx.result(), f_q.result(), f_news.result()
        info: dict = f_info.result() or {}
    if hist is None or hist.empty:
        raise ValueError(f"No price data for {ticker}. Use an NSE symbol like RELIANCE.NS")
    return hist, idx_hist, info, q, news


def _market_evidence(ev: "_Evidence", meta: dict, st: dict, info: dict, q: pd.DataFrame | None) -> None:
    """Tier-1 evidence computed from prices, the index, fundamentals and quarterly results."""
    ticker, name, sector = meta["ticker"], meta["name"], meta["sector"]
    yurl = f"https://finance.yahoo.com/quote/{ticker}"
    ev.add(
        "price",
        "Yahoo Finance (price data)",
        yurl,
        f"{name} ({ticker}) last closed at ₹{st['last']:,.2f} on {st['last_date']}. "
        f"Its 1-month return is {_pct(st['r1m'])}, 3-month return is {_pct(st['r3m'])} "
        f"and 6-month return is {_pct(st['r6m'])}.",
        tier=1,
    )
    if st["idx_r3m"] is not None:
        ev.add(
            "benchmark",
            "Yahoo Finance (NIFTY 50 index data)",
            "https://finance.yahoo.com/quote/%5ENSEI",
            f"Over the same 3 months {ticker} returned {_pct(st['r3m'])} and the NIFTY 50 index returned "
            f"{_pct(st['idx_r3m'])}, so {ticker} "
            f"{'outperformed' if st['r3m'] > st['idx_r3m'] else 'underperformed'} the index by "
            f"{abs(st['r3m'] - st['idx_r3m']) * 100:.1f} percentage points.",
            tier=1,
        )
    beta_txt = f", and the beta to NIFTY 50 is {st['beta']:.2f}" if st["beta"] is not None else ""
    ev.add(
        "risk",
        "Yahoo Finance (derived from daily prices)",
        yurl,
        f"Annualised volatility over 6 months is {st['vol'] * 100:.1f}%, the maximum drawdown in that "
        f"period was {st['mdd'] * 100:.1f}%{beta_txt}. "
        f"The 6-month range is ₹{st['lo']:,.2f} to ₹{st['hi']:,.2f}.",
        tier=1,
    )
    if text := _fundamentals_text(info, name, sector):
        ev.add("fundamentals", "Yahoo Finance (fundamentals)", yurl + "/key-statistics", text, tier=1)
    if text := _safe("quarterly parse", lambda: _filings_text(q)):
        ev.add("filing", "Company quarterly results (via Yahoo Finance financials)", yurl + "/financials", text, tier=1)


def _news_evidence(ev: "_Evidence", name: str, news: list[dict]) -> None:
    """Yahoo and Google News headlines with trust tiers, plus a computed sentiment summary."""
    short = name.replace("Limited", "").replace("Ltd", "").strip(" .")
    headlines = _dedupe_news(news + _google_news(f'"{short}" stock NSE'))
    for n in headlines:
        text = n["title"].rstrip(".") + "." + (" " + n["summary"].strip() if n.get("summary") else "")
        ev.add(
            "news",
            n["source"] or "News",
            n["url"],
            text,
            tier=tier_for(n["source"], n.get("source_url") or n["url"]),
            published=n.get("published"),
        )
    titles = [n["title"] for n in headlines]
    pos, neg = headline_sentiment(titles)
    ev.add(
        "sentiment",
        "Headline sentiment (computed)",
        "",
        f"Across {len(titles)} recent headlines about {short}, {pos} read as positive, {neg} as negative "
        f"and {len(titles) - pos - neg} as neutral by keyword scoring.",
        tier=1,
    )
