# app/services/org_limits.py
# Per-organization brakes, on top of the per-mailbox and per-user limits:
#   - daily caps on cold emails, discovery runs and AI jobs
#   - a pause switch for cold email, pressed by an admin or automatically when
#     bounces or spam complaints get too high
# The Java outreach engine reads the same documents (OrgGate.java): `org_usage`
# counters keyed org|kind|day, and `sending_paused` / `delete_after` on the org.
import logging
from datetime import datetime, timedelta

from bson import ObjectId
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core import config
from app.db import get_database

log = logging.getLogger("nexus")

LABELS = {"sends": "cold emails", "discoveries": "lead searches", "ai": "AI jobs"}

# Auto-pause looks at the last 7 days (or since the last resume, if later).
# Minimum counts keep one unlucky address from stopping a small sender.
WINDOW = timedelta(days=7)
MIN_BOUNCES, MAX_BOUNCE_RATE = 5, 0.08
MIN_COMPLAINTS, MAX_COMPLAINT_RATE = 2, 0.003


def _org_q(org_id: str) -> dict:
    return {"_id": ObjectId(org_id)} if ObjectId.is_valid(org_id or "") else {"_id": org_id}


def get_org(org_id: str) -> dict:
    return get_database()["organizations"].find_one(_org_q(org_id)) or {}


def cap(org: dict, kind: str) -> int:
    own = (org.get("limits") or {}).get(kind)
    return int(own) if own is not None else config.ORG_LIMITS[kind]


# ---- daily caps ----------------------------------------------------------------

def _key(org_id: str, kind: str) -> str:
    return f"{org_id}|{kind}|{datetime.utcnow():%Y-%m-%d}"


def used(org_id: str, kind: str) -> int:
    return int((get_database()["org_usage"].find_one({"_id": _key(org_id, kind)}) or {}).get("count", 0))


def take(org_id: str, kind: str, n: int = 1) -> None:
    """Use n of today's allowance, or raise 429. One conditional update, so
    parallel requests can't go past the cap."""
    limit = cap(get_org(org_id), kind)
    refused = HTTPException(429, f"Your organization reached today's limit of {limit} {LABELS[kind]}. "
                                 "It resets at midnight UTC.")
    if n > limit:
        raise refused
    col, now = get_database()["org_usage"], datetime.utcnow()
    query = {"_id": _key(org_id, kind), "count": {"$lte": limit - n}}
    if col.update_one(query, {"$inc": {"count": n}}).matched_count:
        return
    try:
        col.insert_one({"_id": _key(org_id, kind), "org_id": org_id, "kind": kind, "day": f"{now:%Y-%m-%d}",
                        "count": n, "created_at": now})
    except DuplicateKeyError:
        # over the cap, or another request created today's row a moment ago
        if not col.update_one(query, {"$inc": {"count": n}}).matched_count:
            raise refused


def give_back(org_id: str, kind: str, n: int = 1) -> None:
    """The work the allowance was taken for didn't happen."""
    get_database()["org_usage"].update_one({"_id": _key(org_id, kind), "count": {"$gte": n}}, {"$inc": {"count": -n}})


# ---- pause -----------------------------------------------------------------------

def closing_problem(org_id: str) -> str | None:
    if get_org(org_id).get("delete_after"):
        return "This organization is scheduled for deletion. An owner can cancel that on the Organization page."
    return None


def refuse_if_closing(org_id: str) -> None:
    problem = closing_problem(org_id)
    if problem:
        raise HTTPException(409, problem)


def sending_problem(org_id: str) -> str | None:
    """Why this org can't send cold email right now, or None."""
    org = get_org(org_id)
    if org.get("delete_after"):
        return "This organization is scheduled for deletion, so it can't send cold email."
    if org.get("sending_paused"):
        return (f"Cold email is paused: {org['sending_paused'].get('reason') or 'paused by an admin'} "
                "An owner or admin can resume it on the Organization page.")
    return None


def _record(org_id: str, action: str, reason: str, by: str) -> None:
    get_database()["audit_logs"].insert_one({"org_id": org_id, "user_id": by, "action": action,
                                             "resource": "organization", "metadata": {"reason": reason},
                                             "timestamp": datetime.utcnow()})


def pause_sending(org_id: str, reason: str, by: str) -> bool:
    """False if it was already paused."""
    db, now = get_database(), datetime.utcnow()
    changed = db["organizations"].find_one_and_update(
        {**_org_q(org_id), "sending_paused": None},
        {"$set": {"sending_paused": {"at": now, "reason": reason, "by": by}}}, return_document=ReturnDocument.AFTER)
    if not changed:
        return False
    _record(org_id, "sending_paused", reason, by)
    if by == "auto":
        db["alerts"].insert_one({"org_id": org_id, "type": "sending_paused", "reason": reason, "severity": "critical",
                                 "timestamp": now, "created_at": now})
        log.warning("[limits] cold email paused for org %s: %s", org_id, reason)
    return True


def resume_sending(org_id: str, by: str) -> None:
    get_database()["organizations"].update_one(
        _org_q(org_id), {"$unset": {"sending_paused": ""}, "$set": {"sending_resumed_at": datetime.utcnow()}})
    _record(org_id, "sending_resumed", "", by)


def check_reputation(org_id: str) -> None:
    """Called after every bounce and spam complaint. Pauses the whole org's cold
    email when either rate is high: mailbox providers judge the domain, not the campaign."""
    if not org_id:
        return
    since = datetime.utcnow() - WINDOW
    resumed = get_org(org_id).get("sending_resumed_at")
    if resumed and resumed > since:
        since = resumed
    events = get_database()["events"]

    def count(type_: str) -> int:
        return events.count_documents({"org_id": org_id, "type": type_, "at": {"$gte": since}})

    bounced, spam = count("bounced"), count("spam")
    if bounced < MIN_BOUNCES and spam < MIN_COMPLAINTS:
        return
    sent = max(count("sent"), 1)
    if bounced >= MIN_BOUNCES and bounced / sent > MAX_BOUNCE_RATE:
        pause_sending(org_id, f"{bounced} of {sent} emails bounced. Check your addresses before sending more.", "auto")
    elif spam >= MIN_COMPLAINTS and spam / sent > MAX_COMPLAINT_RATE:
        pause_sending(org_id, f"{spam} of {sent} emails were reported as spam. "
                              "Review who you contact and what you send.", "auto")
