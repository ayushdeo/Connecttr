# app/services/reply_handling.py
# What happens after a prospect replies (Phase 4):
#   every reply      -> stop the lead's follow-ups, record a `replied` event
#   unsubscribe      -> do-not-contact org-wide
#   later            -> follow_up_at on the lead (shown on the pipeline board)
#   referral         -> the referred person becomes a new lead
#   everything else  -> an AI draft of our answer, with the booking link for
#                       meeting / positive / question replies, waiting for approval
import logging
import time
import uuid
from datetime import datetime, timedelta

from app.core.tenancy import find_campaign
from app.db import get_database
from app.services import outreach_settings as ost
from app.services.events import record_event
from app.services.suppression import is_suppressed, stop_sequence, suppress

log = logging.getLogger("nexus")

NO_DRAFT = {"unsubscribe", "error"}


def on_inbound(lead: dict, msg: dict) -> None:
    """Fast part, run inside the webhook: state changes that must not wait for an LLM."""
    org_id, lead_id = lead.get("org_id"), lead.get("id")
    category = (msg.get("classification") or {}).get("category")
    stop_sequence(org_id, lead_id, "replied")
    record_event(org_id, "replied", lead_id=lead_id, campaign_id=msg.get("campaign_id"),
                 variant=lead.get("sent_variant"), step=lead.get("sequence_step"),
                 dedupe_key=f"reply:{msg.get('provider_msg_id') or msg.get('id')}", category=category)
    updates = {"reply_category": category, "last_reply_at": time.time()}
    get_database()["leads"].update_one({"_id": lead["_id"]}, {"$set": updates})
    if category == "unsubscribe":
        suppress(org_id, lead.get("email"), "unsubscribed", lead_id=lead_id, campaign_id=msg.get("campaign_id"))


def draft_reply(message_id: str, org_id: str) -> dict | None:
    """Slow part: write the AI answer and store it on the inbound message.
    Also applies the `later` and `referral` follow-ups the draft extracted."""
    from app.services.sequence_writer import write_reply

    db = get_database()
    msg = db["emails"].find_one({"id": message_id, "org_id": org_id, "direction": "inbound"})
    if not msg:
        return None
    category = (msg.get("classification") or {}).get("category") or "question"
    if category in NO_DRAFT:
        return None
    lead = db["leads"].find_one({"org_id": org_id, "id": msg.get("lead_id")})
    if not lead:
        return None
    camp = find_campaign(msg.get("campaign_id") or "", org_id) or {}
    last_out = db["emails"].find_one({"lead_id": lead["id"], "direction": "outbound"}, sort=[("created_at", -1)])
    settings = ost.get_settings(org_id)
    subject = (last_out or {}).get("subject") or msg.get("subject") or ""
    try:
        draft = write_reply(dict(camp.get("brief") or {}), lead, category=category, their_reply=msg.get("text", ""),
                            our_last=(last_out or {}).get("text", ""), subject=subject.removeprefix("Re: "),
                            booking_url=settings.get("booking_url", ""), signature=settings.get("signature", ""))
    except Exception as e:
        log.error("[reply_handling] draft failed for %s: %s", message_id, e)
        db["emails"].update_one({"_id": msg["_id"]}, {"$set": {"reply_draft_error": "The AI service didn't answer. Try again in a minute."}})
        return None
    draft["created_at"] = time.time()
    db["emails"].update_one({"_id": msg["_id"]}, {"$set": {"reply_draft": draft}, "$unset": {"reply_draft_error": ""}})

    if category == "later":
        when = draft.get("follow_up_date") or (datetime.utcnow() + timedelta(days=30)).date().isoformat()
        db["leads"].update_one({"_id": lead["_id"]}, {"$set": {"follow_up_at": when}})
    if category == "referral" and draft.get("referral_email"):
        add_referral(lead, draft["referral_name"], draft["referral_email"])
    return draft


def add_referral(lead: dict, name: str, email: str) -> str | None:
    """The person a prospect pointed us to becomes a new lead in the same campaign."""
    org_id = lead["org_id"]
    db = get_database()
    if is_suppressed(org_id, email) or db["leads"].find_one({"org_id": org_id, "email": email}):
        return None
    new_id = uuid.uuid4().hex
    db["leads"].insert_one({
        "id": new_id, "org_id": org_id, "campaign_id": lead.get("campaign_id"),
        "name": name or email.split("@")[0], "email": email, "company": lead.get("company"),
        "status": "New", "source": "referral", "referred_by": lead.get("id"),
        "evidence": f"Referred by {lead.get('name') or 'a prospect'} at {lead.get('company') or 'their company'}",
        "score": lead.get("score", 0), "created_at": time.time(),
    })
    return new_id
