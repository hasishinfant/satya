"""Risk manager: deterministic paper portfolio with hard limits and stress tests.

Paper trading only. No orders are ever sent anywhere.
"""
import numpy as np
import pandas as pd

LIMITS = {
    "max_position": 0.10,   # 10% of capital per stock
    "max_sector": 0.30,     # 30% per sector
    "max_drawdown": 0.15,   # portfolio drawdown budget (historical simulation)
    "stop_loss": 0.08,      # per-position paper stop-loss
    "min_prob": 0.55,       # only hold names with >55% probability of beating NIFTY
}
CAPITAL = 1_000_000  # ₹10 lakh paper capital

# Approximate one-day sensitivity of each sector to a surprise +50 bps RBI repo-rate hike.
RATE_HIKE_SENSITIVITY = {
    "Financial Services": -0.040, "Real Estate": -0.060, "Consumer Cyclical": -0.035,
    "Industrials": -0.030, "Utilities": -0.025, "Basic Materials": -0.025, "Energy": -0.020,
    "Communication Services": -0.020, "Consumer Defensive": -0.015, "Healthcare": -0.012,
    "Technology": -0.010,
}


def rate_sensitivity(sector: str) -> float:
    return RATE_HIKE_SENSITIVITY.get(sector, -0.025)


def _size(rows: list[dict], notes: list[str]) -> None:
    """Weight eligible names by edge / volatility, capped per position."""
    total_raw = sum(r["raw"] for r in rows if r["eligible"]) or 1
    for r in rows:
        share = r["raw"] / total_raw if r["eligible"] else 0.0
        r["weight"] = min(share, LIMITS["max_position"])
        if share > LIMITS["max_position"]:
            notes.append(f"{r['ticker']}: capped at the {LIMITS['max_position']:.0%} position limit")
        if not r["eligible"]:
            r["why_not"] = (f"probability {r['prob']:.0%} is below the {LIMITS['min_prob']:.0%} entry bar"
                            if r["prob"] < LIMITS["min_prob"] else f"forecast is {r['direction']}")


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
    df = pd.concat({r["ticker"]: r["returns"] for r in held}, axis=1).fillna(0)
    curve = np.cumprod(1 + df.values @ np.array([r["weight"] for r in held]))
    dd = float((curve / np.maximum.accumulate(curve) - 1).min())
    if dd < -LIMITS["max_drawdown"]:
        scale = LIMITS["max_drawdown"] / abs(dd)
        for r in held:
            r["weight"] *= scale
        notes.append(f"Exposure scaled by {scale:.2f} to keep historical drawdown within {LIMITS['max_drawdown']:.0%}")
        dd *= scale
    return dd


def build(analyses: dict[str, dict]) -> dict:
    """analyses: ticker -> {'prob', 'direction', 'sector', 'vol', 'beta', 'returns' (pd.Series), 'price'}"""
    rows = [{**a, "ticker": t,
             "eligible": a["prob"] >= LIMITS["min_prob"] and a["direction"] == "outperform",
             "raw": max(a["prob"] - 0.5, 0) / max(a["vol"], 0.05)} for t, a in analyses.items()]
    notes: list[str] = []
    _size(rows, notes)
    sectors = _cap_sectors(rows, notes)
    hist_dd = _cap_drawdown(rows, notes)

    invested = sum(r["weight"] for r in rows)
    positions = []
    for r in sorted(rows, key=lambda x: -x["weight"]):
        amt = r["weight"] * CAPITAL
        positions.append({
            "ticker": r["ticker"], "sector": r["sector"], "prob": round(r["prob"], 3), "direction": r["direction"],
            "weight": round(r["weight"], 4), "amount_inr": round(amt), "price": r["price"],
            "qty": int(amt // r["price"]) if r["price"] else 0,
            "stop_loss": round(r["price"] * (1 - LIMITS["stop_loss"]), 2) if r["weight"] > 0 else None,
            "why_not": r.get("why_not"),
        })

    def shock(name, desc, fn):
        loss = sum(r["weight"] * fn(r) for r in rows)
        return {"scenario": name, "description": desc, "portfolio_impact": round(loss, 4),
                "impact_inr": round(loss * CAPITAL), "within_budget": loss > -LIMITS["max_drawdown"]}

    top_sector = max(sectors, key=lambda s: sum(r["weight"] for r in sectors[s])) if rows else "-"
    stress = [
        shock("RBI +50 bps surprise hike", "Sector rate sensitivities plus a 2% market drop scaled by beta",
              lambda r: rate_sensitivity(r["sector"]) + r["beta"] * -0.02),
        shock("NIFTY -10% crash", "Each holding falls by beta x 10%", lambda r: r["beta"] * -0.10),
        shock(f"{top_sector} sector -20%", "Largest sector exposure drops 20%",
              lambda r: -0.20 if r["sector"] == top_sector else 0.0),
        shock("Every stop-loss hit", f"All holdings fall {LIMITS['stop_loss']:.0%} and are exited",
              lambda r: -LIMITS["stop_loss"]),
    ]
    sector_w = {s: round(sum(r["weight"] for r in rs), 4) for s, rs in sectors.items()}
    return {
        "capital_inr": CAPITAL, "invested": round(invested, 4), "cash": round(1 - invested, 4),
        "limits": LIMITS, "positions": positions, "sector_weights": sector_w,
        "historical_drawdown": round(hist_dd, 4), "stress_tests": stress, "notes": notes,
        "paper_only": True,
    }
