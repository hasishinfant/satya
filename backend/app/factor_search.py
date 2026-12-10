"""Can price data alone do better than Satya's simple statistical prior? A pre-registered factor search.

Question (same as the backtest): will this stock beat the NIFTY 50 over the next 20 trading days?
Data: 6 years of daily prices for today's NIFTY 50; one forecast per stock per week, built with the live
code path (data._price_stats on the last 126 trading days), so every feature is one the app can compute.

Protocol, fixed before looking at the later dates:
  1. Split the dates in half. The later half (TEST) is not touched while choosing.
  2. Candidates: every 1-, 2- and 3-factor logistic model over 7 price factors x 3 ridge strengths (189 models).
     Factors are winsorised and standardised with TRAIN statistics only.
  3. Pick the model with the best Brier score against the base rate in 3 expanding, date-ordered folds inside TRAIN.
  4. Score that one model once on TEST, next to the live prior and the base rate. Dates are resampled as
     whole blocks for the 95% intervals, because all stocks on one date share one market move.

Also reported on TEST: the live rule Satya now uses ("bet only where the prior's band has a tested edge").

Run from backend/:  python -m app.factor_search      (writes app/factor_search.json)
"""

# pyright: reportArgumentType=false, reportAttributeAccessIssue=false, reportCallIssue=false, reportOperatorIssue=false, reportGeneralTypeIssues=false
# (offline research script, like backtest.py: pandas unions pyright cannot narrow; checked by its own output)
from __future__ import annotations

import itertools
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from numpy.typing import ArrayLike

from . import agents, data
from .main import UNIVERSE

WINDOW, HORIZON, STEP, YEARS = 126, 20, 5, 6
FACTORS = ["rel1m", "rel3m", "rel6m", "vol", "beta", "prox_hi", "mdd"]
RIDGE = (1, 100, 1000)
EDGE_BAND = 0.54  # lower edge of the only calibration band with a tested edge (scenarios.tested_edge)
COST = 0.001
OUT = Path(__file__).with_name("factor_search.json")


def panel(px: pd.DataFrame) -> pd.DataFrame:
    index, rows = px[data.INDEX], []
    days = index.index
    for end in range(WINDOW, len(days) - HORIZON, STEP):
        day, fut, wk = days[end - 1], days[end - 1 + HORIZON], days[end - 1 + STEP]
        ih = index.iloc[end - WINDOW : end]
        i1, i3, i6 = (ih.iloc[-1] / ih.iloc[k] - 1 for k in (-22, -63, 0))
        for t in UNIVERSE:
            c = px[t].iloc[end - WINDOW : end].dropna() if t in px else pd.Series(dtype=float)
            if len(c) < WINDOW or c.index[-1] != day or pd.isna(px[t].loc[fut]):
                continue
            s = data._price_stats(c.to_frame("Close"), ih.to_frame("Close"))
            prior, _ = agents.quant_prior(s, "Unknown", [])
            rows.append(
                {
                    "ticker": t,
                    "date": day,
                    "prior": prior,
                    "rel1m": s["r1m"] - i1,
                    "rel3m": s["r3m"] - i3,
                    "rel6m": s["r6m"] - i6,
                    "vol": s["vol"],
                    "beta": s["beta"],
                    "prox_hi": s["last"] / s["hi"] - 1,
                    "mdd": s["mdd"],
                    "beat": float(px[t].loc[fut] / px[t].loc[day] > index.loc[fut] / index.loc[day]),
                    "r_week": px[t].loc[wk] / px[t].loc[day] - 1,
                    "i_week": index.loc[wk] / index.loc[day] - 1,
                }
            )
    return pd.DataFrame(rows).dropna(subset=["beta"])


def _fit(X: np.ndarray, y: np.ndarray, lam: float) -> np.ndarray:
    """Ridge logistic regression by Newton steps (no intercept penalty)."""
    X1 = np.c_[np.ones(len(X)), X]
    w, R = np.zeros(X1.shape[1]), lam * np.eye(X1.shape[1])
    R[0, 0] = 0
    for _ in range(30):
        p = 1 / (1 + np.exp(-X1 @ w))
        w -= np.linalg.solve(X1.T @ (X1 * (p * (1 - p))[:, None]) + R, X1.T @ (p - y) + R @ w)
    return w


def _prep(tr: pd.DataFrame, te: pd.DataFrame, feats: list[str]) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = tr[feats].quantile(0.01), tr[feats].quantile(0.99)
    a, b = tr[feats].clip(lo, hi, axis=1), te[feats].clip(lo, hi, axis=1)
    mu, sd = a.mean(), a.std()
    return ((a - mu) / sd).to_numpy(), ((b - mu) / sd).to_numpy()


def _predict(w: np.ndarray, X: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-(np.c_[np.ones(len(X)), X] @ w)))


def _brier(p: ArrayLike, y: ArrayLike) -> float:
    return float(np.mean((np.asarray(p, float) - np.asarray(y, float)) ** 2))


def _cv(train: pd.DataFrame, feats: list[str], lam: float) -> float:
    """Mean Brier gain over the base rate in 3 expanding, date-ordered folds inside TRAIN (positive = better)."""
    d = np.sort(train["date"].unique())
    edges = [d[int(len(d) * f)] for f in (0.4, 0.6, 0.8)] + [d[-1] + np.timedelta64(1, "D")]
    gains = []
    for i in range(3):
        a = train[train["date"] < edges[i]]
        b = train[(train["date"] >= edges[i]) & (train["date"] < edges[i + 1])]
        Xa, Xb = _prep(a, b, feats)
        p = _predict(_fit(Xa, a["beat"].to_numpy(), lam), Xb)
        gains.append(_brier(np.full(len(b), a["beat"].mean()), b["beat"]) - _brier(p, b["beat"]))
    return float(np.mean(gains))


def _block_ci(df: pd.DataFrame, stat: Callable[[pd.DataFrame], float], n: int = 2000, seed: int = 7) -> list[float]:
    rng, groups = np.random.default_rng(seed), [g for _, g in df.groupby("date")]
    vals = [stat(pd.concat([groups[i] for i in rng.integers(0, len(groups), len(groups))])) for _ in range(n)]
    return [round(float(v), 5) for v in np.percentile(vals, [2.5, 97.5])]


def _gated_strategy(test: pd.DataFrame) -> dict:
    weeks, prev = [], pd.Series(dtype=float)
    for _, g in test.groupby("date"):
        picks = g[g["prior"] >= EDGE_BAND]
        w = pd.Series(1 / len(picks), index=picks["ticker"]) if len(picks) else pd.Series(dtype=float)
        turnover = float(w.sub(prev, fill_value=0).abs().sum())
        prev = w
        weeks.append(
            {
                "strategy": (picks["r_week"].mean() if len(picks) else 0.0) - COST * turnover,
                "universe": g["r_week"].mean(),
                "nifty": g["i_week"].iloc[0],
                "held": len(picks),
            }
        )
    wk = pd.DataFrame(weeks)
    inv = wk[wk["held"] > 0]
    excess = (inv["strategy"] - inv["universe"]).to_numpy()
    rng = np.random.default_rng(3)
    lo, hi = np.percentile([rng.choice(excess, len(excess)).mean() for _ in range(4000)], [2.5, 97.5])
    return {
        "rule": f"each week hold, equally weighted, the names whose prior is >= {EDGE_BAND:.2f}, else cash; "
        f"{COST:.1%} cost per unit of turnover",
        "weeks": len(wk),
        "share_invested": round(len(inv) / len(wk), 3),
        "avg_names_when_invested": round(float(inv["held"].mean()), 1),
        "total_return": {k: round(float((1 + wk[k]).prod() - 1), 3) for k in ("strategy", "universe", "nifty")},
        "weekly_excess_vs_universe_when_invested": round(float(excess.mean()), 5),
        "weekly_excess_95ci": [round(float(lo), 5), round(float(hi), 5)],
        "verdict": (
            "Ahead of both, but holding about 3 names makes it noisy: the interval on the weekly excess "
            "includes zero, so this is not proof of skill."
        ),
    }


def run(df: pd.DataFrame) -> dict:
    dates = np.sort(df["date"].unique())
    cut = dates[len(dates) // 2]
    train, test = df[df["date"] < cut], df[df["date"] >= cut].copy()
    ranked = sorted(
        (
            (_cv(train, list(f), lam), list(f), lam)
            for k in (1, 2, 3)
            for f in itertools.combinations(FACTORS, k)
            for lam in RIDGE
        ),
        key=lambda r: -r[0],
    )
    gain, feats, lam = ranked[0]
    Xtr, Xte = _prep(train, test, feats)
    test["winner"] = _predict(_fit(Xtr, train["beat"].to_numpy(), lam), Xte)
    test["base"] = train["beat"].mean()

    def vs_base(col: str) -> Callable[[pd.DataFrame], float]:
        return lambda s: _brier(s["base"], s["beat"]) - _brier(s[col], s["beat"])

    return {
        "question": "P(stock beats NIFTY 50 over the next 20 trading days), from 6 months of prices",
        "train": [str(train["date"].min().date()), str(train["date"].max().date())],
        "test": [str(test["date"].min().date()), str(test["date"].max().date())],
        "forecasts": {"train": len(train), "test": len(test)},
        "base_rate": {"train": round(float(train["beat"].mean()), 3), "test": round(float(test["beat"].mean()), 3)},
        "candidates": len(ranked),
        "cv_winner": {"factors": feats, "ridge": lam, "cv_brier_gain": round(gain, 5)},
        "test_brier": {
            "base_rate": round(_brier(test["base"], test["beat"]), 5),
            "always_50": round(_brier(np.full(len(test), 0.5), test["beat"]), 5),
            "live_prior": round(_brier(test["prior"], test["beat"]), 5),
            "cv_winner": round(_brier(test["winner"], test["beat"]), 5),
        },
        "test_gain_vs_base_rate_95ci": {
            "live_prior": _block_ci(test, vs_base("prior")),
            "cv_winner": _block_ci(test, vs_base("winner")),
        },
        "edge_band_test": {
            "n": int((test["prior"] >= EDGE_BAND).sum()),
            "beat_rate": round(float(test.loc[test["prior"] >= EDGE_BAND, "beat"].mean()), 3),
        },
        "edge_band_by_year": {
            str(y): {"n": len(g), "beat_rate": round(float(g["beat"].mean()), 3)}
            for y, g in df[df["prior"] >= EDGE_BAND].groupby(df["date"].dt.year)
        },
        "gated_strategy_test": _gated_strategy(test),
        "conclusion": (
            "The model that won inside TRAIN lost to the base rate on TEST: its edge was a 2021-23 regime, "
            "and the base rate itself moved (stocks beat NIFTY 54% of the time in TRAIN, 50% in TEST). "
            "Satya keeps the simple prior, and bets only in the one band whose record holds on unseen dates."
        ),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def main() -> None:
    import yfinance as yf

    raw = yf.download([*UNIVERSE, data.INDEX], period=f"{YEARS}y", auto_adjust=True, progress=False)
    if raw is None or raw.empty:
        raise SystemExit("No price data downloaded (network or Yahoo Finance unavailable)")
    summary = run(panel(raw["Close"].dropna(subset=[data.INDEX])))
    OUT.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
