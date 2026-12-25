"""Org A must never read or change org B's data (S1, S2). Every endpoint that
takes an ID is tried with org B's IDs while authenticated as org A."""
import pytest
from bson import ObjectId


@pytest.fixture()
def b_data(db, two_orgs):
    """Extra org B rows: an outbound and an inbound message, template stats."""
    lead = two_orgs["lead_b"]
    db.emails.insert_many([
        {"id": "msg-out-b", "org_id": two_orgs["org_b"], "lead_id": lead, "direction": "outbound", "text": "hi", "created_at": 1},
        {"id": "msg-in-b", "org_id": two_orgs["org_b"], "lead_id": lead, "direction": "inbound", "text": "sure", "created_at": 2},
    ])
    db.template_performance.insert_one({"org_id": two_orgs["org_b"], "campaign_id": "cB", "template_variant": "A", "sent": 3})
    return two_orgs


def test_lead_list_only_shows_own_org(client, b_data):
    a = client.get("/emailhub/leads", headers=b_data["auth_a"])
    b = client.get("/emailhub/leads", headers=b_data["auth_b"])
    assert a.status_code == b.status_code == 200
    assert a.json() == []
    assert [l["id"] for l in b.json()] == [b_data["lead_b"]]


@pytest.mark.parametrize("method,path,body", [
    ("get", "/emailhub/threads/{lead}", None),
    ("get", "/intent/score/{lead}", None),
    ("get", "/intent/explain/{lead}", None),
    ("get", "/intent/campaigns/cB/health", None),
    ("post", "/emailhub/templates", {"lead_id": "{lead}", "campaign_id": "cB"}),
    ("post", "/emailhub/classify-reply", {"message_id": "msg-in-b"}),
    ("post", "/emailhub/send", {"lead_id": "{lead}", "campaign_id": "cB", "from_email": "a@example.com",
                                "choice": "A", "draft": {"subject": "s", "body": "b"}}),
])
def test_org_a_gets_404_for_org_b_ids(client, b_data, method, path, body):
    path = path.format(lead=b_data["lead_b"])
    if body:
        body = {k: (v.format(lead=b_data["lead_b"]) if isinstance(v, str) else v) for k, v in body.items()}
    r = getattr(client, method)(path, headers=b_data["auth_a"], **({"json": body} if body else {}))
    assert r.status_code == 404, r.text


def test_org_b_can_read_its_own_thread(client, b_data):
    r = client.get(f"/emailhub/threads/{b_data['lead_b']}", headers=b_data["auth_b"])
    assert r.status_code == 200
    assert [m["id"] for m in r.json()["messages"]] == ["msg-out-b", "msg-in-b"]


def test_import_cannot_overwrite_other_orgs_lead(client, db, b_data):
    # Org A imports a lead with org B's lead id: it must become a separate org A row
    r = client.post("/emailhub/leads/import", headers=b_data["auth_a"],
                    json=[{"id": b_data["lead_b"], "campaign_id": "cA", "name": "Hijack"}])
    assert r.status_code == 200
    b_lead = db.leads.find_one({"id": b_data["lead_b"], "org_id": b_data["org_b"]})
    assert b_lead["name"] == "Org B lead"
    assert db.leads.count_documents({"id": b_data["lead_b"], "org_id": b_data["org_a"]}) == 1


def test_manual_send_does_not_reuse_other_orgs_lead(client, db, b_data, monkeypatch):
    from app.api import email_hub
    monkeypatch.setattr(email_hub, "send_postmark_email", lambda **kw: {"MessageID": "pm-1"})
    db.outreach_settings.insert_one({"org_id": b_data["org_a"], "outreach_ack_at": __import__("datetime").datetime(2026, 12, 1), "postal_address": "1 Main St",
                                     "senders": [{"name": "A", "email": "a@example.com"}]})
    r = client.post("/emailhub/send", headers=b_data["auth_a"], json={
        "lead_id": "", "campaign_id": "default", "from_email": "a@example.com",
        "to_email": "x@corp.example.com", "choice": "A", "draft": {"subject": "s", "body": "b"}})
    assert r.status_code == 200, r.text
    # Org B's lead (same address in their data) is untouched
    assert db.leads.find_one({"id": b_data["lead_b"]})["status"] == "New"
    sent = db.emails.find_one({"provider_msg_id": "pm-1"})
    assert sent["org_id"] == b_data["org_a"]


def test_behavioral_metrics_are_per_org_and_serializable(client, b_data):
    a = client.get("/intent/orgs/behavioral-metrics", headers=b_data["auth_a"])
    b = client.get("/intent/orgs/behavioral-metrics", headers=b_data["auth_b"])
    assert a.status_code == b.status_code == 200
    assert a.json()["top_variants"] == []
    assert b.json()["top_variants"][0]["template_variant"] == "A"


def test_intent_pipeline_only_scores_one_org(db, two_orgs):
    from app.services.intent_service import run_intent_pipeline
    db.leads.insert_one({"id": "a-lead", "org_id": two_orgs["org_a"], "campaign_id": "cB", "name": "Org A lead"})
    res = run_intent_pipeline("cB", two_orgs["org_b"])
    assert res["processed"] == 1
    assert "final_score" not in db.leads.find_one({"id": "a-lead"})
    assert db.leads.find_one({"id": two_orgs["lead_b"]})["name"] == "Org B lead"  # B7: name kept


def test_engagement_webhook_needs_api_key(client, two_orgs):
    body = {"org_id": two_orgs["org_b"], "lead_id": two_orgs["lead_b"], "event": "click"}
    assert client.post("/intent/webhooks/engagement", json=body).status_code == 401
    r = client.post("/intent/webhooks/engagement", json=body, headers={"X-API-KEY": "test-api-secret"})
    assert r.status_code == 200, r.text


def test_invite_roles(client, db, two_orgs):
    bad = client.post("/orgs/invites", json={"email": "n@example.com", "role": "owner"}, headers=two_orgs["auth_a"])
    assert bad.status_code == 422
    ok = client.post("/orgs/invites", json={"email": "n@example.com", "role": "admin"}, headers=two_orgs["auth_a"])
    assert ok.status_code == 200, ok.text
    assert db.org_invites.find_one({"email": "n@example.com"})["role"] == "admin"


def test_role_change_rejects_unknown_role(client, db, two_orgs):
    uid = db.users.insert_one({"email": "m@example.com", "provider_user_id": "g-m", "role": "member",
                               "org_id": two_orgs["org_a"], "is_active": True}).inserted_id
    r = client.patch(f"/orgs/members/{uid}", json={"role": "superadmin"}, headers=two_orgs["auth_a"])
    assert r.status_code == 422
