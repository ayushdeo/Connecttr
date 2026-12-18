# app/services/outreach_settings.py
# Per-org outreach settings: who can send (sender identities, F7), the postal
# address every cold email must carry, the booking link used in reply drafts,
# and the signed unsubscribe links the footer points to.
import hashlib
import hmac
import re
import secrets
from datetime import datetime

from app.core import config
from app.db import get_database

DEFAULTS = {
    "senders": [],          # [{"name": "...", "email": "..."}]
    "postal_address": "",
    "booking_url": "",      # Cal.com / Calendly link, used in reply drafts
    "company_name": "",
    "signature": "",
    # Open/click tracking (Postmark only; Gmail sends never carry it). Off unless
    # an admin turns it on: it is personal data about the recipient.
    "track_engagement": False,
}

# A first email may not dress up as a reply or forward (CAN-SPAM: deceptive subject lines)
_FAKE_THREAD = re.compile(r"^\s*(re|fwd?|fw|aw|wg|tr|rv|sv|vs)\s*(\[\d+\])?\s*:", re.I)


def subject_problem(subject: str) -> str | None:
    if _FAKE_THREAD.match(subject or ""):
        return "A first email can't start with “Re:” or “Fwd:”: it isn't a reply. Edit the subject line."
    return None


def strip_fake_thread(subject: str) -> str:
    """For AI drafts: drop a leading Re:/Fwd: the model may have added."""
    while _FAKE_THREAD.match(subject or ""):
        subject = _FAKE_THREAD.sub("", subject, count=1).strip()
    return subject


def cold_send_problem(settings: dict) -> str | None:
    """Why this org can't send cold email yet, or None."""
    if not (settings.get("postal_address") or "").strip():
        # CAN-SPAM: every commercial email carries a postal address and an opt-out
        return "Add your postal address in Settings → Outreach before sending cold email"
    if not settings.get("outreach_ack_at"):
        return ("An owner or admin has to accept the outreach rules in Settings → Outreach "
                "before cold email can be sent")
    return None


def settings_col():
    return get_database()["outreach_settings"]


def get_settings(org_id: str) -> dict:
    doc = settings_col().find_one({"org_id": org_id}) or {}
    out = {k: doc.get(k, v) for k, v in DEFAULTS.items()}
    out["booking_webhook_id"] = doc.get("booking_webhook_id", "")
    out["booking_webhook_secret_set"] = bool(doc.get("booking_webhook_secret"))
    out["outreach_ack_at"] = doc["outreach_ack_at"].isoformat() + "Z" if doc.get("outreach_ack_at") else None
    return out


def acknowledge_rules(org_id: str, user_id: str, accepted: bool) -> None:
    """Record (or withdraw) an admin's acceptance of the outreach rules
    (acceptable use policy, lawful basis per recipient)."""
    if accepted:
        update = {"$set": {"outreach_ack_at": datetime.utcnow(), "outreach_ack_by": user_id},
                  "$setOnInsert": {"org_id": org_id}}
    else:
        update = {"$unset": {"outreach_ack_at": "", "outreach_ack_by": ""}, "$setOnInsert": {"org_id": org_id}}
    settings_col().update_one({"org_id": org_id}, update, upsert=True)


def save_settings(org_id: str, changes: dict) -> dict:
    changes = {k: v for k, v in changes.items() if k in DEFAULTS}
    changes["updated_at"] = datetime.utcnow()
    settings_col().update_one({"org_id": org_id}, {"$set": changes, "$setOnInsert": {"org_id": org_id}}, upsert=True)
    return get_settings(org_id)


def ensure_booking_webhook(org_id: str) -> dict:
    """Give the org a webhook id (in the URL) and a signing secret for Cal.com.
    Returns the secret once, when it is created."""
    doc = settings_col().find_one({"org_id": org_id}) or {}
    if doc.get("booking_webhook_id") and doc.get("booking_webhook_secret"):
        return {"webhook_id": doc["booking_webhook_id"], "secret": None}
    hook_id, secret = secrets.token_hex(12), secrets.token_urlsafe(24)
    settings_col().update_one({"org_id": org_id},
                              {"$set": {"booking_webhook_id": hook_id, "booking_webhook_secret": secret},
                               "$setOnInsert": {"org_id": org_id}}, upsert=True)
    return {"webhook_id": hook_id, "secret": secret}


def find_by_webhook_id(hook_id: str) -> dict | None:
    return settings_col().find_one({"booking_webhook_id": hook_id}) if hook_id else None


def sender_allowed(org_id: str, email: str) -> bool:
    senders = get_settings(org_id)["senders"]
    return any((s.get("email") or "").lower() == (email or "").lower() for s in senders)


# ---- unsubscribe links -------------------------------------------------------
# The token is org|lead plus an HMAC, so a link can't be forged or pointed at
# another org's lead, and it needs no database row.

def _sig(payload: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), f"unsub|{payload}".encode(), hashlib.sha256).hexdigest()[:32]


def unsubscribe_token(org_id: str, lead_id: str) -> str:
    payload = f"{org_id}.{lead_id}"
    return f"{payload}.{_sig(payload)}"


def parse_unsubscribe_token(token: str) -> tuple[str, str] | None:
    parts = (token or "").split(".")
    if len(parts) != 3:
        return None
    org_id, lead_id, sig = parts
    if not hmac.compare_digest(sig, _sig(f"{org_id}.{lead_id}")):
        return None
    return org_id, lead_id


def unsubscribe_url(org_id: str, lead_id: str) -> str:
    return f"{config.BACKEND_PUBLIC_URL.rstrip('/')}/u/{unsubscribe_token(org_id, lead_id)}"


def footer(settings: dict, unsub_url: str) -> str:
    """Plain-text footer: who sent it, where they are, how to opt out (CAN-SPAM)."""
    lines = ["", "--"]
    if settings.get("company_name"):
        lines.append(settings["company_name"])
    if settings.get("postal_address"):
        lines.append(settings["postal_address"])
    lines.append(f"Not interested? Unsubscribe: {unsub_url}")
    return "\n".join(lines)
