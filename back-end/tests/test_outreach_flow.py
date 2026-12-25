"""Phases 3-5 end to end on the API: unsubscribe, reply -> AI answer, meeting booked, pipeline, analytics."""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta

import pytest

from app.core import config
from app.services import outreach_settings as ost


def basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


@pytest.fixture()
def org(db, two_orgs, monkeypatch):
    monkeypatch.setattr(config, "POSTMARK_WEBHOOK_PASSWORD", "a-long-webhook-password")
    monkeypatch.setattr(config, "POSTMARK_WEBHOOK_USER", "postmark")
    monkeypatch.setenv("LLM_DRY_RUN", "1")
    a = two_orgs["org_a"]
    db.campaigns.insert_one({"id": "cA", "org_id": a, "name": "Launch photos",
                             "brief": {"services": ["Launch photography"], "icp_summary": "Product teams"}})
    db.leads.insert_many([
        {"id": "maya", "org_id": a, "campaign_id": "cA", "name": "Maya", "role": "Founder",
         "email": "Maya@Brightside.example.com", "status": "Sent", "created_at": datetime.utcnow().timestamp()},
        {"id": "maya2", "org_id": a, "campaign_id": "cOther", "name": "Maya again",
         "email": "maya@brightside.example.com", "status": "New"},
        {"id": "raj", "org_id": a, "campaign_id": "cA", "name": "Raj", "role": "Marketing Manager",
         "email": "raj@acme.example.com", "status": "Sent"},
    ])
    db.outreach_settings.insert_one({"org_id": a, "outreach_ack_at": __import__("datetime").datetime(2026, 12, 1), "postal_address": "1 Main St", "booking_url": "https://cal.com/studio/intro",
                                     "senders": [{"name": "Me", "email": "me@studio.example.com"}]})
    # Maya has follow-ups waiting
    for step, status in ((2, "approved"), (3, "approved")):
        db.outbound_messages.insert_one({"id": f"m{step}", "org_id": a, "campaign_id": "cA", "lead_id": "maya",
                                         "step": step, "status": status, "kind": "sequence"})
    return {**two_orgs, "a": a}


def _reply(client, text, mailbox="cA.maya", msg_id="pm-in-1"):
    payload = {"MailboxHash": mailbox, "TextBody": text, "Subject": "Re: Photos for your launch", "MessageID": msg_id}
    return client.post("/emailhub/webhooks/postmark/inbound", json=payload, headers=basic("postmark", "a-long-webhook-password"))


# ---- unsubscribe ------------------------------------------------------------

def test_unsubscribe_link_marks_every_lead_with_that_address(client, db, org):
    url = ost.unsubscribe_url(org["a"], "maya")
    path = url.split("localhost:8000")[1]
    page = client.get(path)
    assert page.status_code == 200 and "<form method=\"post\">" in page.text
    assert db.leads.find_one({"id": "maya"}).get("do_not_contact") is None  # a GET never unsubscribes

    assert "unsubscribed" in client.post(path).text
    for lid in ("maya", "maya2"):  # same address, other campaign, different case
        assert db.leads.find_one({"id": lid})["do_not_contact"] is True
    assert {m["status"] for m in db.outbound_messages.find({"lead_id": "maya"})} == {"cancelled"}
    assert db.suppressions.find_one({"org_id": org["a"]})["email"] == "maya@brightside.example.com"
    assert db.events.count_documents({"type": "unsubscribed"}) == 2
    assert db.leads.find_one({"id": "raj"}).get("do_not_contact") is None


def test_forged_unsubscribe_token_is_refused(client, db, org):
    good = ost.unsubscribe_token(org["a"], "maya")
    forged = good.rsplit(".", 1)[0].replace("maya", "raj") + "." + good.rsplit(".", 1)[1]
    assert "not valid" in client.post(f"/u/{forged}").text
    assert db.leads.find_one({"id": "raj"}).get("do_not_contact") is None


def test_settings_are_admin_only_and_validated(client, db, org):
    r = client.put("/outreach/settings", headers=org["auth_a"],
                   json={"senders": [{"name": "X", "email": "x@a.example.com"}, {"email": "X@a.example.com"}],
                         "booking_url": "https://cal.com/x"})
    assert r.status_code == 200 and len(r.json()["senders"]) == 1  # duplicates dropped
    assert client.put("/outreach/settings", headers=org["auth_a"], json={"booking_url": "http://x"}).status_code == 422
    db.users.update_one({"email": "a@example.com"}, {"$set": {"role": "member"}})
    assert client.put("/outreach/settings", headers=org["auth_a"], json={"postal_address": "x"}).status_code == 403
    assert client.get("/outreach/settings", headers=org["auth_a"]).status_code == 200


# ---- reply -> AI answer ------------------------------------------------------

def test_meeting_reply_stops_follow_ups_and_drafts_answer_with_booking_link(client, db, org, monkeypatch):
    from app.api import email_hub
    monkeypatch.setattr(email_hub, "classify_reply", lambda o, r: {"category": "meeting", "confidence": 90})
    assert _reply(client, "Sure, let's talk next week").status_code == 200

    lead = db.leads.find_one({"id": "maya"})
    assert lead["status"] == "Responded" and lead["reply_category"] == "meeting"
    assert {m["status"] for m in db.outbound_messages.find({"lead_id": "maya"})} == {"cancelled"}
    assert db.events.count_documents({"type": "replied", "lead_id": "maya"}) == 1
    # Postmark retries the same webhook: still one event
    _reply(client, "Sure, let's talk next week")
    assert db.events.count_documents({"type": "replied", "lead_id": "maya"}) == 1

    msg = db.emails.find_one({"provider_msg_id": "pm-in-1"})
    draft = msg["reply_draft"]  # written by the background task
    assert "https://cal.com/studio/intro" in draft["body"] and draft["booking_link_included"] is True
    replies = client.get("/emailhub/replies", headers=org["auth_a"]).json()
    assert replies[0]["lead_name"] == "Maya" and replies[0]["reply_draft"]["category"] == "meeting"


def test_unsubscribe_reply_blocks_the_address(client, db, org, monkeypatch):
    from app.api import email_hub
    monkeypatch.setattr(email_hub, "classify_reply", lambda o, r: {"category": "unsubscribe", "confidence": 95})
    _reply(client, "Please remove me")
    assert db.leads.find_one({"id": "maya2"})["do_not_contact"] is True
    assert "reply_draft" not in db.emails.find_one({"provider_msg_id": "pm-in-1"})


def test_referral_reply_creates_the_new_lead(client, db, org, monkeypatch):
    from app.api import email_hub
    from app.services import sequence_writer
    monkeypatch.setattr(email_hub, "classify_reply", lambda o, r: {"category": "referral", "confidence": 80})
    monkeypatch.setattr(sequence_writer, "REPLY_FIXTURE", {**sequence_writer.REPLY_FIXTURE,
                        "referral_name": "Sam Lee", "referral_email": "sam@brightside.example.com"})
    _reply(client, "Talk to Sam, sam@brightside.example.com")
    new = db.leads.find_one({"email": "sam@brightside.example.com"})
    assert new["org_id"] == org["a"] and new["source"] == "referral" and new["referred_by"] == "maya"


def test_answering_a_reply_marks_it_done_and_keeps_the_lead_stage(client, db, org, monkeypatch):
    from app.api import email_hub
    monkeypatch.setattr(email_hub, "classify_reply", lambda o, r: {"category": "question", "confidence": 80})
    monkeypatch.setattr(email_hub, "send_postmark_email", lambda **kw: {"MessageID": "pm-out-9"})
    _reply(client, "What does it cost?")
    inbound = db.emails.find_one({"provider_msg_id": "pm-in-1"})
    r = client.post("/emailhub/send", headers=org["auth_a"], json={
        "lead_id": "maya", "campaign_id": "cA", "from_email": "me@studio.example.com", "choice": "manual",
        "draft": {"subject": "Re: Photos", "body": "It starts at $500."}, "reply_to_message_id": inbound["id"]})
    assert r.status_code == 200, r.text
    assert db.leads.find_one({"id": "maya"})["status"] == "Responded"
    assert client.get("/emailhub/replies", headers=org["auth_a"]).json() == []
    # an answer to a reply is not a cold email: no unsubscribe footer
    assert "Unsubscribe" not in db.emails.find_one({"provider_msg_id": "pm-out-9"})["text"]


def test_cold_send_from_email_hub_gets_footer_and_needs_a_known_sender(client, db, org, monkeypatch):
    from app.api import email_hub
    seen = {}
    monkeypatch.setattr(email_hub, "send_postmark_email", lambda **kw: seen.update(kw) or {"MessageID": "pm-2"})
    body = {"lead_id": "raj", "campaign_id": "cA", "choice": "A", "draft": {"subject": "Hi", "body": "Hello Raj"}}
    assert client.post("/emailhub/send", headers=org["auth_a"],
                       json={**body, "from_email": "nobody@x.example.com"}).status_code == 400
    r = client.post("/emailhub/send", headers=org["auth_a"], json={**body, "from_email": "me@studio.example.com"})
    assert r.status_code == 200, r.text
    assert "1 Main St" in seen["text_body"] and "/u/" in seen["text_body"]
    assert any(h["Name"] == "List-Unsubscribe" for h in seen["extra_headers"])
    assert db.events.find_one({"type": "sent", "lead_id": "raj"})["variant"] == "A"


# ---- meetings and the pipeline board ----------------------------------------

def _calcom(client, db, org, body: dict, secret_override=None):
    hook = client.post("/outreach/settings/booking-webhook", headers=org["auth_a"]).json()
    secret = db.outreach_settings.find_one({"org_id": org["a"]})["booking_webhook_secret"]
    raw = json.dumps(body).encode()
    sig = hmac.new((secret_override or secret).encode(), raw, hashlib.sha256).hexdigest()
    path = hook["url"].split("localhost:8000")[1]
    return client.post(path, content=raw, headers={"X-Cal-Signature-256": sig, "Content-Type": "application/json"})


BOOKING = {"triggerEvent": "BOOKING_CREATED", "payload": {
    "uid": "bk-1", "title": "Intro call", "startTime": "2026-12-20T17:00:00Z", "endTime": "2026-12-20T17:30:00Z",
    "attendees": [{"email": "MAYA@brightside.example.com", "name": "Maya"}]}}


def test_calcom_booking_creates_meeting_and_moves_lead(client, db, org):
    assert _calcom(client, db, org, BOOKING, secret_override="wrong").status_code == 401
    r = _calcom(client, db, org, BOOKING)
    assert r.status_code == 200 and r.json()["status"] == "booked"
    meeting = db.meetings.find_one({"external_id": "bk-1"})
    assert meeting["lead_id"] in ("maya", "maya2") and meeting["start_time"] == datetime(2026, 12, 20, 17, 0)
    assert db.leads.find_one({"id": meeting["lead_id"]})["status"] == "Meeting booked"
    _calcom(client, db, org, BOOKING)  # Cal.com retry
    assert db.meetings.count_documents({}) == 1 and db.events.count_documents({"type": "meeting_booked"}) == 1

    cancel = {**BOOKING, "triggerEvent": "BOOKING_CANCELLED"}
    _calcom(client, db, org, cancel)
    assert db.meetings.find_one({"external_id": "bk-1"})["status"] == "cancelled"


def test_board_groups_by_stage_and_moves_leads(client, db, org):
    board = client.get("/board?campaign_id=cA", headers=org["auth_a"]).json()
    assert board["stages"] == ["New", "Contacted", "Replied", "Meeting booked", "Won", "Lost"]
    assert {c["id"] for c in board["columns"]["Contacted"]} == {"maya", "raj"}

    r = client.patch("/board/leads/raj", json={"stage": "Meeting booked"}, headers=org["auth_a"])
    assert r.status_code == 200 and db.meetings.find_one({"lead_id": "raj"})["source"] == "board"
    client.patch("/board/leads/raj", json={"stage": "Won"}, headers=org["auth_a"])
    assert db.leads.find_one({"id": "raj"})["status"] == "Won"
    assert db.events.count_documents({"type": "won", "lead_id": "raj"}) == 1
    assert client.patch("/board/leads/raj", json={"stage": "Nope"}, headers=org["auth_a"]).status_code == 400
    # another org can't move it
    assert client.patch("/board/leads/raj", json={"stage": "Lost"}, headers=org["auth_b"]).status_code == 404


def test_manual_meeting(client, db, org):
    r = client.post("/meetings", headers=org["auth_a"], json={"lead_id": "raj", "start_time": "2026-12-21T10:00:00"})
    assert r.status_code == 201
    assert client.get("/meetings", headers=org["auth_a"]).json()[0]["lead_name"] == "Raj"
    assert client.get("/meetings", headers=org["auth_b"]).json() == []
    mid = r.json()["id"]
    assert client.patch(f"/meetings/{mid}", json={"status": "completed"}, headers=org["auth_a"]).json()["status"] == "completed"


# ---- analytics ----------------------------------------------------------------

def test_analytics_counts_leads_from_events(client, db, org):
    t0 = datetime.utcnow() - timedelta(days=2)
    rows = [
        ("sent", "maya", 1, "A", 0), ("opened", "maya", 1, None, 1), ("opened", "maya", 1, None, 2),
        ("sent", "maya", 2, None, 24), ("replied", "maya", None, None, 30), ("meeting_booked", "maya", None, None, 31),
        ("sent", "raj", 1, "B", 0), ("bounced", "raj", 1, None, 1),
    ]
    for type_, lid, step, variant, hours in rows:
        db.events.insert_one({"org_id": org["a"], "campaign_id": "cA", "type": type_, "lead_id": lid, "step": step,
                              "variant": variant, "at": t0 + timedelta(hours=hours)})
    db.events.insert_one({"org_id": org["org_b"], "campaign_id": "cB", "type": "sent", "lead_id": "x", "at": t0})

    s = client.get("/analytics/summary", headers=org["auth_a"]).json()
    t = s["totals"]
    assert (t["found"], t["contacted"], t["opened"], t["replied"], t["meetings"], t["bounced"]) == (3, 2, 1, 1, 1, 1)
    assert s["rates"]["reply_rate"] == 50.0 and s["rates"]["reply_to_meeting"] == 100.0
    # the reply is credited to step 2, the last email Maya got before answering
    steps = {r["key"]: r for r in s["by_step"]}
    assert steps[1] == {"key": 1, "sent": 2, "replied": 0, "reply_rate": 0.0}
    assert steps[2]["replied"] == 1
    assert {r["key"]: r["sent"] for r in s["by_variant"]} == {"A": 1, "B": 1}
    camp = next(c for c in s["campaigns"] if c["id"] == "cA")
    assert camp["name"] == "Launch photos" and camp["meetings"] == 1
    assert len(s["by_hour"]) == 24 and sum(h["sent"] for h in s["by_hour"]) == 2
    assert client.get("/analytics/summary", headers=org["auth_b"]).json()["totals"]["contacted"] == 1


# ---- Postmark threading -------------------------------------------------------

def test_postmark_client_sets_message_id_and_reply_headers(monkeypatch):
    from app.services import postmark_client as pm
    seen = []

    class R:
        status_code = 200

        def json(self):
            return {"MessageID": "pm-x"}

    monkeypatch.setattr(pm, "POSTMARK_TOKEN", "t")
    monkeypatch.setattr(pm, "POSTMARK_STREAM", "s")
    monkeypatch.setattr(pm, "INBOUND_DOMAIN", "in.example.com")
    monkeypatch.setattr(pm.requests, "post", lambda url, headers, json, timeout: seen.append(json) or R())
    kw = dict(campaign_id="c", lead_id="l", to_email="t@x.example", from_email="me@studio.example.com",
              subject="s", text_body="b")
    first = pm.send_postmark_email(**kw)
    h1 = {h["Name"]: h["Value"] for h in seen[0]["Headers"]}
    assert first["RfcMessageId"] == h1["Message-ID"] and h1["Message-ID"].endswith("@studio.example.com>")
    assert "In-Reply-To" not in h1 and "References" not in h1

    pm.send_postmark_email(**kw, in_reply_to="<b@x>", references=["<a@x>"])
    h2 = {h["Name"]: h["Value"] for h in seen[1]["Headers"]}
    assert h2["In-Reply-To"] == "<b@x>" and h2["References"] == "<a@x> <b@x>"


def test_postmark_emails_stay_in_one_conversation(client, db, org, monkeypatch):
    """First email, then the prospect's reply, then our answer: each points at the one before."""
    from app.api import email_hub
    calls = []

    def fake_send(**kw):
        calls.append(kw)
        return {"MessageID": f"pm-{len(calls)}", "RfcMessageId": f"<out{len(calls)}@studio.example.com>"}
    monkeypatch.setattr(email_hub, "send_postmark_email", fake_send)

    def send(subject):
        r = client.post("/emailhub/send", headers=org["auth_a"], json={
            "lead_id": "raj", "campaign_id": "cA", "from_email": "me@studio.example.com", "choice": "A",
            "draft": {"subject": subject, "body": "Hi Raj"}})
        assert r.status_code == 200, r.text

    send("Launch photos")
    assert calls[0]["in_reply_to"] is None
    send("Re: Launch photos")
    assert calls[1]["in_reply_to"] == "<out1@studio.example.com>"

    payload = {"MailboxHash": "cA.raj", "TextBody": "Sounds good, what does it cost?", "Subject": "Re: Launch photos",
               "MessageID": "pm-in-9", "Headers": [
                   {"Name": "Message-ID", "Value": "<raj-1@acme.example.com>"},
                   {"Name": "References", "Value": "<out1@studio.example.com> <out2@studio.example.com>"}]}
    assert client.post("/emailhub/webhooks/postmark/inbound", json=payload,
                       headers=basic("postmark", "a-long-webhook-password")).status_code == 200
    stored = db.emails.find_one({"provider_msg_id": "pm-in-9"})
    assert stored["rfc_message_id"] == "<raj-1@acme.example.com>"

    send("Re: Launch photos")
    assert calls[2]["in_reply_to"] == "<raj-1@acme.example.com>"
    assert calls[2]["references"] == ["<out1@studio.example.com>", "<out2@studio.example.com>"]
    last = db.emails.find_one({"provider_msg_id": "pm-3"})
    assert last["rfc_message_id"] == "<out3@studio.example.com>" and "thread_id" not in last
