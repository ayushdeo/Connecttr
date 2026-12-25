# app/core/config.py
# The one place the backend loads its environment.
#
# Import this module before anything that reads os.environ at import time
# (app.main does it first). Values are read once; existing os.getenv() calls
# elsewhere keep working because load_dotenv() fills os.environ.
#
# ENV=dev  -> localhost defaults, non-secure Lax cookies, insecure secrets allowed
# ENV=prod -> (default) secure cross-site cookies, startup fails on default secrets
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
# Tests set CONNECTTR_SKIP_DOTENV so a developer's real .env (keys, ENV=dev) never leaks in
if not os.getenv("CONNECTTR_SKIP_DOTENV"):
    load_dotenv(BACKEND_DIR / ".env")


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


def _list(name: str) -> list[str]:
    return [v.strip().lower() for v in os.getenv(name, "").split(",") if v.strip()]


# --- Environment -------------------------------------------------------------
# Default is prod so a deploy that forgets ENV never gets dev-grade cookies.
ENV = os.getenv("ENV", "prod").strip().lower()
IS_PROD = ENV != "dev"

FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN") or ("" if IS_PROD else "http://localhost:3000")
BACKEND_PUBLIC_URL = os.getenv("BACKEND_PUBLIC_URL") or ("" if IS_PROD else "http://localhost:8000")
# Make the defaults visible to modules that still call os.getenv directly.
os.environ.setdefault("FRONTEND_ORIGIN", FRONTEND_ORIGIN)
os.environ.setdefault("BACKEND_PUBLIC_URL", BACKEND_PUBLIC_URL)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO" if IS_PROD else "DEBUG").upper()

# --- Secrets -----------------------------------------------------------------
_DEFAULT_SECRET_KEY = "supersecretkey_change_me_in_production"
_DEFAULT_API_SECRET = "change_me_in_prod"
SECRET_KEY = os.getenv("SECRET_KEY") or _DEFAULT_SECRET_KEY
API_SECRET = os.getenv("API_SECRET") or _DEFAULT_API_SECRET


def _derive(purpose: str) -> str:
    """A separate key per purpose from SECRET_KEY (HKDF-SHA256, RFC 5869), so
    learning one of them reveals neither SECRET_KEY nor the others."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=f"connecttr/{purpose}/v1".encode()).derive(SECRET_KEY.encode()).hex()


# One key per job. JWT_KEY and UNSUBSCRIBE_KEY can also be set on their own, which
# makes them independent of SECRET_KEY: a leaked SECRET_KEY then can't be used to
# forge sign-ins, and changing it doesn't break unsubscribe links already sent.
JWT_KEY = os.getenv("JWT_KEY") or _derive("jwt")
UNSUBSCRIBE_KEY = os.getenv("UNSUBSCRIBE_KEY") or _derive("unsubscribe")
# Retired unsubscribe keys (comma-separated): links signed with them keep working
UNSUBSCRIBE_KEYS_OLD = [k.strip() for k in os.getenv("UNSUBSCRIBE_KEYS_OLD", "").split(",") if k.strip()]
OAUTH_SESSION_KEY = _derive("oauth-session")
MAILBOX_STATE_KEY = _derive("mailbox-state")
# Encrypts connected mailboxes' Google refresh tokens (AES-256-GCM). 32 random
# bytes, base64. The outreach engine needs the same value to send.
MAILBOX_TOKEN_KEY = os.getenv("MAILBOX_TOKEN_KEY", "").strip()
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")

# --- Webhooks ------------------------------------------------------------------
# Postmark sends HTTP basic auth if the webhook URL contains credentials:
#   https://<user>:<password>@api.example.com/emailhub/webhooks/postmark/inbound
POSTMARK_WEBHOOK_USER = os.getenv("POSTMARK_WEBHOOK_USER", "postmark")
POSTMARK_WEBHOOK_PASSWORD = os.getenv("POSTMARK_WEBHOOK_PASSWORD", "")

# --- Access / signup ---------------------------------------------------------
# SIGNUP_MODE=invite : only invited emails (and BOOTSTRAP_ADMIN_EMAILS) can join
# SIGNUP_MODE=open   : anyone with a Google account gets their own organization
SIGNUP_MODE = os.getenv("SIGNUP_MODE", "invite").strip().lower()
BOOTSTRAP_ADMIN_EMAILS = _list("BOOTSTRAP_ADMIN_EMAILS")


def can_self_signup(email: str | None) -> bool:
    """True if a user with no invite may create their own organization."""
    if not email:
        return False
    return SIGNUP_MODE == "open" or email.strip().lower() in BOOTSTRAP_ADMIN_EMAILS


# --- Cookies -----------------------------------------------------------------
# Prod default: frontend and API on different sites (Fargate + CloudFront), so
# cookies must be SameSite=None; Secure. The single-box deploy serves both from
# one origin and sets COOKIE_SAMESITE=lax, which also blocks cross-site requests
# from carrying the session (D2). Dev runs on http://localhost with Lax.
COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "none").strip().lower()


def auth_cookie_kwargs() -> dict:
    if IS_PROD:
        return {"httponly": True, "secure": True,
                "samesite": COOKIE_SAMESITE if COOKIE_SAMESITE in ("lax", "strict", "none") else "none"}
    return {"httponly": True, "secure": False, "samesite": "lax"}


# "__Host-" makes browsers refuse the cookie unless it is Secure, for this exact host
# and Path=/, so a sibling subdomain can't plant one. It needs HTTPS, so not in dev.
_COOKIE_PREFIX = "__Host-" if IS_PROD else ""
ACCESS_COOKIE = f"{_COOKIE_PREFIX}access_token"
REFRESH_COOKIE = f"{_COOKIE_PREFIX}refresh_token"
OAUTH_COOKIE = f"{_COOKIE_PREFIX}session"
MAILBOX_COOKIE = f"{_COOKIE_PREFIX}mailbox_connect"

ACCESS_COOKIE_MAX_AGE = 30 * 60
REFRESH_COOKIE_MAX_AGE = 30 * 24 * 60 * 60  # signed out after this long without use
SESSION_MAX_DAYS = int(os.getenv("SESSION_MAX_DAYS") or 90)  # and after this long regardless


# --- Limits per organization and day (UTC). An organization document can override
# them: {"limits": {"sends": 500}}. 0 switches a kind off entirely. ----------------
ORG_LIMITS = {
    # cold emails across all mailboxes; the outreach engine reads the same variable
    "sends": int(os.getenv("ORG_DAILY_SENDS") or 200),
    "discoveries": int(os.getenv("ORG_DAILY_DISCOVERIES") or 10),
    # AI jobs a person starts: briefs, sequences (one per lead), drafts, classifications
    "ai": int(os.getenv("ORG_DAILY_AI") or 500),
}

# --- Data retention, in days (0 = keep). Applied by app/services/maintenance.py ---
RETENTION_DAYS = {
    # prospects with no activity; an organization can pick its own in Settings
    "prospects": int(os.getenv("RETENTION_PROSPECTS_DAYS") or 365),
    "candidates": int(os.getenv("RETENTION_CANDIDATES_DAYS") or 90),
    "events": int(os.getenv("RETENTION_EVENTS_DAYS") or 730),
    "audit": int(os.getenv("RETENTION_AUDIT_DAYS") or 365),
}
ORG_DELETION_GRACE_DAYS = int(os.getenv("ORG_DELETION_GRACE_DAYS") or 7)
# The background job that deletes expired data and closed organizations, and checks
# that the engine and backups are alive. On in prod; off in dev unless asked for.
MAINTENANCE_ENABLED = _bool("MAINTENANCE_ENABLED", IS_PROD)

# --- Error alerts (app/services/error_alerts.py) ----------------------------------
ALERT_EMAIL = os.getenv("ALERT_EMAIL", "").strip()
ALERT_WEBHOOK_URL = os.getenv("ALERT_WEBHOOK_URL", "").strip()  # Slack-style: {"text": "..."}


# --- Startup checks ----------------------------------------------------------
def check_startup() -> None:
    """Fail fast in prod on missing or default settings."""
    if not IS_PROD:
        return
    problems = []
    if not FRONTEND_ORIGIN:
        problems.append("FRONTEND_ORIGIN is not set")
    if not BACKEND_PUBLIC_URL:
        problems.append("BACKEND_PUBLIC_URL is not set")
    if SECRET_KEY == _DEFAULT_SECRET_KEY or len(SECRET_KEY) < 32:
        problems.append("SECRET_KEY is unset, the default, or shorter than 32 characters")
    if API_SECRET == _DEFAULT_API_SECRET:
        problems.append("API_SECRET is unset or the default")
    for name in ("JWT_KEY", "UNSUBSCRIBE_KEY"):
        value = os.getenv(name)
        if value and (len(value) < 32 or value == SECRET_KEY):
            problems.append(f"{name} must be at least 32 characters and different from SECRET_KEY")
    if MAILBOX_TOKEN_KEY:
        import base64, binascii
        try:
            if len(base64.b64decode(MAILBOX_TOKEN_KEY + "=" * (-len(MAILBOX_TOKEN_KEY) % 4), altchars=b"-_")) != 32:
                problems.append("MAILBOX_TOKEN_KEY must be 32 bytes, base64-encoded")
        except (binascii.Error, ValueError):
            problems.append("MAILBOX_TOKEN_KEY is not valid base64")
    if os.getenv("POSTMARK_TOKEN") and len(POSTMARK_WEBHOOK_PASSWORD) < 16:
        problems.append("POSTMARK_TOKEN is set but POSTMARK_WEBHOOK_PASSWORD is missing or shorter than 16 characters")
    if problems:
        raise RuntimeError(
            "Refusing to start with ENV=prod: " + "; ".join(problems)
            + ". Set them, or set ENV=dev for local development."
        )
