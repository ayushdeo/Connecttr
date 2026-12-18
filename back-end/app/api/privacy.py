# app/api/privacy.py
# Requests from the people our customers contact (GDPR Art. 15/17/21, CCPA):
# export everything held about one prospect, or erase it. Owners and admins of
# the org that holds the lead can do both; the person can't log in, so requests
# reach the customer (or us, via the contact form) and are actioned here.
from datetime import datetime

from fastapi import APIRouter, Depends

from app.core.deps import RoleChecker
from app.core.tenancy import get_lead_or_404, public_id, to_jsonable
from app.db import get_database
from app.models.user_model import UserInDB
from app.services.suppression import suppress

router = APIRouter(prefix="/privacy", tags=["privacy"])

# Where a prospect's data lives, keyed by lead id within the org
BY_LEAD = ["emails", "outbound_messages", "events", "meetings"]
HIDDEN = {"_id", "refresh_token_enc", "booking_webhook_secret"}


def _clean(doc: dict) -> dict:
    return to_jsonable({k: v for k, v in doc.items() if k not in HIDDEN})


@router.get("/leads/{lead_id}/export")
def export_lead(lead_id: str, current_user: UserInDB = Depends(RoleChecker(["owner", "admin"]))):
    """Everything Connecttr holds about one prospect, as JSON (access / portability)."""
    org_id = current_user.org_id
    lead = get_lead_or_404(lead_id, org_id)
    lid = public_id(lead)
    db = get_database()
    out = {"generated_at": datetime.utcnow().isoformat() + "Z", "lead": _clean(lead)}
    for col in BY_LEAD:
        out[col] = [_clean(d) for d in db[col].find({"org_id": org_id, "lead_id": lid})]
    email = (lead.get("email") or "").strip().lower()
    out["suppressions"] = [_clean(d) for d in db["suppressions"].find({"org_id": org_id, "email": email})] if email else []
    db["audit_logs"].insert_one({"org_id": org_id, "user_id": current_user.id, "action": "privacy_export",
                                 "resource": f"lead/{lid}", "timestamp": datetime.utcnow()})
    return out


@router.delete("/leads/{lead_id}")
def erase_lead(lead_id: str, keep_opt_out: bool = True,
               current_user: UserInDB = Depends(RoleChecker(["owner", "admin"]))):
    """Erase a prospect and everything linked to them. By default their address
    stays on the do-not-contact list (only the address and the reason), so they
    aren't found and emailed again; pass keep_opt_out=false to drop that too."""
    org_id = current_user.org_id
    lead = get_lead_or_404(lead_id, org_id)
    lid, email = public_id(lead), (lead.get("email") or "").strip().lower()
    db = get_database()
    if email and keep_opt_out:
        suppress(org_id, email, "erasure request", lead_id=lid)
    counts = {}
    for col in BY_LEAD:
        counts[col] = db[col].delete_many({"org_id": org_id, "lead_id": lid}).deleted_count
    # the same person may also sit in discovery results and other campaigns' lead lists
    if email:
        counts["other_leads"] = db["leads"].delete_many({"org_id": org_id, "email": email, "id": {"$ne": lid}}).deleted_count
        counts["candidates"] = db["lead_candidates"].delete_many({"org_id": org_id, "email": email}).deleted_count
    db["leads"].delete_one({"org_id": org_id, "id": lid})
    if email and not keep_opt_out:
        db["suppressions"].delete_many({"org_id": org_id, "email": email})
    db["audit_logs"].insert_one({"org_id": org_id, "user_id": current_user.id, "action": "privacy_erase",
                                 "resource": f"lead/{lid}", "metadata": {"kept_opt_out": keep_opt_out, **counts},
                                 "timestamp": datetime.utcnow()})
    return {"ok": True, "deleted": counts, "kept_opt_out": bool(email and keep_opt_out)}
