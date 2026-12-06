"""run_task: dry run, schema validation, one repair retry, then a clear error."""
import pytest

from app.services.llm import structured
from app.services.llm.schemas import ReplyClass, CandidateVerdicts, Brief
from app.services.llm.structured import LLMOutputError, run_task


def _fake_llm(answers):
    calls = []

    def fake(system, user, **kw):
        calls.append(user)
        return answers[len(calls) - 1]
    return fake, calls


def test_dry_run_returns_fixture_without_calling_model(monkeypatch):
    monkeypatch.setenv("LLM_DRY_RUN", "1")
    monkeypatch.setattr(structured, "call_llm", lambda *a, **k: pytest.fail("model called"))
    out = run_task("reply", "s", "u", ReplyClass, fixture={"category": "meeting", "confidence": 0.9})
    assert out.category == "meeting" and out.confidence == 90


def test_dry_run_without_fixture_is_an_error(monkeypatch):
    monkeypatch.setenv("LLM_DRY_RUN", "1")
    with pytest.raises(LLMOutputError):
        run_task("reply", "s", "u", ReplyClass)


def test_valid_answer_first_time(monkeypatch):
    monkeypatch.delenv("LLM_DRY_RUN", raising=False)
    fake, calls = _fake_llm(['```json\n{"category": "Objection", "confidence": "70"}\n```'])
    monkeypatch.setattr(structured, "call_llm", fake)
    out = run_task("reply", "s", "u", ReplyClass)
    assert (out.category, out.confidence, len(calls)) == ("objection", 70, 1)


def test_bad_answer_is_repaired_once(monkeypatch):
    monkeypatch.delenv("LLM_DRY_RUN", raising=False)
    fake, calls = _fake_llm(['{"category": "maybe"}', '{"category": "later", "confidence": 60}'])
    monkeypatch.setattr(structured, "call_llm", fake)
    out = run_task("reply", "s", "u", ReplyClass)
    assert out.category == "later"
    assert len(calls) == 2 and "could not be used" in calls[1]


def test_bad_answer_twice_raises(monkeypatch):
    monkeypatch.delenv("LLM_DRY_RUN", raising=False)
    fake, calls = _fake_llm(["not json", "still not json"])
    monkeypatch.setattr(structured, "call_llm", fake)
    with pytest.raises(LLMOutputError):
        run_task("reply", "s", "u", ReplyClass)
    assert len(calls) == 2


def test_schemas_coerce_near_misses():
    b = Brief.model_validate({"services": "Event photography", "search_queries": ["a", " ", "b"]})
    assert b.services == ["Event photography"] and b.search_queries == ["a", "b"]
    v = CandidateVerdicts.model_validate({"verdicts": [{"index": 0, "relevant": True, "intent_score": 0.85}]})
    assert v.verdicts[0].intent_score == 85


def test_eval_harness_runs_in_dry_run(monkeypatch):
    # The eval set must stay runnable; scores are meaningless with fixtures
    monkeypatch.setenv("LLM_DRY_RUN", "1")
    from evals import run
    for name, fn in run.TASKS.items():
        res = fn()
        assert res["n"] > 0 and res["unusable"] == 0, name
