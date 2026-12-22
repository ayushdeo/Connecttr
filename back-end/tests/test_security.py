"""Security controls from the December 2026 audit (docs/15-security-audit.md)."""
import os
import socket
import subprocess
import sys
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from bson import ObjectId

from app.api import auth
from app.core import http_security, safe_fetch
from app.core.limiter import limiter
from app.services import sessions


@pytest.fixture(autouse=True)
def _fresh_limits():
    limiter.reset()
    yield
    limiter.reset()


def _uid(db, email="a@example.com"):
    return str(db.users.find_one({"email": email})["_id"])


def _cookies(client, refresh):
    client.cookies.clear()
    client.cookies.set("refresh_token", refresh)


# ---- web addresses that must not be fetched (SSRF) -----------------------------------

@pytest.mark.parametrize("ip", [
    "127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1",
    "::1", "fe80::1", "fd00::1", "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "2002:7f00:1::"])
def test_internal_addresses_are_not_public(ip):
    assert not safe_fetch.is_public(ip)


def test_public_addresses_are_public():
    assert safe_fetch.is_public("93.184.215.14") and safe_fetch.is_public("2606:4700:4700::1111")


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://[::1]/", "http://169.254.169.254/latest/meta-data/",
    "http://2130706433/", "file:///etc/passwd", "ftp://example.com/", "http://user:pw@example.com/",
    "http://93.184.215.14:27017/", "http:///x", "http://[bad"])
def test_unsafe_urls_are_refused(url):
    with pytest.raises(safe_fetch.BlockedAddress):
        safe_fetch.check_url(url)


class _Site(BaseHTTPRequestHandler):
    hits = []

    def do_GET(self):
        _Site.hits.append(self.path)
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://internal.test/secret")
            self.end_headers()
        else:
            self.send_response(200)
            self.end_headers()
            try:
                self.wfile.write(b"x" * (5 * 1024 * 1024 if self.path == "/big" else 5))
            except OSError:
                pass

    def log_message(self, *a):
        pass


@pytest.fixture()
def site(monkeypatch):
    """A real local server standing in for a public site: "public.test" counts as public,
    "internal.test" (the same server) doesn't."""
    server = HTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Site.hits = []
    port = server.server_port
    real_connect = safe_fetch.create_connection
    real_lookup = socket.getaddrinfo
    names = {"public.test": "93.184.215.14", "internal.test": "10.0.0.5"}
    monkeypatch.setattr(safe_fetch.socket, "getaddrinfo",
                        lambda host, p, *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (names[host], p))]
                        if host in names else real_lookup(host, p, *a, **k))
    monkeypatch.setattr(safe_fetch, "create_connection", lambda addr, *a, **k: real_connect(("127.0.0.1", port), *a, **k)
                        if addr[0] == "93.184.215.14" else pytest.fail(f"connected to {addr}"))
    yield
    server.shutdown()
    server.server_close()


def test_public_page_is_fetched(site):
    r = safe_fetch.safe_get("http://public.test/")
    assert r.status_code == 200 and r.text == "xxxxx" and _Site.hits == ["/"]


def test_redirect_to_an_internal_address_is_refused(site):
    with pytest.raises(Exception, match="not a public website"):
        safe_fetch.safe_get("http://public.test/redirect")
    assert _Site.hits == ["/redirect"]


def test_huge_pages_are_cut_off(site):
    assert len(safe_fetch.safe_get("http://public.test/big").content) == safe_fetch.MAX_BYTES


def test_analyze_refuses_internal_websites(client, two_orgs, monkeypatch):
    from app.services import web_extractor
    monkeypatch.setattr(web_extractor.requests, "get", lambda *a, **k: pytest.fail("fetched"))
    r = client.post("/campaigns/analyze", headers=two_orgs["auth_a"], json={"website": "http://169.254.169.254/latest"})
    assert r.status_code == 400 and "Couldn't read" in r.json()["detail"]


def test_search_errors_never_carry_the_api_token(monkeypatch):
    import requests
    from app.services import lead_discovery
    monkeypatch.setenv("SCRAPEDO_TOKEN", "sk-secret-token")

    def fail(url, **k):
        assert url.startswith("https://")
        raise requests.ConnectionError(f"cannot reach {url}")
    monkeypatch.setattr(lead_discovery.requests, "get", fail)
    with pytest.raises(RuntimeError) as e:
        list(lead_discovery._google_results("q"))
    assert "sk-secret-token" not in str(e.value) and e.value.__suppress_context__


# ---- sign-in ---------------------------------------------------------------------------

@pytest.fixture()
def google_user(monkeypatch):
    def set_user(**info):
        async def fake_token(request):
            return {"userinfo": {"name": "T", "email_verified": True, **info}}
        monkeypatch.setattr(auth.oauth.google, "authorize_access_token", fake_token)
    return set_user


def _sign_in(client):
    return client.get("/auth/callback/google", follow_redirects=False).headers["location"]


def test_unverified_email_cannot_sign_in(client, db, two_orgs, google_user):
    google_user(email="a@example.com", sub="g-a", email_verified=False)
    assert _sign_in(client).endswith("error=oauth_failed")


def test_another_google_account_with_the_same_address_is_refused(client, db, two_orgs, google_user):
    google_user(email="a@example.com", sub="someone-else")
    assert _sign_in(client).endswith("error=account_mismatch")
    assert db.audit_logs.find_one({"action": "sign_in_refused"})["org_id"] == two_orgs["org_a"]
    google_user(email="a@example.com", sub="g-a")
    assert _sign_in(client).endswith("/email-hub")
    assert client.get("/auth/me").status_code == 200


def test_removed_member_loses_access_at_once_and_cannot_return(client, db, two_orgs, google_user):
    uid = db.users.insert_one({"email": "m@example.com", "provider_user_id": "g-m", "role": "member",
                               "org_id": two_orgs["org_a"], "is_active": True}).inserted_id
    theirs = {"Authorization": f"Bearer {two_orgs['token'](uid)}"}
    assert client.get("/orgs/status", headers=theirs).status_code == 200
    assert client.delete(f"/orgs/members/{uid}", headers=two_orgs["auth_a"]).status_code == 200
    assert client.get("/orgs/status", headers=theirs).status_code == 401
    google_user(email="m@example.com", sub="g-m")
    assert _sign_in(client).endswith("error=account_inactive")
    assert db.organizations.count_documents({}) == 2  # no new organization for them


# ---- sessions --------------------------------------------------------------------------

def test_signing_out_stops_the_access_token_too(client, db, two_orgs, google_user):
    google_user(email="a@example.com", sub="g-a")
    _sign_in(client)
    stolen = client.cookies["access_token"]
    assert client.post("/auth/logout").status_code == 200
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {stolen}"}).status_code == 401


def test_reused_refresh_token_ends_the_session(client, db, two_orgs):
    uid = _uid(db)
    sid, first = sessions.start(uid, "Firefox", "1.2.3.4")
    _cookies(client, first)
    assert client.post("/auth/refresh").status_code == 200
    second = client.cookies.get("refresh_token", domain="testserver.local")
    # another tab with the old cookie, moments later: fine, and it gets no refresh token
    _cookies(client, first)
    r = client.post("/auth/refresh")
    assert r.status_code == 200 and not any(c.startswith("refresh_token") for c in r.headers.get_list("set-cookie"))
    # the same token well after it was used: a copy is in someone else's hands
    db.sessions.update_one({"_id": ObjectId(sid)}, {"$set": {"last_refresh": datetime.utcnow() - timedelta(minutes=5)}})
    _cookies(client, first)
    assert client.post("/auth/refresh").status_code == 401
    _cookies(client, second)
    assert second and client.post("/auth/refresh").status_code == 401
    assert db.audit_logs.find_one({"action": "session_ended_token_reuse"})["org_id"] == two_orgs["org_a"]


def test_sessions_end_after_the_maximum_age(db, two_orgs):
    sid, token = sessions.start(_uid(db), "x", None)
    db.sessions.update_one({"_id": ObjectId(sid)}, {"$set": {"created_at": datetime.utcnow() - timedelta(days=91)}})
    assert not sessions.is_live(sid, _uid(db)) and sessions.rotate(token) is None


def test_inactive_user_cannot_refresh(client, db, two_orgs):
    _, token = sessions.start(_uid(db), "x", None)
    db.users.update_one({"email": "a@example.com"}, {"$set": {"is_active": False}})
    _cookies(client, token)
    assert client.post("/auth/refresh").status_code == 401


def test_people_can_see_and_end_only_their_own_sessions(client, db, two_orgs):
    other, _ = sessions.start(_uid(db), "Phone", "1.2.3.4")
    rows = client.get("/auth/sessions", headers=two_orgs["auth_a"]).json()
    assert len(rows) == 2 and sum(r["current"] for r in rows) == 1 and "hash" not in str(rows)
    assert client.delete(f"/auth/sessions/{other}", headers=two_orgs["auth_b"]).status_code == 404
    assert client.delete("/auth/sessions/nonsense", headers=two_orgs["auth_a"]).status_code == 404
    assert client.delete(f"/auth/sessions/{other}", headers=two_orgs["auth_a"]).status_code == 200
    sessions.start(_uid(db), "Laptop", None)
    assert client.post("/auth/sessions/end-others", headers=two_orgs["auth_a"]).json() == {"ended": 1}
    assert client.get("/auth/me", headers=two_orgs["auth_a"]).status_code == 200
    assert client.get("/auth/me", headers=two_orgs["auth_b"]).status_code == 200


# ---- mailbox connection ------------------------------------------------------------------

def test_mailbox_consent_link_only_works_in_the_browser_that_asked(client, db, two_orgs, monkeypatch):
    """An attacker's consent link opened by a victim must not attach the victim's mailbox."""
    from app.services import gmail
    monkeypatch.setattr(gmail, "exchange_code", lambda code: pytest.fail("code was exchanged"))
    state = gmail.make_state(two_orgs["org_a"], _uid(db))
    r = client.get(f"/mailboxes/google/callback?state={state}&code=victim", follow_redirects=False)
    assert r.headers["location"].endswith("mailbox=expired") and db.mailboxes.count_documents({}) == 0


# ---- requests and responses ------------------------------------------------------------------

def test_every_response_has_security_headers(client, two_orgs, monkeypatch):
    from app.api import analytics
    monkeypatch.setattr(analytics, "get_database", lambda: 1 / 0)
    client.cookies.set("access_token", "x")
    answers = [client.get("/health"), client.get("/nope"), client.get("/auth/me"),
               client.post("/auth/logout", headers={"Origin": "https://evil.example"}),
               client.get("/analytics/summary", headers={"Authorization": two_orgs["auth_a"]["Authorization"], "Cookie": ""}),
               client.post("/public/contact", content=b"x" * (http_security.MAX_BODY + 1))]
    assert [r.status_code for r in answers][:4] == [200, 404, 401, 403] and answers[5].status_code == 413
    for r in answers:
        for name, value in http_security.HEADERS.items():
            assert r.headers.get(name) == value, (r.status_code, name)


def test_oversized_bodies_without_a_length_are_refused(client, db):
    def chunks():
        for _ in range(40):
            yield b" " * 65536 * 2
    r = client.post("/public/contact", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code in (400, 413)


def test_routes_without_their_own_limit_are_still_limited(client):
    codes = [client.get("/auth/me").status_code for _ in range(601)]
    assert codes[599] == 401 and codes[600] == 429
    assert client.get("/health").status_code == 200


@pytest.mark.parametrize("website,ok", [("https://acme.com", True), ("acme.com", True), ("acme.com:8080/x", True), (None, True),
                                        ("javascript:alert(1)", False), ("data:text/html,x", False), (" JavaScript:x", False)])
def test_campaign_links_must_be_web_addresses(client, db, two_orgs, website, ok):
    r = client.post("/campaigns", headers=two_orgs["auth_a"], json={"name": "n", "website": website, "brief": {}})
    assert (r.status_code == 200) is ok


def test_bad_credentials_with_odd_characters_are_a_401(client, two_orgs):
    r = client.post("/pipeline/classify", json={"campaign_id": "c", "org_id": "o"}, headers={"X-API-KEY": "é".encode()})
    assert r.status_code == 401


def test_production_hides_api_docs_and_hardens_cookies():
    code = """
from fastapi.testclient import TestClient
from app.main import app
from app.core import config
c = TestClient(app, base_url="https://testserver")
assert [c.get(p).status_code for p in ("/docs", "/redoc", "/openapi.json")] == [404] * 3
assert "max-age=31536000" in c.get("/health").headers["strict-transport-security"]
assert config.ACCESS_COOKIE == "__Host-access_token" and config.auth_cookie_kwargs()["secure"]
print("ok")
"""
    env = {**os.environ, "ENV": "prod", "API_SECRET": "p" * 32, "SECRET_KEY": "s" * 40}
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60,
                       cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.stdout.strip().endswith("ok"), r.stderr[-1500:]


def test_hostile_text_cannot_stall_the_server():
    import time
    from app.services import company_analyzer, contact_enricher, outreach_settings
    start = time.perf_counter()
    outreach_settings.subject_problem("re" + " " * 100_000)
    company_analyzer._focus_content("[a](" + "a](" * 50_000)
    contact_enricher.EMAIL_RE.findall("%" * 100_000)
    assert time.perf_counter() - start < 2
    assert outreach_settings.subject_problem("Re [2] : hi") and not outreach_settings.subject_problem("Reaching out: hi")
    assert company_analyzer._focus_content("[Home](/)\nWe shoot [launches](/x) well") == "We shoot [launches](/x) well"
    assert contact_enricher.EMAIL_RE.findall("write to maya@studio.example.com today") == ["maya@studio.example.com"]


def test_booking_ids_are_always_text(db, two_orgs):
    from app.api.meetings import handle_calcom
    db.meetings.insert_one({"org_id": two_orgs["org_a"], "external_id": "real", "status": "booked"})
    handle_calcom(two_orgs["org_a"], {"triggerEvent": "BOOKING_CANCELLED", "payload": {"uid": {"$ne": None}}})
    assert db.meetings.find_one({})["status"] == "booked"


def test_cancellation_without_a_booking_id_changes_nothing(db, two_orgs):
    from app.api.meetings import handle_calcom
    org = two_orgs["org_a"]
    db.meetings.insert_one({"org_id": org, "id": "manual", "external_id": None, "status": "booked"})
    db.meetings.insert_one({"org_id": org, "id": "cal", "external_id": "abc", "status": "booked"})
    assert handle_calcom(org, {"triggerEvent": "BOOKING_CANCELLED", "payload": {}})["status"] == "ignored"
    assert db.meetings.count_documents({"status": "booked"}) == 2
    handle_calcom(org, {"triggerEvent": "BOOKING_CANCELLED", "payload": {"uid": "abc"}})
    assert db.meetings.find_one({"id": "cal"})["status"] == "cancelled"
    assert db.meetings.find_one({"id": "manual"})["status"] == "booked"
