# app/services/llm/schemas.py
# One schema per LLM task. Validators coerce the near-misses cheap models make
# (0.85 instead of 85, "Meeting" instead of "meeting") and reject the rest.
from typing import Literal

from pydantic import BaseModel, Field, field_validator


def _to_percent(v):
    """Accept 0-1 floats, numeric strings and 0-100 numbers; return int 0-100."""
    try:
        f = float(str(v).strip().rstrip("%"))
    except (TypeError, ValueError):
        raise ValueError("expected a number from 0 to 100")
    if 0 < f <= 1 and not float(f).is_integer():
        f *= 100
    return int(round(max(0.0, min(100.0, f))))


def _str_list(v):
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    return [str(x).strip() for x in v if str(x).strip()]


class Brief(BaseModel):
    services: list[str] = Field(default_factory=list)
    icp_summary: str = ""
    lead_signals: list[str] = Field(default_factory=list)
    search_queries: list[str] = Field(default_factory=list)
    exclude_terms: list[str] = Field(default_factory=list)
    exclude_domains: list[str] = Field(default_factory=list)
    outreach_angles: list[str] = Field(default_factory=list)
    quality: float = 0.0

    _lists = field_validator("services", "lead_signals", "search_queries", "exclude_terms",
                             "exclude_domains", "outreach_angles", mode="before")(_str_list)

    @field_validator("quality", mode="before")
    @classmethod
    def _quality(cls, v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return 0.0
        if f > 1:  # 85 -> 0.85
            f = f / 100
        return max(0.0, min(1.0, f))


class IntentVerdict(BaseModel):
    intent_score: int
    intent_type: Literal["direct", "indirect", "weak", "none"] = "none"
    reasoning: str = ""

    _score = field_validator("intent_score", mode="before")(_to_percent)

    @field_validator("intent_type", mode="before")
    @classmethod
    def _type(cls, v):
        return str(v or "none").strip().lower()


class EmailDraft(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=20)
    structural_feature: str = ""


class EmailDrafts(BaseModel):
    option_a: EmailDraft
    option_b: EmailDraft
    option_c: EmailDraft


ReplyCategory = Literal["meeting", "positive", "question", "objection", "later", "referral", "unsubscribe", "not_interested"]


class ReplyClass(BaseModel):
    category: ReplyCategory
    confidence: int = 0
    summary: str = ""

    _conf = field_validator("confidence", mode="before")(_to_percent)

    @field_validator("category", mode="before")
    @classmethod
    def _cat(cls, v):
        return str(v or "").strip().lower().replace(" ", "_").replace("-", "_")


class CandidateVerdict(BaseModel):
    index: int
    relevant: bool
    intent_score: int = 0
    person_name: str = ""
    role: str = ""
    company: str = ""
    company_domain: str = ""
    evidence: str = ""
    reason: str = ""

    _score = field_validator("intent_score", mode="before")(_to_percent)

    @field_validator("company_domain", mode="before")
    @classmethod
    def _domain(cls, v):
        d = str(v or "").strip().lower()
        for prefix in ("https://", "http://", "www."):
            d = d.removeprefix(prefix)
        return d.split("/")[0]


class CandidateVerdicts(BaseModel):
    verdicts: list[CandidateVerdict]


class SequenceStep(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=20)
    delay_days: int = 0

    @field_validator("delay_days", mode="before")
    @classmethod
    def _delay(cls, v):
        try:
            return max(0, min(30, int(float(v))))
        except (TypeError, ValueError):
            return 3


class SequenceDraft(BaseModel):
    steps: list[SequenceStep] = Field(min_length=1, max_length=3)


class ReplyDraft(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=10)
    # filled in for `later` and `referral` replies; empty otherwise
    follow_up_date: str = ""
    referral_name: str = ""
    referral_email: str = ""

    @field_validator("follow_up_date", mode="before")
    @classmethod
    def _date(cls, v):
        import re
        v = str(v or "").strip()
        return v if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else ""

    @field_validator("referral_email", mode="before")
    @classmethod
    def _ref_email(cls, v):
        v = str(v or "").strip()
        return v if "@" in v and " " not in v else ""
