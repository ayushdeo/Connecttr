# app/api/site_admin.py
# For the people who run this Connecttr, not for customers: contact form messages.
# Access is BOOTSTRAP_ADMIN_EMAILS. An organization's owner is a customer, so being
# an owner or admin of one gives nothing here.
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.core import config
from app.core.deps import get_current_user
from app.db import get_database
from app.models.user_model import UserInDB

router = APIRouter(prefix="/site-admin", tags=["site-admin"])


def require_site_admin(user: UserInDB = Depends(get_current_user)) -> UserInDB:
    if not config.is_site_admin(user.email):
        raise HTTPException(404, "Not found")
    return user


@router.get("/contact-requests")
def contact_requests(_: UserInDB = Depends(require_site_admin)):
    rows = get_database()["contact_requests"].find({}, {"_id": 0}).sort("created_at", -1).limit(200)
    # stored in UTC without a zone: say so, or browsers read it as local time
    return [{**r, "created_at": r["created_at"].isoformat() + "Z"} for r in rows]


class StatusIn(BaseModel):
    status: Literal["new", "done"]


@router.patch("/contact-requests/{request_id}")
def set_status(request_id: str, body: StatusIn, _: UserInDB = Depends(require_site_admin)):
    done = get_database()["contact_requests"].update_one({"id": request_id}, {"$set": {"status": body.status}})
    if not done.matched_count:
        raise HTTPException(404, "Message not found")
    return {"ok": True, "status": body.status}
