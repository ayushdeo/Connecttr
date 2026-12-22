# app/api/outreach.py
# Outreach settings (senders, postal address, booking link), the suppression
# list, and the public unsubscribe page every outbound email links to.
import html
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator

from app.core import config
from app.core.deps import RoleChecker, get_current_user_with_org
from app.core.limiter import limiter
from app.db import get_database
from app.models.user_model import UserInDB
from app.services import outreach_settings as ost
from app.services.suppression import suppress

router = APIRouter(tags=["outreach"])
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SenderIn(BaseModel):
    name: str = Field(default="", max_length=100)
    email: str = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip()
        if not EMAIL_RE.match(v):
            raise ValueError("not an email address")
        return v


class SettingsIn(BaseModel):
    senders: list[SenderIn] | None = Field(default=None, max_length=20)
    postal_address: str | None = Field(default=None, max_length=300)
    booking_url: str | None = Field(default=None, max_length=300)
    company_name: str | None = Field(default=None, max_length=120)
    signature: str | None = Field(default=None, max_length=500)
    track_engagement: bool | None = None
    source_notice: bool | None = None
    privacy_url: str | None = Field(default=None, max_length=300)
    # True: an owner/admin accepts the outreach rules (required for cold email)
    accept_outreach_rules: bool | None = None

    @field_validator("booking_url", "privacy_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        if v and (not v.strip().startswith("https://") or len(v.split()) != 1):
            raise ValueError("links must start with https://")
        return v.strip() if v else v


class BlockIn(BaseModel):
    email: str = Field(max_length=254)


@router.get("/outreach/settings")
def read_settings(current_user: UserInDB = Depends(get_current_user_with_org)):
    s = ost.get_settings(current_user.org_id)
    if s.get("booking_webhook_id"):
        s["booking_webhook_url"] = f"{config.BACKEND_PUBLIC_URL.rstrip('/')}/meetings/webhooks/calcom/{s['booking_webhook_id']}"
    return s


@router.put("/outreach/settings")
def write_settings(body: SettingsIn, current_user: UserInDB = Depends(RoleChecker(["owner", "admin"]))):
    changes = body.model_dump(exclude_none=True)
    accept = changes.pop("accept_outreach_rules", None)
    if accept is not None:
        ost.acknowledge_rules(current_user.org_id, current_user.id, accept)
    if "senders" in changes:
        seen, senders = set(), []
        for s in changes["senders"]:
            if s["email"].lower() not in seen:
                seen.add(s["email"].lower())
                senders.append(s)
        changes["senders"] = senders
    return ost.save_settings(current_user.org_id, changes)


@router.post("/outreach/settings/booking-webhook")
def booking_webhook(current_user: UserInDB = Depends(RoleChecker(["owner", "admin"]))):
    """Create the Cal.com webhook URL and signing secret. The secret is shown once."""
    res = ost.ensure_booking_webhook(current_user.org_id)
    return {"url": f"{config.BACKEND_PUBLIC_URL.rstrip('/')}/meetings/webhooks/calcom/{res['webhook_id']}",
            "secret": res["secret"]}


@router.get("/outreach/suppressions")
def list_suppressions(current_user: UserInDB = Depends(get_current_user_with_org)):
    rows = get_database()["suppressions"].find({"org_id": current_user.org_id}).sort("created_at", -1).limit(500)
    return [{"email": r["email"], "reason": r.get("reason", ""),
             "created_at": r["created_at"].isoformat() + "Z" if r.get("created_at") else None} for r in rows]


@router.post("/outreach/suppressions")
def block_address(body: BlockIn, current_user: UserInDB = Depends(get_current_user_with_org)):
    if not EMAIL_RE.match(body.email.strip()):
        raise HTTPException(400, "Not an email address")
    marked = suppress(current_user.org_id, body.email, "blocked")
    return {"ok": True, "leads_marked": marked}


# ---- public unsubscribe page ------------------------------------------------

def _page(title: str, text: str, with_button: bool = False) -> HTMLResponse:
    # no action attribute: post back to this same URL, whatever prefix the proxy adds
    button = '<form method="post"><button type="submit">Unsubscribe</button></form>' if with_button else ""
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title)}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1.5rem;color:#222}}
button{{font:inherit;padding:.6rem 1.2rem;border:0;border-radius:.5rem;background:#5b3a8c;color:#fff;cursor:pointer}}</style>
</head><body><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>{button}</body></html>""")


def _lead_for(token: str) -> tuple[str, dict] | None:
    parsed = ost.parse_unsubscribe_token(token)
    if not parsed:
        return None
    org_id, lead_id = parsed
    lead = get_database()["leads"].find_one({"org_id": org_id, "id": lead_id})
    return (org_id, lead) if lead else None


def _already_deleted() -> HTMLResponse:
    # a genuine link whose prospect was erased or expired
    return _page("Nothing left to unsubscribe", "This sender's record of you has already been deleted from Connecttr.")


@router.get("/u/{token}", include_in_schema=False)
def unsubscribe_page(token: str):
    if ost.parse_unsubscribe_token(token) and not _lead_for(token):
        return _already_deleted()
    if not _lead_for(token):
        return _page("Link not valid", "This unsubscribe link is broken or expired. Reply to the email and ask to be removed.")
    # A GET must not unsubscribe: link scanners open every URL in an email.
    return _page("Unsubscribe", "Click below and you won't get any more emails from this sender.", True)


@router.post("/u/{token}", include_in_schema=False)
@limiter.limit("30/minute")
def unsubscribe(request: Request, token: str):
    """Form button and RFC 8058 one-click (List-Unsubscribe-Post) both land here."""
    found = _lead_for(token)
    if not found and ost.parse_unsubscribe_token(token):
        return _already_deleted()
    if not found:
        return _page("Link not valid", "This unsubscribe link is broken or expired.")
    org_id, lead = found
    suppress(org_id, lead.get("email"), "unsubscribed", lead_id=lead.get("id"), campaign_id=lead.get("campaign_id"))
    return _page("You're unsubscribed", "You won't get any more emails from this sender.")
