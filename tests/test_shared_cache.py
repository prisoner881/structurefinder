"""The shared source cache by default (found through sourcecache's /discover), and --fresh."""
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from structurefinder import sharedcache
from structurefinder.config import Config
from structurefinder.httpclient import HttpClient

PEM = "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n"


@pytest.fixture
def admin():
    """A stand-in for sourcecache's admin port."""
    answer = {"version": "0.17.0", "proxy": "http://127.0.0.1:3128", "web": "http://127.0.0.1:3129",
              "dns": ["127.0.0.2:53"], "ca_pem": PEM}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps(answer).encode() if self.path == "/discover" else b"no"
            self.send_response(200 if self.path == "/discover" else 404)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/discover"
    srv.shutdown()


def test_the_source_cache_is_used_by_default_when_it_runs(admin, monkeypatch):
    monkeypatch.setenv("STRUCTUREFINDER_SOURCE_CACHE", admin)
    s = Config()
    note = sharedcache.apply_defaults(s, "structurefinder", "STRUCTUREFINDER")
    assert (s.source_proxy, s.web_proxy) == ("http://127.0.0.1:3128", "http://127.0.0.1:3129")
    assert open(s.source_ca).read() == PEM and "sourcecache 0.17.0" in note


def test_without_a_running_source_cache_sources_are_asked_directly(monkeypatch):
    monkeypatch.setenv("STRUCTUREFINDER_SOURCE_CACHE", "http://127.0.0.1:9/discover")
    s = Config()
    assert "none found" in sharedcache.apply_defaults(s, "structurefinder", "STRUCTUREFINDER")
    assert not (s.source_proxy or s.web_proxy or s.source_ca)


def test_the_source_cache_can_be_turned_off_and_given_addresses_win(admin, monkeypatch):
    monkeypatch.setenv("STRUCTUREFINDER_SOURCE_CACHE", admin)
    s = Config()
    assert sharedcache.apply_defaults(s, "structurefinder", "STRUCTUREFINDER", off=True) == "source cache: off" and not s.source_proxy
    monkeypatch.setenv("STRUCTUREFINDER_SOURCE_CACHE", "off")
    assert sharedcache.apply_defaults(s, "structurefinder", "STRUCTUREFINDER") == "source cache: off" and not s.source_proxy
    s.source_proxy = "http://127.0.0.1:4000"
    monkeypatch.setenv("STRUCTUREFINDER_SOURCE_CACHE", admin)
    assert sharedcache.apply_defaults(s, "structurefinder", "STRUCTUREFINDER") == "" and s.source_proxy == "http://127.0.0.1:4000"


def test_fresh_goes_with_every_request_through_the_cache_and_never_directly():
    h = HttpClient("sf-test", source_proxy="http://127.0.0.1:3128", web_proxy="http://127.0.0.1:3129",
                   fresh_after=1766422800.5)
    assert h._session(True).headers[sharedcache.FRESH_HEADER] == "1766422800.500"
    assert h._session(web=True).headers[sharedcache.FRESH_HEADER] == "1766422800.500"
    assert sharedcache.FRESH_HEADER not in h._session().headers
    plain = HttpClient("sf-test", source_proxy="http://127.0.0.1:3128")
    assert sharedcache.FRESH_HEADER not in plain._session(True).headers


def test_fresh_without_a_source_cache_is_refused_before_the_run(capsys):
    import pytest as _pytest
    from structurefinder.cli import main
    with _pytest.raises(SystemExit) as e:
        main(["--fresh", "--name", "Acme Inc"])
    assert e.value.code == 2 and "--fresh needs the source cache" in capsys.readouterr().err
