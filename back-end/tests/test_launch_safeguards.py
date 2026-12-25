"""Launch safeguards: contact form, outreach rules, honest subjects, tracking opt-in,
cross-site write protection, prospect export/erasure, and safe error messages."""
from datetime import datetime

import pytest

from app.core.limiter import limiter


@pytest.fixture(autouse=True)
def _fresh_limits():
    limiter.reset()
    yield
    limiter.reset()


GOOD = {"topic": "access", "name": "Maya Chen", "email": "Maya@Studio.example.com", "company": "Bright Studio",
        "message": "We shoot product launches and want to try Connecttr."}


# ---- contact form ------------------------------------------------------------------

def test_contact_form_stores_request(client, db):
    r = client.post("/public/contact", json=GOOD)
    assert r.status_code == 201 and r.json() == {"ok": True}
    doc = db.contact_requests.find_one({})
    assert doc["email"] == "maya@studio.example.com" and doc["topic"] == "access" and "website" not in doc


def test_contact_form_keeps_the_company_website(client, db):
    """`website` is the spam trap, so the real field has another name."""
    r = client.post("/public/contact", json={**GOOD, "topic": "investor", "company_url": " brightstudio.example "})
    assert r.status_code == 201
    doc = db.contact_requests.find_one({})
    assert doc["topic"] == "investor" and doc["company_url"] == "brightstudio.example"


def test_contact_form_rejects_bad_input_and_drops_bots(client, db):
    assert client.post("/public/contact", json={**GOOD, "email": "not-an-email"}).status_code == 422
    assert client.post("/public/contact", json={**GOOD, "message": "hi"}).status_code == 422
    assert client.post("/public/contact", json={**GOOD, "topic": "admin"}).status_code == 422
    assert client.post("/public/contact", json={**GOOD, "website": "http://spam.example"}).status_code == 201
    assert db.contact_requests.count_documents({}) == 0


def test_contact_form_is_rate_limited(client):
    codes = [client.post("/public/contact", json=GOOD).status_code for _ in range(6)]
    assert codes[:5] == [201] * 5 and codes[5] == 429


def test_only_site_admins_read_contact_messages(client, db, two_orgs, monkeypatch):
    """Owners of an organization are customers: the messages aren't theirs."""
    from app.core import config
    client.post("/public/contact", json=GOOD)
    url = "/site-admin/contact-requests"
    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_EMAILS", ["a@example.com"])
    [row] = client.get(url, headers=two_orgs["auth_a"]).json()
    assert row["email"] == "maya@studio.example.com" and row["status"] == "new" and "_id" not in row
    assert row["created_at"].endswith("Z")
    assert client.get("/auth/me", headers=two_orgs["auth_a"]).json()["user"]["site_admin"] is True

    one = f"{url}/{row['id']}"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=two_orgs["auth_b"]).status_code == 404  # an owner, but of org B
    assert client.patch(one, headers=two_orgs["auth_b"], json={"status": "done"}).status_code == 404
    assert client.get("/auth/me", headers=two_orgs["auth_b"]).json()["user"]["site_admin"] is False
    assert db.contact_requests.find_one({})["status"] == "new"

    assert client.patch(one, headers=two_orgs["auth_a"], json={"status": "done"}).status_code == 200
    assert db.contact_requests.find_one({})["status"] == "done"
    assert client.patch(one, headers=two_orgs["auth_a"], json={"status": "x"}).status_code == 422
    assert client.patch(url + "/nope", headers=two_orgs["auth_a"], json={"status": "done"}).status_code == 404
    monkeypatch.setattr(config, "BOOTSTRAP_ADMIN_EMAILS", [])
    assert client.get(url, headers=two_orgs["auth_a"]).status_code == 404


# ---- outreach rules, subjects --------------------------------------------

@pytest.fixture()
def org(db, two_orgs):
    a = two_orgs["org_a"]
    db.campaigns.insert_one({"id": "cA", "org_id": a, "name": "A"})
    db.leads.insert_one({"id": "raj", "org_id": a, "campaign_id": "cA", "name": "Raj", "email": "raj@acme.example.com",
                         "status": "New"})
    db.outreach_settings.insert_one({"org_id": a, "postal_address": "1 Main St",
                                     "senders": [{"name": "Me", "email": "me@studio.example.com"}]})
    return {**two_orgs, "a": a}


def _send(client, org, subject="Launch photos"):
    return client.post("/emailhub/send", headers=org["auth_a"], json={
        "lead_id": "raj", "campaign_id": "cA", "from_email": "me@studio.example.com", "choice": "A",
        "draft": {"subject": subject, "body": "Hi Raj"}})


def test_cold_email_waits_for_an_admin_to_accept_the_rules(client, db, org, gmail_sent):
    r = _send(client, org)
    assert r.status_code == 400 and "accept the outreach rules" in r.json()["detail"]
    s = client.put("/outreach/settings", headers=org["auth_a"], json={"accept_outreach_rules": True}).json()
    assert s["outreach_ack_at"]
    assert _send(client, org).status_code == 200
    assert len(gmail_sent) == 1


def test_first_email_cannot_pretend_to_be_a_reply(client, db, org, gmail_sent):
    db.outreach_settings.update_one({"org_id": org["a"]}, {"$set": {"outreach_ack_at": datetime(2026, 12, 1)}})
    for subject in ("Re: our call", "FWD: pricing", "Fw: hello", "RE[2]: follow up"):
        r = _send(client, org, subject)
        assert r.status_code == 400 and "Re:" in r.json()["detail"], subject
    assert _send(client, org, "Launch photos").status_code == 200
    # once there's a real thread, "Re:" is honest
    assert _send(client, org, "Re: Launch photos").status_code == 200


def test_sequence_approval_checks_step_one_subject(client, db, org):
    db.outreach_settings.update_one({"org_id": org["a"]}, {"$set": {"outreach_ack_at": datetime(2026, 12, 1)}})
    r = client.post("/sequences/enroll", headers=org["auth_a"], json={
        "campaign_id": "cA", "lead_id": "raj", "from_email": "me@studio.example.com",
        "steps": [{"subject": "Re: quick question", "body": "Hi"}]})
    assert r.status_code == 400
    r = client.post("/sequences/enroll", headers=org["auth_a"], json={
        "campaign_id": "cA", "lead_id": "raj", "from_email": "me@studio.example.com",
        "steps": [{"subject": "Quick question", "body": "Hi"}]})
    mid = r.json()["messages"][0]["id"]
    assert client.patch(f"/sequences/messages/{mid}", headers=org["auth_a"], json={"subject": "Fwd: x"}).status_code == 400
    db.outbound_messages.update_one({"id": mid}, {"$set": {"subject": "RE: sneaky"}})
    r = client.post("/sequences/approve", headers=org["auth_a"], json={"message_ids": [mid]})
    assert r.status_code == 400 and "raj@acme.example.com" in r.json()["detail"]


def test_ai_drafts_lose_a_fake_reply_prefix():
    from app.services.outreach_settings import strip_fake_thread
    assert strip_fake_thread("Re: Fwd: Launch photos") == "Launch photos"
    assert strip_fake_thread("Reaching out about photos") == "Reaching out about photos"


def test_an_address_that_is_not_connected_cannot_send(client, db, org):
    """Being on the sender list isn't enough, and a refusal uses none of the day's allowance."""
    from app.services import org_limits
    db.outreach_settings.update_one({"org_id": org["a"]}, {"$set": {"outreach_ack_at": datetime(2026, 12, 1)}})
    r = _send(client, org)
    assert r.status_code == 400 and "Connect me@studio.example.com" in r.json()["detail"]
    assert db.emails.count_documents({}) == 0 and org_limits.used(org["a"], "sends") == 0


# ---- cross-site writes -----------------------------------------------------------------

def test_cookie_writes_from_another_site_are_refused(client, db, org):
    uid = str(db.users.find_one({"org_id": org["a"]})["_id"])
    client.cookies.set("access_token", org["token"](uid))
    body = {"company_name": "Evil"}
    r = client.put("/outreach/settings", json=body, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.put("/outreach/settings", json=body, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    r = client.put("/outreach/settings", json=body, headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 200
    client.cookies.clear()
    # webhooks and one-click unsubscribe carry no session and aren't affected
    assert client.post("/public/contact", json=GOOD, headers={"Origin": "https://evil.example"}).status_code == 201


# ---- prospect privacy requests ---------------------------------------------------------

def test_export_and_erase_a_prospect(client, db, org):
    a = org["a"]
    db.emails.insert_one({"id": "e1", "org_id": a, "lead_id": "raj", "direction": "outbound", "text": "Hi"})
    db.outbound_messages.insert_one({"id": "m1", "org_id": a, "lead_id": "raj", "status": "approved", "step": 2})
    db.events.insert_one({"id": "v1", "org_id": a, "lead_id": "raj", "type": "sent"})
    db.leads.insert_one({"id": "raj2", "org_id": a, "campaign_id": "cX", "email": "raj@acme.example.com"})
    db.lead_candidates.insert_one({"id": "k1", "org_id": a, "email": "raj@acme.example.com"})

    assert client.get("/privacy/leads/raj/export", headers=org["auth_b"]).status_code == 404  # other org
    out = client.get("/privacy/leads/raj/export", headers=org["auth_a"]).json()
    assert out["lead"]["email"] == "raj@acme.example.com" and len(out["emails"]) == 1 and "_id" not in out["lead"]

    assert client.delete("/privacy/leads/raj", headers=org["auth_b"]).status_code == 404
    r = client.delete("/privacy/leads/raj", headers=org["auth_a"]).json()
    assert r["kept_opt_out"] is True and r["deleted"]["emails"] == 1 and r["deleted"]["other_leads"] == 1
    for col in ("leads", "emails", "outbound_messages", "events", "lead_candidates"):
        assert db[col].count_documents({"org_id": a, "$or": [{"lead_id": "raj"}, {"id": "raj"}, {"id": "raj2"}, {"id": "k1"}]}) == 0, col
    assert db.suppressions.find_one({"org_id": a, "email": "raj@acme.example.com"})["reason"] == "erasure request"


def test_members_cannot_export_or_erase(client, db, org):
    db.users.update_one({"org_id": org["a"]}, {"$set": {"role": "member"}})
    assert client.get("/privacy/leads/raj/export", headers=org["auth_a"]).status_code == 403
    assert client.delete("/privacy/leads/raj", headers=org["auth_a"]).status_code == 403


# ---- errors ----------------------------------------------------------------------------

def test_unexpected_errors_reveal_nothing(client, org, monkeypatch):
    from app.api import analytics

    def boom(*a, **k):
        raise RuntimeError("mongodb://admin:hunter2@db.internal failed")
    monkeypatch.setattr(analytics, "get_database", boom)
    r = client.get("/analytics/summary", headers=org["auth_a"])
    assert r.status_code == 500 and "hunter2" not in r.text and "went wrong" in r.json()["detail"]
