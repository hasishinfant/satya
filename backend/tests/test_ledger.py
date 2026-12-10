"""Paper-trade ledger: target positions become recorded trades with costs, stops and a running P&L."""

import pytest
from test_api import analyze

from app import ledger
from app.risk import CAPITAL, LIMITS

AT = "2026-12-10T10:00:00+00:00"


def target(ticker: str, qty: int, price: float, why_not: str | None = None) -> dict:
    return {"ticker": ticker, "qty": qty, "price": price, "why_not": why_not}


def holding(book: dict, ticker: str) -> dict | None:
    return next((h for h in book["holdings"] if h["ticker"] == ticker), None)


def test_first_rebalance_buys_the_targets_and_pays_costs():
    book = ledger.rebalance(None, [target("A.NS", 50, 1000.0), target("B.NS", 0, 500.0, "no tested edge")], AT)
    assert [(t["ticker"], t["side"], t["qty"]) for t in book["last_trades"]] == [("A.NS", "BUY", 50)]
    assert book["cash"] == pytest.approx(CAPITAL - 50_000 * (1 + ledger.COST))
    assert holding(book, "A.NS")["stop"] == pytest.approx(1000 * (1 - LIMITS["stop_loss"]))
    assert book["pnl_inr"] == round(-50_000 * ledger.COST)  # only the cost so far
    assert book["value_inr"] == round(book["cash"] + 50 * 1000)


def test_same_targets_again_trade_nothing():
    first = ledger.rebalance(None, [target("A.NS", 50, 1000.0)], AT)
    again = ledger.rebalance(first, [target("A.NS", 50, 1000.0)], AT)
    assert again["last_trades"] == [] and again["cash"] == first["cash"] and len(again["trades"]) == 1


def test_price_moves_show_as_unrealised_then_realised_pnl():
    book = ledger.rebalance(None, [target("A.NS", 50, 1000.0)], AT)
    up = ledger.rebalance(book, [target("A.NS", 50, 1100.0)], AT)
    assert up["unrealised_inr"] == 5_000 and up["last_trades"] == []
    out = ledger.rebalance(up, [target("A.NS", 0, 1100.0, "probability fell below 51%")], AT)
    sell = out["last_trades"][0]
    assert (sell["side"], sell["qty"], sell["why"]) == ("SELL", 50, "exit: probability fell below 51%")
    assert out["realised"] == pytest.approx(5_000 - 55_000 * ledger.COST)
    assert out["holdings"] == [] and out["unrealised_inr"] == 0
    assert out["pnl_inr"] == round(5_000 - 50_000 * ledger.COST - 55_000 * ledger.COST)


def test_stop_loss_exits_and_is_not_bought_back_in_the_same_rebalance():
    book = ledger.rebalance(None, [target("A.NS", 50, 1000.0)], AT)
    hit = ledger.rebalance(book, [target("A.NS", 50, 900.0)], AT)  # below the 8% stop at 920
    assert [(t["side"], t["why"]) for t in hit["last_trades"]] == [("SELL", "stop-loss hit at 900.00")]
    assert holding(hit, "A.NS") is None


def test_small_changes_are_skipped_but_exits_always_go_through():
    book = ledger.rebalance(None, [target("A.NS", 50, 1000.0)], AT)
    assert ledger.rebalance(book, [target("A.NS", 52, 1000.0)], AT)["last_trades"] == []  # ₹2,000 < minimum
    assert ledger.rebalance(book, [target("A.NS", 47, 1000.0)], AT)["last_trades"] == []
    trimmed = ledger.rebalance(book, [target("A.NS", 40, 1000.0)], AT)
    assert [(t["side"], t["qty"], t["why"]) for t in trimmed["last_trades"]] == [("SELL", 10, "trim to target")]
    small = {
        **ledger.new(),
        "holdings": [{"ticker": "A.NS", "qty": 3, "avg_price": 1000.0, "stop": 920.0, "last_price": 1000.0}],
    }
    out = ledger.rebalance(small, [target("A.NS", 0, 1000.0, "no tested edge")], AT)
    assert [(t["side"], t["qty"]) for t in out["last_trades"]] == [
        ("SELL", 3)
    ]  # ₹3,000, but an exit ignores the minimum


def test_buys_never_spend_more_than_the_cash():
    book = ledger.rebalance(None, [target("A.NS", 900, 1000.0), target("B.NS", 900, 1000.0)], AT)
    assert book["cash"] >= 0
    assert sum(h["qty"] for h in book["holdings"]) == int(CAPITAL / (1000 * (1 + ledger.COST)))


def test_holdings_without_a_new_target_are_kept_at_their_last_price():
    book = ledger.rebalance(None, [target("A.NS", 50, 1000.0)], AT)
    later = ledger.rebalance(book, [target("B.NS", 20, 500.0)], AT)
    assert holding(later, "A.NS")["qty"] == 50 and holding(later, "B.NS")["qty"] == 20


def test_the_api_returns_a_ledger_the_browser_sends_back(client):
    pos = {**analyze(client)["position"], "prob": 0.75, "direction": "outperform", "edge": True}
    first = client.post("/api/portfolio", json={"positions": [pos]}).json()["ledger"]
    assert first["last_trades"] and first["last_trades"][0]["side"] == "BUY"
    stored = {k: first[k] for k in ("cash", "realised", "costs", "holdings", "trades")}
    again = client.post("/api/portfolio", json={"positions": [pos], "ledger": stored}).json()["ledger"]
    assert again["last_trades"] == [] and again["trades"] == first["trades"]
    empty = client.post("/api/portfolio", json={"positions": [], "ledger": stored}).json()
    assert empty["empty"] and empty["ledger"]["holdings"] == first["holdings"]


def test_the_api_rejects_a_malformed_ledger(client):
    bad = {
        "cash": 1,
        "realised": 0,
        "costs": 0,
        "holdings": [{"ticker": "../x", "qty": 1, "avg_price": 1, "stop": 0, "last_price": 1}],
    }
    assert client.post("/api/portfolio", json={"positions": [], "ledger": bad}).status_code == 422
