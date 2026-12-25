# app/api/sequences.py
# Sequences and the approval queue (Phase 3).
#
# This API only writes `outbound_messages`; it never sends. The Java outreach
# engine (outreach-engine/) picks up approved messages when they are due, sends
# them within each mailbox's daily cap, schedules the next step, and stops a
# lead's sequence when the lead replies, bounces or unsubscribes.
#
#   draft --approve--> approved --(engine)--> sending -> sent / failed / needs_review
#   draft/approved --cancel or stop rule--> cancelled
import re
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from app.core.limiter import limiter
from pydantic import BaseModel, Field, field_validator

from app.core.deps import get_current_user_with_org
from app.core.tenancy import find_campaign, find_lead, get_lead_or_404, public_id
from app.db import get_audit_collection, get_database
from app.models.user_model import UserInDB
from app.services import org_limits
from app.services import outreach_settings as ost
from app.services.suppression import is_suppressed

router = APIRouter(prefix="/sequences", tags=["sequences"])

MAX_STEPS = 3
EDITABLE = ("draft", "approved")
# a lead in one of these stages is in a conversation, not a cold sequence
PAST_COLD = ("Responded", "Replied", "Meeting booked", "Won", "Lost", "Bounced", "SpamComplaint")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def messages_col():
    return get_database()["outbound_messages"]


class StepIn(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    delay_days: int = Field(default=0, ge=0, le=60, description="days after the previous step is sent")


class EnrollIn(BaseModel):
    campaign_id: str
    lead_id: str
    from_email: str = Field(max_length=254)
    steps: list[StepIn] = Field(min_length=1, max_length=MAX_STEPS)

    @field_validator("from_email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if not EMAIL_RE.match(v):
            raise ValueError("from_email is not an email address")
        return v


class GenerateIn(BaseModel):
    campaign_id: str
    lead_ids: list[str] = Field(min_length=1, max_length=10)
    from_email: str = Field(max_length=254)
    steps: int = Field(default=3, ge=1, le=MAX_STEPS)
    first_email: StepIn | None = Field(default=None, description="keep this as step 1, AI writes the follow-ups")


class IdsIn(BaseModel):
    message_ids: list[str] = Field(min_length=1, max_length=500)


class EditIn(BaseModel):
    subject: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, min_length=1, max_length=10000)
    delay_days: int | None = Field(default=None, ge=0, le=60)


def _public(doc: dict) -> dict:
    out = {k: v for k, v in doc.items() if k != "_id"}
    for k, v in out.items():
        if isinstance(v, datetime):
            out[k] = v.isoformat() + "Z"
    return out


def _audit(user: UserInDB, action: str, resource: str, **metadata) -> None:
    get_audit_collection().insert_one({
        "org_id": user.org_id, "user_id": user.id, "action": action, "resource": resource,
        "metadata": metadata, "timestamp": datetime.utcnow(),
    })


def _check_sender(org_id: str, from_email: str) -> None:
    # F7: only addresses the org added in Settings -> Outreach can send
    if not ost.sender_allowed(org_id, from_email):
        raise HTTPException(400, "Add this address as a sender in Settings → Outreach first")


def _refusal(lead: dict, org_id: str, campaign_id: str) -> str | None:
    """Why this lead can't get a new sequence, or None."""
    if lead.get("do_not_contact") or is_suppressed(org_id, lead.get("email")):
        return "Lead is marked as Do Not Contact"
    if not lead.get("email"):
        return "Lead has no email address"
    if lead.get("status") in PAST_COLD:
        return f"Lead is past cold outreach ({lead['status']})"
    if lead.get("sequence_active") is False:
        return f"Lead's outreach was stopped ({lead.get('sequence_reason_stopped') or 'stopped'})"
    base = {"org_id": org_id, "campaign_id": campaign_id, "lead_id": public_id(lead)}
    if messages_col().find_one({**base, "status": {"$in": ["approved", "sending", "sent"]}}):
        return "This lead already has an approved or sent sequence in this campaign"
    return None


def _create_drafts(user: UserInDB, campaign_id: str, lead: dict, from_email: str, steps: list[dict],
                   source: str) -> list[dict]:
    lead_id = public_id(lead)
    base = {"org_id": user.org_id, "campaign_id": campaign_id, "lead_id": lead_id}
    col = messages_col()
    col.delete_many({**base, "status": "draft", "kind": {"$ne": "reply"}})
    now = datetime.utcnow()
    docs = []
    for i, step in enumerate(steps, start=1):
        docs.append({
            **base,
            "id": uuid.uuid4().hex,
            "kind": "sequence",
            "step": i,
            "delay_days": 0 if i == 1 else int(step.get("delay_days") or 0),
            "from_email": from_email,
            "to_email": lead["email"],
            "subject": step["subject"],
            "body": step["body"],
            "status": "draft",
            "send_after": None,
            "attempts": 0,
            "source": source,
            "lead_name": lead.get("name"),
            "lead_company": lead.get("company"),
            "created_by": user.id,
            "created_at": now,
            "updated_at": now,
        })
    col.insert_many([dict(d) for d in docs])
    _audit(user, "sequence_enroll", f"lead/{lead_id}", campaign_id=campaign_id, steps=len(docs), source=source)
    return docs


@router.post("/enroll", status_code=201)
def enroll(body: EnrollIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    """Create draft messages (one per step) for a lead. Replaces earlier unsent drafts."""
    org_id = current_user.org_id
    if not find_campaign(body.campaign_id, org_id):
        raise HTTPException(404, "Campaign not found")
    lead = get_lead_or_404(body.lead_id, org_id)
    why = _refusal(lead, org_id, body.campaign_id)
    if why:
        raise HTTPException(409 if "already" in why else 400, why)
    _check_sender(org_id, body.from_email)
    if body.steps and ost.subject_problem(body.steps[0].subject):
        raise HTTPException(400, ost.subject_problem(body.steps[0].subject))
    docs = _create_drafts(current_user, body.campaign_id, lead, body.from_email,
                          [s.model_dump() for s in body.steps], source="manual")
    return {"messages": [_public(d) for d in docs]}


@router.post("/generate", status_code=201)
@limiter.limit("60/hour")  # up to 10 leads (10+ AI calls) per request
def generate(request: Request, body: GenerateIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    """AI-write a sequence for each lead and save it as drafts for approval.
    Up to 10 leads per call; the UI sends larger selections in batches."""
    from app.services.sequence_writer import write_sequence  # LLM imports stay off the hot path

    org_id = current_user.org_id
    camp = find_campaign(body.campaign_id, org_id)
    if not camp:
        raise HTTPException(404, "Campaign not found")
    _check_sender(org_id, body.from_email)
    org_limits.refuse_if_closing(org_id)
    settings = ost.get_settings(org_id)
    brief = dict(camp.get("brief") or {})

    created, skipped = [], []
    for lid in dict.fromkeys(body.lead_ids):
        lead = find_lead(lid, org_id)
        if not lead:
            skipped.append({"lead_id": lid, "reason": "Lead not found"})
            continue
        why = _refusal(lead, org_id, body.campaign_id)
        if why:
            skipped.append({"lead_id": lid, "reason": why})
            continue
        try:
            org_limits.take(org_id, "ai")
        except HTTPException as e:  # daily AI limit: report it, keep what was written so far
            skipped.append({"lead_id": lid, "reason": e.detail})
            continue
        try:
            steps = write_sequence(brief, lead, steps=body.steps, signature=settings.get("signature", ""),
                                   first_email=body.first_email.model_dump() if body.first_email else None)
        except Exception as e:  # LLM down or bad output: report per lead, keep going
            skipped.append({"lead_id": lid, "reason": "AI drafting failed. Try again in a minute."})
            continue
        if steps:
            steps[0]["subject"] = ost.strip_fake_thread(steps[0]["subject"]) or "Quick question"
        docs = _create_drafts(current_user, body.campaign_id, lead, body.from_email, steps, source="ai")
        created.append({"lead_id": public_id(lead), "messages": [_public(d) for d in docs]})
    return {"created": created, "skipped": skipped}


@router.get("/candidates")
def candidates(campaign_id: str, current_user: UserInDB = Depends(get_current_user_with_org)):
    """The campaign's leads, each with whether it can get a sequence and its current sequence status."""
    org_id = current_user.org_id
    if not find_campaign(campaign_id, org_id):
        raise HTTPException(404, "Campaign not found")
    status_by_lead: dict[str, dict[str, int]] = {}
    for m in messages_col().find({"org_id": org_id, "campaign_id": campaign_id, "kind": {"$ne": "reply"}},
                                 {"lead_id": 1, "status": 1}):
        counts = status_by_lead.setdefault(m["lead_id"], {})
        counts[m["status"]] = counts.get(m["status"], 0) + 1
    out = []
    for lead in get_database()["leads"].find({"org_id": org_id, "campaign_id": campaign_id}).limit(1000):
        lid = public_id(lead)
        out.append({"id": lid, "name": lead.get("name"), "company": lead.get("company"), "role": lead.get("role"),
                    "email": lead.get("email"), "score": lead.get("score", 0), "status": lead.get("status"),
                    "sequence": status_by_lead.get(lid, {}), "blocked": _refusal(lead, org_id, campaign_id)})
    out.sort(key=lambda r: (r["blocked"] is not None, -(r["score"] or 0)))
    return out


@router.get("/queue")
def queue(campaign_id: str | None = None, status: str | None = None, lead_id: str | None = None,
          current_user: UserInDB = Depends(get_current_user_with_org)):
    q: dict = {"org_id": current_user.org_id}
    if campaign_id:
        q["campaign_id"] = campaign_id
    if status:
        q["status"] = status
    if lead_id:
        q["lead_id"] = lead_id
    rows = messages_col().find(q).sort([("lead_id", 1), ("step", 1)]).limit(1000)
    msgs = [_public(r) for r in rows]
    counts: dict[str, int] = {}
    for m in msgs:
        counts[m["status"]] = counts.get(m["status"], 0) + 1
    return {"messages": msgs, "counts": counts}


@router.patch("/messages/{message_id}")
def edit_message(message_id: str, body: EditIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    if not changes:
        raise HTTPException(400, "Nothing to change")
    if "subject" in changes:
        current = messages_col().find_one({"id": message_id, "org_id": current_user.org_id}) or {}
        if current.get("step") == 1 and ost.subject_problem(changes["subject"]):
            raise HTTPException(400, ost.subject_problem(changes["subject"]))
    changes["updated_at"] = datetime.utcnow()
    col = messages_col()
    res = col.update_one({"id": message_id, "org_id": current_user.org_id, "status": {"$in": list(EDITABLE)}},
                         {"$set": changes})
    if res.matched_count == 0:
        if col.find_one({"id": message_id, "org_id": current_user.org_id}):
            raise HTTPException(409, "Only draft or approved messages that haven't started sending can be edited")
        raise HTTPException(404, "Message not found")
    return {"message": _public(col.find_one({"id": message_id}))}


@router.post("/approve")
def approve(body: IdsIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    """Approve drafts. Step 1 becomes due now; later steps get their time when
    the step before them is sent (the engine sets it)."""
    org_id = current_user.org_id
    col = messages_col()
    now = datetime.utcnow()
    drafts = list(col.find({"id": {"$in": body.message_ids}, "org_id": org_id, "status": "draft"}))
    if not drafts:
        raise HTTPException(404, "No draft messages with those ids")
    settings = ost.get_settings(org_id)
    problem = org_limits.sending_problem(org_id) or ost.cold_send_problem(settings)
    if problem:
        raise HTTPException(400, problem)
    for m in drafts:
        if m["step"] == 1 and ost.subject_problem(m.get("subject", "")):
            raise HTTPException(400, f"{ost.subject_problem(m['subject'])} (email to {m.get('to_email')})")

    approved = 0
    for m in drafts:
        lead = get_database()["leads"].find_one({"org_id": org_id, "id": m["lead_id"]}) or {}
        if lead.get("do_not_contact") or lead.get("sequence_active") is False or is_suppressed(org_id, m.get("to_email")):
            col.update_one({"_id": m["_id"]}, {"$set": {"status": "cancelled", "last_error": "lead stopped",
                                                         "updated_at": now}})
            continue
        send_after = now if m["step"] == 1 else None
        if m["step"] > 1:
            # if the step before it already went out, this one is due delay_days after that
            prev = col.find_one({"org_id": org_id, "campaign_id": m["campaign_id"], "lead_id": m["lead_id"],
                                 "step": m["step"] - 1, "status": "sent"})
            if prev and prev.get("sent_at"):
                send_after = prev["sent_at"] + timedelta(days=m.get("delay_days", 0))
        unsub = ost.unsubscribe_url(org_id, m["lead_id"])
        # the source on the lead describes the lead's own address, not one typed over it
        same = (m.get("to_email") or "").lower() == (lead.get("email") or "").lower()
        col.update_one({"_id": m["_id"], "status": "draft"},
                       {"$set": {"status": "approved", "send_after": send_after, "approved_by": current_user.id,
                                 "approved_at": now, "updated_at": now,
                                 # the engine appends the footer and sets List-Unsubscribe headers
                                 "unsubscribe_url": unsub, "footer": ost.footer(settings, unsub, lead if same else None)}})
        approved += 1
    _audit(current_user, "sequence_approve", "outbound_messages", count=approved)
    return {"approved": approved, "skipped": len(drafts) - approved}


@router.post("/cancel")
def cancel(body: IdsIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    """Cancel messages that haven't been sent. A message the engine is sending right now can't be cancelled."""
    res = messages_col().update_many(
        {"id": {"$in": body.message_ids}, "org_id": current_user.org_id, "status": {"$in": list(EDITABLE)}},
        {"$set": {"status": "cancelled", "last_error": "cancelled by user", "updated_at": datetime.utcnow()}})
    _audit(current_user, "sequence_cancel", "outbound_messages", count=res.modified_count)
    return {"cancelled": res.modified_count}
