"""With sourcecache handling both public sources and websites, structurefinder keeps no cache of its own."""
from structurefinder.config import Config, default_cache_dir

PROXY = "STRUCTUREFINDER_SOURCE_PROXY", "STRUCTUREFINDER_WEB_PROXY"


def _env(monkeypatch, source="", web="", own=""):
    for name, value in zip(PROXY + ("STRUCTUREFINDER_CACHE",), (source, web, own)):
        if value:
            monkeypatch.setenv(name, value)
        else:
            monkeypatch.delenv(name, raising=False)


def test_no_proxies_keeps_own_cache(monkeypatch):
    _env(monkeypatch)
    assert Config.from_env().cache_dir == default_cache_dir()


def test_source_proxy_alone_keeps_own_cache(monkeypatch):
    _env(monkeypatch, source="http://127.0.0.1:3128")  # websites would go direct and uncached
    assert Config.from_env().cache_dir == default_cache_dir()


def test_both_proxies_turn_own_cache_off(monkeypatch):
    _env(monkeypatch, source="http://127.0.0.1:3128", web="http://127.0.0.1:3129")
    assert Config.from_env().cache_dir is None


def test_env_brings_own_cache_back(monkeypatch):
    _env(monkeypatch, source="http://127.0.0.1:3128", web="http://127.0.0.1:3129", own="1")
    assert Config.from_env().cache_dir == default_cache_dir()


def test_explicit_cache_dir_wins(monkeypatch, tmp_path):
    _env(monkeypatch, source="http://127.0.0.1:3128", web="http://127.0.0.1:3129")
    assert Config.from_env(cache_dir=tmp_path).cache_dir == tmp_path
