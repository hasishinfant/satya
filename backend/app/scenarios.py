"""How sure, and what could happen: a range around the probability and three 4-week scenarios.

Range: grounded in the held-out backtest (calibration.json). For the band the forecast falls in, it adds
how far that band was off (calibration error) to the 95% Wilson interval of how often such forecasts came
true. A band with few past forecasts therefore gets a wide range.

Scenarios: the stock's return relative to NIFTY over 20 trading days is modelled as normal, with spread
from its own recent tracking error and a centre chosen so that P(beat NIFTY) equals the forecast. The
10th / 50th / 90th percentiles are the bear / base / bull cases. Fat tails make the extremes likelier
than this suggests, which the output says.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist

CALIBRATION = Path(__file__).with_name("calibration.json")
HORIZON_DAYS = 20
Z90 = NormalDist().inv_cdf(0.9)


@lru_cache(maxsize=1)
def _bins() -> tuple[dict, ...]:
    try:
        bins = json.loads(CALIBRATION.read_text())["bins"]
    except (OSError, ValueError, KeyError):
        return ()
    out = []
    for b in bins:
        lo, hi = (float(x) for x in b["range"].replace("–", "-").split("-"))
        out.append({**b, "lo": lo, "hi": hi})
    return tuple(out)


def _wilson(k: float, n: float, z: float = 1.96) -> tuple[float, float]:
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


# The backtest made a forecast every week for a 4-week horizon, so neighbouring outcomes overlap and are not
# independent. Each band is counted as a quarter as many independent forecasts, or its interval would look
# about twice as precise as the evidence allows.
OVERLAP = 4


def _band(p: float) -> dict | None:
    b = next((b for b in _bins() if b["lo"] <= p <= b["hi"]), None)
    return b if b and b["n"] else None


def _interval(b: dict) -> tuple[float, float]:
    n = max(b["n"] / OVERLAP, 1.0)
    return _wilson(b["observed"] * n, n)


def tested_edge(prior: float) -> dict | None:
    """Has the statistical part of this forecast shown an edge on unseen dates? Only the prior was backtested,
    so it is judged by the band the prior falls in: an edge needs the band's whole 95% interval on its side of 50%."""
    b = _band(prior)
    if not b:
        return None
    lo, hi = _interval(b)
    edge = "up" if lo > 0.5 and b["predicted"] > 0.5 else "down" if hi < 0.5 and b["predicted"] < 0.5 else "none"
    return {
        "edge": edge,
        "band": [b["lo"], b["hi"]],
        "n": b["n"],
        "observed": b["observed"],
        "interval": [round(lo, 3), round(hi, 3)],
    }


def probability_range(p: float) -> dict | None:
    b = _band(p)
    if not b:
        return None
    lo, hi = _interval(b)
    half = (hi - lo) / 2 + abs(b["observed"] - b["predicted"])
    return {
        "low": round(max(p - half, 0.02), 3),
        "high": round(min(p + half, 0.98), 3),
        "based_on": b["n"],
        "how": (
            f"In the held-out backtest, {b['n']:,} forecasts between {b['lo']:.0%} and {b['hi']:.0%} came true "
            f"{b['observed']:.0%} of the time (95% interval {lo:.0%}–{hi:.0%}, counting overlapping 4-week windows once); the range adds "
            "that uncertainty and the band's calibration error around this forecast."
        ),
    }


def scenarios(p: float, tracking_error: float | None, capital: float = 100_000) -> dict | None:
    """Bear / base / bull 4-week return vs NIFTY, and the gain or loss vs NIFTY on Rs 1 lakh."""
    if not tracking_error or tracking_error <= 0:
        return None
    sd = tracking_error * math.sqrt(HORIZON_DAYS / 252)
    mu = sd * NormalDist().inv_cdf(min(max(p, 0.01), 0.99))
    cases = [
        ("Bear case", "1 in 10 chance of worse", mu - Z90 * sd),
        ("Base case", "middle outcome", mu),
        ("Bull case", "1 in 10 chance of better", mu + Z90 * sd),
    ]
    return {
        "horizon": "4 weeks",
        "vs": "NIFTY 50",
        "cases": [
            {"name": n, "odds": o, "excess_return": round(r, 4), "on_1_lakh": round(r * capital)} for n, o, r in cases
        ],
        "assumption": (
            f"Return vs NIFTY modelled as normal with this stock's recent tracking error "
            f"({tracking_error:.0%} a year). Real returns have fatter tails, so extremes are likelier than shown."
        ),
    }
