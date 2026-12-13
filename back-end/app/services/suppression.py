# app/services/suppression.py
# Do-not-contact, org-wide. An unsubscribe (link or reply), a spam complaint or
# a manual block marks every lead with that address in the org, stops their
# sequences, cancels unsent messages, and keeps the address on a list so a
# later import or enrollment can't contact it again.
import re
from datetime import datetime

from app.db import get_database
from app.services.events import record_event

PENDING = ["draft", "approved"]


def _email_q(email: str) -> dict:
    return {"$regex": f"^{re.escape(email.strip())}$", "$options": "i"}


def is_suppressed(org_id: str, email: str | None) -> bool:
    if not email:
        return False
    return get_database()["suppressions"].find_one({"org_id": org_id, "email": email.strip().lower()}) is not None


def suppress(org_id: str, email: str | None, reason: str, *, lead_id: str | None = None,
             campaign_id: str | None = None) -> int:
    """Returns how many leads were marked. Safe to call twice."""
    db = get_database()
    now = datetime.utcnow()
    lead_ids = [lead_id] if lead_id else []
    if email:
        email_l = email.strip().lower()
        db["suppressions"].update_one({"org_id": org_id, "email": email_l},
                                      {"$setOnInsert": {"org_id": org_id, "email": email_l, "reason": reason,
                                                        "created_at": now}}, upsert=True)
        lead_ids += [d.get("id") for d in db["leads"].find({"org_id": org_id, "email": _email_q(email)}, {"id": 1})
                     if d.get("id")]
    lead_ids = sorted(set(lead_ids))
    if not lead_ids:
        return 0
    db["leads"].update_many({"org_id": org_id, "id": {"$in": lead_ids}},
                            {"$set": {"do_not_contact": True, "sequence_active": False,
                                      "sequence_reason_stopped": reason, "updated_at": now}})
    db["outbound_messages"].update_many(
        {"org_id": org_id, "lead_id": {"$in": lead_ids}, "status": {"$in": PENDING}},
        {"$set": {"status": "cancelled", "last_error": reason, "updated_at": now}})
    if reason == "unsubscribed":
        for lid in lead_ids:
            record_event(org_id, "unsubscribed", lead_id=lid, campaign_id=campaign_id,
                         dedupe_key=f"unsub:{lid}")
    return len(lead_ids)


def stop_sequence(org_id: str, lead_id: str, reason: str) -> None:
    """A reply stops the follow-ups for that lead (not org-wide, not do-not-contact)."""
    now = datetime.utcnow()
    db = get_database()
    db["outbound_messages"].update_many(
        {"org_id": org_id, "lead_id": lead_id, "status": {"$in": PENDING}, "kind": {"$ne": "reply"}},
        {"$set": {"status": "cancelled", "last_error": reason, "updated_at": now}})
