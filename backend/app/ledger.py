"""Paper-trade ledger: turns the risk manager's target positions into recorded paper trades.

Paper trading only: nothing is ever sent to a broker. The server keeps no state; the browser
holds the ledger and sends it back with each portfolio request, and gets the updated copy.

Each rebalance, in this order:
  1. Mark every holding to its latest analysed price.
  2. Exit any holding at or below its stop-loss (and do not buy it back in the same rebalance).
  3. Sell what the risk manager no longer wants, or wants less of.
  4. Buy towards the targets with the cash available.
Every trade pays COST (brokerage, taxes and slippage). Changes smaller than MIN_TRADE_INR are
skipped so small forecast moves do not churn the book; exits always go through.
"""

from .risk import CAPITAL, LIMITS

COST = 0.001  # 0.1% of the trade value
MIN_TRADE_INR = 5_000
MAX_TRADES_KEPT = 200


def new() -> dict:
    return {"cash": float(CAPITAL), "realised": 0.0, "costs": 0.0, "holdings": [], "trades": []}


def _trade(book: dict, h: dict, qty: int, price: float, at: str, why: str) -> None:
    """Fill qty shares (negative = sell) at price, and record it."""
    value = abs(qty) * price
    cost = value * COST
    if qty > 0:
        h["avg_price"] = (h["avg_price"] * h["qty"] + value) / (h["qty"] + qty)
        h["stop"] = round(h["avg_price"] * (1 - LIMITS["stop_loss"]), 2)
        book["cash"] -= value + cost
    else:
        pnl = (price - h["avg_price"]) * -qty
        book["realised"] += pnl - cost
        book["cash"] += value - cost
    h["qty"] += qty
    book["costs"] += cost
    book["trades"].append(
        {
            "at": at,
            "ticker": h["ticker"],
            "side": "BUY" if qty > 0 else "SELL",
            "qty": abs(qty),
            "price": round(price, 2),
            "value_inr": round(value),
            "cost_inr": round(cost, 2),
            "why": why,
        }
    )


def rebalance(ledger: dict | None, targets: list[dict], at: str) -> dict:
    """targets: the risk manager's positions (ticker, qty, price, why_not). Returns the updated ledger
    with this rebalance's trades in `last_trades` and a mark-to-market summary."""
    book = {**new(), **(ledger or {})}
    book["holdings"] = [dict(h) for h in book["holdings"]]
    book["trades"] = list(book["trades"])
    before = len(book["trades"])
    held = {h["ticker"]: h for h in book["holdings"]}
    want = {t["ticker"]: t for t in targets}

    stopped = set()
    for t, h in held.items():
        if t in want:
            h["last_price"] = want[t]["price"]
        if h["qty"] > 0 and h["last_price"] <= h["stop"]:
            _trade(book, h, -h["qty"], h["last_price"], at, f"stop-loss hit at {h['last_price']:,.2f}")
            stopped.add(t)

    for t, target in want.items():  # sells first, so their cash can fund the buys
        h = held.get(t)
        if h and t not in stopped and target["qty"] < h["qty"]:
            cut = h["qty"] - target["qty"]
            if target["qty"] == 0 or cut * target["price"] >= MIN_TRADE_INR:
                why = f"exit: {target['why_not']}" if target["qty"] == 0 and target.get("why_not") else "trim to target"
                _trade(book, h, -cut, target["price"], at, why)

    for t, target in want.items():
        if t in stopped:
            continue
        h = held.setdefault(t, {"ticker": t, "qty": 0, "avg_price": 0.0, "stop": 0.0, "last_price": target["price"]})
        affordable = int(book["cash"] / (target["price"] * (1 + COST)))
        add = min(target["qty"] - h["qty"], affordable)
        if add > 0 and add * target["price"] >= MIN_TRADE_INR:
            _trade(book, h, add, target["price"], at, "new position" if h["qty"] == 0 else "add to target")

    book["holdings"] = [h for h in held.values() if h["qty"] > 0]
    book["last_trades"] = book["trades"][before:]
    book["trades"] = book["trades"][-MAX_TRADES_KEPT:]
    return {**book, **_summary(book)}


def _summary(book: dict) -> dict:
    market = sum(h["qty"] * h["last_price"] for h in book["holdings"])
    unrealised = sum(h["qty"] * (h["last_price"] - h["avg_price"]) for h in book["holdings"])
    value = book["cash"] + market
    return {
        "value_inr": round(value),
        "pnl_inr": round(value - CAPITAL),
        "return": round(value / CAPITAL - 1, 4),
        "unrealised_inr": round(unrealised),
        "cash": round(book["cash"], 2),
        "realised": round(book["realised"], 2),
        "costs": round(book["costs"], 2),
    }
