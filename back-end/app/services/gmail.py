# app/services/gmail.py
# Sending from a user's own Gmail / Google Workspace mailbox (decision 1).
#
# The user connects a mailbox once (OAuth, offline access); we keep only the
# encrypted refresh token. Every send asks Google for a short-lived access token
# and calls users.messages.send with a raw RFC 5322 message, so the email goes
# out from their address, lands in their Sent folder and replies come back to
# their inbox. The Java outreach engine sends sequence steps the same way.
import base64
import hashlib
import hmac
import json
import time
import uuid
from email import policy
from email.message import EmailMessage
from email.utils import formataddr, formatdate
from urllib.parse import urlencode

import requests

from app.core import config
from app.db import get_database
from app.services import mailbox_crypto

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"
# gmail.send to send; gmail.readonly to see replies in the threads we started
SCOPES = ["openid", "email", "https://www.googleapis.com/auth/gmail.send",
          "https://www.googleapis.com/auth/gmail.readonly"]
STATE_MAX_AGE = 600


class GmailError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False, reconnect: bool = False):
        super().__init__(message)
        self.retryable = retryable
        self.reconnect = reconnect


def mailboxes_col():
    return get_database()["mailboxes"]


def redirect_uri() -> str:
    return f"{config.BACKEND_PUBLIC_URL.rstrip('/')}/mailboxes/google/callback"


# ---- OAuth state: signed, so the callback needs no server session ------------

def _sign(payload: str) -> str:
    return hmac.new(config.MAILBOX_STATE_KEY.encode(), f"mbx|{payload}".encode(), hashlib.sha256).hexdigest()[:32]


def make_state(org_id: str, user_id: str, now: float | None = None) -> str:
    payload = base64.urlsafe_b64encode(json.dumps(
        {"o": org_id, "u": user_id, "t": int(now or time.time()), "n": uuid.uuid4().hex[:8]}).encode()).decode()
    return f"{payload}.{_sign(payload)}"


def read_state(state: str, now: float | None = None) -> dict | None:
    try:
        payload, sig = state.rsplit(".", 1)
        if not hmac.compare_digest(sig, _sign(payload)):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload))
    except (ValueError, json.JSONDecodeError):
        return None
    if (now or time.time()) - data.get("t", 0) > STATE_MAX_AGE:
        return None
    return data


def consent_url(state: str, login_hint: str | None = None) -> str:
    q = {"client_id": config.GOOGLE_CLIENT_ID, "redirect_uri": redirect_uri(), "response_type": "code",
         "scope": " ".join(SCOPES), "access_type": "offline", "prompt": "consent",
         "include_granted_scopes": "true", "state": state}
    if login_hint:
        q["login_hint"] = login_hint
    return f"{AUTH_URL}?{urlencode(q)}"


def exchange_code(code: str) -> dict:
    r = requests.post(TOKEN_URL, data={"code": code, "client_id": config.GOOGLE_CLIENT_ID,
                                       "client_secret": config.GOOGLE_CLIENT_SECRET,
                                       "redirect_uri": redirect_uri(), "grant_type": "authorization_code"}, timeout=20)
    if r.status_code != 200:
        raise GmailError(f"Google refused the code: {r.text[:200]}")
    return r.json()


def userinfo(access_token: str) -> dict:
    r = requests.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}, timeout=20)
    if r.status_code != 200:
        raise GmailError("Could not read the Google account's email address")
    return r.json()


def revoke(refresh_token: str) -> None:
    try:
        requests.post(REVOKE_URL, data={"token": refresh_token}, timeout=10)
    except requests.RequestException:
        pass  # best effort; the token is deleted on our side either way


# ---- tokens --------------------------------------------------------------------

_access_cache: dict[str, tuple[str, float]] = {}


def access_token(mailbox: dict) -> str:
    cached = _access_cache.get(mailbox["id"])
    if cached and cached[1] > time.time() + 60:
        return cached[0]
    refresh = mailbox_crypto.decrypt(mailbox["refresh_token_enc"])
    try:
        r = requests.post(TOKEN_URL, data={"client_id": config.GOOGLE_CLIENT_ID,
                                           "client_secret": config.GOOGLE_CLIENT_SECRET,
                                           "refresh_token": refresh, "grant_type": "refresh_token"}, timeout=20)
    except requests.RequestException as e:
        raise GmailError(f"Google unreachable: {e}", retryable=True) from e
    if r.status_code != 200:
        if "invalid_grant" in r.text:
            mailboxes_col().update_one({"id": mailbox["id"]}, {"$set": {"status": "reconnect",
                                                                        "last_error": "access revoked or expired"}})
            raise GmailError("Gmail access was revoked or expired; reconnect the mailbox in Settings", reconnect=True)
        raise GmailError(f"token refresh failed: HTTP {r.status_code}", retryable=r.status_code >= 500)
    data = r.json()
    _access_cache[mailbox["id"]] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
    return data["access_token"]


def find_mailbox(org_id: str, email: str) -> dict | None:
    if not email:
        return None
    return mailboxes_col().find_one({"org_id": org_id, "email": email.strip().lower(), "provider": "gmail"})


# ---- sending ---------------------------------------------------------------------

def build_message(*, from_email: str, from_name: str, to_email: str, subject: str, body: str,
                  in_reply_to: str | None = None, references: list[str] | None = None,
                  headers: dict[str, str] | None = None) -> tuple[bytes, str]:
    """Plain-text RFC 5322 message. Returns (bytes, our Message-ID)."""
    domain = from_email.rsplit("@", 1)[-1]
    message_id = f"<{uuid.uuid4().hex}@{domain}>"
    # long lines stay unfolded (unsubscribe URLs), CRLF as RFC 5322 wants
    msg = EmailMessage(policy=policy.SMTP.clone(max_line_length=998))
    msg["From"] = formataddr((from_name, from_email)) if from_name else from_email
    msg["To"] = to_email
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = message_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = " ".join([*(references or []), in_reply_to][-10:])
    for k, v in (headers or {}).items():
        msg[k] = v
    msg.set_content(body)
    return msg.as_bytes(), message_id


def send(mailbox: dict, *, to_email: str, subject: str, body: str, thread_id: str | None = None,
         in_reply_to: str | None = None, references: list[str] | None = None,
         headers: dict[str, str] | None = None) -> dict:
    """Returns {"id", "thread_id", "message_id"}."""
    raw, message_id = build_message(from_email=mailbox["email"], from_name=mailbox.get("name", ""),
                                    to_email=to_email, subject=subject, body=body, in_reply_to=in_reply_to,
                                    references=references, headers=headers)
    payload = {"raw": base64.urlsafe_b64encode(raw).decode()}
    if thread_id:
        payload["threadId"] = thread_id
    try:
        r = requests.post(f"{GMAIL_API}/messages/send", json=payload, timeout=30,
                          headers={"Authorization": f"Bearer {access_token(mailbox)}"})
    except requests.RequestException as e:
        raise GmailError(f"Gmail unreachable: {e}", retryable=True) from e
    if r.status_code != 200:
        retry = r.status_code in (429, 500, 502, 503) or "rateLimitExceeded" in r.text
        raise GmailError(f"Gmail HTTP {r.status_code}: {r.text[:200]}", retryable=retry,
                         reconnect=r.status_code == 401)
    data = r.json()
    return {"id": data.get("id"), "thread_id": data.get("threadId"), "message_id": message_id}
