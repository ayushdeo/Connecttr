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

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.core.deps import get_current_user_with_org
from app.core.tenancy import find_campaign, get_lead_or_404, public_id
from app.db import get_audit_collection, get_database
from app.models.user_model import UserInDB

router = APIRouter(prefix="/sequences", tags=["sequences"])

MAX_STEPS = 3
EDITABLE = ("draft", "approved")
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
    from_email: str
    steps: list[StepIn] = Field(min_length=1, max_length=MAX_STEPS)

    @field_validator("from_email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if not EMAIL_RE.match(v):
            raise ValueError("from_email is not an email address")
        return v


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


@router.post("/enroll", status_code=201)
def enroll(body: EnrollIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    """Create draft messages (one per step) for a lead. Replaces earlier unsent drafts."""
    org_id = current_user.org_id
    if not find_campaign(body.campaign_id, org_id):
        raise HTTPException(404, "Campaign not found")
    lead = get_lead_or_404(body.lead_id, org_id)
    if lead.get("do_not_contact"):
        raise HTTPException(400, "Lead is marked as Do Not Contact")
    if not lead.get("email"):
        raise HTTPException(400, "Lead has no email address")
    lead_id = public_id(lead)

    col = messages_col()
    base = {"org_id": org_id, "campaign_id": body.campaign_id, "lead_id": lead_id}
    if col.find_one({**base, "status": {"$in": ["approved", "sending", "sent"]}}):
        raise HTTPException(409, "This lead already has an approved or sent sequence in this campaign")
    col.delete_many({**base, "status": "draft"})

    now = datetime.utcnow()
    docs = []
    for i, step in enumerate(body.steps, start=1):
        docs.append({
            **base,
            "id": uuid.uuid4().hex,
            "step": i,
            "delay_days": 0 if i == 1 else step.delay_days,
            "from_email": body.from_email,
            "to_email": lead["email"],
            "subject": step.subject,
            "body": step.body,
            "status": "draft",
            "send_after": None,
            "attempts": 0,
            "created_by": current_user.id,
            "created_at": now,
            "updated_at": now,
        })
    col.insert_many([dict(d) for d in docs])
    _audit(current_user, "sequence_enroll", f"lead/{lead_id}", campaign_id=body.campaign_id, steps=len(docs))
    return {"messages": [_public(d) for d in docs]}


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

    approved = 0
    for m in drafts:
        lead = get_database()["leads"].find_one({"org_id": org_id, "id": m["lead_id"]}) or {}
        if lead.get("do_not_contact") or lead.get("sequence_active") is False:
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
        col.update_one({"_id": m["_id"], "status": "draft"},
                       {"$set": {"status": "approved", "send_after": send_after, "approved_by": current_user.id,
                                 "approved_at": now, "updated_at": now}})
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
