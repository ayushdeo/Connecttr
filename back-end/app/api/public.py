# app/api/public.py
# The public site's contact form: early access requests, questions, privacy
# requests and security reports. Stored for 12 months (TTL index) and read
# on the Messages page (app/api/site_admin.py).
import logging
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request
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


@router.post("/contact", status_code=201)
@limiter.limit("5/hour")
def contact(request: Request, body: ContactIn):
    if body.website:  # bot: pretend it worked
        return {"ok": True}
    doc = {"id": uuid.uuid4().hex, **body.model_dump(exclude={"website"}), "email": str(body.email).lower(),
           "status": "new", "created_at": datetime.utcnow()}
    get_database()["contact_requests"].insert_one(dict(doc))
    log.info("[contact] new %s request %s", body.topic, doc["id"])  # no personal data in logs
    return {"ok": True}
