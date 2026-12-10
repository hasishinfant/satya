"""The judge's reasoning: cited steps set its probability, and the ladder from 50% to the final forecast adds up.

The online tests run the real pipeline with the LLM switched on, but every model call is faked; any call that
would reach the network fails the test instead of silently falling back."""

import dataclasses
import json

import httpx
import pytest
from conftest import RBI_RELEASE, fake_research
from test_api import analyze, feed_item

from app import agents, data, llm
from app.session import Case, Run

# Evidence the statistical model does not use, added to the fake research for these tests.
NEWS = {
    "id": "E3",
    "kind": "news",
    "source": "Reuters",
    "url": "https://www.reuters.com/x",
    "tier": 2,
    "published": "2026-12-09T00:00:00+00:00",
    "origin": "researcher",
    "text": "Test Bank wins a large government banking mandate that should lift its fee income next year.",
}
FUND = {
    "id": "E4",
    "kind": "fundamentals",
    "source": "Yahoo Finance (fundamentals)",
    "url": "",
    "tier": 1,
    "published": "2026-12-09T00:00:00+00:00",
    "origin": "researcher",
    "text": "For Test Bank Limited (Financial Services sector): return on equity is 17.2%; profit margin is 24.1%.",
}

GOOD = {
    "claim": "Test Bank won a large government banking mandate that should lift fee income",
    "evidence_id": "E3",
    "quote": "wins a large government banking mandate",
    "effect_pp": 3,
}
CAPPED = {
    "claim": "Return on equity is 17.2%, but margins may compress",
    "evidence_id": "E4",
    "quote": "return on equity is 17.2%",
    "effect_pp": -20,
}
FAKE_QUOTE = {
    "claim": "Profits doubled",
    "evidence_id": "E3",
    "quote": "profits doubled in the quarter",
    "effect_pp": 8,
}
MADE_UP = {
    "claim": "Revenue grew 45% this year",
    "evidence_id": "E4",
    "quote": "return on equity is 17.2%",
    "effect_pp": 6,
}
UNSUPPORTED = {
    "claim": "UNSUPPORTED the bank is the market leader",
    "evidence_id": "E4",
    "quote": "profit margin is 24.1%",
    "effect_pp": 5,
}
NO_SIZE = {
    "claim": "Test Bank won a mandate",
    "evidence_id": "E3",
    "quote": "wins a large government banking mandate",
    "effect_pp": "a lot",
}
# Cites the 3-month comparison the statistical model is already built from.
REUSED = {
    "claim": "Test Bank outperformed the NIFTY 50 by 2.0 percentage points",
    "evidence_id": "E2",
    "quote": "so it outperformed the index by 2.0 percentage points",
    "effect_pp": 4,
}


def assert_adds_up(rows: list[dict]) -> None:
    """Each subtotal equals the previous value plus the effects in between (to within the ladder's rounding)."""
    value = rows[0]["value"]
    for r in rows[1:]:
        if "effect" in r:
            value += r["effect"]
        else:
            got = r.get("exact", r["value"])  # the final row is rounded to a whole percent for display
            assert got == pytest.approx(value, abs=agents.LADDER_MIN), r["label"]
            assert r["value"] == pytest.approx(got, abs=0.0051)  # half a percent, plus float error
            value = got
    assert rows[0]["kind"] == "start" and rows[-1]["kind"] == "final"


# ---------------------------------------------------------------- pure functions
@pytest.mark.parametrize(
    "raw, expected",
    [
        (3, 0.03),
        (-20, -0.08),
        (8.0, 0.08),
        ("2.5", 0.025),
        ("a lot", None),
        (None, None),
        (float("nan"), None),
        (True, None),
    ],
)
def test_step_effect_is_capped_and_needs_a_number(raw, expected):
    got = agents.step_effect({"effect_pp": raw})
    assert got == (pytest.approx(expected) if expected is not None else None)


def test_judge_view_is_the_prior_plus_steps_within_bounds():
    assert agents.judge_view(0.52, [{"effect_pp": 3}, {"effect_pp": -1}]) == pytest.approx(0.54)
    assert agents.judge_view(0.70, [{"effect_pp": 8}, {"effect_pp": 8}]) == agents.JUDGE_BOUNDS[1]
    assert agents.judge_view(0.48, []) == 0.48  # no cited reason, no move


@pytest.mark.parametrize(
    "comps, prior, steps, llm_p, final, rejected",
    [
        # mean reversion only
        (
            [{"factor": "3-month mean reversion vs NIFTY", "value": "+2.0 pp", "effect": -0.006}],
            0.494,
            [GOOD],
            0.524,
            0.51,
            False,
        ),
        # reversion + rate rule, shrunk for volatility, and a capped step
        (
            [
                {"factor": "3-month mean reversion vs NIFTY", "value": "-9 pp", "effect": 0.027},
                {
                    "factor": "RBI rate hike (F1) vs Financial Services sensitivity",
                    "value": "-4%",
                    "effect": -0.04,
                    "evidence_id": "F1",
                },
                {"factor": "volatility shrinkage", "value": "45% annualised", "effect": "x0.71 toward 50%"},
            ],
            0.491,
            [GOOD, CAPPED],
            0.441,
            0.47,
            False,
        ),
        # the judge hits its upper bound
        ([], 0.5, [{**GOOD, "effect_pp": 8}] * 4, 0.75, 0.62, False),
        # a consistency check kept the previous view instead
        ([], 0.47, [GOOD], 0.52, 0.5, True),
    ],
)
def test_ladder_rows_add_up_from_50_to_the_final_number(comps, prior, steps, llm_p, final, rejected):
    rows = agents.reasoning_ladder(prior, comps, steps, llm_p, final, rejected)
    assert_adds_up(rows)
    assert [r["value"] for r in rows if r["kind"] == "subtotal"] == [prior, llm_p]
    labels = " ".join(r["label"] for r in rows)
    assert ("Consistency check" in labels) == rejected


# ---------------------------------------------------------------- the online pipeline, with fake models
@pytest.fixture
def online(client, monkeypatch):
    """The real pipeline with the LLM on. Debaters and explainer use their rule-based output, the support
    check marks claims containing UNSUPPORTED as unsupported, and the judge returns `script["judge"]`."""
    script: dict = {"judge": {}, "seen": []}

    def research(ticker):
        res = fake_research(ticker)
        return {**res, "evidence": res["evidence"] + [NEWS, FUND]}

    monkeypatch.setattr(data, "research", research)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "HTTP", httpx.Client(transport=httpx.MockTransport(_no_network)))
    monkeypatch.setattr(llm, "prompt_guard_score", lambda text, meter: 0.0)
    for name, at in (("debate", 3), ("change_explanation", 5)):
        orig = getattr(agents, name)
        monkeypatch.setattr(agents, name, lambda *a, _o=orig, _i=at: _o(*a[:_i], False, *a[_i + 1 :]))
    explain = agents.explain
    monkeypatch.setattr(agents, "explain", lambda *a: explain(*a[:4], dataclasses.replace(a[4], online=False)))

    def chat_json(system, user, meter, **kw):
        assert "check citations" in system, "unexpected model call"
        items = json.loads(user)["items"]
        return {
            "verdicts": [
                {"i": it["i"], "supported": "UNSUPPORTED" not in it["claim"], "why": "not in source"} for it in items
            ]
        }

    def judge(case, verified, run, previous=None, deep=True):
        script["seen"].append(previous)
        script["deep"] = deep
        return {
            "thesis": "Cited reasoning.",
            "what_would_change_my_mind": [],
            "confidence_note": "",
            **{k: ([dict(x) for x in v] if isinstance(v, list) else v) for k, v in script["judge"].items()},
        }

    monkeypatch.setattr(agents.llm, "chat_json", chat_json)
    monkeypatch.setattr(agents, "judge", judge)
    agents._SUPPORT_CACHE.clear()
    return script


def _no_network(request):
    raise AssertionError(f"test tried to reach the network: {request.url}")


def test_only_verified_cited_steps_move_the_judge(client, online):
    online["judge"] = {
        "reasoning_steps": [GOOD, CAPPED, FAKE_QUOTE, MADE_UP, UNSUPPORTED, NO_SIZE, REUSED],
        "key_drivers": [{k: GOOD[k] for k in ("claim", "evidence_id", "quote")}],
    }
    res = analyze(client)
    f = res["forecast"]
    # Judge = prior + 3 pts (GOOD) - 8 pts (CAPPED at the limit); the other four steps move nothing.
    assert f["llm_probability"] == pytest.approx(agents.judge_view(f["statistical_prior"], [GOOD, CAPPED]))
    steps = [r for r in f["reasoning"] if r["kind"] == "step"]
    assert [(s["evidence_id"], s["effect"]) for s in steps] == [("E3", 0.03), ("E4", -0.08)]
    assert all(s["quote"] for s in steps)
    assert_adds_up(f["reasoning"])
    assert f["reasoning"][-1]["value"] == f["probability"]
    assert not [r for r in f["reasoning"] if r["kind"] == "blend" and abs(r["effect"]) < agents.LADDER_MIN]

    why = {d["claim"]: d["why"] for d in res["citations"]["dropped_as_hallucination"] if d["agent"] == "judge"}
    assert "quote not found" in why["Profits doubled"]
    assert "45%" in why["Revenue grew 45% this year"]
    assert "does not support" in why["UNSUPPORTED the bank is the market leader"]
    assert len(res["key_drivers"]) == 1
    assert online["deep"] is True  # the debaters were not rate limited, so the judge reasons in depth
    # Re-using the statistical model's own input is set aside as double counting, not as a hallucination.
    assert [d["evidence_id"] for d in f["double_counted"]] == ["E2"]
    assert "Test Bank outperformed the NIFTY 50 by 2.0 percentage points" not in why


def test_no_verified_steps_means_the_judge_keeps_the_statistical_view(client, online):
    online["judge"] = {"reasoning_steps": [FAKE_QUOTE, MADE_UP], "key_drivers": []}
    f = analyze(client)["forecast"]
    assert f["llm_probability"] == f["statistical_prior"]
    assert not [r for r in f["reasoning"] if r["kind"] == "step"]


def test_update_rejected_by_the_consistency_check_still_adds_up(client, online):
    online["judge"] = {"reasoning_steps": [GOOD], "key_drivers": []}
    first = analyze(client)
    hike = feed_item(
        client,
        1,
        title="RBI raises repo rate by 50 basis points",
        source="RBI",
        url=RBI_RELEASE,
        ticker="MARKET",
    )
    # Against the evidence: the judge raises a bank's odds after a rate hike.
    online["judge"] = {"reasoning_steps": [GOOD, {**GOOD, "effect_pp": 5}], "key_drivers": []}
    second = analyze(client, [hike], first["memo"])

    assert online["seen"][1]["reasoning_steps"][0]["evidence_id"] == "E3"  # previous steps were passed back
    assert second["consistency_check"] and "rejected" in second["consistency_check"]
    assert second["forecast"]["llm_probability"] == first["forecast"]["llm_probability"]
    rows = second["forecast"]["reasoning"]
    assert any(r["kind"] == "adjust" and "Consistency check" in r["label"] for r in rows)
    assert any(r["kind"] == "factor" and r.get("evidence_id") == "F1" and r["effect"] < 0 for r in rows)
    assert_adds_up(rows)


def test_offline_ladder_shows_the_statistical_model_only(client):
    f = analyze(client)["forecast"]
    kinds = [r["kind"] for r in f["reasoning"]]
    assert kinds[0] == "start" and kinds[-1] == "final" and "step" not in kinds
    assert "blend" not in kinds  # judge == statistical model, so blending changes nothing
    assert_adds_up(f["reasoning"])


def test_judge_asks_for_deeper_reasoning_only_for_itself(monkeypatch):
    sent = []

    def fake(system, user, meter, **kw):
        sent.append(kw.get("reasoning"))
        return {"reasoning_steps": [], "thesis": "t", "key_drivers": []}

    monkeypatch.setattr(agents.llm, "chat_json", fake)
    case = Case({"name": "Test", "ticker": "TEST.NS", "sector": "Technology"}, [], [], 0.5, [])
    run = Run("TEST.NS", online=True)
    agents.judge(case, {}, run)
    agents.judge(case, {}, run, deep=False)  # debaters were rate limited
    assert sent == [llm.JUDGE_REASONING, None] and llm.JUDGE_REASONING == "medium"
    body = llm._body("openai/gpt-oss-120b", "s", "u", 0.0, "medium")
    assert body["reasoning_effort"] == "medium" and body["max_completion_tokens"] == 2 * llm.MAX_OUTPUT_TOKENS
    assert llm._body("openai/gpt-oss-20b", "s", "u", 0.0)["reasoning_effort"] == llm.REASONING_EFFORT


def test_a_stated_probability_without_cited_steps_moves_nothing(client, online):
    online["judge"] = {"llm_probability": 0.9, "reasoning_steps": [], "key_drivers": []}
    f = analyze(client)["forecast"]
    assert f["llm_probability"] == f["statistical_prior"]


def test_prior_evidence_ids_cover_price_data_and_applied_rate_news():
    accepted = [
        {"id": "E1", "kind": "price"},
        {"id": "E2", "kind": "benchmark"},
        {"id": "E3", "kind": "risk"},
        {"id": "E4", "kind": "news"},
        {"id": "F1", "kind": "news"},
    ]
    comps = [{"factor": "RBI rate hike (F1)", "effect": -0.04, "evidence_id": "F1"}]
    assert agents.prior_evidence_ids(accepted, comps) == {"E1", "E2", "E3", "F1"}


def test_judge_is_told_which_evidence_the_prior_already_counts(monkeypatch):
    seen = {}
    monkeypatch.setattr(agents.llm, "chat_json", lambda system, user, meter, **kw: seen.update(user=user) or {})
    accepted = [
        {"id": "E1", "kind": "price", "source": "Yahoo", "tier": 1, "text": "price"},
        {"id": "E4", "kind": "news", "source": "Reuters", "tier": 2, "text": "news", "origin": "researcher"},
    ]
    agents.judge(Case({"name": "T", "ticker": "T.NS", "sector": "Banks"}, accepted, [], 0.5, []), {}, Run("T.NS", True))
    assert "computed from E1: reasoning steps must NOT cite" in seen["user"]


def test_small_jobs_fail_over_to_qwen_before_the_big_model(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    llm._EXHAUSTED.clear()
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["model"])
        return httpx.Response(429, headers={"retry-after": "30"})

    monkeypatch.setattr(llm, "HTTP", httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(RuntimeError):
        llm.chat_json("s", "u", llm.CostMeter(), big=False)
    assert sent[:3] == ["openai/gpt-oss-20b", "qwen/qwen3.8-27b", "openai/gpt-oss-120b"]  # then one wait-and-retry


def test_judge_reasons_lean_when_the_debate_was_rate_limited(client, online, monkeypatch):
    orig = agents.debate

    def busy_debate(*a):
        out = orig(*a)
        out["bear"]["error"] = "LLM unavailable (rate limited)"
        return out

    monkeypatch.setattr(agents, "debate", busy_debate)
    online["judge"] = {"reasoning_steps": [GOOD], "key_drivers": []}
    res = analyze(client)
    assert online["deep"] is False
    assert res["degraded"]["agents"] == ["bear"]


# ---------------------------------------------------------------- figures in free text
def test_invented_figures_in_thesis_and_explanations_are_dropped(client, online, monkeypatch):
    online["judge"] = {
        "reasoning_steps": [GOOD],
        "key_drivers": [],
        "thesis": "The mandate should lift fee income. Net profit will jump 47.5% next quarter. "
        "Its 3-month return is +6.0%.",
    }
    monkeypatch.setattr(
        agents,
        "explain",
        lambda case, f, thesis, change, run: {
            "summary_en": f"The desk gives {f['probability']:.0%} odds. Analysts see a ₹2,345 target.",
            "summary_hi": "लक्ष्य ₹2,345 है। जोखिम मध्यम है।",
            "jargon": [],
        },
    )
    monkeypatch.setattr(agents, "change_explanation", lambda *a: "Nothing new was added. Yet odds rose 12.5 pp.")
    res = analyze(client)

    assert res["thesis"] == "The mandate should lift fee income. Its 3-month return is +6.0%."
    assert res["explanation"]["summary_en"] == f"The desk gives {res['forecast']['probability']:.0%} odds."
    assert res["explanation"]["summary_hi"] == "जोखिम मध्यम है।"
    assert res["change"] == "Nothing new was added."
    caught = {(d["agent"], d["why"].split(", which")[0]) for d in res["citations"]["dropped_as_hallucination"]}
    assert caught == {("thesis", "states 47.5%"), ("explainer", "states ₹2,345"), ("what changed", "states 12.5 pp")}


def test_offline_texts_pass_the_figure_check(client):
    first = analyze(client)
    hike = feed_item(
        client, 1, title="RBI raises repo rate by 50 bps to 6.00 per cent", url=RBI_RELEASE, ticker="MARKET"
    )
    second = analyze(client, [hike], first["memo"])
    for res in (first, second):
        assert res["citations"]["dropped_as_hallucination"] == []
        assert res["change"] is None or res["change"].strip()
