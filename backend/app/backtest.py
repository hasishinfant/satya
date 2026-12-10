"""Calibration backtest of Satya's statistical prior.

Question tested: "Will this stock beat the NIFTY 50 over the next 4 weeks (20 trading days)?"

For every stock in the app's universe and every week of the test period, we rebuild the exact
inputs the live app sees (the last 6 months of prices, via data._price_stats) using only data up
to that day, run agents.quant_prior, and compare the probability with what actually happened.

How the rule was chosen: the first half of the dates (TRAIN) was used to pick the prior's rule and
weight; the second half (TEST) was never looked at while choosing. The headline numbers are TEST only.

It also runs a paper strategy on the TEST half: every week, hold (equal weight) the names the prior
leans towards beating NIFTY, for one week, after 0.1% cost per unit of turnover. It is compared with
NIFTY and with holding the whole universe equally, which isolates stock selection from market beta.
Caveat: the universe is today's NIFTY 50, so names that dropped out of the index are missing
(survivorship bias, which flatters both the strategy and the equal-weight universe alike).

Not tested: the LLM Judge (the other half of the final blend). A model that has read the news
after the test date would be scored on hindsight, so any number for it would be misleading.
News-driven adjustments (the RBI rate rule) are also left out: there is no point-in-time news archive.

Run from backend/:  python -m app.backtest      (writes app/calibration.json)
"""

# pyright: reportArgumentType=false, reportAttributeAccessIssue=false, reportCallIssue=false, reportReturnType=false, reportGeneralTypeIssues=false, reportAssignmentType=false
# (pandas label indexing returns "Series | scalar" unions that pyright cannot narrow; this offline research
#  script is checked by its own output instead. Every module the server runs is fully type-checked.)
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from . import agents, data
from .main import UNIVERSE

HORIZON = 20  # trading days ahead (about 4 weeks), the forecast's horizon
WINDOW = 126  # trading days of history the live app uses (period="6mo")
STEP = 5  # one forecast per stock per week
YEARS = 4
BINS = [0.0, 0.46, 0.49, 0.51, 0.54, 1.0]
LEAN = 0.02  # the prior "leans" when it is at least 2 points from 50%
COST = 0.001  # 0.1% per unit of turnover (brokerage, STT, slippage, roughly)
OUT = Path(__file__).with_name("calibration.json")


def _download() -> tuple[dict[str, pd.Series], pd.Series]:
    import yfinance as yf

    raw = yf.download([*UNIVERSE, data.INDEX], period=f"{YEARS}y", auto_adjust=True, progress=False)
    if raw is None or raw.empty:
        raise SystemExit("No price data downloaded (network or Yahoo Finance unavailable)")
    px = raw["Close"].dropna(subset=[data.INDEX])
    return {t: px[t].dropna() for t in UNIVERSE if t in px and px[t].notna().sum() > WINDOW}, px[data.INDEX]


def forecasts(prices: dict[str, pd.Series], index: pd.Series) -> pd.DataFrame:
    """One forecast per stock per week, on the same index dates for every stock (so weeks line up)."""
    rows, days = [], index.index
    prices = {t: c[c.index.isin(days)] for t, c in prices.items()}
    for end in range(WINDOW, len(days) - HORIZON, STEP):
        day, wk, fut = days[end - 1], days[end - 1 + STEP], days[end - 1 + HORIZON]
        idx_hist = index.iloc[end - WINDOW : end].to_frame("Close")
        for ticker, close in prices.items():
            hist = close.loc[:day]
            if len(hist) < WINDOW or hist.index[-1] != day or fut not in close.index or wk not in close.index:
                continue
            stats = data._price_stats(hist.iloc[-WINDOW:].to_frame("Close"), idx_hist)  # live code path
            p, _ = agents.quant_prior(stats, "Unknown", [])  # no news: no rate-event adjustment
            rows.append(
                {
                    "ticker": ticker,
                    "date": day,
                    "p": p,
                    "beat": float(close[fut] / close[day] > index[fut] / index[day]),
                    "r_week": close[wk] / close[day] - 1,
                    "i_week": index[wk] / index[day] - 1,
                }
            )
    return pd.DataFrame(rows)


def strategy(df: pd.DataFrame) -> dict:
    """Weekly paper strategy on the forecasts: equal weight in names the prior leans up on, else cash."""
    weeks, prev_w = [], pd.Series(dtype=float)
    for day, g in df.groupby("date"):
        picks = g[g["p"] >= 0.5 + LEAN]
        w = pd.Series(1 / len(picks), index=picks["ticker"]) if len(picks) else pd.Series(dtype=float)
        turnover = float(w.sub(prev_w, fill_value=0).abs().sum())
        gross = float((picks["r_week"] * (1 / len(picks))).sum()) if len(picks) else 0.0
        weeks.append(
            {
                "date": day,
                "strategy": gross - COST * turnover,
                "universe": float(g["r_week"].mean()),
                "nifty": float(g["i_week"].iloc[0]),
                "held": len(picks),
                "turnover": turnover,
            }
        )
        prev_w = w
    wk = pd.DataFrame(weeks).set_index("date")
    curves = (1 + wk[["strategy", "universe", "nifty"]]).cumprod()
    dd = curves["strategy"] / curves["strategy"].cummax() - 1
    excess = wk["strategy"] - wk["universe"]
    rng = np.random.default_rng(11)
    boot = [rng.choice(excess.to_numpy(), len(excess)).mean() for _ in range(2000)]
    lo, hi = np.percentile(boot, [2.5, 97.5])
    ann = lambda r: float((1 + r).prod() ** (52 / len(r)) - 1)  # noqa: E731
    return {
        "rule": f"weekly: equal weight in names with prior >= {0.5 + LEAN:.2f}, else cash; {COST:.1%} cost per turnover",
        "weeks": int(len(wk)),
        "avg_names_held": round(float(wk["held"].mean()), 1),
        "total_return": {k: round(float(curves[k].iloc[-1] - 1), 4) for k in curves},
        "annualised": {k: round(ann(wk[k]), 4) for k in curves},
        "max_drawdown": round(float(dd.min()), 4),
        "weekly_excess_vs_universe": round(float(excess.mean()), 5),
        "weekly_excess_95ci": [round(float(lo), 5), round(float(hi), 5)],
        "beat_nifty_weeks": round(float((wk["strategy"] > wk["nifty"]).mean()), 3),
        "caveat": (
            "Universe is today's NIFTY 50, so past members that dropped out are missing: that survivorship "
            "flatters the strategy and the equal-weight universe alike, which is why selection skill is "
            "measured against the universe, not against NIFTY."
        ),
        "curve": {
            "dates": [str(d.date()) for d in curves.index],
            **{k: [round(float(v), 4) for v in curves[k]] for k in curves},
            "drawdown": [round(float(v), 4) for v in dd],
        },
    }


def brier(p: ArrayLike, y: ArrayLike) -> float:
    """Mean squared error of probabilities against 0/1 outcomes (lower is better; always saying 50% scores 0.25)."""
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def _bootstrap_skill(df: pd.DataFrame, n: int = 2000, seed: int = 7) -> tuple[float, float]:
    """95% interval for (Brier of always-50%) minus (Brier of the prior).
    Forecasts on the same date are correlated (one market move), so whole dates are resampled."""
    rng = np.random.default_rng(seed)
    groups = [g for _, g in df.groupby("date")]
    gains = []
    for _ in range(n):
        s = pd.concat([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        gains.append(brier(np.full(len(s), 0.5), s["beat"]) - brier(s["p"], s["beat"]))
    lo, hi = np.percentile(gains, [2.5, 97.5])
    return float(lo), float(hi)


def split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Earlier half of the dates for choosing the rule, later half for the honest score."""
    dates = np.sort(df["date"].unique())
    cut = dates[len(dates) // 2]
    return df[df["date"] < cut], df[df["date"] >= cut]


def summarise(df: pd.DataFrame) -> dict:
    y, p = df["beat"].to_numpy(), df["p"].to_numpy()
    base = float(y.mean())
    b_model, b_half = brier(p, y), brier(np.full_like(p, 0.5), y)
    bins = []
    for iv, part in df.groupby(pd.cut(df["p"], BINS, include_lowest=True), observed=True):
        bins.append(
            {
                "range": f"{max(iv.left, 0):.2f}–{iv.right:.2f}",
                "n": int(len(part)),
                "predicted": round(float(part["p"].mean()), 3),
                "observed": round(float(part["beat"].mean()), 3),
            }
        )
    lo, hi = _bootstrap_skill(df)
    leaning = df[(df["p"] - 0.5).abs() >= 0.02]
    return {
        "question": "P(stock beats NIFTY 50 over the next 20 trading days)",
        "model": "statistical prior only (agents.quant_prior); LLM Judge and news rules not backtested",
        "universe": sorted(df["ticker"].unique()),
        "period": [str(df["date"].min().date()), str(df["date"].max().date())],
        "forecasts": int(len(df)),
        "dates": int(df["date"].nunique()),
        "base_rate": round(base, 3),
        "brier": round(b_model, 4),
        "brier_always_50": round(b_half, 4),
        "brier_skill_vs_50": round(1 - b_model / b_half, 4),
        "brier_gain_95ci": [round(lo, 4), round(hi, 4)],
        "hit_rate_when_leaning": round(float(((leaning["p"] > 0.5) == (leaning["beat"] == 1)).mean()), 3)
        if len(leaning)
        else None,
        "share_leaning": round(len(leaning) / len(df), 3),
        "bins": bins,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def main() -> None:
    prices, index = _download()
    df = forecasts(prices, index)
    train, test = split(df)
    summary = {
        **summarise(test),
        "strategy": strategy(test),
        "split": "headline = held-out TEST half (later dates); rule chosen on TRAIN half",
        "train": {
            k: v for k, v in summarise(train).items() if k in ("period", "forecasts", "brier", "brier_always_50")
        },
    }
    OUT.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
