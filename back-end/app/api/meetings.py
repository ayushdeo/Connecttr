# app/api/meetings.py
# Phase 4: the finish line. A prospect books through the org's Cal.com link
# (or someone records the meeting by hand); we store a `meetings` row, move the
# lead to "Meeting booked", and write a `meeting_booked` event for analytics.
#
# Also the pipeline board: New -> Contacted -> Replied -> Meeting booked -> Won / Lost.
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.deps import get_current_user_with_org
from app.core.limiter import limiter
from app.core.tenancy import get_lead_or_404, public_id, to_jsonable
from app.db import get_database
from app.models.user_model import UserInDB
from app.services import outreach_settings as ost
from app.services.events import record_event
from app.services.suppression import stop_sequence

log = logging.getLogger("nexus")
router = APIRouter(tags=["meetings"])

STAGES = ["New", "Contacted", "Replied", "Meeting booked", "Won", "Lost"]
STATUS_STAGE = {
    "Sent": "Contacted", "Opened": "Contacted", "Clicked": "Contacted", "Bounced": "Contacted",
    "SpamComplaint": "Contacted", "Responded": "Replied", "Replied": "Replied",
    "Meeting booked": "Meeting booked", "Won": "Won", "Lost": "Lost",
}
STAGE_STATUS = {"New": "New", "Contacted": "Sent", "Replied": "Responded",
                "Meeting booked": "Meeting booked", "Won": "Won", "Lost": "Lost"}


def stage_of(lead: dict) -> str:
    return STATUS_STAGE.get(lead.get("status") or "", "New")


def meetings_col():
    return get_database()["meetings"]


def _parse_time(v) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def book(org_id: str, lead: dict, *, start: datetime | None, end: datetime | None, title: str,
         source: str, external_id: str | None = None, user_id: str | None = None, notes: str = "") -> dict:
    """Create (or update, by external id) a booked meeting and move the lead."""
    lead_id = public_id(lead)
    now = datetime.utcnow()
    doc = {"org_id": org_id, "lead_id": lead_id, "campaign_id": lead.get("campaign_id"),
           "start_time": start, "end_time": end, "title": title or "Meeting", "source": source,
           "status": "booked", "notes": notes, "updated_at": now}
    col = meetings_col()
    existing = col.find_one({"org_id": org_id, "external_id": external_id}) if external_id else None
    if existing:
        col.update_one({"_id": existing["_id"]}, {"$set": doc})
        doc = {**existing, **doc}
    else:
        doc.update({"id": uuid.uuid4().hex, "external_id": external_id, "created_at": now, "created_by": user_id})
        col.insert_one(dict(doc))
    if lead.get("status") not in ("Won", "Lost"):
        get_database()["leads"].update_one({"org_id": org_id, "id": lead_id},
                                           {"$set": {"status": "Meeting booked", "sequence_active": False,
                                                     "sequence_reason_stopped": "meeting_booked"}})
    stop_sequence(org_id, lead_id, "meeting booked")
    record_event(org_id, "meeting_booked", lead_id=lead_id, campaign_id=lead.get("campaign_id"),
                 variant=lead.get("sent_variant"), dedupe_key=f"meeting:{external_id or doc['id']}", source=source)
    return doc


def _public(doc: dict) -> dict:
    return to_jsonable({k: v for k, v in doc.items() if k != "_id"})


# ---- Cal.com webhook ----------------------------------------------------------

@router.post("/meetings/webhooks/calcom/{hook_id}")
@limiter.limit("120/minute")
async def calcom_webhook(hook_id: str, request: Request):
    """Cal.com signs the raw body with the webhook secret (X-Cal-Signature-256, hex HMAC-SHA256)."""
    settings = ost.find_by_webhook_id(hook_id)
    if not settings or not settings.get("booking_webhook_secret"):
        raise HTTPException(404, "Unknown webhook")
    raw = await request.body()
    expected = hmac.new(settings["booking_webhook_secret"].encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), request.headers.get("X-Cal-Signature-256", "").encode()):
        raise HTTPException(401, "Bad signature")
    try:
        data = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "Body is not JSON")
    return handle_calcom(settings["org_id"], data)


def handle_calcom(org_id: str, data: dict) -> dict:
    trigger = data.get("triggerEvent") or ""
    p = data.get("payload") or {}
    uid = str(p.get("uid") or p.get("bookingId") or "")[:200] or None  # text, never a query object
    if trigger == "PING":
        return {"ok": True}
    leads = get_database()["leads"]
    lead = None
    meta_lead = (p.get("metadata") or {}).get("lead")
    if meta_lead:
        lead = leads.find_one({"org_id": org_id, "id": str(meta_lead)})
    for a in p.get("attendees") or []:
        if lead:
            break
        email = str(a.get("email") or "").strip()[:254]
        if email:
            lead = leads.find_one({"org_id": org_id, "email": {"$regex": f"^{re.escape(email)}$", "$options": "i"}})
    if trigger == "BOOKING_CANCELLED":
        if not uid:  # would match meetings added by hand, which have no external id
            return {"ok": True, "status": "ignored"}
        meetings_col().update_one({"org_id": org_id, "external_id": uid},
                                  {"$set": {"status": "cancelled", "updated_at": datetime.utcnow()}})
        if lead:
            record_event(org_id, "meeting_cancelled", lead_id=lead.get("id"), campaign_id=lead.get("campaign_id"),
                         dedupe_key=f"meeting_cancelled:{uid}")
        return {"ok": True, "status": "cancelled"}
    if trigger not in ("BOOKING_CREATED", "BOOKING_RESCHEDULED"):
        return {"ok": True, "status": "ignored"}
    if not lead:
        # someone booked who isn't a lead (e.g. a referral we never imported): keep it, unlinked
        log.info("[calcom] booking %s matched no lead in org %s", uid, org_id)
        return {"ok": True, "status": "no_lead"}
    book(org_id, lead, start=_parse_time(p.get("startTime")), end=_parse_time(p.get("endTime")),
         title=p.get("title") or "Meeting", source="calcom", external_id=uid)
    return {"ok": True, "status": "booked"}


# ---- meetings API -----------------------------------------------------------

class MeetingIn(BaseModel):
    lead_id: str
    start_time: str | None = None
    title: str = Field(default="Intro call", max_length=200)
    notes: str = Field(default="", max_length=2000)


class MeetingEdit(BaseModel):
    status: str | None = Field(default=None, pattern="^(booked|completed|no_show|cancelled)$")
    notes: str | None = Field(default=None, max_length=2000)


@router.get("/meetings")
def list_meetings(current_user: UserInDB = Depends(get_current_user_with_org)):
    org_id = current_user.org_id
    rows = list(meetings_col().find({"org_id": org_id}).sort("start_time", -1).limit(500))
    leads = {d["id"]: d for d in get_database()["leads"].find(
        {"org_id": org_id, "id": {"$in": [r["lead_id"] for r in rows]}}, {"id": 1, "name": 1, "company": 1, "email": 1})}
    out = []
    for r in rows:
        lead = leads.get(r["lead_id"], {})
        out.append(_public({**r, "lead_name": lead.get("name"), "lead_company": lead.get("company"),
                            "lead_email": lead.get("email")}))
    return out


@router.post("/meetings", status_code=201)
def add_meeting(body: MeetingIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    """Record a meeting booked outside Cal.com (calendar invite, phone)."""
    lead = get_lead_or_404(body.lead_id, current_user.org_id)
    start = _parse_time(body.start_time)
    if body.start_time and not start:
        raise HTTPException(400, "start_time must be an ISO date-time")
    doc = book(current_user.org_id, lead, start=start, end=None, title=body.title, source="manual",
               user_id=current_user.id, notes=body.notes)
    return _public(doc)


@router.patch("/meetings/{meeting_id}")
def edit_meeting(meeting_id: str, body: MeetingEdit, current_user: UserInDB = Depends(get_current_user_with_org)):
    changes = body.model_dump(exclude_none=True)
    if not changes:
        raise HTTPException(400, "Nothing to change")
    changes["updated_at"] = datetime.utcnow()
    res = meetings_col().update_one({"id": meeting_id, "org_id": current_user.org_id}, {"$set": changes})
    if res.matched_count == 0:
        raise HTTPException(404, "Meeting not found")
    return _public(meetings_col().find_one({"id": meeting_id}))


# ---- pipeline board -----------------------------------------------------------

class StageIn(BaseModel):
    stage: str


BOARD_FIELDS = ("id", "name", "company", "role", "email", "status", "score", "campaign_id", "reply_category",
                "follow_up_at", "do_not_contact", "sequence_step", "last_contacted_at", "last_reply_at")


@router.get("/board")
def board(campaign_id: str | None = None, current_user: UserInDB = Depends(get_current_user_with_org)):
    org_id = current_user.org_id
    q = {"org_id": org_id}
    if campaign_id:
        q["campaign_id"] = campaign_id
    next_meeting: dict[str, datetime] = {}
    for m in meetings_col().find({"org_id": org_id, "status": "booked"}):
        t = m.get("start_time")
        if t and (m["lead_id"] not in next_meeting or t < next_meeting[m["lead_id"]]):
            next_meeting[m["lead_id"]] = t
    columns = {s: [] for s in STAGES}
    for lead in get_database()["leads"].find(q).limit(2000):
        lid = public_id(lead)
        card = {k: lead.get(k) for k in BOARD_FIELDS}
        card["id"] = lid
        card["next_meeting"] = next_meeting.get(lid)
        columns[stage_of(lead)].append(to_jsonable(card))
    for cards in columns.values():
        cards.sort(key=lambda c: -(c.get("last_reply_at") or c.get("last_contacted_at") or 0))
    return {"stages": STAGES, "columns": columns}


@router.patch("/board/leads/{lead_id}")
def move_lead(lead_id: str, body: StageIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    if body.stage not in STAGE_STATUS:
        raise HTTPException(400, f"stage must be one of {', '.join(STAGES)}")
    org_id = current_user.org_id
    lead = get_lead_or_404(lead_id, org_id)
    lid = public_id(lead)
    if body.stage == "Meeting booked":
        # dragged here by hand: record the meeting too, so analytics count it
        book(org_id, lead, start=None, end=None, title="Meeting", source="board", user_id=current_user.id)
        return {"id": lid, "stage": body.stage, "status": "Meeting booked"}
    updates = {"status": STAGE_STATUS[body.stage], "stage_changed_at": time.time()}
    if body.stage in ("Won", "Lost"):
        updates.update({"sequence_active": False, "sequence_reason_stopped": body.stage.lower()})
        stop_sequence(org_id, lid, body.stage.lower())
    get_database()["leads"].update_one({"_id": lead["_id"]}, {"$set": updates})
    if body.stage in ("Won", "Lost"):
        record_event(org_id, body.stage.lower(), lead_id=lid, campaign_id=lead.get("campaign_id"),
                     variant=lead.get("sent_variant"), dedupe_key=f"{body.stage.lower()}:{lid}")
    get_database()["audit_logs"].insert_one({"org_id": org_id, "user_id": current_user.id, "action": "move_lead",
                                             "resource": f"lead/{lid}", "metadata": {"stage": body.stage},
                                             "timestamp": datetime.utcnow()})
    return {"id": lid, "stage": body.stage, "status": updates["status"]}
