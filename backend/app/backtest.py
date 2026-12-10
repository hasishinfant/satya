"""Calibration backtest of Satya's statistical prior.

Question tested: "Will this stock beat the NIFTY 50 over the next 4 weeks (20 trading days)?"

For every stock in the app's universe and every week of the test period, we rebuild the exact
inputs the live app sees (the last 6 months of prices, via data._price_stats) using only data up
to that day, run agents.quant_prior, and compare the probability with what actually happened.

How the rule was chosen: the first half of the dates (TRAIN) was used to pick the prior's rule and
weight; the second half (TEST) was never looked at while choosing. The headline numbers are TEST only.

Not tested: the LLM Judge (the other half of the final blend). A model that has read the news
after the test date would be scored on hindsight, so any number for it would be misleading.
News-driven adjustments (the RBI rate rule) are also left out: there is no point-in-time news archive.

Run from backend/:  python -m app.backtest      (writes app/calibration.json)
"""
from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from . import agents, data
from .main import UNIVERSE

HORIZON = 20         # trading days ahead (about 4 weeks), the forecast's horizon
WINDOW = 126         # trading days of history the live app uses (period="6mo")
STEP = 5             # one forecast per stock per week
YEARS = 4
BINS = [0.0, 0.46, 0.49, 0.51, 0.54, 1.0]
OUT = Path(__file__).with_name("calibration.json")


def _download() -> tuple[dict[str, pd.Series], pd.Series]:
    import yfinance as yf

    px = yf.download([*UNIVERSE, data.INDEX], period=f"{YEARS}y", auto_adjust=True, progress=False)["Close"]
    px = px.dropna(subset=[data.INDEX])
    return {t: px[t].dropna() for t in UNIVERSE}, px[data.INDEX]


def forecasts(prices: dict[str, pd.Series], index: pd.Series) -> pd.DataFrame:
    rows = []
    for ticker, close in prices.items():
        close = close[close.index.isin(index.index)]
        for end in range(WINDOW, len(close) - HORIZON, STEP):
            day = close.index[end - 1]
            hist = close.iloc[end - WINDOW:end].to_frame("Close")
            idx_hist = index.loc[:day].iloc[-WINDOW:].to_frame("Close")
            stats = data._price_stats(hist, idx_hist)        # the live code path, point in time
            p, _ = agents.quant_prior(stats, "Unknown", [])  # no news: no rate-event adjustment
            fut = close.index[end - 1 + HORIZON]
            stock_r = close.loc[fut] / close.loc[day] - 1
            index_r = index.loc[fut] / index.loc[day] - 1
            rows.append({"ticker": ticker, "date": day, "p": p, "beat": float(stock_r > index_r)})
    return pd.DataFrame(rows)


def _brier(p, y) -> float:
    return float(np.mean((np.asarray(p) - np.asarray(y)) ** 2))


def _bootstrap_skill(df: pd.DataFrame, n: int = 2000, seed: int = 7) -> tuple[float, float]:
    """95% interval for (Brier of always-50%) minus (Brier of the prior).
    Forecasts on the same date are correlated (one market move), so whole dates are resampled."""
    rng = np.random.default_rng(seed)
    groups = [g for _, g in df.groupby("date")]
    gains = []
    for _ in range(n):
        s = pd.concat([groups[i] for i in rng.integers(0, len(groups), len(groups))])
        gains.append(_brier(np.full(len(s), 0.5), s["beat"]) - _brier(s["p"], s["beat"]))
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
    b_model, b_half = _brier(p, y), _brier(np.full_like(p, 0.5), y)
    bins = []
    for iv, part in df.groupby(pd.cut(df["p"], BINS, include_lowest=True), observed=True):
        bins.append({"range": f"{max(iv.left, 0):.2f}–{iv.right:.2f}",
                     "n": int(len(part)), "predicted": round(float(part["p"].mean()), 3),
                     "observed": round(float(part["beat"].mean()), 3)})
    lo, hi = _bootstrap_skill(df)
    leaning = df[(df["p"] - 0.5).abs() >= 0.02]
    return {
        "question": "P(stock beats NIFTY 50 over the next 20 trading days)",
        "model": "statistical prior only (agents.quant_prior); LLM Judge and news rules not backtested",
        "universe": UNIVERSE, "period": [str(df["date"].min().date()), str(df["date"].max().date())],
        "forecasts": int(len(df)), "dates": int(df["date"].nunique()),
        "base_rate": round(base, 3),
        "brier": round(b_model, 4), "brier_always_50": round(b_half, 4),
        "brier_skill_vs_50": round(1 - b_model / b_half, 4),
        "brier_gain_95ci": [round(lo, 4), round(hi, 4)],
        "hit_rate_when_leaning": round(float(((leaning["p"] > 0.5) == (leaning["beat"] == 1)).mean()), 3)
        if len(leaning) else None,
        "share_leaning": round(len(leaning) / len(df), 3),
        "bins": bins,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def main() -> None:
    prices, index = _download()
    df = forecasts(prices, index)
    train, test = split(df)
    summary = {**summarise(test), "split": "headline = held-out TEST half (later dates); rule chosen on TRAIN half",
               "train": {k: v for k, v in summarise(train).items() if k in ("period", "forecasts", "brier", "brier_always_50")}}
    OUT.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
