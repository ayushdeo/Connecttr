"""The engine's webhook for Gmail replies needs the API key and only touches the lead it names."""
from app.core import config

URL = "/emailhub/webhooks/gmail/inbound"


def _body(org_id, lead_id, **extra):
    return {"org_id": org_id, "lead_id": lead_id, "gmail_message_id": "m1", "text": "Sure, let's talk", "subject": "Re: hi", **extra}


def test_rejects_missing_or_wrong_key(client, two_orgs):
    body = _body(two_orgs["org_b"], two_orgs["lead_b"])
    assert client.post(URL, json=body).status_code == 401
    assert client.post(URL, json=body, headers={"X-API-KEY": "wrong"}).status_code == 401
    assert client.post(URL, json=body, headers=two_orgs["auth_b"]).status_code == 401


def test_reply_marks_lead_responded(client, db, two_orgs, monkeypatch):
    from app.api import email_hub
    monkeypatch.setattr(email_hub, "classify_reply", lambda o, r: {"category": "meeting", "confidence": 90})
    r = client.post(URL, json=_body(two_orgs["org_b"], two_orgs["lead_b"], campaign_id="cB"), headers={"X-API-KEY": config.API_SECRET})
    assert r.status_code == 200 and r.json()["status"] == "stored"
    lead = db.leads.find_one({"id": two_orgs["lead_b"]})
    assert lead["status"] == "Responded" and lead["sequence_active"] is False
    assert db.emails.find_one({"provider_msg_id": "m1"})["org_id"] == two_orgs["org_b"]


def test_reply_for_another_orgs_lead_is_orphaned(client, db, two_orgs):
    r = client.post(URL, json=_body(two_orgs["org_a"], two_orgs["lead_b"]), headers={"X-API-KEY": config.API_SECRET})
    assert r.json()["status"] == "orphaned"
    assert db.leads.find_one({"id": two_orgs["lead_b"]})["status"] == "New"


def test_a_second_bounce_at_a_domain_blocks_it(client, db, two_orgs):
    for n in (1, 2):
        db.leads.insert_one({"id": f"l{n}", "org_id": two_orgs["org_b"], "campaign_id": "cB", "email": f"p{n}@gone.example.com"})
        assert db.blacklisted_domains.count_documents({}) == 0
        client.post(URL, json=_body(two_orgs["org_b"], f"l{n}", kind="bounce") | {"gmail_message_id": f"b{n}"},
                    headers={"X-API-KEY": config.API_SECRET})
    assert db.blacklisted_domains.find_one({})["domain"] == "gone.example.com"
