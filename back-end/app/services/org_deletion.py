# app/services/org_deletion.py
# Closing an organization: an owner schedules it, sending stops at once, and after
# a grace period (ORG_DELETION_GRACE_DAYS) the maintenance job deletes everything.
# Until then an owner can cancel.
import logging
import re
from datetime import datetime, timedelta

from bson import ObjectId
from pymongo import ReturnDocument

from app.core import config
from app.db import get_database

log = logging.getLogger("nexus")

# Every collection whose rows carry org_id. A new collection with org data must be
# added here; tests/test_org_lifecycle.py fails if the code uses one that isn't listed.
ORG_COLLECTIONS = [
    "alerts", "audit_logs", "blacklisted_domains", "bounce_stats", "campaign_audit_logs", "campaigns", "emails",
    "events", "jobs", "lead_candidates", "leads", "learning_updates", "mailbox_usage", "mailboxes", "meetings",
    "model_registry", "org_invites", "org_send_profiles", "org_usage", "outbound_messages", "outreach_settings",
    "performance_metrics", "signal_weights", "suppressions", "template_performance", "usage_stats",
]
# Not per org: handled separately, or holding no customer data
OTHER_COLLECTIONS = ["contact_requests", "error_reports", "organizations", "service_status", "sessions", "users"]


def schedule(org_id: str, user_id: str) -> datetime:
    db, now = get_database(), datetime.utcnow()
    when = now + timedelta(days=config.ORG_DELETION_GRACE_DAYS)
    org = db["organizations"].find_one_and_update(
        {"_id": ObjectId(org_id), "delete_after": None},
        {"$set": {"delete_after": when, "deletion_requested_at": now, "deletion_requested_by": user_id}},
        return_document=ReturnDocument.AFTER)
    if not org:  # already scheduled: keep the first date
        return db["organizations"].find_one({"_id": ObjectId(org_id)})["delete_after"]
    db["audit_logs"].insert_one({"org_id": org_id, "user_id": user_id, "action": "org_deletion_scheduled",
                                 "resource": "organization", "metadata": {"delete_after": when}, "timestamp": now})
    return when


def cancel(org_id: str, user_id: str) -> bool:
    """False if nothing was scheduled or the deletion has already started."""
    db = get_database()
    res = db["organizations"].update_one(
        {"_id": ObjectId(org_id), "delete_after": {"$ne": None}, "deletion_started_at": None},
        {"$unset": {"delete_after": "", "deletion_requested_at": "", "deletion_requested_by": ""}})
    if res.modified_count:
        db["audit_logs"].insert_one({"org_id": org_id, "user_id": user_id, "action": "org_deletion_cancelled",
                                     "resource": "organization", "metadata": {}, "timestamp": datetime.utcnow()})
    return bool(res.modified_count)


def _revoke_mailboxes(org_id: str) -> None:
    from app.services import gmail, mailbox_crypto
    for m in get_database()["mailboxes"].find({"org_id": org_id}):
        try:
            gmail.revoke(mailbox_crypto.decrypt(m["refresh_token_enc"]))
        except Exception:  # unreadable token: deleting our copy is all that's left to do
            log.warning("[deletion] could not revoke a mailbox token at Google")
        gmail._access_cache.pop(m.get("id"), None)


def purge(org_id: str) -> dict:
    """Delete the organization, its members and everything it stored. Can be run
    again after a crash: the organization row goes last, so it is found again."""
    db = get_database()
    _revoke_mailboxes(org_id)
    counts = {name: db[name].delete_many({"org_id": org_id}).deleted_count for name in ORG_COLLECTIONS}
    # rows written before org_id was stored on them carry it in the key
    db["bounce_stats"].delete_many({"_id": {"$regex": f"^bounce_[a-z]+:{re.escape(org_id)}:"}})
    user_ids = [str(u["_id"]) for u in db["users"].find({"org_id": org_id}, {"_id": 1})]
    db["sessions"].delete_many({"user_id": {"$in": user_ids}})
    counts["users"] = db["users"].delete_many({"org_id": org_id}).deleted_count
    db["organizations"].delete_one({"_id": ObjectId(org_id)})
    # proof that it was done, with no personal data; expires with the audit log
    db["audit_logs"].insert_one({"org_id": org_id, "user_id": None, "action": "org_deleted",
                                 "resource": "organization", "metadata": counts, "timestamp": datetime.utcnow()})
    log.info("[deletion] organization %s deleted: %s", org_id, counts)
    return counts


def purge_due(now: datetime | None = None) -> int:
    """Delete every organization whose grace period is over."""
    db, now, done = get_database(), now or datetime.utcnow(), 0
    for row in list(db["organizations"].find({"delete_after": {"$lte": now}}, {"_id": 1})):
        # from this update on, cancel() no longer works
        org = db["organizations"].find_one_and_update({"_id": row["_id"], "delete_after": {"$lte": now}},
                                                      {"$set": {"deletion_started_at": now}})
        if org:
            purge(str(row["_id"]))
            done += 1
    return done
