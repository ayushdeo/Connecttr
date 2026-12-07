"""Settings loader, startup checks, signup rules and LLM provider resolution."""
import importlib

import pytest


def reload_config(monkeypatch, **env):
    for k, v in env.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    import app.core.config as config
    return importlib.reload(config)


@pytest.fixture(autouse=True)
def restore_config():
    yield
    import app.core.config as config
    importlib.reload(config)


def test_prod_refuses_default_secrets(monkeypatch):
    cfg = reload_config(monkeypatch, ENV="prod", SECRET_KEY=None, API_SECRET=None)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        cfg.check_startup()


def test_prod_accepts_real_secrets(monkeypatch):
    cfg = reload_config(monkeypatch, ENV="prod", SECRET_KEY="x" * 40, API_SECRET="real-secret")
    cfg.check_startup()
    assert cfg.auth_cookie_kwargs() == {"httponly": True, "secure": True, "samesite": "none"}


def test_unset_env_means_prod(monkeypatch):
    cfg = reload_config(monkeypatch, ENV=None)
    assert cfg.IS_PROD


def test_dev_cookies_work_over_http(monkeypatch):
    cfg = reload_config(monkeypatch, ENV="dev")
    assert cfg.auth_cookie_kwargs() == {"httponly": True, "secure": False, "samesite": "lax"}


def test_bootstrap_and_open_signup(monkeypatch):
    cfg = reload_config(monkeypatch, SIGNUP_MODE="invite", BOOTSTRAP_ADMIN_EMAILS="Boss@Example.com, other@x.test")
    assert cfg.can_self_signup("boss@example.com")
    assert not cfg.can_self_signup("stranger@x.test")
    cfg = reload_config(monkeypatch, SIGNUP_MODE="open", BOOTSTRAP_ADMIN_EMAILS="")
    assert cfg.can_self_signup("stranger@x.test")


def test_llm_provider_defaults(monkeypatch):
    from app.services.llm_client import llm_settings
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    s = llm_settings()
    assert s["base_url"] == "https://api.deepseek.com/v1" and s["model"]


def test_llm_legacy_gemini_key(monkeypatch):
    from app.services.llm_client import llm_settings
    for k in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GOOGLE_AI_API_KEY", "legacy")
    s = llm_settings()
    assert s["provider"] == "gemini" and s["api_key"] == "legacy"


def test_llm_openai_uses_completion_tokens(monkeypatch):
    from app.services import llm_client
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_API_KEY", "k")
    sent = {}

    class Resp:
        status_code = 200
        def json(self):
            return {"choices": [{"message": {"content": '{"ok": true}'}}]}

    def fake_post(url, headers, json, timeout):
        sent.update(json)
        return Resp()

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    out = llm_client.call_llm("sys", "user", max_tokens=200)
    assert llm_client.extract_json(out) == {"ok": True}
    assert "temperature" not in sent and sent["max_completion_tokens"] >= 200


def test_llm_busy_provider_raises_http_error_after_retries(monkeypatch):
    """After its retries call_llm raises LLMHTTPError (what callers catch), not tenacity's RetryError."""
    import pytest
    from app.services import llm_client
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "k")
    calls = []

    class Busy:
        status_code = 503
        text = '{"error": {"message": "high demand"}}'

    def fake_post(url, headers, json, timeout):
        calls.append(1)
        return Busy()

    monkeypatch.setattr(llm_client.requests, "post", fake_post)
    monkeypatch.setattr(llm_client.call_llm.retry, "sleep", lambda s: None)
    with pytest.raises(llm_client.LLMHTTPError, match="503"):
        llm_client.call_llm("sys", "user")
    assert len(calls) == 3
