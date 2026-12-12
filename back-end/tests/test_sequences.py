"""Sequences: drafts, approval queue, cancel; all per org. Sending is the Java engine's job."""
from datetime import datetime, timedelta

import pytest

STEPS = [
    {"subject": "Photos for your launch", "body": "Hi Maya, saw your post..."},
    {"subject": "Re: Photos for your launch", "body": "Following up", "delay_days": 3},
    {"subject": "Re: Photos for your launch", "body": "Last note", "delay_days": 4},
]


@pytest.fixture()
def seq(db, two_orgs):
    db.campaigns.insert_one({"id": "cA", "org_id": two_orgs["org_a"], "name": "A campaign"})
    db.leads.insert_one({"id": "leadA", "org_id": two_orgs["org_a"], "campaign_id": "cA", "name": "Maya",
                         "email": "maya@brightside.example.com", "status": "New"})
    return two_orgs


def _enroll(client, auth, **over):
    body = {"campaign_id": "cA", "lead_id": "leadA", "from_email": "me@studio.example.com", "steps": STEPS, **over}
    return client.post("/sequences/enroll", json=body, headers=auth)


def test_enroll_creates_drafts(client, seq):
    r = _enroll(client, seq["auth_a"])
    assert r.status_code == 201, r.text
    msgs = r.json()["messages"]
    assert [m["step"] for m in msgs] == [1, 2, 3]
    assert [m["delay_days"] for m in msgs] == [0, 3, 4]
    assert all(m["status"] == "draft" and m["to_email"] == "maya@brightside.example.com" for m in msgs)


def test_approve_makes_step_one_due_now(client, db, seq):
    ids = [m["id"] for m in _enroll(client, seq["auth_a"]).json()["messages"]]
    r = client.post("/sequences/approve", json={"message_ids": ids}, headers=seq["auth_a"])
    assert r.json() == {"approved": 3, "skipped": 0}
    rows = {m["step"]: m for m in db.outbound_messages.find({"lead_id": "leadA"})}
    assert rows[1]["status"] == "approved" and rows[1]["send_after"] <= datetime.utcnow()
    # later steps wait for the engine to send the step before them
    assert rows[2]["status"] == "approved" and rows[2]["send_after"] is None


def test_late_approval_of_follow_up_uses_previous_send_time(client, db, seq):
    ids = [m["id"] for m in _enroll(client, seq["auth_a"]).json()["messages"]]
    sent_at = (datetime.utcnow() - timedelta(days=1)).replace(microsecond=0)  # Mongo keeps milliseconds
    db.outbound_messages.update_one({"id": ids[0]}, {"$set": {"status": "sent", "sent_at": sent_at}})
    client.post("/sequences/approve", json={"message_ids": [ids[1]]}, headers=seq["auth_a"])
    step2 = db.outbound_messages.find_one({"id": ids[1]})
    assert step2["send_after"] == sent_at + timedelta(days=3)


def test_cannot_reenroll_after_approval(client, seq):
    ids = [m["id"] for m in _enroll(client, seq["auth_a"]).json()["messages"]]
    client.post("/sequences/approve", json={"message_ids": ids}, headers=seq["auth_a"])
    assert _enroll(client, seq["auth_a"]).status_code == 409


def test_do_not_contact_lead_is_refused_and_skipped(client, db, seq):
    ids = [m["id"] for m in _enroll(client, seq["auth_a"]).json()["messages"]]
    db.leads.update_one({"id": "leadA"}, {"$set": {"do_not_contact": True}})
    assert _enroll(client, seq["auth_a"]).status_code == 400
    r = client.post("/sequences/approve", json={"message_ids": ids}, headers=seq["auth_a"])
    assert r.json() == {"approved": 0, "skipped": 3}
    assert {m["status"] for m in db.outbound_messages.find({"lead_id": "leadA"})} == {"cancelled"}


def test_edit_and_cancel(client, db, seq):
    ids = [m["id"] for m in _enroll(client, seq["auth_a"]).json()["messages"]]
    r = client.patch(f"/sequences/messages/{ids[1]}", json={"body": "Edited"}, headers=seq["auth_a"])
    assert r.status_code == 200 and r.json()["message"]["body"] == "Edited"
    db.outbound_messages.update_one({"id": ids[0]}, {"$set": {"status": "sent"}})
    assert client.patch(f"/sequences/messages/{ids[0]}", json={"body": "x"}, headers=seq["auth_a"]).status_code == 409
    r = client.post("/sequences/cancel", json={"message_ids": ids}, headers=seq["auth_a"])
    assert r.json() == {"cancelled": 2}  # the sent one stays sent


def test_queue_lists_and_counts(client, seq):
    _enroll(client, seq["auth_a"])
    r = client.get("/sequences/queue?campaign_id=cA", headers=seq["auth_a"])
    assert r.json()["counts"] == {"draft": 3}
    assert [m["step"] for m in r.json()["messages"]] == [1, 2, 3]


def test_other_org_cannot_see_or_touch(client, seq):
    ids = [m["id"] for m in _enroll(client, seq["auth_a"]).json()["messages"]]
    b = seq["auth_b"]
    assert client.get("/sequences/queue", headers=b).json()["messages"] == []
    assert client.post("/sequences/approve", json={"message_ids": ids}, headers=b).status_code == 404
    assert client.patch(f"/sequences/messages/{ids[0]}", json={"body": "x"}, headers=b).status_code == 404
    assert client.post("/sequences/cancel", json={"message_ids": ids}, headers=b).json() == {"cancelled": 0}
    # org B can't enroll org A's lead either
    assert _enroll(client, b).status_code == 404


def test_validation(client, seq):
    assert _enroll(client, seq["auth_a"], steps=[]).status_code == 422
    assert _enroll(client, seq["auth_a"], steps=STEPS + STEPS[:1]).status_code == 422
    assert _enroll(client, seq["auth_a"], from_email="not-an-email").status_code == 422
