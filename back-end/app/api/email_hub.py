from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Body
from pydantic import BaseModel, EmailStr, Field
import time, uuid
from typing import Annotated, List, Optional, Dict, Any

from app.services.email_writer import generate_email_templates
from app.services.postmark_client import send_postmark_email
from app.services.reply_classifier import classify_reply
from app.services.email_service import check_send_limits, upsert_leads_to_hub, is_domain_blacklisted, process_bounce
from app.db import get_leads_collection, get_emails_collection

router = APIRouter(prefix="/emailhub", tags=["emailhub"])

import logging
log = logging.getLogger("uvicorn")

from fastapi import Depends
from app.core.deps import get_current_user_with_org
from app.core.tenancy import find_lead, get_lead_or_404, find_campaign, doc_filter, public_id, to_jsonable
from app.core.webhooks import verify_postmark_basic_auth
from app.api.pipeline import verify_api_key
from app.models.user_model import UserInDB
from app.services import gmail, org_limits
from app.services import outreach_settings as ost
from app.services.events import record_event
from app.services.reply_handling import draft_reply, on_inbound
from app.services.suppression import is_suppressed, stop_sequence, suppress

# ---- models
class Lead(BaseModel):
    id: str = Field(max_length=64)
    campaign_id: str = Field(max_length=64)
    name: str = Field(max_length=200)
    company: str | None = Field(default=None, max_length=200)
    role: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    score: int = 0
    status: str = Field(default="New", max_length=40)

class TemplateReq(BaseModel):
    lead_id: str
    campaign_id: str
    company_brief: str = Field(default="", max_length=10_000)
    signal: str = Field(default="", max_length=2_000)

class SendReq(BaseModel):
    lead_id: str
    campaign_id: str
    from_email: EmailStr
    to_email: Optional[EmailStr] = None  # Added for manual sends
    choice: str  # "A" | "B" | "C"
    draft: dict   # {subject, body}
    reply_to_message_id: Optional[str] = None  # inbound message this answers (marks it answered)

# ---- leads
@router.get("/leads")
def list_leads(current_user: UserInDB = Depends(get_current_user_with_org)):
    # Only this organization's leads (S1)
    collection = get_leads_collection()
    leads = []
    for doc in collection.find({"org_id": current_user.org_id}):
        doc["id"] = public_id(doc)
        leads.append(to_jsonable(doc))
    return leads

from app.services.email_service import upsert_leads_to_hub

@router.post("/leads/import")
def import_leads(items: Annotated[List[Lead], Body(max_length=1000)], current_user: UserInDB = Depends(get_current_user_with_org)):
    # Convert Pydantic models to dicts
    data = [l.dict() for l in items]
    count = upsert_leads_to_hub(data, org_id=current_user.org_id)
    return {"count": count, "message": "Imported successfully"}

# ---- templates (LLM)
@router.post("/templates")
def make_templates(body: TemplateReq, current_user: UserInDB = Depends(get_current_user_with_org)):
    lead = get_lead_or_404(body.lead_id, current_user.org_id)
    org_limits.take(current_user.org_id, "ai")
    lead_out = to_jsonable({**lead, "id": public_id(lead)})

    camp = find_campaign(body.campaign_id, current_user.org_id)
    real_brief = dict(camp.get("brief") or {}) if camp else {}
    real_brief["id"] = body.campaign_id

    tpl = generate_email_templates(real_brief, lead_out, body.signal)
    if not tpl or not any((v or {}).get("body") for v in tpl.values() if isinstance(v, dict)):
        # B14: say so instead of returning empty drafts
        raise HTTPException(502, "The AI model returned no usable drafts. Check the LLM settings and try again.")
    return {"lead": lead_out, "templates": tpl}

# ---- send via Postmark
from app.core.limiter import limiter
from app.db import get_database
from datetime import datetime

from app.services.campaign_health import check_campaign_health
from app.services.experiments import thompson_select

VARIANTS = ["A", "B", "C"]


def variant_stats(org_id: str, campaign_id: str) -> list[dict]:
    """Per variant: leads who got it and leads who replied after it, from `events` (Phase 5)."""
    db = get_database()
    sent, replied = {v: set() for v in VARIANTS}, {v: set() for v in VARIANTS}
    for e in db["events"].find({"org_id": org_id, "campaign_id": campaign_id,
                                "type": {"$in": ["sent", "replied"]}, "variant": {"$in": VARIANTS}}):
        (sent if e["type"] == "sent" else replied)[e["variant"]].add(e.get("lead_id"))
    return [{"template_variant": v, "sent": len(sent[v]), "positive_replies": len(replied[v] & sent[v])}
            for v in VARIANTS]


def select_template_variant(org_id: str, campaign_id: str) -> str:
    """"Auto" picks a draft variant by Thompson sampling over reply rates
    (Beta(1 + replies, 1 + sends - replies) per variant). With no data every
    variant has the same prior, so the choice is uniform until replies come in."""
    return thompson_select(variant_stats(org_id, campaign_id))


@router.post("/send")
@limiter.limit("20/hour")
def send_email(request: Request, body: SendReq, current_user: UserInDB = Depends(get_current_user_with_org)):
    leads_col = get_leads_collection()
    emails_col = get_emails_collection()
    db = get_database()
    
    # PHASE 3: Health Check
    org_id = current_user.org_id
    if body.campaign_id != "default" and not find_campaign(body.campaign_id, org_id):
        raise HTTPException(404, "Campaign not found")
    health = check_campaign_health(body.campaign_id, org_id)
    if health.get("status") == "paused":
         raise HTTPException(400, f"Campaign is paused: {health.get('reason')}")

    # ABUSE PROTECTION: Daily Cap
    check_send_limits(current_user.id, current_user.org_id, limit=50)

    # Resolve Lead
    lead = None
    if body.campaign_id == "default":
        if not body.to_email: raise HTTPException(400, "to_email is required for manual sends")
        existing = leads_col.find_one({"email": body.to_email, "org_id": org_id})
        if existing:
            lead = existing
        else:
            new_id = body.lead_id if body.lead_id else uuid.uuid4().hex
            lead = {
                "id": new_id,
                "email": body.to_email,
                "name": body.to_email.split("@")[0],
                "status": "New",
                "org_id": current_user.org_id,
                "campaign_id": "default",
                "created_at": time.time()
            }
            leads_col.insert_one(lead)
    else:
        lead = get_lead_or_404(body.lead_id, org_id)

    # Applies to manual sends too: never email someone who opted out or bounced
    if lead.get("do_not_contact"): raise HTTPException(400, "Lead is marked as Do Not Contact")
    # A stopped sequence blocks new cold email, not an answer to someone who wrote back
    if not lead.get("sequence_active", True) and not lead.get("last_reply_at"):
        raise HTTPException(400, f"Lead sequence is stopped ({lead.get('sequence_reason_stopped') or 'stopped'})")

    # Resolve Variant & Rotation
    final_choice = body.choice
    if final_choice == "Auto":
        final_choice = select_template_variant(current_user.org_id, body.campaign_id)

    recipient = body.to_email or lead.get("email")
    if not recipient: raise HTTPException(400, "Lead has no email address")
    if is_suppressed(org_id, recipient):
        raise HTTPException(400, "This address unsubscribed or was blocked")
    # F7: only the org's own sender identities (Settings -> Outreach)
    if not ost.sender_allowed(org_id, str(body.from_email)):
        raise HTTPException(400, "Add this address as a sender in Settings → Outreach first")

    text_body = body.draft.get("body", "")
    headers = []
    cold = not lead.get("last_reply_at")
    if cold:
        # first contact is a cold email: postal address + opt-out, like the sequences
        settings = ost.get_settings(org_id)
        problem = org_limits.sending_problem(org_id) or ost.cold_send_problem(settings)
        if problem:
            raise HTTPException(400, problem)
        first_contact = not emails_col.find_one({"org_id": org_id, "lead_id": public_id(lead), "direction": "outbound"})
        if first_contact and ost.subject_problem(body.draft.get("subject", "")):
            raise HTTPException(400, ost.subject_problem(body.draft.get("subject", "")))
        unsub = ost.unsubscribe_url(org_id, public_id(lead))
        # the source on the lead describes the lead's own address, not one typed over it
        same = str(recipient).lower() == (lead.get("email") or "").lower()
        text_body = f"{text_body.rstrip()}\n{ost.footer(settings, unsub, lead if same else None)}"
        headers = [{"Name": "List-Unsubscribe", "Value": f"<{unsub}>"},
                   {"Name": "List-Unsubscribe-Post", "Value": "List-Unsubscribe=One-Click"}]

    if is_domain_blacklisted(recipient, current_user.org_id):
        raise HTTPException(400, f"Domain blacklisted: {recipient.split('@')[-1]}")

    subject = body.draft.get("subject", "(no subject)")
    mailbox = gmail.find_mailbox(org_id, str(body.from_email))
    thread_fields = {}
    if mailbox:
        # Send from the user's own Gmail; stay in the lead's thread if there is one
        if mailbox.get("status") == "reconnect":
            raise HTTPException(400, f"Reconnect {mailbox['email']} in Settings → Outreach; Google access expired")
        prev = emails_col.find_one({"org_id": org_id, "lead_id": public_id(lead), "thread_id": {"$exists": True},
                                    "mailbox_email": mailbox["email"]}, sort=[("created_at", -1)])
        refs = (prev or {}).get("references", [])
        if cold:
            org_limits.take(org_id, "sends")
        try:
            sent = gmail.send(mailbox, to_email=recipient, subject=subject, body=text_body,
                              thread_id=(prev or {}).get("thread_id"),
                              in_reply_to=(prev or {}).get("rfc_message_id"), references=refs,
                              headers={h["Name"]: h["Value"] for h in headers})
        except gmail.GmailError as e:
            if cold:
                org_limits.give_back(org_id, "sends")
            raise HTTPException(502 if e.retryable else 400, str(e))
        provider, provider_id = "gmail", sent["id"]
        thread_fields = {"thread_id": sent["thread_id"], "rfc_message_id": sent["message_id"],
                         "mailbox_email": mailbox["email"],
                         "references": [*refs, *([prev["rfc_message_id"]] if prev and prev.get("rfc_message_id") else [])][-10:]}
    else:
        # Reply to the latest email in this conversation we know the Message-ID of
        # (an earlier step, or the prospect's own reply)
        prev = emails_col.find_one({"org_id": org_id, "lead_id": public_id(lead), "provider": "postmark",
                                    "rfc_message_id": {"$type": "string"}}, sort=[("created_at", -1)])
        refs = (prev or {}).get("references", [])
        if cold:
            org_limits.take(org_id, "sends")
        try:
            resp = send_postmark_email(
                campaign_id=body.campaign_id,
                lead_id=public_id(lead),
                to_email=recipient,
                from_email=body.from_email,
                subject=subject,
                text_body=text_body,
                extra_headers=headers,
                track=bool(ost.get_settings(org_id).get("track_engagement")),
                in_reply_to=(prev or {}).get("rfc_message_id"), references=refs,
            )
        except Exception:
            if cold:
                org_limits.give_back(org_id, "sends")
            raise
        provider, provider_id = "postmark", resp.get("MessageID")
        if resp.get("RfcMessageId"):
            thread_fields = {"rfc_message_id": resp["RfcMessageId"],
                             "references": [*refs, *([prev["rfc_message_id"]] if prev else [])][-10:]}

    # persist message with performance metadata
    msg = {
        "id": uuid.uuid4().hex, 
        "org_id": org_id,
        "lead_id": public_id(lead),
        "campaign_id": body.campaign_id,
        "direction": "outbound", 
        "provider": provider,
        "provider_msg_id": provider_id,
        **thread_fields,
        "subject": subject,
        "text": text_body,
        "sent_variant": final_choice, # A | B | C
        "structural_feature": body.draft.get("structural_feature"),
        "created_at": time.time(), 
        "events": []
    }
    emails_col.insert_one(msg)
    record_event(org_id, "sent", lead_id=public_id(lead), campaign_id=body.campaign_id, variant=final_choice,
                 dedupe_key=f"sent:{msg['id']}", provider=provider, reply=bool(lead.get("last_reply_at")))
    if body.reply_to_message_id:
        emails_col.update_one({"id": body.reply_to_message_id, "org_id": org_id},
                              {"$set": {"answered_at": time.time()}})

    # 4D. Update Lead with variant info for webhook tracking
    # a reply to someone who answered must not move them back to "Sent"
    new_status = {"sent_variant": final_choice}
    if lead.get("status") in (None, "New", "Needs Email", "Sent"):
        new_status["status"] = "Sent"
    leads_col.update_one(doc_filter(lead), {"$set": new_status})

    # 4E. Record Template Send to Performance Collection
    db["template_performance"].update_one(
        {"org_id": current_user.org_id, "campaign_id": body.campaign_id, "template_variant": final_choice},
        {"$inc": {"sent": 1}, "$set": {"last_updated": datetime.utcnow()}},
        upsert=True
    )

    msg_out = dict(msg)
    if "_id" in msg_out: del msg_out["_id"]
    return {"ok": True, "message": msg_out, "chosen_variant": final_choice}

# ---- thread
@router.get("/threads/{lead_id}")
def thread(lead_id: str, current_user: UserInDB = Depends(get_current_user_with_org)):
    lead = get_lead_or_404(lead_id, current_user.org_id)  # S1: must be this org's lead
    emails_col = get_emails_collection()
    cursor = emails_col.find({"lead_id": public_id(lead)}).sort("created_at", 1)
    msgs = []
    for m in cursor:
        m["id"] = public_id(m)
        msgs.append(to_jsonable(m))
    return {"messages": msgs}

class ClassifyReq(BaseModel):
    message_id: str

@router.post("/classify-reply")
@limiter.limit("120/hour")
def classify_message_reply(request: Request, body: ClassifyReq, current_user: UserInDB = Depends(get_current_user_with_org)):
    """
    Manually trigger AI classification for a specific inbound message.
    """
    emails_col = get_emails_collection()
    
    # Find the message
    msg = emails_col.find_one({"id": body.message_id})
    # S1: the message must belong to one of this org's leads
    if not msg or not find_lead(msg.get("lead_id") or "", current_user.org_id):
        raise HTTPException(404, "Message not found")

    if msg.get("direction") != "inbound":
        raise HTTPException(400, "Can only classify inbound replies")
        
    # Find the original outbound email to get context
    org_limits.take(current_user.org_id, "ai")
    lead_id = msg.get("lead_id")
    # Simplest: find the last outbound email to this lead before this message
    original = emails_col.find_one({
        "lead_id": lead_id,
        "direction": "outbound",
        "created_at": {"$lt": msg.get("created_at")}
    }, sort=[("created_at", -1)])
    
    orig_body = original.get("text", "") if original else "(No original email found)"
    reply_body = msg.get("text", "")
    
    res = classify_reply(orig_body, reply_body)
    if res.get("category") == "error":
        raise HTTPException(502, res.get("reason") or "Classification failed")

    # Store result
    emails_col.update_one(
        {"_id": msg["_id"]},
        {"$set": {"classification": res}}
    )
    
    return res

# ---- AI answer to a reply (Phase 4)
@router.post("/messages/{message_id}/reply-draft")
@limiter.limit("120/hour")
def make_reply_draft(request: Request, message_id: str, current_user: UserInDB = Depends(get_current_user_with_org)):
    """(Re)write the AI answer to an inbound reply. The draft waits in the Email Hub for approval."""
    msg = get_emails_collection().find_one({"id": message_id, "org_id": current_user.org_id})
    if not msg or msg.get("direction") != "inbound":
        raise HTTPException(404, "Reply not found")
    org_limits.take(current_user.org_id, "ai")
    draft = draft_reply(message_id, current_user.org_id)
    if not draft:
        err = (get_emails_collection().find_one({"id": message_id}) or {}).get("reply_draft_error")
        raise HTTPException(502 if err else 400, err or "No answer needed for this reply (unsubscribe or unclassified)")
    return {"reply_draft": draft}


@router.get("/replies")
def list_replies(only_open: bool = True, current_user: UserInDB = Depends(get_current_user_with_org)):
    """Inbound replies with their category and AI draft, newest first (the reply inbox)."""
    q = {"org_id": current_user.org_id, "direction": "inbound"}
    if only_open:
        q["answered_at"] = {"$exists": False}
    out = []
    for m in get_emails_collection().find(q).sort("created_at", -1).limit(200):
        lead = find_lead(m.get("lead_id") or "", current_user.org_id) or {}
        out.append(to_jsonable({**{k: v for k, v in m.items() if k != "events"},
                                "lead_name": lead.get("name"), "lead_company": lead.get("company"),
                                "lead_email": lead.get("email")}))
    return out


# ---- replies, from any channel ---------------------------------------------------

def ingest_reply(lead: dict, cid: str | None, *, text: str, subject: str, provider: str,
                 provider_msg_id: str | None, sender: str | None, background: BackgroundTasks | None = None,
                 extra: dict | None = None) -> dict | None:
    """Store a prospect's reply, stop their follow-ups, classify it and queue the AI answer.
    Returns None when this reply was already stored (webhook retry, two pollers)."""
    emails_col = get_emails_collection()
    lid = lead.get("id")
    if provider_msg_id and emails_col.find_one({"provider": provider, "provider_msg_id": provider_msg_id,
                                                "org_id": lead.get("org_id")}):
        return None
    last_out = emails_col.find_one({"lead_id": lid, "direction": "outbound"}, sort=[("created_at", -1)])
    classification = classify_reply((last_out or {}).get("text", ""), text)
    msg = {
        "id": uuid.uuid4().hex,
        "org_id": lead.get("org_id"),
        "lead_id": lid,
        "campaign_id": cid,
        "direction": "inbound",
        "provider": provider,
        "provider_msg_id": provider_msg_id,
        "subject": subject,
        "text": text,
        "created_at": time.time(),
        "classification": classification,
        **(extra or {}),
        # Keep only routing metadata, not the whole raw payload (S8)
        "events": [{"type": "reply_inbound", "t": time.time(), "from": sender, "message_id": provider_msg_id}],
    }
    emails_col.insert_one(msg)
    get_leads_collection().update_one(doc_filter(lead), {"$set": {
        "status": "Responded" if lead.get("status") not in ("Meeting booked", "Won", "Lost") else lead["status"],
        "sequence_active": False,
        "sequence_reason_stopped": "replied",
    }})
    on_inbound(lead, msg)
    if background is not None:
        background.add_task(draft_reply, msg["id"], lead.get("org_id"))  # after the caller gets its 200
    else:
        draft_reply(msg["id"], lead.get("org_id"))
    return msg


class GmailInbound(BaseModel):
    org_id: str
    lead_id: str
    campaign_id: Optional[str] = None
    kind: str = "reply"              # reply | bounce
    gmail_message_id: str
    rfc_message_id: Optional[str] = None
    thread_id: Optional[str] = None
    mailbox_email: Optional[str] = None
    sender: Optional[str] = None
    subject: str = ""
    text: str = ""


@router.post("/webhooks/gmail/inbound", dependencies=[Depends(verify_api_key)])
def gmail_inbound(body: GmailInbound, background: BackgroundTasks):
    """The outreach engine polls the Gmail threads it started and posts each new
    message from the prospect (or a bounce notice) here. Internal: X-API-KEY."""
    lead = get_leads_collection().find_one({"org_id": body.org_id, "id": body.lead_id})
    if not lead:
        return {"ok": True, "status": "orphaned"}
    if body.kind == "bounce":
        if get_emails_collection().find_one({"provider": "gmail", "provider_msg_id": body.gmail_message_id}):
            return {"ok": True, "status": "duplicate"}
        get_emails_collection().insert_one({
            "id": uuid.uuid4().hex, "org_id": body.org_id, "lead_id": body.lead_id, "campaign_id": body.campaign_id,
            "direction": "system", "provider": "gmail", "provider_msg_id": body.gmail_message_id,
            "subject": body.subject, "text": body.text[:2000], "created_at": time.time(), "events": []})
        get_leads_collection().update_one(doc_filter(lead), {"$set": {
            "status": "Bounced", "sequence_active": False, "sequence_reason_stopped": "bounced"}})
        stop_sequence(body.org_id, body.lead_id, "bounced")
        record_event(body.org_id, "bounced", lead_id=body.lead_id, campaign_id=body.campaign_id,
                     dedupe_key=f"bounced:gmail:{body.gmail_message_id}")
        org_limits.check_reputation(body.org_id)
        return {"ok": True, "status": "bounce"}
    msg = ingest_reply(lead, body.campaign_id or lead.get("campaign_id"), text=body.text, subject=body.subject,
                       provider="gmail", provider_msg_id=body.gmail_message_id, sender=body.sender,
                       background=background,
                       extra={"thread_id": body.thread_id, "rfc_message_id": body.rfc_message_id,
                              "mailbox_email": body.mailbox_email})
    return {"ok": True, "status": "stored" if msg else "duplicate"}


# ---- webhooks (Postmark)
@router.get("/webhooks/postmark/inbound")
def postmark_inbound_check():
    """
    Simple check endpoint for Postmark UI.
    """
    return {"ok": True, "message": "Inbound webhook ready"}

@router.post("/webhooks/postmark/inbound", dependencies=[Depends(verify_postmark_basic_auth)])
def postmark_inbound(background: BackgroundTasks, payload: Dict[str, Any] = Body(default={})):
    """
    Handle inbound replies from Postmark.
    Stops sequence and marks lead as Responded.
    [SYNC] Uses threadpool to avoid blocking event loop with PyMongo.
    """
    # Authenticated by verify_postmark_basic_auth (S3)

    # 2. Parse Metadata
    # MailboxHash will be "<campaignId>.<leadId>" from Reply-To r+<cid>.<lid>@...
    mailbox_hash = payload.get("MailboxHash") or ""
    parts = mailbox_hash.split(".", 1)
    
    cid = parts[0] if len(parts) > 0 else None
    lid = parts[1] if len(parts) > 1 else None

    text = payload.get("TextBody") or ""
    subj = payload.get("Subject") or ""
    msg_id = payload.get("MessageID")

    if not lid:
        log.warning(f"[Webhook] No lead ID found in MailboxHash: {mailbox_hash}")
        # We store it for manual review, but can't link effectively
        # return 200 to avoid retries
        return {"ok": True, "status": "orphaned"}
    
    lead = get_leads_collection().find_one({"id": lid, "campaign_id": cid})
    if not lead:
        log.warning(f"[Webhook] Reply for unknown lead/campaign: {mailbox_hash}")
        return {"ok": True, "status": "orphaned"}
    # The prospect's Message-ID and References, so our answer threads under their reply
    hdrs = {(h.get("Name") or "").lower(): h.get("Value") or "" for h in payload.get("Headers") or []
            if isinstance(h, dict)}
    rfc_id = (hdrs.get("message-id") or "").strip() or None
    extra = {"rfc_message_id": rfc_id, "references": hdrs.get("references", "").split()[-10:]} if rfc_id else None
    try:
        ingest_reply(lead, cid, text=text, subject=subj, provider="postmark", provider_msg_id=msg_id,
                     sender=payload.get("From"), background=background, extra=extra)
    except Exception:
        log.exception("Postmark inbound webhook failed")  # always 200 so Postmark doesn't retry forever
    return {"ok": True}

@router.get("/webhooks/postmark/events")
def postmark_events_check():
    """
    Simple check endpoint for Postmark UI.
    """
    return {"ok": True, "message": "Events webhook ready"}

@router.post("/webhooks/postmark/events", dependencies=[Depends(verify_postmark_basic_auth)])
def postmark_events(data: Dict[str, Any] | List[Dict[str, Any]] = Body(default={})):
    """
    Handle delivery/open/click/bounce/spam events.
    [SYNC] Uses threadpool to avoid blocking event loop with PyMongo.
    """
    # Authenticated by verify_postmark_basic_auth (S3)
    items = data if isinstance(data, list) else [data]
    
    emails_col = get_emails_collection()
    leads_col = get_leads_collection()
    
    count = 0
    try:
        for ev in items:
            msg_id = ev.get("MessageID")
            etype = ev.get("RecordType")  # Delivery, Open, Click, Bounce, SpamComplaint
            
            # update message events
            msg = emails_col.find_one({"provider_msg_id": msg_id}, max_time_ms=200)
            lid = None
            
            if msg:
                lid = msg.get("lead_id")
                kind = {"Delivery": "delivered", "Open": "opened", "Click": "clicked",
                        "Bounce": "bounced", "SpamComplaint": "spam"}.get(etype)
                if kind:
                    # first open/click per message counts; Postmark retries are ignored
                    record_event(msg.get("org_id"), kind, lead_id=lid, campaign_id=msg.get("campaign_id"),
                                 step=msg.get("sequence_step"), variant=msg.get("sent_variant"),
                                 dedupe_key=f"{kind}:{msg_id}")
                event_entry = {"type": etype, "t": time.time(),
                               "recipient": ev.get("Recipient") or ev.get("Email"),
                               "detail": ev.get("Description") or ev.get("Type")}
                emails_col.update_one(
                    {"_id": msg["_id"]},
                    {"$push": {"events": event_entry}}
                )
            else:
                pass
    
            if not lid:
                continue
    
            # 2. Handle State Transitions
            # Find lead (support ObjectId fallback)
            # The message row knows the org; fall back to the id alone for old rows
            lead_q = {"id": lid}
            if msg.get("org_id"):
                lead_q["org_id"] = msg["org_id"]
            lead = leads_col.find_one(lead_q)
            if not lead:
                continue
            filter_q = doc_filter(lead)
                
            current_status = lead.get("status")
    
            updates = {}
            
            if etype == "Open" or etype == "Click":
                # Only mark Opened if not already further along
                if current_status in (None, "New", "Sent"):
                    updates["status"] = "Opened"
            
            elif etype == "Bounce":
                # HARD STOP
                updates["status"] = "Bounced"
                updates["sequence_active"] = False
                updates["sequence_reason_stopped"] = "bounced"
                
            elif etype == "SpamComplaint":
                # HARD STOP + DO NOT CONTACT
                updates["status"] = "SpamComplaint"
                updates["sequence_active"] = False
                updates["sequence_reason_stopped"] = "spam_complaint"
                updates["do_not_contact"] = True
                
            if updates:
                leads_col.update_one(filter_q, {"$set": updates})
            if etype == "Bounce":
                stop_sequence(lead.get("org_id"), lead.get("id"), "bounced")
            elif etype == "SpamComplaint":
                suppress(lead.get("org_id"), lead.get("email"), "spam_complaint", lead_id=lead.get("id"))
            
            if etype in ("Bounce", "SpamComplaint"):
                org_limits.check_reputation(lead.get("org_id"))

            # 3. EXTRA: Process Bounce Feedback Loop
            if etype == "Bounce":
                # Need org_id and email
                email = lead.get("email")
                org_id = lead.get("org_id")
                if email and org_id:
                    process_bounce(lead.get("campaign_id"), email, org_id)
                
            count += 1
    except Exception:
        log.exception("Postmark events webhook failed")
        # Return OK so Postmark doesn't retry endlessly specific malformed events
        pass
            
    return {"ok": True, "count": count}