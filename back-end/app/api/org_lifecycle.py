# app/api/org_lifecycle.py
# The organization's own controls: today's usage against its limits, pausing and
# resuming cold email, how long prospects are kept, and deleting the organization.
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.core import config
from app.core.deps import RoleChecker, get_current_user_with_org
from app.core.limiter import limiter
from app.db import get_database
from app.models.user_model import UserInDB
from app.services import maintenance, org_deletion, org_limits

router = APIRouter(prefix="/orgs", tags=["orgs"])

ADMINS = RoleChecker(["owner", "admin"])
OWNER = RoleChecker(["owner"])


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() + "Z" if d else None


class PauseIn(BaseModel):
    reason: str = Field(default="", max_length=200)


class RetentionIn(BaseModel):
    prospect_days: int = Field(ge=maintenance.MIN_PROSPECT_DAYS, le=3650)


class DeleteIn(BaseModel):
    confirm_name: str = Field(max_length=200)


@router.get("/status")
def status(current_user: UserInDB = Depends(get_current_user_with_org)):
    org_id = current_user.org_id
    org = org_limits.get_org(org_id)
    paused = org.get("sending_paused")
    return {
        "name": org.get("name", ""),
        "sending_paused": {"at": _iso(paused.get("at")), "reason": paused.get("reason", ""),
                           "automatic": paused.get("by") == "auto"} if paused else None,
        "limits": {k: {"used": org_limits.used(org_id, k), "limit": org_limits.cap(org, k)} for k in config.ORG_LIMITS},
        "prospect_retention_days": maintenance.prospect_days(org_id),
        "delete_after": _iso(org.get("delete_after")),
        "deletion_grace_days": config.ORG_DELETION_GRACE_DAYS,
    }


@router.post("/sending/pause")
def pause(body: PauseIn, current_user: UserInDB = Depends(ADMINS)):
    org_limits.pause_sending(current_user.org_id, body.reason.strip() or "Paused by an admin.", current_user.id)
    return status(current_user)


@router.post("/sending/resume")
def resume(current_user: UserInDB = Depends(ADMINS)):
    org_limits.resume_sending(current_user.org_id, current_user.id)
    return status(current_user)


@router.put("/retention")
def set_retention(body: RetentionIn, current_user: UserInDB = Depends(ADMINS)):
    db, now = get_database(), datetime.utcnow()
    db["outreach_settings"].update_one(
        {"org_id": current_user.org_id},
        {"$set": {"prospect_retention_days": body.prospect_days, "updated_at": now},
         "$setOnInsert": {"org_id": current_user.org_id}}, upsert=True)
    db["audit_logs"].insert_one({"org_id": current_user.org_id, "user_id": current_user.id,
                                 "action": "retention_changed", "resource": "organization",
                                 "metadata": {"prospect_days": body.prospect_days}, "timestamp": now})
    return status(current_user)


@router.post("/deletion")
@limiter.limit("5/minute")
def request_deletion(request: Request, body: DeleteIn, current_user: UserInDB = Depends(OWNER)):
    """Schedule the organization for deletion. Cold email stops now; everything is
    deleted after the grace period unless an owner cancels."""
    name = (org_limits.get_org(current_user.org_id).get("name") or "").strip()
    if not name or body.confirm_name.strip() != name:
        raise HTTPException(400, "Type the organization's name exactly as shown to confirm")
    org_deletion.schedule(current_user.org_id, current_user.id)
    return status(current_user)


@router.delete("/deletion")
def cancel_deletion(current_user: UserInDB = Depends(OWNER)):
    if not org_deletion.cancel(current_user.org_id, current_user.id):
        raise HTTPException(409, "There is no scheduled deletion to cancel")
    return status(current_user)
