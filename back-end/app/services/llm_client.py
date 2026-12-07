# app/services/llm_client.py
# One LLM client for the whole backend. Every LLM call goes through call_llm().
#
# It speaks the OpenAI-compatible /chat/completions protocol, which Gemini,
# DeepSeek, OpenRouter, Groq, OpenAI, Mistral, Together, Ollama and most
# others accept. Pick a provider with LLM_PROVIDER, or point LLM_BASE_URL at
# anything compatible. See docs/11-llm-providers.md for prices and setup.
#
#   LLM_PROVIDER=gemini      LLM_API_KEY=...   (free tier: aistudio.google.com/app/apikey)
#   LLM_PROVIDER=deepseek    LLM_API_KEY=...   (platform.deepseek.com)
#   LLM_PROVIDER=openrouter  LLM_API_KEY=...   (openrouter.ai, ":free" models cost nothing)
#   LLM_PROVIDER=groq        LLM_API_KEY=...   (console.groq.com)
#   LLM_PROVIDER=openai      LLM_API_KEY=...
#   LLM_PROVIDER=custom      LLM_BASE_URL=http://localhost:11434/v1  (e.g. Ollama)
#
# LLM_MODEL overrides the provider's default model.
# GOOGLE_AI_API_KEY / GOOGLE_AI_MODEL from older .env files still work.
import os, re, json, logging, threading, requests
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

log = logging.getLogger("nexus")

# provider -> (base_url, default model, sends `temperature`, max-tokens field name)
# Defaults are starting points; check docs/11-llm-providers.md for current model names.
PROVIDERS = {
    "gemini":     ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.1-flash-lite", True,  "max_tokens"),
    "deepseek":   ("https://api.deepseek.com/v1",                             "deepseek-flash",        True,  "max_tokens"),
    "openrouter": ("https://openrouter.ai/api/v1",                            "openai/gpt-oss-120b:free", True, "max_tokens"),
    "groq":       ("https://api.groq.com/openai/v1",                          "openai/gpt-oss-120b",   True,  "max_tokens"),
    # OpenAI's reasoning models reject temperature and want max_completion_tokens
    "openai":     ("https://api.openai.com/v1",                               "gpt-5-nano",            False, "max_completion_tokens"),
    "custom":     ("",                                                        "",                      True,  "max_tokens"),
}

# Reasoning models spend output tokens on thinking before the answer. A small
# max_tokens (the old callers ask for 200-300) can leave the answer empty, so
# requests never go below this floor. Set LLM_MIN_OUTPUT_TOKENS=0 to disable.
DEFAULT_MIN_OUTPUT_TOKENS = 2048


class LLMConfigError(RuntimeError): ...
class LLMHTTPError(RuntimeError): ...


# Running token totals for this process, keyed by "provider:model". The eval
# runner and logs read these; reset_usage() clears them.
_usage: dict[str, dict] = {}
_usage_lock = threading.Lock()


def _record_usage(label: str, usage: dict | None) -> None:
    usage = usage or {}
    with _usage_lock:
        u = _usage.setdefault(label, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        u["calls"] += 1
        u["input_tokens"] += int(usage.get("prompt_tokens") or 0)
        u["output_tokens"] += int(usage.get("completion_tokens") or 0)


def usage_totals() -> dict:
    with _usage_lock:
        return {k: dict(v) for k, v in _usage.items()}


def reset_usage() -> None:
    with _usage_lock:
        _usage.clear()


def llm_settings(task: str | None = None) -> dict:
    """Resolve provider, base URL, model and key from the environment.
    `task` (e.g. "brief", "intent") lets LLM_MODEL_<TASK> override the model
    for that task only, so cheap/strong models can be mixed."""
    legacy_key = os.getenv("GOOGLE_AI_API_KEY")
    provider = (os.getenv("LLM_PROVIDER") or ("gemini" if legacy_key else "")).strip().lower()
    if not provider:
        raise LLMConfigError("LLM_PROVIDER is not set. See back-end/.env.example and docs/11-llm-providers.md.")
    if provider not in PROVIDERS:
        raise LLMConfigError(f"Unknown LLM_PROVIDER '{provider}'. Use one of: {', '.join(PROVIDERS)}.")

    base_url, default_model, sends_temperature, max_field = PROVIDERS[provider]
    base_url = (os.getenv("LLM_BASE_URL") or base_url).rstrip("/")
    task_model = os.getenv(f"LLM_MODEL_{task.upper()}") if task else None
    model = task_model or os.getenv("LLM_MODEL") or (os.getenv("GOOGLE_AI_MODEL") if provider == "gemini" else None) or default_model
    api_key = os.getenv("LLM_API_KEY") or (legacy_key if provider == "gemini" else None)

    if not base_url:
        raise LLMConfigError("LLM_PROVIDER=custom needs LLM_BASE_URL.")
    if not model:
        raise LLMConfigError("LLM_MODEL is not set.")
    if not api_key and provider != "custom":
        raise LLMConfigError(f"LLM_API_KEY is not set for provider '{provider}'.")

    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
        "sends_temperature": sends_temperature,
        "max_field": max_field,
    }


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=20),  # free tiers rate-limit per minute
    retry=retry_if_exception_type(LLMHTTPError),  # never retry config/auth errors
    reraise=True,  # callers catch LLMHTTPError, not tenacity's RetryError
)
def call_llm(system: str, user: str, max_tokens: int = 1000, temperature: float = 0.0,
             task: str | None = None, json_mode: bool = False) -> str:
    """Send one system + user message and return the reply text.
    json_mode asks the provider for a JSON object (response_format); if the
    provider rejects that parameter the request is repeated without it.
    Retries up to 3 times with exponential backoff on transient errors."""
    cfg = llm_settings(task)
    timeout = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "60"))
    floor = int(os.getenv("LLM_MIN_OUTPUT_TOKENS", str(DEFAULT_MIN_OUTPUT_TOKENS)))

    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        cfg["max_field"]: max(max_tokens, floor),
    }
    if cfg["sends_temperature"]:
        payload["temperature"] = temperature

    headers = {"Content-Type": "application/json"}
    if cfg["api_key"]:
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    if cfg["provider"] == "openrouter":
        headers["X-Title"] = "Connecttr"

    label = f"{cfg['provider']}:{cfg['model']}"
    use_json = json_mode and os.getenv("LLM_JSON_MODE", "1") != "0"
    if use_json:
        payload["response_format"] = {"type": "json_object"}
    log.debug("[llm] calling %s task=%s max_tokens=%s json=%s", label, task, payload[cfg["max_field"]], use_json)
    url = f"{cfg['base_url']}/chat/completions"
    try:
        r = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if use_json and r.status_code == 400 and "response_format" in r.text:
            log.warning("[llm] %s rejected response_format; retrying without JSON mode", label)
            payload.pop("response_format", None)
            r = requests.post(url, headers=headers, json=payload, timeout=timeout)
    except requests.RequestException as e:
        raise LLMHTTPError(f"{label} request failed: {e}") from e

    if r.status_code in (401, 403):
        raise LLMConfigError(f"{label} auth failed (HTTP {r.status_code}): check LLM_API_KEY. {r.text[:200]}")
    if r.status_code in (400, 404):
        # Bad model name or unsupported parameter: retrying won't help.
        raise LLMConfigError(f"{label} rejected the request (HTTP {r.status_code}): {r.text[:300]}")
    if r.status_code != 200:
        raise LLMHTTPError(f"{label} HTTP {r.status_code}: {r.text[:300]}")

    data = r.json()
    choice = (data.get("choices") or [{}])[0]
    content = (choice.get("message") or {}).get("content") or ""
    if not content:
        raise LLMHTTPError(
            f"{label} returned empty content (finish_reason={choice.get('finish_reason')}, "
            f"usage={data.get('usage')}). Raise LLM_MIN_OUTPUT_TOKENS if it ran out while thinking."
        )
    _record_usage(label, data.get("usage"))
    log.debug("[llm] %s ok content_len=%d usage=%s", label, len(content), data.get("usage"))
    return content.strip()


def extract_json(text: str) -> dict:
    """Pull the first JSON object from LLM output, handling prose and code-block wrappers."""
    if not text:
        return {}
    # Some reasoning models emit <think>...</think> before the answer
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S | re.I)
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S | re.I)
    if not m:
        m = re.search(r"(\{.*\})", text, flags=re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except Exception:
        return {}
