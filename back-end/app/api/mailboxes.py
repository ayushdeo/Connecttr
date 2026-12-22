# app/api/mailboxes.py
# Connect a Gmail / Google Workspace mailbox to send from (decision 1).
#
#   GET  /mailboxes/google/connect   -> Google consent screen (gmail.send + gmail.readonly)
#   GET  /mailboxes/google/callback  -> store the encrypted refresh token, add the
#                                       address as a sender, back to Settings
#   GET  /mailboxes                  -> the org's connected mailboxes
#   DELETE /mailboxes/{id}           -> revoke at Google and forget it
import hmac
import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.core import config
from app.core.deps import RoleChecker, get_current_user_with_org
from app.core.limiter import limiter
from app.models.user_model import UserInDB
from app.services import gmail, mailbox_crypto
from app.services import outreach_settings as ost

log = logging.getLogger("nexus")
router = APIRouter(prefix="/mailboxes", tags=["mailboxes"])


def _settings_url(status: str) -> str:
    return f"{(config.FRONTEND_ORIGIN or '').rstrip('/')}/settings?mailbox={status}"


def _public(m: dict) -> dict:
    return {"id": m["id"], "email": m["email"], "name": m.get("name", ""), "provider": m["provider"],
            "status": m.get("status", "active"), "last_error": m.get("last_error"),
            "connected_at": m["connected_at"].isoformat() + "Z" if m.get("connected_at") else None}


@router.get("")
def list_mailboxes(current_user: UserInDB = Depends(get_current_user_with_org)):
    return [_public(m) for m in gmail.mailboxes_col().find({"org_id": current_user.org_id}).sort("email", 1)]


@router.get("/google/connect")
@limiter.limit("10/minute")
def connect(request: Request, current_user: UserInDB = Depends(get_current_user_with_org)):
    # a browser navigation: problems go back to Settings as a message, not as JSON
    if not (config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET):
        log.error("[mailboxes] GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET not set")
        return RedirectResponse(_settings_url("not_configured"), status_code=302)
    try:
        mailbox_crypto._key()
    except mailbox_crypto.MailboxKeyError as e:
        log.error("[mailboxes] %s", e)
        return RedirectResponse(_settings_url("not_configured"), status_code=302)
    # The state goes to Google and also into a cookie. Without the cookie, someone could
    # send their own consent link to a victim, whose mailbox would join the sender's org.
    state = gmail.make_state(current_user.org_id, current_user.id)
    response = RedirectResponse(gmail.consent_url(state, current_user.email), status_code=302)
    response.set_cookie(config.MAILBOX_COOKIE, state, max_age=gmail.STATE_MAX_AGE, httponly=True,
                        secure=config.IS_PROD, samesite="lax")
    return response


@router.get("/google/callback", include_in_schema=False)
@limiter.limit("10/minute")
def callback(request: Request, state: str = "", code: str = "", error: str = ""):
    data = gmail.read_state(state)
    started_here = hmac.compare_digest(request.cookies.get(config.MAILBOX_COOKIE, "").encode(), state.encode())
    if not data or not started_here:
        return RedirectResponse(_settings_url("expired"), status_code=302)
    if error or not code:
        return RedirectResponse(_settings_url("cancelled"), status_code=302)
    try:
        tokens = gmail.exchange_code(code)
        granted = set((tokens.get("scope") or "").split())
        if "https://www.googleapis.com/auth/gmail.send" not in granted:
            return RedirectResponse(_settings_url("missing_scope"), status_code=302)
        if not tokens.get("refresh_token"):
            return RedirectResponse(_settings_url("no_refresh_token"), status_code=302)
        info = gmail.userinfo(tokens["access_token"])
    except gmail.GmailError as e:
        log.warning("[mailboxes] connect failed: %s", e)
        return RedirectResponse(_settings_url("failed"), status_code=302)

    email = (info.get("email") or "").strip().lower()
    if not email or not info.get("email_verified", True):
        return RedirectResponse(_settings_url("failed"), status_code=302)
    org_id, now = data["o"], datetime.utcnow()
    col = gmail.mailboxes_col()
    existing = col.find_one({"org_id": org_id, "email": email, "provider": "gmail"})
    doc = {"org_id": org_id, "email": email, "provider": "gmail", "name": info.get("name") or "",
           "refresh_token_enc": mailbox_crypto.encrypt(tokens["refresh_token"]),
           "scopes": sorted(granted), "status": "active", "last_error": None,
           "can_read_replies": "https://www.googleapis.com/auth/gmail.readonly" in granted,
           "connected_by": data["u"], "connected_at": now, "updated_at": now}
    if existing:
        col.update_one({"_id": existing["_id"]}, {"$set": doc})
        gmail._access_cache.pop(existing["id"], None)
    else:
        col.insert_one({**doc, "id": uuid.uuid4().hex})

    # the mailbox becomes a sender identity for the org (F7)
    senders = ost.get_settings(org_id)["senders"]
    if not any((s.get("email") or "").lower() == email for s in senders):
        ost.save_settings(org_id, {"senders": [*senders, {"name": doc["name"], "email": email}]})
    return RedirectResponse(_settings_url("connected"), status_code=302)


@router.delete("/{mailbox_id}")
def disconnect(mailbox_id: str, current_user: UserInDB = Depends(RoleChecker(["owner", "admin"]))):
    col = gmail.mailboxes_col()
    m = col.find_one({"id": mailbox_id, "org_id": current_user.org_id})
    if not m:
        raise HTTPException(404, "Mailbox not found")
    try:
        gmail.revoke(mailbox_crypto.decrypt(m["refresh_token_enc"]))
    except Exception:  # undecryptable token (key rotated): just forget it
        pass
    col.delete_one({"_id": m["_id"]})
    gmail._access_cache.pop(m["id"], None)
    senders = [s for s in ost.get_settings(current_user.org_id)["senders"] if (s.get("email") or "").lower() != m["email"]]
    ost.save_settings(current_user.org_id, {"senders": senders})
    return {"ok": True}
