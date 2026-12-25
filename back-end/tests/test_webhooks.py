"""Postmark webhooks need basic auth when a password is configured (S3)."""
import base64

import pytest

from app.core import config


def basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


@pytest.fixture()
def webhook_password(monkeypatch):
    monkeypatch.setattr(config, "POSTMARK_WEBHOOK_PASSWORD", "a-long-webhook-password")
    monkeypatch.setattr(config, "POSTMARK_WEBHOOK_USER", "postmark")


@pytest.mark.parametrize("path", ["/emailhub/webhooks/postmark/inbound", "/emailhub/webhooks/postmark/events"])
def test_rejects_missing_or_wrong_credentials(client, webhook_password, path):
    assert client.post(path, json={}).status_code == 401
    assert client.post(path, json={}, headers=basic("postmark", "wrong")).status_code == 401


def test_inbound_reply_marks_lead_responded(client, db, two_orgs, webhook_password, monkeypatch):
    from app.api import email_hub
    monkeypatch.setattr(email_hub, "classify_reply", lambda o, r: {"category": "meeting", "confidence": 90})
    payload = {"MailboxHash": f"cB.{two_orgs['lead_b']}", "TextBody": "Sure, let's talk", "Subject": "Re: hi", "MessageID": "m1"}
    r = client.post("/emailhub/webhooks/postmark/inbound", json=payload, headers=basic("postmark", "a-long-webhook-password"))
    assert r.status_code == 200 and r.json() == {"ok": True}
    lead = db.leads.find_one({"id": two_orgs["lead_b"]})
    assert lead["status"] == "Responded" and lead["sequence_active"] is False
    msg = db.emails.find_one({"provider_msg_id": "m1"})
    assert msg["org_id"] == two_orgs["org_b"] and "payload" not in msg["events"][0]


def test_inbound_with_mismatched_campaign_is_orphaned(client, db, two_orgs, webhook_password):
    payload = {"MailboxHash": f"wrong-campaign.{two_orgs['lead_b']}", "TextBody": "x"}
    r = client.post("/emailhub/webhooks/postmark/inbound", json=payload, headers=basic("postmark", "a-long-webhook-password"))
    assert r.json()["status"] == "orphaned"
    assert db.leads.find_one({"id": two_orgs["lead_b"]})["status"] == "New"


def test_prod_without_password_refuses(client, monkeypatch):
    monkeypatch.setattr(config, "POSTMARK_WEBHOOK_PASSWORD", "")
    monkeypatch.setattr(config, "IS_PROD", True)
    assert client.post("/emailhub/webhooks/postmark/events", json={}).status_code == 503
