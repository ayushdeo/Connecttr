"""search_web picks a provider from the environment; Serper returns Google
results as JSON and falls back to Scrape.do when it fails."""
import pytest
import requests

from app.services import lead_discovery


class _Resp:
    def __init__(self, status, data):
        self.status_code = status
        self.ok = status < 400
        self._data = data
        self.text = str(data)

    def json(self):
        return self._data

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(f"{self.status_code}")


SERPER_BODY = {"organic": [
    {"title": "Maya Patel on LinkedIn: we still need a photographer", "link": "https://www.linkedin.com/posts/maya-1",
     "snippet": "Launching next month, need a photographer.", "position": 1},
    {"title": "No link here", "snippet": "dropped"},
    {"title": "Jordan Lee | LinkedIn", "link": "https://www.linkedin.com/in/jordan", "snippet": "Planning our conference."},
]}


@pytest.fixture()
def env(monkeypatch):
    for k in ("SEARCH_PROVIDER", "SERPER_API_KEY", "SCRAPEDO_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_provider_defaults(env):
    assert lead_discovery.search_provider() == "scrapedo"
    env.setenv("SERPER_API_KEY", "k")
    assert lead_discovery.search_provider() == "serper"
    env.setenv("SEARCH_PROVIDER", "Scrapedo")
    assert lead_discovery.search_provider() == "scrapedo"


def test_serper_maps_results(env):
    env.setenv("SEARCH_PROVIDER", "serper")
    env.setenv("SERPER_API_KEY", "test-key")
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, headers, json))
        return _Resp(200, SERPER_BODY)

    env.setattr(lead_discovery.requests, "post", fake_post)
    hits = list(lead_discovery.search_web("need event photographer", 15))
    assert [h["url"] for h in hits] == ["https://www.linkedin.com/posts/maya-1", "https://www.linkedin.com/in/jordan"]
    assert hits[0]["title"].startswith("Maya Patel") and hits[0]["snippet"]
    url, headers, body = calls[0]
    assert url == lead_discovery.SERPER_URL
    assert headers["X-API-KEY"] == "test-key"
    assert body["q"] == "need event photographer" and body["num"] == 10


def test_serper_respects_max_results(env):
    env.setenv("SEARCH_PROVIDER", "serper")
    env.setenv("SERPER_API_KEY", "k")
    env.setattr(lead_discovery.requests, "post", lambda *a, **kw: _Resp(200, SERPER_BODY))
    assert len(list(lead_discovery.search_web("q", 1))) == 1


def test_serper_without_key_fails(env):
    env.setenv("SEARCH_PROVIDER", "serper")
    with pytest.raises(RuntimeError, match="SERPER_API_KEY"):
        list(lead_discovery.search_web("q"))


def test_serper_error_falls_back_to_scrapedo(env):
    env.setenv("SEARCH_PROVIDER", "serper")
    env.setenv("SERPER_API_KEY", "k")
    env.setenv("SCRAPEDO_TOKEN", "t")
    env.setattr(lead_discovery.requests, "post", lambda *a, **kw: _Resp(403, {"message": "Unauthorized"}))
    env.setattr(lead_discovery, "_google_results",
                lambda q, n: iter([{"url": "https://example.com/a", "title": "A", "snippet": "s"}]))
    assert [h["url"] for h in lead_discovery.search_web("q")] == ["https://example.com/a"]


def test_serper_error_without_fallback_raises(env):
    env.setenv("SEARCH_PROVIDER", "serper")
    env.setenv("SERPER_API_KEY", "k")
    env.setattr(lead_discovery.requests, "post", lambda *a, **kw: _Resp(500, {}))
    with pytest.raises(requests.HTTPError):
        list(lead_discovery.search_web("q"))


def test_unknown_provider(env):
    env.setenv("SEARCH_PROVIDER", "bing")
    with pytest.raises(RuntimeError, match="Unknown SEARCH_PROVIDER"):
        list(lead_discovery.search_web("q"))
