import os, requests, uuid


POSTMARK_TOKEN = os.getenv("POSTMARK_TOKEN")          # Server token
POSTMARK_STREAM = os.getenv("POSTMARK_BROADCAST")     # e.g., "broadcast"
INBOUND_DOMAIN = os.getenv("INBOUND_DOMAIN")          # e.g., "reply.yourdomain.com"


class PostmarkError(RuntimeError): ...

def send_postmark_email(*, campaign_id: str, lead_id: str,
                        to_email: str, from_email: str,
                        subject: str, text_body: str,
                        html_body: str | None = None, extra_headers: list[dict] | None = None,
                        track: bool = False, in_reply_to: str | None = None,
                        references: list[str] | None = None) -> dict:
    """Send one email. The result is Postmark's JSON plus "RfcMessageId", the
    Message-ID header we set, so a later email can reply to this one."""
    if not (POSTMARK_TOKEN and POSTMARK_STREAM and INBOUND_DOMAIN):
        raise PostmarkError("Missing POSTMARK_TOKEN/POSTMARK_BROADCAST/INBOUND_DOMAIN")

    reply_to = f"r+{campaign_id}.{lead_id}@{INBOUND_DOMAIN}"
    domain = from_email.rsplit("@", 1)[-1].strip() if "@" in from_email else INBOUND_DOMAIN
    rfc_message_id = f"<{uuid.uuid4().hex}@{domain}>"
    thread_headers = [{"Name": "Message-ID", "Value": rfc_message_id}]
    if in_reply_to:
        # Follow-ups and answers point at the earlier email, so clients keep one conversation
        chain = [*(references or []), in_reply_to][-10:]
        thread_headers += [{"Name": "In-Reply-To", "Value": in_reply_to},
                           {"Name": "References", "Value": " ".join(chain)}]
    payload = {
        "From": from_email,
        "To": to_email,
        "ReplyTo": reply_to,
        "Subject": subject,
        "TextBody": text_body,
        "HtmlBody": html_body or None,
        "MessageStream": POSTMARK_STREAM,
        "Headers": [
            {"Name": "X-Campaign-ID", "Value": campaign_id},
            {"Name": "X-Lead-ID", "Value": lead_id},
            {"Name": "X-Message-UUID", "Value": uuid.uuid4().hex},
            *thread_headers,
            *(extra_headers or []),
        ],
        # Off unless the org turned tracking on (Settings → Outreach)
        "TrackOpens": bool(track),
        "TrackLinks": "HtmlAndText" if track else "None",
    }
    r = requests.post(
        "https://api.postmarkapp.com/email",
        headers={"X-Postmark-Server-Token": POSTMARK_TOKEN, "Content-Type": "application/json"},
        json=payload, timeout=30
    )
    if r.status_code >= 300:
        raise PostmarkError(f"HTTP {r.status_code}: {r.text[:300]}")
    return {**r.json(), "RfcMessageId": rfc_message_id}

