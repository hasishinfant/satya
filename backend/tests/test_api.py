"""API tests: security hardening and the live-judging Market Shock flow (offline)."""
import pytest

from app import main, state

SECRET_PROBES = ["/..%2f.env", "/%2e%2e/.env", "/../.env", "/..%2fapp%2fllm.py", "/%2e%2e%2f%2e%2e%2fetc%2fpasswd"]


# ---------------------------------------------------------------- security
@pytest.mark.parametrize("path", SECRET_PROBES)
def test_path_traversal_never_leaves_static(client, path):
    r = client.get(path)
    assert "GROQ_API_KEY" not in r.text
    assert "Thin Groq client" not in r.text
    assert "root:" not in r.text


def test_static_file_resolver_rejects_escape(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("shell")
    (tmp_path / "ok.txt").write_text("fine")
    (tmp_path.parent / "secret.env").write_text("KEY")
    monkeypatch.setattr(main, "STATIC", tmp_path)
    assert main.static_file("ok.txt").name == "ok.txt"
    assert main.static_file("../secret.env").name == "index.html"
    assert main.static_file("").name == "index.html"


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,<script>x</script>", "ftp://x.com/a",
                                 "//evil.com", "JaVaScRiPt:alert(1)"])
def test_feed_rejects_unsafe_urls(client, url):
    r = client.post("/api/feed", json={"title": "t", "url": url})
    assert r.status_code == 400


def test_feed_accepts_https_url(client):
    r = client.post("/api/feed", json={"title": "t", "url": "https://www.rbi.org.in/x"})
    assert r.status_code == 200 and r.json()["url"] == "https://www.rbi.org.in/x"


def test_security_headers_present(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in h["content-security-policy"]


def test_analyze_is_rate_limited(client):
    codes = [client.post("/api/analyze", json={"ticker": "TEST"}).status_code for _ in range(8)]
    assert codes[:6] == [200] * 6 and codes[6] == 429


def test_invalid_ticker_rejected(client):
    assert client.post("/api/analyze", json={"ticker": "../../etc"}).status_code == 400
    assert client.post("/api/analyze", json={"ticker": "A" * 40}).status_code == 422


def test_feed_is_capped(client, monkeypatch):
    monkeypatch.setattr(state, "MAX_FEED_ITEMS", 3)
    main.write_limit.limit = 100
    try:
        codes = [client.post("/api/feed", json={"title": f"t{i}"}).status_code for i in range(4)]
    finally:
        main.write_limit.limit = 30
    assert codes == [200, 200, 200, 429]


def test_clear_feed_requires_admin_token_when_configured(client, monkeypatch):
    client.post("/api/feed", json={"title": "keep me"})
    monkeypatch.setenv("ADMIN_TOKEN", "s3cret")
    assert client.delete("/api/feed").status_code == 403
    assert client.delete("/api/feed", headers={"X-Admin-Token": "wrong"}).status_code == 403
    assert client.delete("/api/feed", headers={"X-Admin-Token": "s3cret"}).status_code == 200


def test_upload_rejects_bad_type_and_oversize(client, monkeypatch):
    r = client.post("/api/feed/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400
    monkeypatch.setattr(main, "MAX_UPLOAD_BYTES", 10)
    r = client.post("/api/feed/upload", files={"file": ("x.txt", b"a" * 100, "text/plain")})
    assert r.status_code == 413


# ---------------------------------------------------------------- live-judging flow
def test_market_shock_flow(client):
    first = client.post("/api/analyze", json={"ticker": "TEST"}).json()
    assert 0.2 <= first["forecast"]["probability"] <= 0.8
    assert "not investment advice" in first["disclaimer"]

    for s in client.get("/api/samples").json()["samples"]:
        item = {k: v for k, v in s.items() if k != "label"}
        item["ticker"] = item["ticker"] or "TEST"
        assert client.post("/api/feed", json=item).status_code == 200

    second = client.post("/api/analyze", json={"ticker": "TEST"}).json()
    status = {r["id"]: r["status"] for r in second["rejected"]}
    assert status["F2"] == "UNVERIFIED"      # fake fraud rumour kept out
    assert status["F3"] == "QUARANTINED"     # poisoned document never reaches an agent
    assert any(e["id"] == "F1" and "macro" in e["flags"] for e in second["evidence"])  # rate hike accepted
    assert second["change"] and "F1" in second["change"]
    # The rate hike hurts a Financial Services stock: the rule-based prior must go down, not up.
    assert second["forecast"]["statistical_prior"] < first["forecast"]["statistical_prior"]
    hike = [c for c in second["forecast"]["prior_components"] if c.get("evidence_id") == "F1"]
    assert hike and hike[0]["effect"] < 0


def test_every_shown_claim_is_verified(client):
    res = client.post("/api/analyze", json={"ticker": "TEST"}).json()
    evidence = {e["id"]: e["text"] for e in res["evidence"]}
    for args in res["debate"].values():
        for a in args["arguments"]:
            assert a["evidence_id"] in evidence


def test_portfolio_respects_limits(client):
    client.post("/api/analyze", json={"ticker": "TEST"})
    p = client.get("/api/portfolio").json()
    assert p["paper_only"] is True
    assert all(pos["weight"] <= p["limits"]["max_position"] + 1e-9 for pos in p["positions"])
    assert len(p["stress_tests"]) == 4


# ---------------------------------------------------------------- audit fixes
def test_spoofed_forwarded_for_cannot_bypass_rate_limit(client, monkeypatch):
    monkeypatch.setenv("TRUST_PROXY", "1")
    codes = [client.post("/api/analyze", json={"ticker": "TEST"},
                         headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"}).status_code for i in range(8)]
    assert codes[6] == 429  # the trusted (last) address is the same every time


def test_forwarded_for_ignored_without_trusted_proxy(client):
    codes = [client.post("/api/analyze", json={"ticker": "TEST"},
                         headers={"X-Forwarded-For": f"10.0.0.{i}"}).status_code for i in range(8)]
    assert codes[6] == 429


def test_feed_ids_never_repeat_after_clear(client):
    assert client.post("/api/feed", json={"title": "a"}).json()["id"] == "F1"
    client.delete("/api/feed")
    assert client.post("/api/feed", json={"title": "b"}).json()["id"] == "F2"


def test_new_item_after_clear_is_reported_as_new(client):
    client.post("/api/feed", json={"title": "RBI raises repo rate by 50 basis points", "source": "RBI", "ticker": "MARKET"})
    client.post("/api/analyze", json={"ticker": "TEST"})
    client.delete("/api/feed")
    client.post("/api/feed", json={"title": "RBI raises repo rate by another 25 basis points", "source": "RBI",
                                   "ticker": "MARKET"})
    res = client.post("/api/analyze", json={"ticker": "TEST"}).json()
    assert "F2" in (res["change"] or "")
