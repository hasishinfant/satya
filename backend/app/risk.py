"""Risk manager: deterministic paper portfolio with hard limits and stress tests.

Paper trading only. No orders are ever sent anywhere.
"""

from collections.abc import Callable

import numpy as np
import pandas as pd

LIMITS = {
    "max_position": 0.10,  # 10% of capital per stock
    "max_sector": 0.30,  # 30% per sector
    "max_drawdown": 0.15,  # portfolio drawdown budget (historical simulation)
    "stop_loss": 0.08,  # per-position paper stop-loss
    "min_prob": 0.51,  # more than 51% to beat NIFTY, and the statistical part must have a tested edge
    "target_vol": 0.15,  # annualised volatility budget for the whole paper portfolio
}
VAR_LEVEL = 0.95
# Position size = SIZE_SCALE x edge / volatility. A 55% name at 25% volatility reaches the 10% cap;
# a 52% name gets about 4%. Small edges get small positions instead of none or all.
SIZE_SCALE = 0.5
CAPITAL = 1_000_000  # ₹10 lakh paper capital

# Approximate one-day sensitivity of each sector to a surprise +50 bps RBI repo-rate hike.
RATE_HIKE_SENSITIVITY = {
    "Financial Services": -0.040,
    "Real Estate": -0.060,
    "Consumer Cyclical": -0.035,
    "Industrials": -0.030,
    "Utilities": -0.025,
    "Basic Materials": -0.025,
    "Energy": -0.020,
    "Communication Services": -0.020,
    "Consumer Defensive": -0.015,
    "Healthcare": -0.012,
    "Technology": -0.010,
}


def rate_sensitivity(sector: str) -> float:
    return RATE_HIKE_SENSITIVITY.get(sector, -0.025)


def _frame(rows: list[dict]) -> pd.DataFrame:
    """Daily returns of the given rows, aligned on common dates (falls back to an outer join when the
    stocks were analysed on different days and share too few dates)."""
    if not rows:
        return pd.DataFrame()
    series = {r["ticker"]: r["returns"] for r in rows}
    df = pd.concat(series, axis=1, join="inner").dropna()
    return df if len(df) >= 40 else pd.concat(series, axis=1).fillna(0)


def _correlation_penalty(rows: list[dict], notes: list[str]) -> None:
    """Names that move together are one bet, not several: divide each raw weight by
    1 + its average correlation with the other candidates."""
    cand = [r for r in rows if r["eligible"]]
    if len(cand) < 2:
        return
    corr = _frame(cand).corr().fillna(0)
    for r in cand:
        others = corr[r["ticker"]].drop(r["ticker"])
        avg = float(np.mean(others.to_numpy()))
        r["avg_corr"] = round(avg, 3)
        r["raw"] /= 1 + max(avg, 0.0)
        if avg > 0.6:
            notes.append(f"{r['ticker']}: average correlation {avg:.2f} with the other holdings, size reduced")


def _size(rows: list[dict], notes: list[str]) -> None:
    """Size each eligible name by its own edge / volatility (not a share of the others), capped per position.
    What is not allocated stays in cash."""
    for r in rows:
        want = SIZE_SCALE * r["raw"] if r["eligible"] else 0.0
        r["weight"] = min(want, LIMITS["max_position"])
        if want > LIMITS["max_position"]:
            notes.append(f"{r['ticker']}: capped at the {LIMITS['max_position']:.0%} position limit")
        if r["prob"] <= LIMITS["min_prob"]:
            r["why_not"] = (
                f"{r['prob']:.0%} to beat NIFTY is no real edge (entry needs more than "
                f"{LIMITS['min_prob']:.0%}), so it stays in cash"
            )
        elif not r["eligible"]:
            r["why_not"] = (
                "no tested edge: in the backtest, forecasts like this one beat NIFTY about half the "
                "time, so it stays in cash"
            )


def _cap_sectors(rows: list[dict], notes: list[str]) -> dict[str, list[dict]]:
    sectors: dict[str, list[dict]] = {}
    for r in rows:
        sectors.setdefault(r["sector"], []).append(r)
    for s, rs in sectors.items():
        tot = sum(r["weight"] for r in rs)
        if tot > LIMITS["max_sector"]:
            for r in rs:
                r["weight"] *= LIMITS["max_sector"] / tot
            notes.append(f"{s}: scaled down to the {LIMITS['max_sector']:.0%} sector limit")
    return sectors


def _cap_drawdown(rows: list[dict], notes: list[str]) -> float:
    """Historical simulation of current weights; scale exposure down if the drawdown budget is breached."""
    held = [r for r in rows if r["weight"] > 0]
    if not held:
        return 0.0
    df = _frame(held)
    curve = np.cumprod(1 + df.values @ np.array([r["weight"] for r in held]))
    dd = float((curve / np.maximum.accumulate(curve) - 1).min())
    if dd < -LIMITS["max_drawdown"]:
        scale = LIMITS["max_drawdown"] / abs(dd)
        for r in held:
            r["weight"] *= scale
        notes.append(f"Exposure scaled by {scale:.2f} to keep historical drawdown within {LIMITS['max_drawdown']:.0%}")
        dd *= scale
    return dd


def _cap_volatility(rows: list[dict], notes: list[str]) -> None:
    """Scale exposure so the portfolio's annualised volatility (covariance-based) stays within budget."""
    held = [r for r in rows if r["weight"] > 0]
    if not held:
        return
    w = np.array([r["weight"] for r in held])
    cov = _frame(held).cov().to_numpy() * 252
    vol = float(np.sqrt(max(w @ cov @ w, 0)))
    if vol > LIMITS["target_vol"]:
        scale = LIMITS["target_vol"] / vol
        for r in held:
            r["weight"] *= scale
        notes.append(f"Exposure scaled by {scale:.2f} to keep portfolio volatility within {LIMITS['target_vol']:.0%}")


def risk_report(rows: list[dict], bench: pd.Series | None = None) -> dict:
    """Ex-ante risk of the final weights: volatility, each holding's share of risk, historical VaR and
    expected shortfall, and a hindsight replay of these weights against the NIFTY 50."""
    held = [r for r in rows if r["weight"] > 0]
    if not held:
        return {"volatility": 0.0, "var_1d": 0.0, "es_1d": 0.0, "risk_share": {}, "replay": None}
    df = _frame(held)
    w = np.array([r["weight"] for r in held])
    cov = df.cov().to_numpy() * 252
    var_p = float(w @ cov @ w)
    contrib = w * (cov @ w) / var_p if var_p > 0 else np.zeros_like(w)
    port = pd.Series(df.to_numpy() @ w, index=df.index)
    q = float(np.quantile(port, 1 - VAR_LEVEL))
    var_1d, es_1d = -q, -float(port[port <= q].mean())
    stand_alone = float(sum(r["weight"] * r["vol"] for r in held))

    curve = (1 + port).cumprod()
    dd = curve / curve.cummax() - 1
    b = bench.reindex(port.index).fillna(0) if bench is not None and len(bench) else None
    bcurve = (1 + b).cumprod() if b is not None else None
    label = (lambda i: i.strftime("%Y-%m-%d")) if isinstance(port.index, pd.DatetimeIndex) else str
    replay = {
        "dates": [label(i) for i in port.index],
        "portfolio": [round(float(v), 4) for v in curve],
        "nifty": [round(float(v), 4) for v in bcurve] if bcurve is not None else None,
        "drawdown": [round(float(v), 4) for v in dd],
        "total_return": round(float(curve.iloc[-1] - 1), 4),
        "nifty_return": round(float(bcurve.iloc[-1] - 1), 4) if bcurve is not None else None,
        "max_drawdown": round(float(dd.min()), 4),
        "note": (
            f"Today's weights replayed over the last {len(port)} trading days. Hindsight: it shows how "
            "this mix behaves, not a track record (the weights were chosen today)."
        ),
    }
    return {
        "volatility": round(float(np.sqrt(var_p)), 4),
        "diversification": round(stand_alone / float(np.sqrt(var_p)), 2) if var_p > 0 else None,
        "var_1d": round(var_1d, 4),
        "es_1d": round(es_1d, 4),
        "var_1d_inr": round(var_1d * CAPITAL),
        "es_1d_inr": round(es_1d * CAPITAL),
        "var_level": VAR_LEVEL,
        "days": int(len(port)),
        "risk_share": {r["ticker"]: round(float(c), 3) for r, c in zip(held, contrib, strict=True)},
        "replay": replay,
        "method": "Historical simulation on daily returns; covariance-based volatility and risk shares.",
    }


def _position(r: dict, risk_share: dict) -> dict:
    """One sized holding, in rupees and shares, with its stop-loss."""
    amt = r["weight"] * CAPITAL
    return {
        "ticker": r["ticker"],
        "sector": r["sector"],
        "prob": round(r["prob"], 3),
        "direction": r["direction"],
        "weight": round(r["weight"], 4),
        "amount_inr": round(amt),
        "price": r["price"],
        "qty": int(amt // r["price"]) if r["price"] else 0,
        "stop_loss": round(r["price"] * (1 - LIMITS["stop_loss"]), 2) if r["weight"] > 0 else None,
        "why_not": r.get("why_not"),
        "avg_corr": r.get("avg_corr"),
        "risk_share": risk_share.get(r["ticker"], 0.0),
    }


def stress_tests(rows: list[dict], sectors: dict[str, list[dict]]) -> list[dict]:
    """The sized portfolio under four shocks, each checked against the drawdown limit."""

    def shock(name: str, desc: str, fn: Callable[[dict], float]) -> dict:
        loss = sum(r["weight"] * fn(r) for r in rows)
        return {
            "scenario": name,
            "description": desc,
            "portfolio_impact": round(loss, 4),
            "impact_inr": round(loss * CAPITAL),
            "within_budget": loss > -LIMITS["max_drawdown"],
        }

    top_sector = max(sectors, key=lambda s: sum(r["weight"] for r in sectors[s])) if rows else "-"
    return [
        shock(
            "RBI +50 bps surprise hike",
            "Sector rate sensitivities plus a 2% market drop scaled by beta",
            lambda r: rate_sensitivity(r["sector"]) + r["beta"] * -0.02,
        ),
        shock("NIFTY -10% crash", "Each holding falls by beta x 10%", lambda r: r["beta"] * -0.10),
        shock(
            f"{top_sector} sector -20%",
            "Largest sector exposure drops 20%",
            lambda r: -0.20 if r["sector"] == top_sector else 0.0,
        ),
        shock(
            "Every stop-loss hit",
            f"All holdings fall {LIMITS['stop_loss']:.0%} and are exited",
            lambda r: -LIMITS["stop_loss"],
        ),
    ]


def build(analyses: dict[str, dict], bench: pd.Series | None = None) -> dict:
    """analyses: ticker -> {'prob', 'direction', 'sector', 'vol', 'beta', 'returns' (pd.Series), 'price'}.
    bench: NIFTY 50 daily returns on the same dates, for the replay."""
    rows = [
        {
            **a,
            "ticker": t,
            "eligible": a["prob"] > LIMITS["min_prob"] and a.get("edge", False),
            "raw": max(a["prob"] - 0.5, 0) / max(a["vol"], 0.05),
        }
        for t, a in analyses.items()
    ]
    notes: list[str] = []
    _correlation_penalty(rows, notes)
    _size(rows, notes)
    sectors = _cap_sectors(rows, notes)
    _cap_volatility(rows, notes)
    hist_dd = _cap_drawdown(rows, notes)
    report = risk_report(rows, bench)

    invested = sum(r["weight"] for r in rows)
    positions = [_position(r, report["risk_share"]) for r in sorted(rows, key=lambda x: -x["weight"])]
    stress = stress_tests(rows, sectors)
    sector_w = {s: round(sum(r["weight"] for r in rs), 4) for s, rs in sectors.items()}
    return {
        "capital_inr": CAPITAL,
        "invested": round(invested, 4),
        "cash": round(1 - invested, 4),
        "limits": LIMITS,
        "positions": positions,
        "sector_weights": sector_w,
        "historical_drawdown": round(hist_dd, 4),
        "stress_tests": stress,
        "notes": notes,
        "risk": report,
        "paper_only": True,
    }
