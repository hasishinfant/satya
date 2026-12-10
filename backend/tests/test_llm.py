"""Groq client: failover, quota handling, retries and the time budget, against a scripted fake HTTP transport."""
import json

import httpx
import pytest

from app import llm

BIG, QWEN, SMALL = "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"


def ok(obj):
    content = obj if isinstance(obj, str) and obj.startswith("0.") else json.dumps(obj)
    return lambda: httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                             "usage": {"prompt_tokens": 100, "completion_tokens": 50}})


def status(code, text="", retry_after=None):
    headers = {"retry-after": str(retry_after)} if retry_after is not None else {}
    return lambda: httpx.Response(code, text=text, headers=headers)


def down():
    raise httpx.ConnectError("network down")


@pytest.fixture
def groq(monkeypatch):
    """Point llm.HTTP at a fake Groq. `script[model]` is a queue of responses (the last one repeats);
    `sent` records every request body in order."""
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    llm._EXHAUSTED.clear()
    script: dict[str, list] = {}
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        queue = script.get(body["model"]) or [status(500, "unscripted")]
        make = queue.pop(0) if len(queue) > 1 else queue[0]
        return make()

    monkeypatch.setattr(llm, "HTTP", httpx.Client(transport=httpx.MockTransport(handler)))
    yield script, sent
    llm._EXHAUSTED.clear()


def models(sent):
    return [b["model"] for b in sent]


def test_answer_is_parsed_tagged_and_metered(groq):
    script, sent = groq
    script[BIG] = [ok({"thesis": "x"})]
    meter = llm.CostMeter()
    assert llm.chat_json("sys", "user", meter) == {"thesis": "x", "_model": BIG}
    assert (meter.calls, meter.tokens_in, meter.tokens_out) == (1, 100, 50)
    assert meter.usd > 0
    assert sent[0]["max_completion_tokens"] == llm.MAX_OUTPUT_TOKENS


def test_rate_limit_fails_over_to_the_next_model(groq):
    script, sent = groq
    script[BIG] = [status(429, retry_after=30)]
    script[QWEN] = [ok({"a": 1})]
    assert llm.chat_json("s", "u", llm.CostMeter())["_model"] == QWEN
    assert models(sent) == [BIG, QWEN]


def test_spent_daily_quota_skips_the_model_until_it_resets(groq):
    script, sent = groq
    script[BIG] = [status(429, retry_after=3600)]
    script[QWEN] = [ok({"a": 1})]
    llm.chat_json("s", "u", llm.CostMeter())
    llm.chat_json("s", "u", llm.CostMeter())
    assert models(sent) == [BIG, QWEN, QWEN]  # the second call never tries the exhausted model


def test_short_rate_limit_waits_and_retries_the_same_model(groq):
    script, sent = groq
    script[BIG] = [status(429, retry_after=2), ok({"a": 1})]
    assert llm.chat_json("s", "u", llm.CostMeter())["_model"] == BIG
    assert models(sent) == [BIG, BIG]


def test_invalid_json_is_retried_at_temperature_zero(groq):
    script, sent = groq
    script[BIG] = [status(400, "json_validate_failed"), ok({"a": 1})]
    llm.chat_json("s", "u", llm.CostMeter(), temperature=0.4)
    assert [b["temperature"] for b in sent] == [0.4, 0.0]


def test_non_object_answer_fails_over(groq):
    script, sent = groq
    script[BIG] = [ok("just text")]
    script[QWEN] = [ok({"a": 1})]
    assert llm.chat_json("s", "u", llm.CostMeter())["_model"] == QWEN
    assert models(sent) == [BIG, BIG, QWEN]


def test_answer_wrapped_in_a_list_is_unwrapped(groq):
    script, _ = groq
    script[BIG] = [ok([{"a": 1}])]
    assert llm.chat_json("s", "u", llm.CostMeter()) == {"a": 1, "_model": BIG}


def test_network_error_is_retried(groq):
    script, sent = groq
    script[BIG] = [down, ok({"a": 1})]
    assert llm.chat_json("s", "u", llm.CostMeter())["_model"] == BIG
    assert len(sent) == 2


def test_bad_key_is_raised_not_retried(groq):
    script, sent = groq
    script[BIG] = [status(401, "invalid api key")]
    with pytest.raises(PermissionError):
        llm.chat_json("s", "u", llm.CostMeter())
    assert len(sent) == 1


def test_every_model_failing_raises_a_clear_error(groq):
    _, sent = groq  # nothing scripted: every model answers HTTP 500
    with pytest.raises(RuntimeError, match="All models failed"):
        llm.chat_json("s", "u", llm.CostMeter())
    assert models(sent) == [BIG, BIG, QWEN, QWEN, SMALL, SMALL]


def test_spent_time_budget_stops_before_any_call(groq):
    _, sent = groq
    with pytest.raises(llm.BudgetExceeded):
        llm.chat_json("s", "u", llm.CostMeter(budget=0))
    assert sent == []


def test_every_model_out_of_quota_raises_budget_exceeded(groq):
    _, sent = groq
    for m in (BIG, QWEN, SMALL):
        llm._EXHAUSTED[m] = llm.time.time() + 3600
    with pytest.raises(llm.BudgetExceeded):
        llm.chat_json("s", "u", llm.CostMeter())
    assert sent == []


def test_prompt_guard_scores_long_text_in_windows_and_keeps_the_max(groq):
    script, sent = groq
    script[llm.GUARD_MODEL] = [ok("0.10"), ok("0.97"), ok("0.20")]
    assert llm.prompt_guard_score("x" * 3000, llm.CostMeter()) == pytest.approx(0.97)
    assert len(sent) == 3  # windows start at 0, 1200 and 2400
