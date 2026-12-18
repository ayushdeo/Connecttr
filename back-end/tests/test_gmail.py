"""Sending from a connected Gmail mailbox: OAuth connect, encrypted tokens, sends, threading, replies."""
import base64
import email
from urllib.parse import parse_qs, urlparse

import pytest

from app.core import config
from app.services import gmail, mailbox_crypto

KEY = base64.b64encode(bytes(range(32))).decode()


class FakeResp:
    def __init__(self, status, data=None, text=""):
        self.status_code, self._data, self.text = status, data or {}, text or str(data)

    def json(self):
        return self._data


@pytest.fixture()
def google(monkeypatch, db, two_orgs):
    """A fake Google: token endpoint, userinfo and Gmail send, recording what was sent."""
    monkeypatch.setattr(config, "MAILBOX_TOKEN_KEY", KEY)
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "csecret")
    gmail._access_cache.clear()
    sent = []

    def post(url, data=None, json=None, headers=None, timeout=None):
        if url == gmail.TOKEN_URL and data["grant_type"] == "authorization_code":
            return FakeResp(200, {"access_token": "at-1", "refresh_token": "rt-secret", "expires_in": 3600,
                                  "scope": " ".join(gmail.SCOPES)})
        if url == gmail.TOKEN_URL:
            if data["refresh_token"] != "rt-secret":
                return FakeResp(400, text='{"error": "invalid_grant"}')
            return FakeResp(200, {"access_token": "at-2", "expires_in": 3600})
        if url.endswith("/messages/send"):
            sent.append({"headers": headers, **json})
            return FakeResp(200, {"id": f"g{len(sent)}", "threadId": json.get("threadId") or "thread-1"})
        if url == gmail.REVOKE_URL:
            return FakeResp(200)
        raise AssertionError(url)

    monkeypatch.setattr(gmail.requests, "post", post)
    monkeypatch.setattr(gmail.requests, "get", lambda url, headers=None, timeout=None: FakeResp(
        200, {"email": "Maya@BrightStudio.example.com", "email_verified": True, "name": "Maya Chen"}))
    a = two_orgs["org_a"]
    db.campaigns.insert_one({"id": "cA", "org_id": a, "name": "A"})
    db.leads.insert_one({"id": "raj", "org_id": a, "campaign_id": "cA", "name": "Raj", "email": "raj@acme.example.com",
                         "status": "New"})
    db.outreach_settings.insert_one({"org_id": a, "outreach_ack_at": __import__("datetime").datetime(2026, 12, 1), "postal_address": "1 Main St", "senders": []})
    return {**two_orgs, "a": a, "sent": sent}


def _connect(client, auth):
    r = client.get("/mailboxes/google/connect", headers=auth, follow_redirects=False)
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert "https://www.googleapis.com/auth/gmail.send" in q["scope"][0] and q["access_type"] == ["offline"]
    return client.get(f"/mailboxes/google/callback?state={q['state'][0]}&code=abc", follow_redirects=False)


def test_token_encryption_round_trip(monkeypatch):
    monkeypatch.setattr(config, "MAILBOX_TOKEN_KEY", KEY)
    token = mailbox_crypto.encrypt("rt-secret")
    assert token.startswith("v1.") and "rt-secret" not in token
    assert mailbox_crypto.decrypt(token) == "rt-secret"
    assert mailbox_crypto.encrypt("rt-secret") != token  # fresh nonce every time


def test_connect_stores_encrypted_token_and_adds_sender(client, db, google):
    r = _connect(client, google["auth_a"])
    assert r.status_code == 302 and r.headers["location"].endswith("/settings?mailbox=connected")
    mb = db.mailboxes.find_one({"org_id": google["a"]})
    assert mb["email"] == "maya@brightstudio.example.com" and mb["can_read_replies"] is True
    assert "rt-secret" not in str(mb) and mailbox_crypto.decrypt(mb["refresh_token_enc"]) == "rt-secret"
    senders = db.outreach_settings.find_one({"org_id": google["a"]})["senders"]
    assert senders == [{"name": "Maya Chen", "email": "maya@brightstudio.example.com"}]
    listed = client.get("/mailboxes", headers=google["auth_a"]).json()
    assert listed[0]["status"] == "active" and "refresh_token_enc" not in listed[0]
    assert client.get("/mailboxes", headers=google["auth_b"]).json() == []


def test_forged_or_old_state_is_refused(client, db, google):
    r = client.get("/mailboxes/google/callback?state=abc.def&code=x", follow_redirects=False)
    assert r.headers["location"].endswith("mailbox=expired") and db.mailboxes.count_documents({}) == 0
    old = gmail.make_state(google["a"], "u", now=1)
    r = client.get(f"/mailboxes/google/callback?state={old}&code=x", follow_redirects=False)
    assert r.headers["location"].endswith("mailbox=expired")


def test_connect_without_key_is_a_clear_error(client, google, monkeypatch):
    monkeypatch.setattr(config, "MAILBOX_TOKEN_KEY", "")
    r = client.get("/mailboxes/google/connect", headers=google["auth_a"], follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"].endswith("mailbox=not_configured")


def test_email_hub_sends_through_gmail_and_threads_the_next_email(client, db, google):
    _connect(client, google["auth_a"])
    body = {"lead_id": "raj", "campaign_id": "cA", "from_email": "maya@brightstudio.example.com", "choice": "A",
            "draft": {"subject": "Launch photos", "body": "Hi Raj"}}
    r = client.post("/emailhub/send", headers=google["auth_a"], json=body)
    assert r.status_code == 200, r.text
    first = email.message_from_bytes(base64.urlsafe_b64decode(google["sent"][0]["raw"]))
    assert first["From"] == "Maya Chen <maya@brightstudio.example.com>" and first["To"] == "raj@acme.example.com"
    assert "1 Main St" in first.get_payload() and first["List-Unsubscribe"].startswith("<http")
    assert google["sent"][0]["headers"]["Authorization"] == "Bearer at-2"
    row = db.emails.find_one({"provider_msg_id": "g1"})
    assert row["provider"] == "gmail" and row["thread_id"] == "thread-1"

    client.post("/emailhub/send", headers=google["auth_a"], json={**body, "draft": {"subject": "Re: Launch photos", "body": "Following up"}})
    second = google["sent"][1]
    msg2 = email.message_from_bytes(base64.urlsafe_b64decode(second["raw"]))
    assert second["threadId"] == "thread-1" and msg2["In-Reply-To"] == first["Message-ID"]


def test_revoked_access_marks_mailbox_for_reconnect(client, db, google):
    _connect(client, google["auth_a"])
    db.mailboxes.update_one({}, {"$set": {"refresh_token_enc": mailbox_crypto.encrypt("revoked")}})
    body = {"lead_id": "raj", "campaign_id": "cA", "from_email": "maya@brightstudio.example.com", "choice": "A",
            "draft": {"subject": "s", "body": "b"}}
    r = client.post("/emailhub/send", headers=google["auth_a"], json=body)
    assert r.status_code == 400 and "reconnect" in r.json()["detail"].lower()
    assert db.mailboxes.find_one({})["status"] == "reconnect"


def test_gmail_reply_from_engine_is_stored_once(client, db, google, monkeypatch):
    from app.api import email_hub
    monkeypatch.setenv("LLM_DRY_RUN", "1")
    monkeypatch.setattr(email_hub, "classify_reply", lambda o, r: {"category": "question", "confidence": 80})
    payload = {"org_id": google["a"], "lead_id": "raj", "campaign_id": "cA", "gmail_message_id": "in-1",
               "thread_id": "thread-1", "rfc_message_id": "<x@acme>", "sender": "raj@acme.example.com",
               "subject": "Re: Launch photos", "text": "What does it cost?"}
    assert client.post("/emailhub/webhooks/gmail/inbound", json=payload).status_code == 401
    key = {"X-API-KEY": "test-api-secret"}
    assert client.post("/emailhub/webhooks/gmail/inbound", json=payload, headers=key).json()["status"] == "stored"
    assert client.post("/emailhub/webhooks/gmail/inbound", json=payload, headers=key).json()["status"] == "duplicate"
    assert db.emails.count_documents({"direction": "inbound"}) == 1
    assert db.leads.find_one({"id": "raj"})["status"] == "Responded"


def test_gmail_bounce_stops_the_lead(client, db, google):
    payload = {"org_id": google["a"], "lead_id": "raj", "campaign_id": "cA", "kind": "bounce",
               "gmail_message_id": "b-1", "subject": "Delivery Status Notification (Failure)", "text": "not found"}
    r = client.post("/emailhub/webhooks/gmail/inbound", json=payload, headers={"X-API-KEY": "test-api-secret"})
    assert r.json()["status"] == "bounce"
    lead = db.leads.find_one({"id": "raj"})
    assert lead["status"] == "Bounced" and lead["sequence_active"] is False
    assert db.events.count_documents({"type": "bounced"}) == 1


def test_disconnect_revokes_and_removes_sender(client, db, google):
    _connect(client, google["auth_a"])
    mid = db.mailboxes.find_one({})["id"]
    assert client.delete(f"/mailboxes/{mid}", headers=google["auth_b"]).status_code == 404
    assert client.delete(f"/mailboxes/{mid}", headers=google["auth_a"]).json() == {"ok": True}
    assert db.mailboxes.count_documents({}) == 0
    assert db.outreach_settings.find_one({"org_id": google["a"]})["senders"] == []
