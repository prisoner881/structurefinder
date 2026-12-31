"""A server's Retry-After: short waits are kept in full, long ones end the attempts."""
import pytest

from structurefinder import httpclient
from structurefinder.httpclient import HttpClient


class Answer:
    encoding = "utf-8"
    url = "https://api.example.com/x"

    def __init__(self, status, retry_after=None):
        self.status_code = status
        self.headers = {"Content-Type": "text/plain"} | ({"Retry-After": retry_after} if retry_after else {})

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, size):
        yield b"text"


@pytest.mark.parametrize("retry_after,asked,waited", [("16901", 1, []), ("45", 2, [45]), (None, 2, [1])])
def test_retry_after(monkeypatch, tmp_path, retry_after, asked, waited):
    answers = [Answer(429, retry_after), Answer(200)]
    calls, sleeps = [], []
    client = HttpClient("test-agent", cache_dir=tmp_path)
    monkeypatch.setattr(client, "_wait_for_host", lambda host: None)
    monkeypatch.setattr(client, "_send", lambda *a, **k: calls.append(a) or answers[len(calls) - 1])
    monkeypatch.setattr(httpclient.time, "sleep", sleeps.append)
    response = client.get("https://api.example.com/x", use_cache=False)
    assert len(calls) == asked and sleeps == waited
    assert response.status == (429 if asked == 1 else 200)
