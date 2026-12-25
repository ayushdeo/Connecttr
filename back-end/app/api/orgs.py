from fastapi import APIRouter, HTTPException, Depends, Body
from datetime import datetime, timedelta
import secrets, os
import logging
from bson import ObjectId

logger = logging.getLogger(__name__)

from app.db import (
    get_users_collection, get_orgs_collection, get_invites_collection, 
    get_alerts_collection, get_database, get_audit_collection
)
from app.core.tenancy import to_jsonable
from app.core.deps import get_current_user_with_org, RoleChecker
from app.models.user_model import UserInDB
from app.models.invite_model import OrgInvite
from app.core.limiter import limiter
from app.services import sessions
from fastapi import Request

# For now, we'll assume we can use it or extend it.

router = APIRouter(prefix="/orgs", tags=["orgs"])

# S4: the only roles that exist. "owner" is never granted by invite; it moves
# only through an ownership transfer by the current owner.
ROLES = ("owner", "admin", "member")
INVITE_ROLES_BY_INVITER = {"owner": {"admin", "member"}, "admin": {"member"}}


def _invite_link(token: str) -> str:
    return f"{(os.getenv('FRONTEND_ORIGIN') or '').rstrip('/')}/login?invite={token}"


def _fresh_link(invites_coll, invite: dict) -> str:
    """The invite's link. An expired one gets a new token and another 7 days."""
    if invite.get("expires_at") and invite["expires_at"] < datetime.utcnow():
        fresh = {"token": secrets.token_urlsafe(32), "expires_at": datetime.utcnow() + timedelta(days=7)}
        invites_coll.update_one({"_id": invite["_id"]}, {"$set": fresh})
        invite = {**invite, **fresh}
    return _invite_link(invite["token"])

# --- Members ---

@router.get("/members")
def list_members(
    current_user: UserInDB = Depends(get_current_user_with_org),
    _ = Depends(RoleChecker(["owner", "admin"]))
):
    users_coll = get_users_collection()
    members = []
    for u in users_coll.find({"org_id": current_user.org_id}):
        u["id"] = str(u["_id"])
        u.pop("provider_user_id", None)
        members.append(to_jsonable(u))
    return members

@router.patch("/members/{user_id}")
def update_member_role(
    user_id: str, 
    role: str = Body(..., embed=True),
    current_user: UserInDB = Depends(get_current_user_with_org),
    _ = Depends(RoleChecker(["owner"]))
):
    if user_id == current_user.id:
        raise HTTPException(400, "Cannot change your own role")
    if role not in ROLES:
        raise HTTPException(422, f"Role must be one of: {', '.join(ROLES)}")
    
    users_coll = get_users_collection()
    try:
        oid = ObjectId(user_id)
    except:
        raise HTTPException(400, "Invalid ID format")

    member = users_coll.find_one({"_id": oid, "org_id": current_user.org_id})
    if not member:
        raise HTTPException(404, "Member not found")
        
    # Handle ownership transfer
    if role == "owner":
        orgs_coll = get_orgs_collection()
        # Update organization owner
        orgs_coll.update_one(
            {"_id": ObjectId(current_user.org_id)}, 
            {"$set": {"owner_id": user_id}}
        )
        # Demote current owner to admin
        users_coll.update_one(
            {"_id": ObjectId(current_user.id)}, 
            {"$set": {"role": "admin"}}
        )
        # Audit Log for transfer
        get_audit_collection().insert_one({
            "org_id": current_user.org_id,
            "user_id": current_user.id,
            "action": "ownership_transferred",
            "resource": "org",
            "metadata": {"new_owner_id": user_id},
            "timestamp": datetime.utcnow()
        })

    users_coll.update_one({"_id": oid}, {"$set": {"role": role}})
    sessions.audit(current_user.org_id, current_user.id, "role_changed", member_id=user_id, role=role)
    return {"ok": True}

@router.delete("/members/{user_id}")
def remove_member(
    user_id: str,
    current_user: UserInDB = Depends(get_current_user_with_org),
    _ = Depends(RoleChecker(["owner", "admin"]))
):
    if user_id == current_user.id:
        raise HTTPException(400, "Cannot remove yourself")
        
    try:
        oid = ObjectId(user_id)
    except:
        raise HTTPException(400, "Invalid ID format")
        
    users_coll = get_users_collection()
    member = users_coll.find_one({"_id": oid, "org_id": current_user.org_id})
    if not member:
        raise HTTPException(404, "Member not found")
        
    # Check if target is owner?
    if member.get("role") == "owner" and current_user.role != "owner":
        raise HTTPException(403, "Cannot remove an owner")

    # Soft delete or hard delete or just unassign org?
    # Unassign org -> user becomes orphaned.
    users_coll.update_one({"_id": oid}, {"$unset": {"org_id": "", "role": ""}, "$set": {"is_active": False, "removed_at": datetime.utcnow()}})
    ended = sessions.end_all(user_id)
    sessions.audit(current_user.org_id, current_user.id, "member_removed", member_id=user_id, sessions_ended=ended)
    return {"ok": True}

# --- Invites ---

@router.post("/invites")
@limiter.limit("5/minute")
def create_invite(
    request: Request,
    email: str = Body(..., embed=True),
    role: str = Body("member", embed=True),
    current_user: UserInDB = Depends(get_current_user_with_org),
    _ = Depends(RoleChecker(["owner", "admin"]))
):
    email = email.strip().lower()
    allowed = INVITE_ROLES_BY_INVITER.get(current_user.role, set())
    if role not in allowed:
        raise HTTPException(422, f"A {current_user.role} can invite as: {', '.join(sorted(allowed)) or 'nobody'}")

    # Check existing user
    users_coll = get_users_collection()
    if users_coll.find_one({"email": email}):
        # For simplicity: Reject existing users.
        raise HTTPException(400, "User already registered. They must leave their current organization first.")
        
    invites_coll = get_invites_collection()
    # Check pending invite
    existing = invites_coll.find_one({"email": email, "org_id": current_user.org_id, "status": "pending"})
    if existing:
        return {"ok": True, "message": "Invite already pending", "invite_link": _fresh_link(invites_coll, existing)}

    token = secrets.token_urlsafe(32)
    invite = OrgInvite(
        org_id=current_user.org_id,
        email=email,
        role=role,
        token=token,
        expires_at=datetime.utcnow() + timedelta(days=7),
        invited_by_user_id=current_user.id
    )
    
    invites_coll.insert_one(invite.dict(exclude={"id"}))
    
    invite_link = _invite_link(token)

    # Audit Log
    get_audit_collection().insert_one({
        "org_id": current_user.org_id,
        "user_id": current_user.id,
        "action": "invite_created",
        "resource": "org",
        "metadata": {"email": email, "role": role},
        "timestamp": datetime.utcnow()
    })
    logger.info("Invite created", extra={"email": email, "role": role, "org_id": current_user.org_id})
    return {"ok": True, "invite_link": invite_link}

@router.get("/invites")
def list_invites(
    current_user: UserInDB = Depends(get_current_user_with_org),
    _ = Depends(RoleChecker(["owner", "admin"]))
):
    invites_coll = get_invites_collection()
    invites = []
    for doc in invites_coll.find({"org_id": current_user.org_id, "status": "pending"}):
        doc["id"] = str(doc["_id"])
        invites.append(to_jsonable(doc))
    return invites

@router.post("/invites/{invite_id}/link")
@limiter.limit("5/minute")
def invite_link_again(
    request: Request,
    invite_id: str,
    current_user: UserInDB = Depends(get_current_user_with_org),
    _ = Depends(RoleChecker(["owner", "admin"]))
):
    try:
        oid = ObjectId(invite_id)
    except:
        raise HTTPException(400, "Invalid ID format")

    invites_coll = get_invites_collection()
    invite = invites_coll.find_one({"_id": oid, "org_id": current_user.org_id})
    if not invite:
        raise HTTPException(404, "Invite not found")
        
    if invite.get("status") != "pending":
         raise HTTPException(400, f"This invite can't be shared: its status is '{invite.get('status')}'")

    email, invite_link = invite["email"], _fresh_link(invites_coll, invite)

    get_audit_collection().insert_one({
        "org_id": current_user.org_id,
        "user_id": current_user.id,
        "action": "invite_link_copied",
        "resource": "org",
        "metadata": {"invite_id": invite_id, "email": email},
        "timestamp": datetime.utcnow()
    })
    
    logger.info("Invite link copied", extra={"invite_id": invite_id, "email": email, "org_id": current_user.org_id})
    return {"ok": True, "invite_link": invite_link}

@router.delete("/invites/{invite_id}")
def revoke_invite(
    invite_id: str,
    current_user: UserInDB = Depends(get_current_user_with_org),
    _ = Depends(RoleChecker(["owner", "admin"]))
):
    try:
        oid = ObjectId(invite_id)
    except:
        raise HTTPException(400, "Invalid ID format")
        
    invites_coll = get_invites_collection()
    res = invites_coll.update_one(
        {"_id": oid, "org_id": current_user.org_id},
        {"$set": {"status": "revoked"}}
    )
    if res.modified_count > 0:
        get_audit_collection().insert_one({
            "org_id": current_user.org_id,
            "user_id": current_user.id,
            "action": "invite_revoked",
            "resource": "org",
            "metadata": {"invite_id": invite_id},
            "timestamp": datetime.utcnow()
        })
        logger.info("Invite revoked", extra={"invite_id": invite_id, "org_id": current_user.org_id})
    return {"ok": True}

# --- Usage & Alerts ---

@router.get("/usage")
def get_org_usage(current_user: UserInDB = Depends(get_current_user_with_org)):
    db = get_database()
    usage_stats = db["usage_stats"]
    alerts_coll = get_alerts_collection()
    
    today_str = datetime.utcnow().strftime("%Y-%m-%d")
    month_regex = datetime.utcnow().strftime("%Y-%m")
    
    # Aggregate usage
    # usage_stats keys: emails:{org_id}:{user_id}:{date}
    # We query by org_id and date(s)
    
    # Daily Total
    daily_pipeline = [
        {"$match": {"org_id": current_user.org_id, "date": today_str}},
        {"$group": {"_id": None, "total": {"$sum": "$count"}}}
    ]
    daily_res = list(usage_stats.aggregate(daily_pipeline))
    daily_count = daily_res[0]["total"] if daily_res else 0
    
    # Monthly Total
    # Note: 'date' is string YYYY-MM-DD. Regex match?
    monthly_pipeline = [
        {"$match": {"org_id": current_user.org_id, "date": {"$regex": f"^{month_regex}"}}},
        {"$group": {"_id": None, "total": {"$sum": "$count"}}}
    ]
    monthly_res = list(usage_stats.aggregate(monthly_pipeline))
    monthly_count = monthly_res[0]["total"] if monthly_res else 0
    
    # Alerts (Active/Unread)
    # Let's say last 7 days alerts
    alerts = []
    for a in alerts_coll.find({"org_id": current_user.org_id}).sort("created_at", -1).limit(10):
        a["id"] = str(a["_id"])
        alerts.append(to_jsonable(a))
        
    return {
        "emails_today": daily_count,
        "emails_this_month": monthly_count,
        "daily_limit_per_user": 50, # Static for now, or fetch plan
        "alerts": alerts
    }
