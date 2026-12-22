# app/core/webhooks.py
# Authentication for inbound webhooks (S3).
import base64
import hmac

from fastapi import Header, HTTPException

from app.core import config


def verify_postmark_basic_auth(authorization: str | None = Header(None)) -> None:
    """Postmark webhooks must carry the basic-auth credentials configured in
    POSTMARK_WEBHOOK_USER / POSTMARK_WEBHOOK_PASSWORD. In dev with no password
    set the check is skipped so local testing works; prod requires it."""
    password = config.POSTMARK_WEBHOOK_PASSWORD
    if not password:
        if config.IS_PROD:
            raise HTTPException(status_code=503, detail="Webhook auth is not configured")
        return
    if not authorization or not authorization.lower().startswith("basic "):
        raise HTTPException(status_code=401, detail="Missing credentials", headers={"WWW-Authenticate": "Basic"})
    try:
        user, _, given = base64.b64decode(authorization[6:]).decode().partition(":")
    except Exception:
        raise HTTPException(status_code=401, detail="Bad credentials")
    ok_user = hmac.compare_digest(user.encode(), config.POSTMARK_WEBHOOK_USER.encode())
    ok_pass = hmac.compare_digest(given.encode(), password.encode())
    if not (ok_user and ok_pass):
        raise HTTPException(status_code=401, detail="Bad credentials", headers={"WWW-Authenticate": "Basic"})
