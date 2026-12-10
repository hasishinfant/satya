"""One analysis run, as a sequence of small steps.

research -> screen -> debate -> verify -> judge (+ consistency check) -> explain -> record
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import pandas as pd

from . import agents, citations, data, gatekeeper, llm, scenarios, state
from .session import Case, Run


class AnalysisError(Exception):
    """Raised when market data for a ticker cannot be fetched."""


@dataclass
class Findings:
    """What one run concluded, filled in step by step."""

    debate: dict
    verified: dict
    dropped: list[dict]
    judgement: dict
    reused: bool
    consistency: str | None = None
    forecast: dict = field(default_factory=dict)
    thesis: str = ""
    explanation: dict = field(default_factory=dict)
    change: str | None = None


def _memo_key() -> bytes:
    """Key for signing run memos. MEMO_SECRET if set, else derived from the (secret) Groq key."""
    secret = os.getenv("MEMO_SECRET") or ("memo:" + os.getenv("GROQ_API_KEY", "offline-dev"))
    return hashlib.sha256(secret.encode()).digest()


def sign_memo(memo: dict) -> str:
    """The browser keeps the previous run between requests (serverless has no shared memory).
    The memo is signed so a tampered one, e.g. text injected into the judge prompt, is rejected."""
    body = base64.urlsafe_b64encode(json.dumps(memo, separators=(",", ":")).encode()).decode()
    mac = hmac.new(_memo_key(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def verify_memo(token: str | None, ticker: str) -> dict | None:
    if not token or "." not in token:
        return None
    body, mac = token.rsplit(".", 1)
    if not hmac.compare_digest(mac, hmac.new(_memo_key(), body.encode(), hashlib.sha256).hexdigest()):
        return None
    try:
        memo = json.loads(base64.urlsafe_b64decode(body.encode()))
    except ValueError:
        return None
    return memo if memo.get("ticker") == ticker else None


def _feed_evidence(ticker: str, feed: list[dict]) -> list[dict]:
    """Judge/user feed items for this ticker or the whole market, as evidence chunks."""
    return [
        {
            "id": f["id"],
            "kind": "feed",
            "source": f["source"] or "User submission",
            "url": f["url"],
            "tier": data.tier_for(f["source"], f["url"], trust_name=False),
            "published": f["added_at"],
            "text": (f["title"].rstrip(".") + ". " + f["body"]).strip(),
            "origin": "user",
        }
        for f in feed
        if f["ticker"] in ("MARKET", "", ticker)
    ]


def _screen(run: Run, meta: dict, evidence: list[dict]) -> tuple[list[dict], list[dict]]:
    aliases = gatekeeper.company_aliases(meta["name"], run.ticker)
    scores = gatekeeper.guard_scores(evidence, lambda t: llm.prompt_guard_score(t, run.meter)) if run.online else {}
    out = gatekeeper.screen(evidence, aliases, online=True, scores=scores)
    return out["accepted"], out["rejected"]


def _fingerprint(accepted: list[dict]) -> str:
    return hashlib.sha256(json.dumps(sorted((e["id"], e["text"]) for e in accepted)).encode()).hexdigest()


def _new_user_items(items: list[dict], prev: dict | None) -> list[dict]:
    if not prev:
        return []
    seen = set(prev["evidence_ids"])
    return [e for e in items if e["origin"] == "user" and e["id"] not in seen]


def _as_probability(value: object) -> float | None:
    try:
        p = float(value) if isinstance(value, (int, float, str)) else None
    except ValueError:
        return None
    if p is None:
        return None
    return p / 100 if p > 1 else p


def consistency_check(judgement: dict, previous: dict | None, prior: float, prev_prior: float | None) -> str | None:
    """Reject a judge update that moves against the rule-based effect of the new evidence.

    Mutates `judgement` (restores the previous probability) and returns an explanation, or None.
    """
    if not previous or prev_prior is None:
        return None
    new_llm = _as_probability(judgement.get("llm_probability"))
    d_prior = prior - prev_prior
    if new_llm is None or abs(d_prior) <= 0.004:
        return None
    d_llm = new_llm - previous["llm_probability"]
    if d_llm * d_prior >= 0:
        return None
    judgement["llm_probability"] = previous["llm_probability"]
    judgement["consistency_rejected"] = True
    return (
        f"Judge moved {d_llm * 100:+.1f} pp, opposite to the rule-based effect of the new evidence "
        f"({d_prior * 100:+.1f} pp), so the judge's update was rejected and its previous view kept."
    )


def _debate_and_judge(run: Run, case: Case, step: Progress) -> Findings:
    """Run (or reuse) the debate and the judge."""
    fp = _fingerprint(case.accepted)
    cached = state.DEBATE_CACHE.get(run.ticker)
    reused = bool(run.online and cached and cached["fp"] == fp)
    step("debate", status="running", reused=reused)
    by_id = case.by_id
    debate_out = (
        cached["debate"] if reused and cached else agents.debate(case.meta, case.accepted, run.meter, run.online)
    )
    verified, dropped = agents.verify_all(debate_out, by_id, run.meter, run.online)
    step(
        "debate",
        status="done",
        reused=reused,
        arguments={r: len(v) for r, v in verified.items()},
        dropped=len(dropped),
        cited={r: sorted({c["evidence_id"] for c in v}) for r, v in verified.items()},
    )
    if reused and cached:
        return Findings(debate_out, verified, dropped + cached.get("judge_dropped", []), cached["judge"], True)
    step("judge", status="running")

    prev = case.prev
    previous = prev.get("judge") if prev and case.new_accepted and run.online else None
    busy = any(d.get("error") for d in debate_out.values())  # rate limited this run: keep the judge lean
    judgement = agents.judge(case, verified, run, previous=previous, deep=not busy)
    counted = agents.prior_evidence_ids(case.accepted, case.comps)
    judge_dropped = _verify_judge(run, judgement, by_id, case.prior, counted)
    consistency = consistency_check(judgement, previous, case.prior, prev.get("prior") if prev else None)
    if run.online and not busy and not judgement.get("fallback"):
        state.DEBATE_CACHE[run.ticker] = {
            "fp": fp,
            "debate": debate_out,
            "judge": judgement,
            "judge_dropped": judge_dropped,
        }
    return Findings(debate_out, verified, dropped + judge_dropped, judgement, False, consistency)


def _verify_judge(run: Run, judgement: dict, by_id: dict, prior: float, counted: set[str]) -> list[dict]:
    """Check the judge's citations, then set its probability from its verified reasoning steps.

    Key drivers and steps must quote their evidence, match its numbers and be supported by it (one batched
    support check for both). The judge's probability is the statistical prior plus the surviving steps, so an
    uncited or made-up reason cannot move the forecast. Steps citing evidence the statistical model already
    counts (`counted`) are set aside as double counting, not as hallucinations. Returns what was dropped."""
    drivers, d_bad = citations.verify(judgement.get("key_drivers", []), by_id)
    raw = judgement.get("reasoning_steps")
    sized = (
        [s for s in raw if isinstance(s, dict) and agents.step_effect(s) is not None] if isinstance(raw, list) else []
    )
    judgement["double_counted"] = [
        {"claim": str(s.get("claim", ""))[:200], "evidence_id": s.get("evidence_id")}
        for s in sized
        if s.get("evidence_id") in counted
    ]
    sized = [s for s in sized if s.get("evidence_id") not in counted]
    steps, s_bad = citations.verify(sized, by_id, keep=("effect_pp",))
    kept, unsupported = agents.support_check(drivers + steps, by_id, run.meter, run.online)
    ok = {id(c) for c in kept}
    judgement["key_drivers"] = [c for c in drivers if id(c) in ok]
    judgement["reasoning_steps"] = [s for s in steps if id(s) in ok]
    judgement["llm_probability"] = agents.judge_view(prior, judgement["reasoning_steps"])
    return [{**b, "agent": "judge"} for b in d_bad + s_bad + unsupported]


def _degraded(run: Run, debate_out: dict, judgement: dict) -> dict | None:
    """Which agents fell back to rule-based output this run (rate limits or the time budget)."""
    if not run.online:
        return None
    agents_down = [r for r, d in debate_out.items() if d.get("error")]
    if judgement.get("fallback"):
        agents_down.append("judge")
    if not agents_down:
        return None
    return {
        "agents": agents_down,
        "message": (
            f"The AI service is busy, so {', '.join(a.title() for a in agents_down)} used rule-based "
            "picks from the same checked evidence this run. Everything shown is still cited and screened; "
            "re-run in a minute for the full AI debate."
        ),
    }


def _forecast(ticker: str, judgement: dict, prior: float, comps: list, stats: dict | None = None) -> dict:
    p, llm_p, direction = agents.finalize_probability(judgement.get("llm_probability"), prior)
    return {
        "direction": direction,
        "probability": p,
        "horizon": "4 weeks",
        "benchmark": "NIFTY 50",
        "range": scenarios.probability_range(p),
        "tested_edge": scenarios.tested_edge(prior),
        "scenarios": scenarios.scenarios(p, (stats or {}).get("tracking_error")),
        "statement": f"{p:.0%} probability that {ticker} beats the NIFTY 50 over the next 4 weeks",
        "llm_probability": llm_p,
        "statistical_prior": prior,
        "prior_components": comps,
        "reasoning": agents.reasoning_ladder(
            prior,
            comps,
            judgement.get("reasoning_steps", []),
            llm_p,
            p,
            rejected=bool(judgement.get("consistency_rejected")),
        ),
        "double_counted": judgement.get("double_counted", []),
        "blend": "final = 50% judge + 50% statistical prior, clamped to 20-80%",
    }


Progress = Callable[..., None]


def _local_days(ix: pd.Index) -> pd.DatetimeIndex:
    """Exchange-local calendar days (drops the time zone without shifting the date)."""
    ix = pd.DatetimeIndex(ix)
    return (ix.tz_localize(None) if ix.tz is not None else ix).normalize()


def _position_returns(res: dict, days: int = 120) -> dict:
    """The last `days` daily returns with their dates, plus NIFTY's returns on the same dates."""
    r = res["returns"].dropna().iloc[-days:]
    out = {"returns": [round(float(x), 6) for x in r]}
    if isinstance(r.index, pd.DatetimeIndex):
        out["dates"] = [d.strftime("%Y-%m-%d") for d in _local_days(r.index)]
        idx = res.get("idx_returns")
        if idx is not None:
            idx = idx.copy()
            idx.index = _local_days(idx.index)
            days_ = _local_days(r.index)
            out["bench_returns"] = [round(float(x), 6) for x in idx.reindex(days_).fillna(0)]
    return out


def run_analysis(
    ticker: str, feed: list[dict] | None = None, memo: str | None = None, progress: Progress | None = None
) -> dict:
    """Full research run. `progress(stage, **details)` is called as each real step finishes (for streaming)."""

    def step(stage: str, **details: object) -> None:
        if progress:
            progress(stage, **details)

    step("research", status="running")
    res, run, evidence = _research(ticker, feed or [])
    step("research", status="done", **_research_summary(res["meta"], evidence))
    step("screen", status="running")
    case = _case(run, res, evidence, memo)
    blocked = [{"id": r["id"], "status": r["status"]} for r in case.rejected]
    step("screen", status="done", accepted=len(case.accepted), blocked=blocked)

    found = _debate_and_judge(run, case, step)
    found.forecast = f = _forecast(run.ticker, found.judgement, case.prior, case.comps, res["stats"])
    step(
        "judge",
        status="done",
        probability=f["probability"],
        llm_probability=f["llm_probability"],
        prior=case.prior,
        reused=found.reused,
    )
    step("explain", status="running")
    figures = _figures(case, f, res["stats"], found.consistency)
    thesis = agents.guard(found.judgement.get("thesis", ""), run.guard_log)
    found.thesis = _checked(thesis, figures, "thesis", found) or ""
    found.explanation, change = _explain_and_change(run, case, f, found.thesis, found.consistency)
    found.change = _checked(change, figures, "what changed", found)
    for k in ("summary_en", "summary_hi"):
        if k in found.explanation:
            found.explanation[k] = _checked(found.explanation[k], figures, "explainer", found)

    result = _result(run, case, res["stats"], found)
    result["memo"] = _memo(run, result["run_number"], case, found, evidence)
    result["position"] = _position(run.ticker, f, res)
    return result


def _figures(case: Case, forecast: dict, stats: dict, consistency: str | None) -> str:
    """Every figure the thesis and explanations may state: the evidence the desk saw, the numbers it
    computed (also as percentages) and the code-written summary of what changed."""
    prev = case.prev["forecast"] if case.prev else None
    nums: list[str] = []

    def walk(v: object) -> None:
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            nums.extend((f"{v}", f"{v * 100:.2f}", f"{(1 - v) * 100:.2f}"))  # 0.45 is also "45%" and "55% against"
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)

    walk([forecast, stats, prev, case.prior])
    told = agents.change_summary(prev, forecast, case.new_accepted, case.new_rejected) or ""
    return " ".join([e["text"] for e in case.accepted + case.rejected] + nums + [told, consistency or ""])


def _checked(text: str | None, figures: str, author: str, found: Findings) -> str | None:
    """The text without sentences that state an invented figure; those count as caught hallucinations."""
    if not text:
        return text
    kept, dropped = citations.unsupported_sentences(text, figures, author)
    found.dropped = [*found.dropped, *dropped]
    return kept


def _research_summary(meta: dict, evidence: list[dict]) -> dict:
    """What the research step found, for the live Evidence Flow."""
    return {
        "items": len(evidence),
        "name": meta["name"],
        "sources": len({e["source"] for e in evidence}),
        "evidence": [
            {"id": e["id"], "kind": e.get("kind"), "origin": e.get("origin"), "source": e["source"]} for e in evidence
        ],
    }


def _case(run: Run, res: dict, evidence: list[dict], memo: str | None) -> Case:
    """Screen the evidence, compute the statistical prior and find what is new since the last run."""
    meta = res["meta"]
    accepted, rejected = _screen(run, meta, evidence)
    prior, comps = agents.quant_prior(res["stats"], meta["sector"], accepted)
    prev = verify_memo(memo, run.ticker)
    new_acc, new_rej = _new_user_items(accepted, prev), _new_user_items(rejected, prev)
    return Case(meta, accepted, rejected, prior, comps, prev, new_acc, new_rej)


def _models(run: Run, judgement: dict) -> dict | None:
    if not run.online:
        return None
    return {
        "debaters": llm.ROLE_MODELS,
        "judge": judgement.get("_model") or llm.BIG_MODEL,
        "explainer": llm.SMALL_MODEL,
        "injection_classifier": llm.GUARD_MODEL,
    }


def _debate_view(found: Findings) -> dict:
    return {
        r: {
            "arguments": found.verified[r],
            "strongest_point": found.debate[r].get("strongest_point"),
            "model": found.debate[r].get("model"),
            "error": found.debate[r].get("error"),
        }
        for r in found.verified
    }


def _citations_view(found: Findings) -> dict:
    j = found.judgement
    total = sum(len(v) for v in found.verified.values()) + len(j.get("key_drivers", []))
    total += len(j.get("reasoning_steps", [])) + len(found.dropped)
    return {"claims_checked": total, "verified": total - len(found.dropped), "dropped_as_hallucination": found.dropped}


def _result(run: Run, case: Case, stats: dict, found: Findings) -> dict:
    """The response the browser shows."""
    j = found.judgement
    return {
        "ticker": run.ticker,
        "meta": case.meta,
        "run_at": data.now(),
        "run_number": (case.prev["run_number"] + 1) if case.prev else 1,
        "mode": "groq" if run.online else "offline (set GROQ_API_KEY for LLM agents)",
        "models": _models(run, j),
        "price": {k: stats[k] for k in ("last", "last_date", "r1m", "r3m", "r6m", "vol", "mdd", "beta", "idx_r3m")},
        "series": stats["series"],
        "forecast": found.forecast,
        "thesis": found.thesis,
        "key_drivers": j.get("key_drivers", []),
        "what_would_change_my_mind": j.get("what_would_change_my_mind", []),
        "confidence_note": j.get("confidence_note"),
        "consistency_check": found.consistency,
        "debate": _debate_view(found),
        "citations": _citations_view(found),
        "evidence": case.accepted,
        "rejected": case.rejected,
        "change": found.change,
        "explanation": found.explanation,
        "guardrails": {"rewrites": run.guard_log, "disclaimer": agents.DISCLAIMER},
        "cost": {
            **run.meter.as_dict(),
            "total_seconds": round(time.time() - run.started, 2),
            "reused_debate": found.reused,
        },
        "degraded": _degraded(run, found.debate, j),
        "disclaimer": agents.DISCLAIMER,
    }


def _memo(run: Run, run_number: int, case: Case, found: Findings, evidence: list[dict]) -> str:
    """The signed note the browser keeps, so the next run can say what changed."""
    f, steps = found.forecast, found.judgement.get("reasoning_steps", [])
    return sign_memo(
        {
            "ticker": run.ticker,
            "run_number": run_number,
            "forecast": f,
            "evidence_ids": [e["id"] for e in evidence],
            "prior": case.prior,
            "judge": {
                "llm_probability": f["llm_probability"],
                "thesis": found.thesis,
                "reasoning_steps": [{k: s[k] for k in ("claim", "evidence_id", "quote", "effect_pp")} for s in steps],
            },
        }
    )


def _research(ticker: str, feed: list[dict]) -> tuple[dict, Run, list[dict]]:
    """Fetch market data and merge the user's feed items into one evidence list."""
    started = time.time()  # the host's time limit counts from here, so the LLM budget does too
    try:
        res = data.research(ticker)
    except Exception as e:  # yfinance raises many types; surface one clean error
        raise AnalysisError(f"Could not fetch market data for {ticker}: {e}") from e
    run = Run(ticker=res["meta"]["ticker"], online=llm.available(), meter=llm.CostMeter(start=started), started=started)
    return res, run, [dict(e) for e in res["evidence"]] + _feed_evidence(run.ticker, feed)


def _with_consistency(change: str | None, consistency: str | None) -> str | None:
    return change + " Consistency check: " + consistency if change and consistency else change


def _explain_and_change(
    run: Run, case: Case, forecast: dict, thesis: str, consistency: str | None
) -> tuple[dict, str | None]:
    """The plain-words explanation and the 'what changed' note, as two model calls at the same time.
    The explainer is told the measured change (numbers and new items), so it does not wait for the other call."""
    prev_forecast = case.prev["forecast"] if case.prev else None
    new = (case.new_accepted, case.new_rejected)
    told = _with_consistency(agents.change_summary(prev_forecast, forecast, *new), consistency)
    with ThreadPoolExecutor(max_workers=1) as ex:
        pending = ex.submit(agents.change_explanation, prev_forecast, forecast, *new, run.meter, run.online)
        explanation = agents.explain(case, forecast, thesis, told, run)
        return explanation, _with_consistency(pending.result(), consistency)


def _position(ticker: str, forecast: dict, res: dict) -> dict:
    """The candidate paper position the browser keeps and sends to /api/portfolio."""
    meta, stats, edge = res["meta"], res["stats"], forecast["tested_edge"]
    return {
        "ticker": ticker,
        "prob": forecast["probability"],
        "direction": forecast["direction"],
        "edge": bool(edge and edge["edge"] == "up"),
        "sector": meta["sector"],
        "vol": stats["vol"],
        "beta": stats["beta"] if stats["beta"] is not None else 1.0,
        "price": stats["last"],
        **_position_returns(res),
    }
