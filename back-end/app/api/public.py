# app/api/public.py
# The public site's contact form: early access requests, questions, privacy
# requests and security reports. Stored for 12 months (TTL index), optionally
# forwarded by email to CONTACT_NOTIFY_EMAIL through Postmark.
import logging
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Request
from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.limiter import limiter
from app.db import get_database

log = logging.getLogger("nexus")
router = APIRouter(prefix="/public", tags=["public"])

Topic = Literal["access", "sales", "support", "privacy", "security", "investor", "other"]


class ContactIn(BaseModel):
    topic: Topic = "other"
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    company: str = Field(default="", max_length=150)
    company_url: str = Field(default="", max_length=200)  # what they typed; never fetched
    message: str = Field(min_length=10, max_length=4000)
    website: str = Field(default="", max_length=200)  # spam trap; people never see it

    @field_validator("name", "company", "company_url", "message")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


def _notify(doc: dict) -> None:
    import os
    to = os.getenv("CONTACT_NOTIFY_EMAIL", "").strip()
    sender = os.getenv("POSTMARK_FROM_EMAIL", "").strip()
    if not (to and sender and os.getenv("POSTMARK_TOKEN")):
        return
    try:
        import requests
        requests.post("https://api.postmarkapp.com/email", timeout=20, json={
            "From": sender, "To": to, "ReplyTo": doc["email"],
            "Subject": f"[Connecttr contact] {doc['topic']}: {doc['name']}",
            "TextBody": f"{doc['name']} <{doc['email']}> ({', '.join(filter(None, [doc['company'], doc['company_url']])) or 'no company'})\n\n{doc['message']}",
            "MessageStream": "outbound", "TrackOpens": False, "TrackLinks": "None",
        }, headers={"X-Postmark-Server-Token": os.getenv("POSTMARK_TOKEN"), "Accept": "application/json"})
    except Exception as e:  # stored either way; notification is best effort
        log.warning("[contact] notification failed: %s", type(e).__name__)


@router.post("/contact", status_code=201)
@limiter.limit("5/hour")
def contact(request: Request, body: ContactIn, background: BackgroundTasks):
    if body.website:  # bot: pretend it worked
        return {"ok": True}
    doc = {"id": uuid.uuid4().hex, **body.model_dump(exclude={"website"}), "email": str(body.email).lower(),
           "status": "new", "created_at": datetime.utcnow()}
    get_database()["contact_requests"].insert_one(dict(doc))
    log.info("[contact] new %s request %s", body.topic, doc["id"])  # no personal data in logs
    background.add_task(_notify, doc)
    return {"ok": True}
