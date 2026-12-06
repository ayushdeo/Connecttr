# app/services/llm/structured.py
# run_task(): call the model in JSON mode, validate against a schema, and on a
# bad answer ask once more with the validation error. Callers get a typed
# object or an LLMOutputError, never a silent {} (B14).
import json
import logging
import os
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from app.services.llm_client import call_llm, extract_json

log = logging.getLogger("nexus")
T = TypeVar("T", bound=BaseModel)


class LLMOutputError(RuntimeError):
    """The model answered, but not with valid JSON for the task's schema."""


def dry_run_enabled() -> bool:
    """LLM_DRY_RUN=1 returns each task's fixture instead of calling a model,
    so local dev and tests cost nothing and need no key."""
    return os.getenv("LLM_DRY_RUN", "0").strip().lower() in ("1", "true", "yes", "on")


def _parse(content: str, schema: Type[T]) -> T:
    data = extract_json(content)
    if not data:
        raise LLMOutputError("no JSON object found in the answer")
    try:
        return schema.model_validate(data)
    except ValidationError as e:
        # Short, model-readable summary of what was wrong
        problems = "; ".join(f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors()[:6])
        raise LLMOutputError(problems) from e


def run_task(task: str, system: str, user: str, schema: Type[T], *,
             max_tokens: int = 1000, temperature: float = 0.0, fixture: dict | None = None) -> T:
    if dry_run_enabled():
        if fixture is None:
            raise LLMOutputError(f"LLM_DRY_RUN is on but task '{task}' has no fixture")
        return schema.model_validate(fixture)

    content = call_llm(system, user, max_tokens=max_tokens, temperature=temperature, task=task, json_mode=True)
    try:
        return _parse(content, schema)
    except LLMOutputError as first:
        log.warning("[llm:%s] invalid answer (%s); asking once more", task, first)
        repair = (
            f"{user}\n\nYour previous answer could not be used: {first}.\n"
            f"Previous answer (truncated): {json.dumps(content[:1500])}\n"
            "Reply again with ONLY the corrected JSON object."
        )
        content = call_llm(system, repair, max_tokens=max_tokens, temperature=temperature, task=task, json_mode=True)
        try:
            return _parse(content, schema)
        except LLMOutputError as second:
            raise LLMOutputError(f"task '{task}': model output invalid twice: {second}") from second
