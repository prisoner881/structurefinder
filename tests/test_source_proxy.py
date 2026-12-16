"""The optional source cache: source lookups go through it, company websites never do."""
import requests

from structurefinder.httpclient import HttpClient, source_cache_problem


class FakeResponse:
    status_code, url, encoding = 200, "", "utf-8"
    headers = {"Content-Type": "application/json"}
    content, text = b"{}", "{}"

    def iter_content(self, n):
        yield b"{}"

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeSession:
    def __init__(self, name, seen, fail=None):
        self.name, self.seen, self.fail = name, seen, fail

    def request(self, method, url, **kw):
        self.seen.append((self.name, url.split("/")[2]))
        if self.fail:
            raise self.fail
        return FakeResponse()


def wired(monkeypatch, fail=None):
    http = HttpClient("test", source_proxy="http://127.0.0.1:3128")
    seen = []
    sessions = {True: FakeSession("cache", seen, fail), False: FakeSession("direct", seen)}
    monkeypatch.setattr(http, "_session", lambda proxied=False: sessions[proxied])
    monkeypatch.setattr(http, "_wait_for_host", lambda host: None)
    return http, seen


def test_sources_go_through_the_cache_and_websites_never(monkeypatch):
    http, seen = wired(monkeypatch)
    assert http.get("https://api.gleif.org/api/v1/lei-records", use_cache=False).ok
    assert http.get("https://www.example.com/about", use_cache=False, direct=True).ok
    assert seen == [("cache", "api.gleif.org"), ("direct", "www.example.com")]


def test_a_host_the_cache_refuses_is_asked_directly_from_then_on(monkeypatch):
    http, seen = wired(monkeypatch, requests.exceptions.ProxyError("Tunnel connection failed: 403 Forbidden"))
    for _ in range(2):
        assert http.get("https://api.keyed.example/x", use_cache=False, retries=0).ok
    assert seen == [("cache", "api.keyed.example"), ("direct", "api.keyed.example"), ("direct", "api.keyed.example")]
    assert http.post("https://api.keyed.example/match", "x", retries=0).ok  # POSTs too


def test_a_cache_that_is_down_is_a_failure_not_a_way_around_it(monkeypatch):
    http, seen = wired(monkeypatch, requests.exceptions.ConnectionError("Connection refused"))
    r = http.get("https://api.gleif.org/x", use_cache=False, retries=0)
    assert r.status == 0 and seen == [("cache", "api.gleif.org")]


def test_without_the_setting_nothing_changes():
    http = HttpClient("test")
    assert not http.source_proxy and http._verify is True


def test_the_proxy_session_trusts_the_cache_and_ignores_proxy_variables(tmp_path, monkeypatch):
    ca = tmp_path / "ca.pem"
    ca.write_text("-----BEGIN CERTIFICATE-----\nAA==\n-----END CERTIFICATE-----\n")
    http = HttpClient("test", cache_dir=tmp_path / "c", source_proxy="http://127.0.0.1:3128", source_ca=str(ca))
    s = http._session(True)
    assert s.proxies["https"] == "http://127.0.0.1:3128" and not s.trust_env
    assert open(s.verify).read().endswith(ca.read_text())
    assert http._session(False).trust_env


def test_problems_are_found_before_a_run(tmp_path):
    assert "not an address" in source_cache_problem("127.0.0.1:3128", None)
    assert "no such file" in source_cache_problem("http://127.0.0.1:1", str(tmp_path / "none.pem"))
    assert "does not answer" in source_cache_problem("http://127.0.0.1:1", None)


def test_company_websites_go_through_the_web_port_when_set(monkeypatch):
    http = HttpClient("test", source_proxy="http://127.0.0.1:3128", web_proxy="http://127.0.0.1:3129")
    seen = []

    class Errored(FakeResponse):
        status_code, headers, text = 502, {"X-Source-Cache": "ERROR", "Content-Type": "text/plain"}, "no connection"

        def close(self):
            pass

    class Web(FakeSession):
        def request(self, method, url, **kw):
            self.seen.append((self.name, url.split("/")[2]))
            return Errored() if "dead" in url else FakeResponse()

    sessions = {"cache": FakeSession("cache", seen), "web": Web("web", seen), "direct": FakeSession("direct", seen)}
    monkeypatch.setattr(http, "_session",
                        lambda proxied=False, web=False: sessions["web" if web else "cache" if proxied else "direct"])
    monkeypatch.setattr(http, "_wait_for_host", lambda host: None)
    assert http.get("https://api.gleif.org/x", use_cache=False).ok
    assert http.get("https://www.example.com/about", use_cache=False, direct=True).ok
    r = http.get("https://dead.example.com/", use_cache=False, direct=True, retries=0)
    assert r.status == 0 and "via the source cache" in r.error  # the cache's error is no answer, not the site's 502
    assert seen == [("cache", "api.gleif.org"), ("web", "www.example.com"), ("web", "dead.example.com")]
