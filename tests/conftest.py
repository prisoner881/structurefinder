import pytest


@pytest.fixture(autouse=True)
def _no_shared_cache_discovery(monkeypatch):
    """Tests never find the sourcecache that may be running on this machine."""
    monkeypatch.setenv("STRUCTUREFINDER_SOURCE_CACHE", "off")
    monkeypatch.delenv("STRUCTUREFINDER_FRESH", raising=False)
