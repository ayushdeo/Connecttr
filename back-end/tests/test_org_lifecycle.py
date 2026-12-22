"""Separate keys, source notice, per-org limits and auto-pause, org deletion,
retention, error alerts and service health."""
import logging
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from bson import ObjectId
from fastapi import HTTPException
from joserfc import jwt
from joserfc.jwk import OctKey

from app.core import config, security
from app.core.limiter import limiter
from app.services import error_alerts, gmail, maintenance, org_deletion, org_limits
from app.services import outreach_settings as ost

NOW = datetime.utcnow()


@pytest.fixture(autouse=True)
def _fresh_limits():
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture()
def org(db, two_orgs):
    a = two_orgs["org_a"]
    db.campaigns.insert_one({"id": "cA", "org_id": a, "name": "A", "brief": {"services": ["photos"]}})
    db.leads.insert_one({"id": "raj", "org_id": a, "campaign_id": "cA", "name": "Raj", "email": "raj@acme.example.com",
                         "status": "New", "created_at": time.time()})
    db.outreach_settings.insert_one({"org_id": a, "postal_address": "1 Main St", "outreach_ack_at": NOW,
                                     "senders": [{"name": "Me", "email": "me@studio.example.com"}]})
    return {**two_orgs, "a": a, "b": two_orgs["org_b"]}


@pytest.fixture()
def postmark(monkeypatch):
    sent = []
    monkeypatch.setattr("app.api.email_hub.send_postmark_email", lambda **k: sent.append(k) or {"MessageID": str(len(sent))})
    return sent


def _send(client, org, **extra):
    return client.post("/emailhub/send", headers=org["auth_a"], json={
        "lead_id": "raj", "campaign_id": "cA", "from_email": "me@studio.example.com", "choice": "A",
        "draft": {"subject": "Launch photos", "body": "Hi Raj"}, **extra})


# ---- keys --------------------------------------------------------------------------

def test_every_purpose_has_its_own_key():
    keys = [config.SECRET_KEY, config.JWT_KEY, config.UNSUBSCRIBE_KEY, config.OAUTH_SESSION_KEY, config.MAILBOX_STATE_KEY]
    assert len(set(keys)) == len(keys)


def test_token_signed_with_another_key_is_refused(client, db, org):
    user_id = str(db.users.find_one({"email": "a@example.com"})["_id"])
    for key in (config.SECRET_KEY, config.UNSUBSCRIBE_KEY):
        forged = jwt.encode({"alg": "HS256"}, {"sub": user_id, "sid": str(ObjectId()), "exp": int(time.time()) + 3600},
                            OctKey.import_key(key))
        assert client.get("/orgs/status", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    good = security.read_access_token(security.create_access_token(user_id, str(ObjectId())))
    assert good["exp"] - time.time() <= config.ACCESS_COOKIE_MAX_AGE + 5


def test_unsubscribe_links_survive_a_key_change(monkeypatch):
    link = ost.unsubscribe_token("o", "l")
    old = config.UNSUBSCRIBE_KEY
    monkeypatch.setattr(config, "UNSUBSCRIBE_KEY", "n" * 40)
    assert ost.parse_unsubscribe_token(link) is None
    monkeypatch.setattr(config, "UNSUBSCRIBE_KEYS_OLD", [old])
    assert ost.parse_unsubscribe_token(link) == ("o", "l")


def test_expired_refresh_session_is_refused(client, db, org):
    import hashlib
    user_id = str(db.users.find_one({"email": "a@example.com"})["_id"])
    db.sessions.insert_one({"user_id": user_id, "refresh_token_hash": hashlib.sha256(b"tok").hexdigest(),
                            "expires_at": NOW - timedelta(days=1)})
    client.cookies.set("refresh_token", "tok")
    assert client.post("/auth/refresh").status_code == 401
    db.sessions.insert_one({"user_id": user_id, "refresh_token_hash": hashlib.sha256(b"tok").hexdigest(),
                            "expires_at": NOW + timedelta(days=1)})
    client.cookies.set("refresh_token", "tok")
    assert client.post("/auth/refresh").status_code == 200


# ---- where the address came from ------------------------------------------------------

@pytest.mark.parametrize("lead,expected", [
    ({"email_source": "public_page", "email_source_url": "https://www.acme.com/team?x=1"}, "found your work address on acme.com"),
    ({"email_source": "hunter"}, "Hunter.io"),
    ({"email_source": "pattern", "source_url": "https://news.example.com/a"}, "worked out your address from your company's website name after finding you on news.example.com"),
    ({"email_candidates": ["a@b.co"], "email_verified": False}, "worked out your address"),
    ({"email_source": "manual", "email_candidates": ["a@b.co"], "email_verified": False}, "Want to know where"),
    ({}, "Want to know where we got your address"),
])
def test_source_notice_says_only_what_is_known(lead, expected):
    assert expected in ost.source_notice(lead)


def test_footer_carries_notice_unless_turned_off(client, db, org, postmark):
    db.leads.update_one({"id": "raj"}, {"$set": {"email_source": "public_page", "email_source_url": "https://acme.example.com/team"}})
    assert _send(client, org).status_code == 200
    assert "found your work address on acme.example.com" in postmark[-1]["text_body"]
    # an address typed over the lead's own did not come from that page
    assert _send(client, org, to_email="other@acme.example.com").status_code == 200
    assert "found your work address" not in postmark[-1]["text_body"]
    r = client.put("/outreach/settings", headers=org["auth_a"], json={"source_notice": False})
    assert r.json()["source_notice"] is False
    _send(client, org)
    assert "address" not in postmark[-1]["text_body"].split("--")[1] and "Unsubscribe" in postmark[-1]["text_body"]
    assert client.put("/outreach/settings", headers=org["auth_a"], json={"privacy_url": "http://x.example"}).status_code == 422


# ---- limits ---------------------------------------------------------------------------

def test_daily_cap_counts_and_refuses(db, org):
    db.organizations.update_one({"_id": ObjectId(org["a"])}, {"$set": {"limits": {"ai": 3}}})
    org_limits.take(org["a"], "ai", 2)
    org_limits.take(org["a"], "ai")
    with pytest.raises(HTTPException) as e:
        org_limits.take(org["a"], "ai")
    assert e.value.status_code == 429 and org_limits.used(org["a"], "ai") == 3
    org_limits.take(org["b"], "ai")  # another org has its own allowance
    org_limits.give_back(org["a"], "ai")
    org_limits.take(org["a"], "ai")


def test_cold_sends_stop_at_the_org_cap_but_replies_dont(client, db, org, postmark):
    db.organizations.update_one({"_id": ObjectId(org["a"])}, {"$set": {"limits": {"sends": 1}}})
    assert _send(client, org).status_code == 200
    r = _send(client, org)
    assert r.status_code == 429 and "today's limit of 1 cold emails" in r.json()["detail"]
    db.leads.update_one({"id": "raj"}, {"$set": {"last_reply_at": time.time()}})
    assert _send(client, org).status_code == 200


def test_failed_send_gives_the_slot_back(client, org, monkeypatch):
    def boom(**_):
        raise RuntimeError("postmark down")
    monkeypatch.setattr("app.api.email_hub.send_postmark_email", boom)
    assert _send(client, org).status_code == 500
    assert org_limits.used(org["a"], "sends") == 0


def test_discovery_cap(client, db, org, monkeypatch):
    monkeypatch.setattr("app.api.campaigns.discovery_jobs.start_discovery", lambda *a, **k: {"id": "j"})
    db.organizations.update_one({"_id": ObjectId(org["a"])}, {"$set": {"limits": {"discoveries": 1}}})
    assert client.post("/campaigns/cA/discover", headers=org["auth_a"]).status_code == 202
    assert client.post("/campaigns/cA/discover", headers=org["auth_a"]).status_code == 429


# ---- pause ----------------------------------------------------------------------------

def _events(db, org_id, type_, n, at=None):
    db.events.insert_many([{"org_id": org_id, "type": type_, "at": at or datetime.utcnow()} for _ in range(n)])


def test_high_bounce_rate_pauses_cold_email_until_resumed(client, db, org, postmark):
    _events(db, org["a"], "sent", 40)
    _events(db, org["a"], "bounced", 4)
    org_limits.check_reputation(org["a"])
    assert org_limits.sending_problem(org["a"]) is None  # 10%, but only 4 bounces
    # the fifth arrives through the engine's webhook
    client.post("/emailhub/webhooks/gmail/inbound", headers={"X-API-KEY": config.API_SECRET}, json={
        "org_id": org["a"], "lead_id": "raj", "kind": "bounce", "gmail_message_id": "b5"})
    s = client.get("/orgs/status", headers=org["auth_a"]).json()
    assert s["sending_paused"]["automatic"] and "5 of 40" in s["sending_paused"]["reason"]
    assert db.alerts.count_documents({"org_id": org["a"], "type": "sending_paused"}) == 1
    db.leads.update_one({"id": "raj"}, {"$set": {"sequence_active": True}})
    r = _send(client, org)
    assert r.status_code == 400 and "paused" in r.json()["detail"]
    assert org_limits.sending_problem(org["b"]) is None

    assert client.post("/orgs/sending/resume", headers=org["auth_a"]).json()["sending_paused"] is None
    org_limits.check_reputation(org["a"])  # the old bounces don't pause it again
    assert org_limits.sending_problem(org["a"]) is None


def test_complaints_pause_and_low_rates_dont(db, org):
    _events(db, org["a"], "sent", 1000)
    _events(db, org["a"], "bounced", 20)
    _events(db, org["a"], "spam", 2)
    org_limits.check_reputation(org["a"])
    assert org_limits.sending_problem(org["a"]) is None  # 2% bounces, 0.2% complaints
    _events(db, org["a"], "spam", 2)
    org_limits.check_reputation(org["a"])
    assert "reported as spam" in org_limits.sending_problem(org["a"])


def test_members_cannot_pause_or_resume(client, db, org):
    db.users.update_one({"email": "a@example.com"}, {"$set": {"role": "member"}})
    assert client.post("/orgs/sending/pause", headers=org["auth_a"], json={}).status_code == 403
    assert client.post("/orgs/sending/resume", headers=org["auth_a"]).status_code == 403


# ---- deleting an organization --------------------------------------------------------------

def test_every_org_collection_is_covered_by_deletion():
    """Fails when code starts using a collection that org deletion doesn't know about."""
    names = set()
    for path in (Path(__file__).parents[1] / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        names |= set(re.findall(r"(?:get_database\(\)|\bdb|database)\[[\"'](\w+)[\"']\]", text))
    assert names - set(org_deletion.ORG_COLLECTIONS) - set(org_deletion.OTHER_COLLECTIONS) == set()


def test_owner_deletes_org_after_grace_period(client, db, org, monkeypatch):
    revoked = []
    monkeypatch.setattr(gmail, "revoke", revoked.append)
    monkeypatch.setattr("app.services.mailbox_crypto.decrypt", lambda t: f"plain-{t}")
    for name in org_deletion.ORG_COLLECTIONS:
        if name not in ("mailboxes", "leads", "campaigns", "outreach_settings"):
            db[name].insert_many([{"org_id": org["a"], "x": 1}, {"org_id": org["b"], "x": 1}])
    db.mailboxes.insert_one({"id": "m", "org_id": org["a"], "email": "me@x.example", "refresh_token_enc": "enc"})
    uid = str(db.users.find_one({"email": "a@example.com"})["_id"])
    db.sessions.insert_many([{"user_id": uid}, {"user_id": "someone-else"}])
    db.sessions.delete_many({"user_id": str(db.users.find_one({"email": "b@example.com"})["_id"])})

    assert client.post("/orgs/deletion", headers=org["auth_a"], json={"confirm_name": "wrong"}).status_code == 400
    r = client.post("/orgs/deletion", headers=org["auth_a"], json={"confirm_name": "A"})
    assert r.status_code == 200 and r.json()["delete_after"]
    assert "scheduled for deletion" in _send(client, org).json()["detail"]  # stops at once
    assert client.post("/campaigns/cA/discover", headers=org["auth_a"]).status_code == 409
    assert org_deletion.purge_due() == 0 and db.leads.count_documents({"org_id": org["a"]}) == 1

    assert org_deletion.purge_due(datetime.utcnow() + timedelta(days=config.ORG_DELETION_GRACE_DAYS, minutes=1)) == 1
    left = {n: db[n].count_documents({"org_id": org["a"]}) for n in org_deletion.ORG_COLLECTIONS}
    assert left.pop("audit_logs") == 1 and not any(left.values())  # one row records that it was deleted
    assert db.organizations.count_documents({}) == 1 and db.users.count_documents({}) == 1
    assert [s["user_id"] for s in db.sessions.find()] == ["someone-else"]
    assert revoked == ["plain-enc"]
    assert db.leads.count_documents({"org_id": org["b"]}) == 1 and db.emails.count_documents({"org_id": org["b"]}) == 1
    assert client.get("/orgs/status", headers=org["auth_a"]).status_code == 401


def test_deletion_can_be_cancelled_and_is_owner_only(client, db, org):
    client.post("/orgs/deletion", headers=org["auth_a"], json={"confirm_name": "A"})
    assert client.delete("/orgs/deletion", headers=org["auth_a"]).json()["delete_after"] is None
    assert client.delete("/orgs/deletion", headers=org["auth_a"]).status_code == 409
    assert org_deletion.purge_due(datetime.utcnow() + timedelta(days=60)) == 0
    db.users.update_one({"email": "a@example.com"}, {"$set": {"role": "admin"}})
    assert client.post("/orgs/deletion", headers=org["auth_a"], json={"confirm_name": "A"}).status_code == 403


# ---- retention -------------------------------------------------------------------------------

def test_inactive_prospects_expire_and_active_ones_stay(client, db, org):
    old, a = time.time() - 400 * 86400, org["a"]
    base = {"org_id": a, "campaign_id": "cA", "created_at": old}
    db.leads.insert_many([
        {**base, "id": "stale", "status": "Sent", "updated_at": datetime.utcfromtimestamp(old)},
        {**base, "id": "recent-email", "status": "Sent"}, {**base, "id": "won", "status": "Won"},
        {**base, "id": "meeting", "status": "Meeting booked"},
        {"org_id": a, "id": "no-date", "_id": "legacy", "status": "New"},
    ])
    db.emails.insert_many([{"org_id": a, "lead_id": "stale", "created_at": old},
                           {"org_id": a, "lead_id": "recent-email", "created_at": time.time() - 86400}])
    db.meetings.insert_one({"org_id": a, "lead_id": "meeting", "start_time": NOW + timedelta(days=3)})
    db.suppressions.insert_one({"org_id": a, "email": "stale@x.example"})
    link = ost.unsubscribe_token(a, "stale")

    assert maintenance.expire_prospects(datetime.utcnow()) == 1
    assert {d["id"] for d in db.leads.find({"org_id": a})} == {"raj", "recent-email", "won", "meeting", "no-date"}
    assert db.emails.count_documents({"lead_id": "stale"}) == 0 and db.suppressions.count_documents({}) == 1
    assert "already been deleted" in client.get(f"/u/{link}").text
    assert "already been deleted" in client.post(f"/u/{link}").text


def test_org_sets_its_own_retention(client, db, org):
    db.leads.update_one({"id": "raj"}, {"$set": {"created_at": time.time() - 100 * 86400}})
    assert maintenance.expire_prospects(datetime.utcnow()) == 0
    assert client.put("/orgs/retention", headers=org["auth_a"], json={"prospect_days": 5}).status_code == 422
    assert client.put("/orgs/retention", headers=org["auth_a"], json={"prospect_days": 90}).json()["prospect_retention_days"] == 90
    assert maintenance.expire_prospects(datetime.utcnow()) == 1


def test_old_records_expire_by_age(db):
    ago = lambda d: NOW - timedelta(days=d)  # noqa: E731
    db.events.insert_many([{"at": ago(800)}, {"at": ago(10)}])
    db.audit_logs.insert_many([{"timestamp": ago(400)}, {"timestamp": ago(10)}])
    db.lead_candidates.insert_many([{"created_at": time.time() - 100 * 86400}, {"created_at": time.time()}])
    db.sessions.insert_many([{"expires_at": ago(1)}, {"expires_at": NOW + timedelta(days=1)}])
    db.usage_stats.insert_many([{"date": "2020-01-01"}, {"date": f"{NOW:%Y-%m-%d}"}])
    out = maintenance.run_daily()
    assert {k: out[k] for k in ("events", "audit_logs", "candidates", "sessions", "usage_stats")} == dict.fromkeys(
        ("events", "audit_logs", "candidates", "sessions", "usage_stats"), 1)


def test_daily_run_is_claimed_once(db):
    assert maintenance._claim_daily(NOW) and not maintenance._claim_daily(NOW + timedelta(minutes=5))
    assert maintenance._claim_daily(NOW + timedelta(hours=25))


# ---- monitoring --------------------------------------------------------------------------------

@pytest.fixture()
def alerts(monkeypatch):
    out = []
    monkeypatch.setattr(error_alerts, "_notify", lambda *a: out.append(a))
    return out


def test_unhandled_error_is_reported_without_personal_data(client, db, org, alerts, monkeypatch):
    def boom(*_):
        raise ValueError("bad row for raj@acme.example.com")
    monkeypatch.setattr("app.api.org_lifecycle.org_limits.get_org", boom)
    assert client.get("/orgs/status", headers=org["auth_a"]).status_code == 500
    error_alerts._queue.join()
    row = db.error_reports.find_one({"kind": "ValueError"})
    assert row["count"] == 1 and "raj" not in str(row)
    assert len([a for a in alerts if a[0] == "ValueError"]) == 1


def test_scrub():
    out = error_alerts.scrub("for maya@x.example at https://a.b/c?t=1 with Bearer abc123 and " + "k" * 40)
    assert "maya" not in out and "a.b" not in out and "abc123" not in out and "kkk" not in out


def test_alerts_repeat_at_most_hourly(db, alerts):
    args = ("Error", "m", "file:fn")
    assert error_alerts.store_and_alert(*args, NOW)
    assert not error_alerts.store_and_alert(*args, NOW + timedelta(minutes=30))
    assert error_alerts.store_and_alert(*args, NOW + timedelta(minutes=61))
    assert db.error_reports.find_one()["count"] == 3 and len(alerts) == 2


def test_error_log_lines_become_reports_and_warnings_dont(db, alerts):
    logging.getLogger("nexus").warning("just a warning")
    logging.getLogger("nexus").error("job for %s failed", "raj@acme.example.com")
    error_alerts._queue.join()
    assert [r["message"] for r in db.error_reports.find()] == ["job for %s failed"]


def test_health_notices_dead_engine_and_failed_backup(db):
    assert maintenance.health_problems(NOW) == []  # nothing has ever reported
    db.service_status.insert_many([{"_id": "engine", "at": NOW}, {"_id": "backup", "at": NOW}])
    assert maintenance.health_problems(NOW) == []
    assert len(maintenance.health_problems(NOW + timedelta(hours=31))) == 2
    db.service_status.update_one({"_id": "backup"}, {"$set": {"error": "upload failed"}})
    assert "upload failed" in maintenance.health_problems(NOW)[0]
