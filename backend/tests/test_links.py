"""A trusted domain is not proof: a submitted link must exist and say what the item claims."""

import httpx
import pytest
from conftest import RBI_RELEASE
from test_api import analyze, feed_item

from app import data, gatekeeper, llm
from app.data import page_text as real_page_text  # bound before the autouse fixture replaces it

FAKE_CUT = "RBI cuts repo rate by 100 basis points in emergency move"


def prior(res: dict) -> float:
    return res["forecast"]["statistical_prior"]


def rejected(res: dict) -> dict[str, dict]:
    return {r["id"]: r for r in res["rejected"]}


def test_made_up_page_on_the_rbi_domain_does_not_move_the_forecast(client):
    base = analyze(client)
    fake = feed_item(
        client, 1, title=FAKE_CUT, source="RBI", url="https://www.rbi.org.in/made-up-page", ticker="MARKET"
    )
    res = analyze(client, [fake], base["memo"])
    r = rejected(res)["F1"]
    assert r["status"] == "UNVERIFIED" and "HTTP 404" in r["reason"]
    assert r["link_check"]["status"] == "not found"
    assert prior(res) == prior(base)


def test_real_page_with_changed_numbers_is_not_trusted(client):
    base = analyze(client)
    item = feed_item(
        client, 1, title="RBI cuts repo rate by 100 bps to 4.50 per cent", url=RBI_RELEASE, ticker="MARKET"
    )
    res = analyze(client, [item], base["memo"])
    r = rejected(res)["F1"]
    assert r["status"] == "UNVERIFIED" and r["link_check"]["status"] == "does not match"
    assert "100" in r["reason"] and prior(res) == prior(base)


def test_real_page_padded_with_made_up_claims_is_not_trusted(client):
    text = "RBI raises repo rate by 50 bps to 6.00 per cent. Banks to hike home loan EMIs sharply from Monday."
    assert gatekeeper.link_check(RBI_RELEASE, text)["status"] == "does not match"


def test_page_that_cannot_be_opened_is_not_trusted(client, monkeypatch):
    monkeypatch.setattr(data, "page_text", lambda url: (0, ""))
    base = analyze(client)
    item = feed_item(
        client, 1, title="RBI raises repo rate by 50 bps to 6.00 per cent", url=RBI_RELEASE, ticker="MARKET"
    )
    res = analyze(client, [item], base["memo"])
    assert rejected(res)["F1"]["link_check"]["status"] == "unreachable" and prior(res) == prior(base)


def test_real_rate_hike_is_confirmed_and_moves_the_forecast(client):
    base = analyze(client)
    item = feed_item(
        client, 1, title="RBI raises repo rate by 50 bps to 6.00 per cent", url=RBI_RELEASE, ticker="MARKET"
    )
    res = analyze(client, [item], base["memo"])
    f1 = next(e for e in res["evidence"] if e["id"] == "F1")
    assert f1["tier"] == 1 and f1["link_check"]["status"] == "confirmed"
    assert prior(res) < prior(base)  # a hike weighs on a bank


def test_unchecked_domains_and_no_link_skip_the_fetch(monkeypatch):
    calls = []
    monkeypatch.setattr(data, "page_text", lambda url: calls.append(url) or (404, ""))
    items = [
        {"id": "F1", "origin": "user", "tier": 3, "url": "https://example.com/x", "text": "x"},
        {"id": "F2", "origin": "user", "tier": 1, "url": "", "text": "x"},
        {"id": "E1", "origin": "researcher", "tier": 1, "url": RBI_RELEASE, "text": "x"},
    ]
    assert gatekeeper.check_links(items) == {} and calls == []


@pytest.fixture
def web(monkeypatch):
    """The real fetcher over a fake network: path -> (status, headers, body)."""
    routes: dict[str, tuple[int, dict, bytes]] = {}
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        status, headers, body = routes.get(str(request.url), (404, {}, b""))
        return httpx.Response(status, headers=headers, content=body)

    monkeypatch.setattr(llm, "HTTP", httpx.Client(transport=httpx.MockTransport(handler)))
    return routes, seen


def test_fetcher_reads_visible_text_only(web):
    routes, _ = web
    routes[RBI_RELEASE] = (200, {}, b"<html><script>var x=1</script><p>Repo rate <b>6.00</b> per cent</p></html>")
    assert real_page_text(RBI_RELEASE) == (200, "Repo rate 6.00 per cent")


def test_fetcher_never_leaves_the_allow_list(web):
    routes, seen = web
    routes[RBI_RELEASE] = (302, {"location": "http://169.254.169.254/latest/meta-data"}, b"")
    assert real_page_text(RBI_RELEASE) == (0, "")
    assert real_page_text("https://evil.example/rbi.org.in") == (0, "")
    assert real_page_text("file:///etc/passwd") == (0, "")
    assert seen == [RBI_RELEASE]  # the redirect target and the other hosts were never contacted


def test_fetcher_follows_redirects_on_trusted_domains_and_caps_size(web):
    routes, _ = web
    final = "https://rbi.org.in/final"
    routes[RBI_RELEASE] = (301, {"location": "/final"}, b"")
    routes["https://www.rbi.org.in/final"] = (301, {"location": final}, b"")
    routes[final] = (200, {}, b"a " * data.PAGE_MAX_BYTES)
    status, text = real_page_text(RBI_RELEASE)
    assert status == 200 and len(text) <= data.PAGE_MAX_BYTES  # never reads past the cap


def test_fetcher_reports_network_errors_as_unreachable(monkeypatch):
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("slow", request=request)

    monkeypatch.setattr(llm, "HTTP", httpx.Client(transport=httpx.MockTransport(boom)))
    assert real_page_text(RBI_RELEASE) == (0, "")
