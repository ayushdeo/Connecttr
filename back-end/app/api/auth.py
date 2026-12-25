import os
from bson import ObjectId
from fastapi import APIRouter, Request, Depends, HTTPException, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, RedirectResponse
from authlib.integrations.starlette_client import OAuth
from starlette.config import Config
from app.models.user_model import UserInDB
from app.db import get_users_collection
from app.core.security import create_access_token
from datetime import datetime


import logging
from app.core import config
from app.services import sessions

log = logging.getLogger("nexus")
router = APIRouter(prefix="/auth", tags=["auth"])


def _frontend() -> str:
    return (config.FRONTEND_ORIGIN or "").rstrip("/")


def _set_auth_cookies(response, access_token: str, refresh_token: str) -> None:
    kw = config.auth_cookie_kwargs()
    response.set_cookie(key=config.ACCESS_COOKIE, value=access_token, max_age=config.ACCESS_COOKIE_MAX_AGE, **kw)
    response.set_cookie(key=config.REFRESH_COOKIE, value=refresh_token, max_age=config.REFRESH_COOKIE_MAX_AGE, **kw)


def _clear_auth_cookies(response) -> None:
    # delete_cookie must repeat SameSite/Secure or browsers may keep the cookie (F3)
    kw = config.auth_cookie_kwargs()
    for key in (config.ACCESS_COOKIE, config.REFRESH_COOKIE):
        response.delete_cookie(key, secure=kw["secure"], samesite=kw["samesite"], httponly=True)

# --- OAuth Setup ---
# Authlib requires a config backend, we can use os.environ via Starlette Config
_oauth_env = Config(environ=os.environ)
oauth = OAuth(_oauth_env)

oauth.register(
    name='google',
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={
        'scope': 'openid email profile',
        'prompt': 'select_account',  # force account selection
    }
)

# --- Endpoints ---

from app.core.limiter import limiter

@router.get("/login/google")
@limiter.limit("5/minute")
async def login_google(request: Request):
    """
    Redirects user to Google Login page.
    """
    # Create the redirect URI using env var
    backend_url = os.getenv('BACKEND_PUBLIC_URL')
    if not backend_url:
        raise HTTPException(status_code=500, detail="BACKEND_PUBLIC_URL not configured")
    
    redirect_uri = f"{backend_url.rstrip('/')}/auth/callback/google"
    return await oauth.google.authorize_redirect(request, redirect_uri)


from app.db import get_users_collection, get_orgs_collection, get_audit_collection, get_invites_collection
from app.models.org_model import Organization
from app.core.deps import get_current_user # Usage for logout

@router.get("/callback/google", name="auth_callback_google")
@limiter.limit("5/minute")
async def auth_callback_google(request: Request):
    """
    Callback for Google OAuth. 
    Exchanges code for token, upserts user, creates Org if needed, issues session.
    """
    try:
        # 1. Exchange code for token
        token = await oauth.google.authorize_access_token(request)
        user_info = token.get('userinfo')
        
        if not user_info:
            user_info = await oauth.google.userinfo(token=token)

    except Exception as e:
        log.warning("OAuth callback failed: %s", e)
        return RedirectResponse(url=f"{_frontend()}/login?error=oauth_failed")
    
    # 2. Extract Data
    email = user_info.get("email")
    google_id = user_info.get("sub")
    name = user_info.get("name")
    picture = user_info.get("picture")

    # Accounts are matched by email, so Google must have confirmed the person owns it
    if not email or not google_id or user_info.get("email_verified") is not True:
        log.warning("Sign-in refused: email address not verified by Google")
        return RedirectResponse(url=f"{_frontend()}/login?error=oauth_failed")
    
    # 3. Upsert User & Organization Logic
    users_coll = get_users_collection()
    orgs_coll = get_orgs_collection()
    invites_coll = get_invites_collection()
    
    existing_user = users_coll.find_one({"email": email})
    
    if existing_user:
        user_id = str(existing_user["_id"])
        if not existing_user.get("is_active", True):
            sessions.audit(existing_user.get("org_id"), user_id, "sign_in_refused", reason="account inactive")
            return RedirectResponse(url=f"{_frontend()}/login?error=account_inactive")
        # Same address but another Google account: the address was reassigned to someone
        # else (common at companies). They must not inherit this account.
        if existing_user.get("provider_user_id") not in (None, "", google_id):
            sessions.audit(existing_user.get("org_id"), user_id, "sign_in_refused", reason="different Google account")
            return RedirectResponse(url=f"{_frontend()}/login?error=account_mismatch")
        update_data = {
            "provider_user_id": google_id,
            "name": name, 
            "picture": picture, 
            "last_login": datetime.utcnow()
        }
        
        # 1. Bootstrap/Update org_id and role
        if not existing_user.get("org_id"):
             # Create new organization if missing
             new_org = Organization(name=f"{name}'s Org" if name else "My Organization", owner_id=user_id)
             res_org = orgs_coll.insert_one(new_org.dict(exclude={"id"}))
             org_id = str(res_org.inserted_id)
             update_data["org_id"] = org_id
             update_data["role"] = "owner"
             user_org_id = org_id
        else:
            user_org_id = existing_user["org_id"]
            # 2. Migration safety: If role is missing, set to "owner" if they match org.owner_id
            if not existing_user.get("role"):
                org = orgs_coll.find_one({"_id": ObjectId(user_org_id)})
                if org and org.get("owner_id") == user_id:
                    update_data["role"] = "owner"
                else:
                    update_data["role"] = "member"

        # Update User Record
        users_coll.update_one({"_id": existing_user["_id"]}, {"$set": update_data})
        user_id = str(existing_user["_id"])
        
    else:
        # INVITE-ONLY LOGIC
        # Search for valid invite for this email
        invite = invites_coll.find_one({
            "email": email,
            "status": "pending",
            "expires_at": {"$gt": datetime.utcnow()}
        })
        
        if not invite and not config.can_self_signup(email):
            # Not invited: send the browser back to the app, not to a JSON page (F2)
            return RedirectResponse(url=f"{_frontend()}/login?error=invite_only")

        if invite:
            org_id = invite["org_id"]
            # S4: invites can't grant owner or made-up roles, including old rows
            role = invite.get("role") if invite.get("role") in ("admin", "member") else "member"
        else:
            # Bootstrap admin or open signup: the user gets their own organization.
            # owner_id is filled in once the user row exists.
            new_org = Organization(name=f"{name}'s Org" if name else "My Organization", owner_id="")
            org_id = str(orgs_coll.insert_one(new_org.dict(exclude={"id"})).inserted_id)
            role = "owner"

        # Create User
        user_data = {
            "email": email,
            "name": name,
            "picture": picture,
            "provider_user_id": google_id,
            "role": role,
            "org_id": org_id,
            "is_active": True,
            "created_at": datetime.utcnow()
        }
        res_user = users_coll.insert_one(user_data)
        user_id = str(res_user.inserted_id)

        if invite:
            invites_coll.update_one(
                {"_id": invite["_id"]},
                {"$set": {"status": "accepted", "accepted_at": datetime.utcnow()}}
            )
            audit_action, audit_meta = "invite_accepted", {"invite_id": str(invite["_id"])}
        else:
            orgs_coll.update_one({"_id": ObjectId(org_id)}, {"$set": {"owner_id": user_id}})
            audit_action, audit_meta = "self_signup", {"mode": config.SIGNUP_MODE}

        get_audit_collection().insert_one({
            "org_id": org_id,
            "user_id": user_id,
            "action": audit_action,
            "resource": "auth",
            "metadata": audit_meta,
            "timestamp": datetime.utcnow()
        })

    # 4. Session & Token Issuance
    session_id, refresh_token = sessions.start(
        user_id, request.headers.get("user-agent"), request.client.host if request.client else None)
    access_token = create_access_token(user_id, session_id)
    signed_in = users_coll.find_one({"_id": ObjectId(user_id)}) or {}
    sessions.audit(signed_in.get("org_id"), user_id, "signed_in")

    # 5. Redirect to Frontend with Cookie
    frontend_url = os.getenv("FRONTEND_ORIGIN")
    if not frontend_url:
         raise HTTPException(status_code=500, detail="FRONTEND_ORIGIN not configured")
         
    response = RedirectResponse(url=f"{frontend_url.rstrip('/')}/email-hub")
    
    _set_auth_cookies(response, access_token, refresh_token)
    return response

@router.post("/refresh")
@limiter.limit("60/minute")
async def refresh_token_endpoint(request: Request):
    refresh_token = request.cookies.get(config.REFRESH_COOKIE)
    if not refresh_token:
        raise HTTPException(status_code=401, detail="No refresh token")

    rotated = sessions.rotate(refresh_token)
    user = None
    if rotated and ObjectId.is_valid(rotated[0]["user_id"]):
        user = get_users_collection().find_one({"_id": ObjectId(rotated[0]["user_id"])})
    if not user or not user.get("is_active", True):
        response = JSONResponse(content={"message": "Invalid session"}, status_code=401)
        _clear_auth_cookies(response)
        return response

    session, new_token = rotated
    response = JSONResponse(content={"message": "Token refreshed"})
    access_token = create_access_token(session["user_id"], str(session["_id"]))
    if new_token:
        _set_auth_cookies(response, access_token, new_token)
    else:  # another tab just rotated it: the browser already has the new refresh cookie
        response.set_cookie(key=config.ACCESS_COOKIE, value=access_token, max_age=config.ACCESS_COOKIE_MAX_AGE,
                            **config.auth_cookie_kwargs())
    return response

@router.get("/me")
async def read_users_me(request: Request):
    # Re-using the dependency logic below
    user = await get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return {"user": {**jsonable_encoder(user), "site_admin": config.is_site_admin(user.email)}}

@router.post("/logout")
async def logout(request: Request):
    refresh_token = request.cookies.get(config.REFRESH_COOKIE)
    if refresh_token:
        sessions.end_by_token(refresh_token)
    response = JSONResponse(content={"message": "Logged out"})
    _clear_auth_cookies(response)
    return response


# --- Where am I signed in? ---------------------------------------------------

@router.get("/sessions")
def list_sessions(request: Request, current_user: UserInDB = Depends(get_current_user)):
    return sessions.listing(current_user.id, request.state.session_id)


@router.delete("/sessions/{session_id}")
def end_session(session_id: str, current_user: UserInDB = Depends(get_current_user)):
    if not sessions.end(session_id, current_user.id):
        raise HTTPException(404, "That session has already ended")
    sessions.audit(current_user.org_id, current_user.id, "session_ended")
    return {"ok": True}


@router.post("/sessions/end-others")
def end_other_sessions(request: Request, current_user: UserInDB = Depends(get_current_user)):
    count = sessions.end_all(current_user.id, keep=request.state.session_id)
    sessions.audit(current_user.org_id, current_user.id, "other_sessions_ended", count=count)
    return {"ended": count}
