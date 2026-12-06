# app/services/email_writer.py
# Three cold-email variants (A/B/C) for one lead, validated against EmailDrafts.
from app.services.llm import run_task, LLMOutputError
from app.services.llm.schemas import EmailDrafts
from app.services.llm_client import LLMConfigError, LLMHTTPError
from app.db import get_database
import logging

log = logging.getLogger("nexus")

TONE_MAP = {
    "Founder": "direct and outcome-focused",
    "Co-Founder": "direct and outcome-focused",
    "CEO": "strategic and high-level",
    "VP": "results-driven and efficient",
    "Manager": "collaborative and practical",
    "Coordinator": "supportive and informative",
    "Freelancer": "peer-to-peer and genuine",
    "Creative": "conversational and respectful of their craft",
}

CTA_MAP = {
    "Founder": "Quick 15-min strategy chat?",
    "Co-Founder": "Quick 15-min strategy chat?",
    "CEO": "Open to a brief conversation?",
    "VP": "Open to a brief conversation?",
    "Freelancer": "Happy to share how we work?",
    "Creative": "Worth a quick chat about your work?",
    "default": "Worth a quick chat?",
}

SYSTEM_PROMPT = "You are an elite B2B cold email strategist. Output strict JSON. No markdown. No commentary."


class WriterError(RuntimeError): ...


_FIXTURE_BODY = ("Hi there, I saw your recent post about the upcoming launch and thought our team could help. "
                 "We cover product launches end to end and deliver edited photos within 48 hours. ")
FIXTURE = {
    "option_a": {"subject": "Photos for your launch", "body": _FIXTURE_BODY + "Worth a quick chat?", "structural_feature": "short subject"},
    "option_b": {"subject": "Who's shooting your launch?", "body": _FIXTURE_BODY + "Open to a short call?", "structural_feature": "question opening"},
    "option_c": {"subject": "Launch coverage, 48h delivery", "body": _FIXTURE_BODY + "Happy to share examples.", "structural_feature": "social proof"},
}


def get_winning_patterns(org_id: str, campaign_id: str) -> str:
    db = get_database()
    col = db["template_performance"]
    best = list(col.find({"org_id": org_id}).sort("conversion_rate", -1).limit(3))
    if not best:
        return "- Conciseness\n- Direct value prop\n- Clear CTA"
    patterns = [f"- {t.get('structural_feature', 'Short subject lines')}" for t in best]
    return "\n".join(set(patterns))


def generate_email_templates(campaign_context: dict, lead: dict, signal: str = "") -> dict:
    org_id = lead.get("org_id", "default")
    campaign_id = campaign_context.get("id", "default")
    role = lead.get("role", "")

    tone_style = TONE_MAP.get(role, "professional and respectful")
    cta = CTA_MAP.get(role, CTA_MAP["default"])
    winning_patterns = get_winning_patterns(org_id, campaign_id)

    user = f"""Generate 3 cold email options.
Tone: {tone_style}

CONTEXT:
- ICP: {campaign_context.get('icp_summary', 'N/A')}
- Value Prop/Services: {campaign_context.get('services', 'N/A')}

LEAD:
- Name: {lead.get('name') or 'unknown'}
- Role: {role or 'unknown'}
- Company: {lead.get('company') or 'unknown'}
- What they posted or did (the reason we're reaching out): {(signal or lead.get('evidence') or lead.get('snippet') or 'N/A')[:600]}

SUCCESSFUL PATTERNS TO BIAS:
{winning_patterns}

SUGGESTED CTA: {cta}

Output ONLY this JSON:
{{
  "option_a": {{"subject": "...", "body": "...", "structural_feature": "short subject"}},
  "option_b": {{"subject": "...", "body": "...", "structural_feature": "question opening"}},
  "option_c": {{"subject": "...", "body": "...", "structural_feature": "social proof"}}
}}

Rules:
- Body 80-130 words, plain text, no markdown.
- Open with the lead's own situation (the signal above), not with us.
- Use only facts given here. Never invent results, clients or numbers.
- No placeholders like [Name] or {{company}}; if the name is unknown, start with "Hi there,".
- End with the suggested CTA or a close variant."""

    try:
        drafts = run_task("draft", SYSTEM_PROMPT, user, EmailDrafts, max_tokens=1200, temperature=0.4, fixture=FIXTURE)
    except (LLMOutputError, LLMConfigError, LLMHTTPError) as e:
        # B14: log the cause; the API turns empty drafts into a 502 with a message
        log.error("[email_writer] drafting failed: %s", e)
        return {"A": {}, "B": {}, "C": {}}
    out = {}
    for key, draft in (("A", drafts.option_a), ("B", drafts.option_b), ("C", drafts.option_c)):
        out[key] = {**draft.model_dump(), "cta": cta}
    return out
