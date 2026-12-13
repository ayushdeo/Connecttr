# app/services/sequence_writer.py
# AI drafts for a whole sequence (step 1 + follow-ups) and for the answer to a
# prospect's reply. Everything here is a draft: a person approves it first.
import logging
from datetime import date

from app.services.llm import run_task
from app.services.llm.schemas import ReplyDraft, SequenceDraft

log = logging.getLogger("nexus")

SYSTEM = "You write short, honest B2B emails. Output strict JSON. No markdown. No commentary."

DEFAULT_DELAYS = [0, 3, 4]

_FIX_BODY = "Hi there, I saw your recent post about the launch and thought we could help with photos delivered in 48 hours."
SEQUENCE_FIXTURE = {"steps": [
    {"subject": "Photos for your launch", "body": _FIX_BODY + " Worth a quick chat?", "delay_days": 0},
    {"subject": "Re: Photos for your launch", "body": "Hi again, one example: a launch shoot we turned around in two days. Happy to send it over?", "delay_days": 3},
    {"subject": "Re: Photos for your launch", "body": "Last note from me. If launch photos aren't a priority right now, no problem at all.", "delay_days": 4},
]}
REPLY_FIXTURE = {"subject": "Re: Photos for your launch",
                 "body": "Great to hear from you. Here's my calendar, pick any time that suits: {booking}",
                 "follow_up_date": "", "referral_name": "", "referral_email": ""}


def _context(brief: dict, lead: dict) -> str:
    services = brief.get("services") or "N/A"
    if isinstance(services, list):
        services = "; ".join(services)
    signal = lead.get("evidence") or lead.get("snippet") or lead.get("signal") or "N/A"
    return f"""WHAT WE SELL: {services}
WHO WE HELP: {brief.get('icp_summary') or 'N/A'}

LEAD:
- Name: {lead.get('name') or 'unknown'}
- Role: {lead.get('role') or 'unknown'}
- Company: {lead.get('company') or 'unknown'}
- Why we're writing (what they posted or did): {str(signal)[:600]}"""


def write_sequence(brief: dict, lead: dict, *, steps: int = 3, first_email: dict | None = None,
                   signature: str = "") -> list[dict]:
    """Return `steps` drafts: [{subject, body, delay_days}]. Raises on LLM failure."""
    steps = max(1, min(3, steps))
    given = ""
    if first_email and first_email.get("body"):
        given = f"""
STEP 1 IS ALREADY WRITTEN (keep it exactly, write only the follow-ups):
Subject: {first_email.get('subject', '')}
{first_email['body']}
"""
    user = f"""Write a {steps}-step cold email sequence for this lead.

{_context(brief, lead)}
{given}
Rules:
- Step 1: 70-120 words. Open with the lead's own situation, not with us. One clear ask.
- Follow-ups: 30-70 words each, same thread, subject "Re: <step 1 subject>". Each adds something new
  (an example, a different angle, a simple question). Never write "just following up" or "bumping this".
- The last step closes politely and makes it easy to say no.
- Use only facts given here. Never invent clients, results or numbers.
- No placeholders like [Name]; if the name is unknown, start with "Hi there,".
- Plain text. Do not add a signature or an unsubscribe line; they are added later.
- delay_days: 0 for step 1, then days to wait after the previous step (3-7).

Output ONLY this JSON:
{{"steps": [{{"subject": "...", "body": "...", "delay_days": 0}}, ...]}}"""
    draft = run_task("sequence", SYSTEM, user, SequenceDraft, max_tokens=1500, temperature=0.4,
                     fixture=SEQUENCE_FIXTURE)
    out = [s.model_dump() for s in draft.steps[:steps]]
    if first_email and first_email.get("body"):
        out[0] = {"subject": first_email.get("subject") or out[0]["subject"], "body": first_email["body"], "delay_days": 0}
    for i, s in enumerate(out):
        s["delay_days"] = 0 if i == 0 else (s["delay_days"] or DEFAULT_DELAYS[min(i, 2)])
        if signature and signature.strip() not in s["body"]:
            s["body"] = f"{s['body'].rstrip()}\n\n{signature.strip()}"
    return out


CATEGORY_GOAL = {
    "meeting": "They want to meet. Confirm warmly and give the booking link so they can pick a time. Keep it to 2-3 sentences.",
    "positive": "They're interested. Answer briefly and suggest a short call, with the booking link.",
    "question": "Answer their question using only the facts given. If a fact isn't given, say you'll confirm it. Offer the booking link.",
    "objection": "Acknowledge the objection honestly, give one relevant point, and leave the door open. No pressure.",
    "later": "Thank them and say you'll check back then. Put the date they mentioned in follow_up_date (YYYY-MM-DD); if none, 30 days from today.",
    "referral": "Thank them. Put the person they pointed to in referral_name / referral_email if given. Say you'll reach out to them.",
    "not_interested": "Thank them politely and close. One or two sentences. No sales pitch.",
    "unsubscribe": "Confirm they won't hear from you again. One sentence.",
}


def write_reply(brief: dict, lead: dict, *, category: str, their_reply: str, our_last: str,
                subject: str, booking_url: str = "", signature: str = "", today: date | None = None) -> dict:
    """Draft the answer to a prospect's reply. Raises on LLM failure."""
    goal = CATEGORY_GOAL.get(category, CATEGORY_GOAL["question"])
    booking = booking_url or "(no booking link set: propose two times next week instead)"
    user = f"""Draft our answer to this reply.

{_context(brief, lead)}

OUR LAST EMAIL:
{(our_last or '')[:1200]}

THEIR REPLY (category: {category}):
{(their_reply or '')[:2000]}

GOAL: {goal}
BOOKING LINK: {booking}
TODAY: {(today or date.today()).isoformat()}

Rules: plain text, under 90 words, sound like a person, use only facts given, no signature.
Subject: "Re: " plus the original subject ({subject}).

Output ONLY this JSON:
{{"subject": "...", "body": "...", "follow_up_date": "", "referral_name": "", "referral_email": ""}}"""
    fixture = {**REPLY_FIXTURE, "body": REPLY_FIXTURE["body"].format(booking=booking_url or "next Tuesday or Wednesday?")}
    draft = run_task("reply_draft", SYSTEM, user, ReplyDraft, max_tokens=600, temperature=0.3, fixture=fixture)
    out = draft.model_dump()
    if booking_url and category in ("meeting", "positive", "question") and booking_url not in out["body"]:
        out["body"] = f"{out['body'].rstrip()}\n\nPick a time here: {booking_url}"
    if signature and signature.strip() not in out["body"]:
        out["body"] = f"{out['body'].rstrip()}\n\n{signature.strip()}"
    out["category"] = category
    out["booking_link_included"] = bool(booking_url) and booking_url in out["body"]
    return out
