from structurefinder.httpclient import HttpClient


def _client(monkeypatch, general=None, sec=None):
    for var, val in (("STRUCTUREFINDER_RATE_SHARE", general), ("STRUCTUREFINDER_SEC_RATE_SHARE", sec)):
        if val is None:
            monkeypatch.delenv(var, raising=False)
        else:
            monkeypatch.setenv(var, val)
    return HttpClient("test")


def test_sec_share_defaults_to_the_general_share(monkeypatch):
    c = _client(monkeypatch, general="4")
    assert (c.rate_share, c.sec_rate_share) == (4, 4)
    c = _client(monkeypatch)
    assert (c.rate_share, c.sec_rate_share) == (1, 1)


def test_sec_share_only_slows_the_sec_hosts(monkeypatch):
    c = _client(monkeypatch, general="4", sec="12")
    assert (c.rate_share, c.sec_rate_share) == (4, 12)
    # invalid values fall back to the default
    c = _client(monkeypatch, general="x", sec="0")
    assert (c.rate_share, c.sec_rate_share) == (1, 1)
