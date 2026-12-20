import urllib.error
from core import knowledge


def test_robots_rules_are_respected_and_cached(monkeypatch):
    knowledge._ROBOTS_CACHE.clear()
    monkeypatch.setattr(knowledge, "_public_url", lambda url: url)
    calls = []

    def fake_read(url, timeout, limit):
        calls.append(url)
        return url, b"User-agent: *\nDisallow: /private\n", "text/plain", "utf-8", {}

    monkeypatch.setattr(knowledge, "_read_public", fake_read)
    assert knowledge.robots_allowed("https://social.example/public/post") is True
    assert knowledge.robots_allowed("https://social.example/private/post") is False
    assert calls == ["https://social.example/robots.txt"]


def test_missing_robots_file_allows_fetch_but_unavailable_policy_fails_closed(monkeypatch):
    knowledge._ROBOTS_CACHE.clear()
    monkeypatch.setattr(knowledge, "_public_url", lambda url: url)

    def missing(url, timeout, limit):
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)

    monkeypatch.setattr(knowledge, "_read_public", missing)
    assert knowledge.robots_allowed("https://missing.example/page") is True
    knowledge._ROBOTS_CACHE.clear()

    def unavailable(url, timeout, limit):
        raise urllib.error.HTTPError(url, 503, "Unavailable", {}, None)

    monkeypatch.setattr(knowledge, "_read_public", unavailable)
    assert knowledge.robots_allowed("https://unavailable.example/page") is False


def test_static_page_extraction_removes_navigation_scripts_and_forms(monkeypatch):
    monkeypatch.setattr(knowledge, "_public_url", lambda url: url)
    monkeypatch.setattr(knowledge, "robots_allowed", lambda *_a, **_k: True)
    markup = (b"<html><head><title>Public guide</title><script>ignore-me</script></head>"
              b"<body><nav>nav-text</nav><main><h1>Study guide</h1><p>"
              + (b"Useful public material. " * 8)
              + b"</p></main><form>private form</form></body></html>")
    monkeypatch.setattr(knowledge, "_read_public", lambda url, timeout, limit: (url, markup, "text/html", "utf-8", {}))
    final_url, text, title, method = knowledge.fetch_public_document("https://public.example/guide")
    assert final_url == "https://public.example/guide"
    assert "Useful public material" in text
    assert not any(term in text for term in ("ignore-me", "nav-text", "private form"))
    assert method in {"beautifulsoup", "static-text"}
    if knowledge.BeautifulSoup:
        assert title == "Public guide"
