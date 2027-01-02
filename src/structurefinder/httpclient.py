"""Small HTTP client with per-host rate limiting, retries and a disk cache.

Errors never raise: callers get a :class:`Response` whose ``status`` is 0 and
whose ``error`` describes what went wrong.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import requests

log = logging.getLogger(__name__)

# Minimum seconds between requests to the same host. Values are chosen to stay
# well inside each service's published fair-use limits.
HOST_INTERVALS = {
    "data.sec.gov": 0.15,
    "www.sec.gov": 0.15,
    "efts.sec.gov": 0.15,
    "api.gleif.org": 1.05,  # ~60 requests/minute
    "query-next.wikidata.org": 1.0,
    "query.wikidata.org": 1.0,
    "www.wikidata.org": 1.0,
    "api.company-information.service.gov.uk": 0.55,  # 600 per 5 minutes
    "login.microsoftonline.com": 0.1,
    "api.brokercheck.finra.org": 1.0,
    "api.sam.gov": 1.0,
    "data.brreg.no": 0.25,
    "projects.propublica.org": 1.0,
    "apps.irs.gov": 0.5,
}
DEFAULT_INTERVAL = 0.5  # any other host (company websites)
SEC_HOSTS = frozenset({"data.sec.gov", "www.sec.gov", "efts.sec.gov"})


def _share(value: str | None, default: int) -> int:
    try:
        return max(1, int(value)) if value else default
    except ValueError:
        return default

RETRY_STATUSES = {429, 500, 502, 503, 504}
LONGEST_WAIT = 120    # seconds; a server that asks for more is not asked again
_SECRET_PARAMS = re.compile(r"((?:api_key|apikey|access-token|token|key)=)[^&\s'\"]+", re.I)


def redact(text: str) -> str:
    """Hide API keys passed in query strings before text is logged or reported."""
    return _SECRET_PARAMS.sub(r"\1***", text or "")
CACHEABLE_STATUSES = {200, 400, 404, 410}


class Response:
    __slots__ = ("status", "url", "text", "headers", "error", "from_cache")

    def __init__(self, status=0, url="", text="", headers=None, error=None, from_cache=False):
        self.status = status
        self.url = url
        self.text = text
        self.headers = headers or {}
        self.error = error
        self.from_cache = from_cache

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def json(self):
        return json.loads(self.text)

    def describe(self) -> str:
        return self.error or f"HTTP {self.status}"


def _not_a_source(url: str, exc: Exception) -> bool:
    """The source cache refused the host: a 403 to the CONNECT (https) or a closed connection (http).
    A cache that is down raises other errors, and those stay failures."""
    if isinstance(exc, requests.exceptions.ProxyError):
        return "403" in str(exc)
    return isinstance(exc, requests.exceptions.ConnectionError) and url.lower().startswith("http://")


def trust_bundle(ca: str, cache_dir: Path | None) -> str:
    """A file with the usual certificate authorities plus the source cache's own (requests takes one file)."""
    import certifi

    out = Path(cache_dir or Path.home() / ".cache" / "structurefinder") / "source-cache-bundle.pem"
    data = Path(certifi.where()).read_bytes() + b"\n" + Path(ca).read_bytes()
    if not out.exists() or out.read_bytes() != data:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(out)
    return str(out)


class HttpClient:
    def __init__(self, user_agent: str, cache_dir: Path | None = None,
                 ttl_seconds: float = 86400, timeout: float = 30.0,
                 source_proxy: str = "", source_ca: str = "", web_proxy: str = "",
                 fresh_after: float | None = None):
        self.user_agent = user_agent
        self.fresh_after = fresh_after  # --fresh: goes with every request through the source cache
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self.ttl = ttl_seconds
        self.timeout = timeout
        # When N structurefinder processes run side by side (batch runs), each keeps
        # to 1/N of every host's rate limit: STRUCTUREFINDER_RATE_SHARE=N.
        self.rate_share = _share(os.environ.get("STRUCTUREFINDER_RATE_SHARE"), 1)
        # SEC EDGAR's limit (10 requests per second) applies per user across all tools; when
        # another tool queries SEC at the same time, the SEC hosts alone can take a smaller
        # share: STRUCTUREFINDER_SEC_RATE_SHARE=M (default: the general share).
        self.sec_rate_share = _share(os.environ.get("STRUCTUREFINDER_SEC_RATE_SHARE"), self.rate_share)
        self._local = threading.local()
        # Optional: lookups at public sources go through a shared cache (sourcecache). Company
        # websites never do (get(..., direct=True)); hosts it refuses are asked directly from then on.
        self.source_proxy = source_proxy
        # Optional: company websites through the shared cache's web port (any site's pages, kept 30 days).
        self.web_proxy = web_proxy
        self._verify: str | bool = (trust_bundle(source_ca, self.cache_dir)
                                    if (source_proxy or web_proxy) and source_ca else True)
        self.direct_hosts: set[str] = set()
        self._host_locks: dict[str, threading.Lock] = {}
        self._host_last: dict[str, float] = {}
        self._meta_lock = threading.Lock()
        if self.cache_dir:
            try:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                log.warning("cache disabled: %s", exc)
                self.cache_dir = None

    # -- internals -----------------------------------------------------
    def _session(self, proxied: bool = False, web: bool = False) -> requests.Session:
        name = "web" if web else "proxied" if proxied else "session"
        s = getattr(self._local, name, None)
        if s is None:
            s = requests.Session()
            if proxied or web:
                proxy = self.web_proxy if web else self.source_proxy
                s.trust_env = False  # HTTPS_PROXY must not apply on top
                s.proxies = {"http": proxy, "https": proxy}
                s.verify = self._verify
                from .sharedcache import fresh_headers

                s.headers.update(fresh_headers(self.fresh_after))  # never on direct requests
            setattr(self._local, name, s)
        return s

    def _send(self, method: str, url: str, direct: bool = False, **kw) -> requests.Response:
        """One request: through the source cache when one is set (unless ``direct``), else directly."""
        host = urlsplit(url).hostname or ""
        if direct and self.web_proxy:
            r = self._session(web=True).request(method, url, **kw)
            if r.headers.get("X-Source-Cache", "").startswith("ERROR"):  # the cache could not reach the site
                text = r.text.strip()[:200]
                r.close()
                raise requests.ConnectionError(f"via the source cache: {text}")
            return r
        if self.source_proxy and not direct and host not in self.direct_hosts:
            try:
                return self._session(True).request(method, url, **kw)
            except requests.RequestException as exc:
                if not _not_a_source(url, exc):
                    raise
                log.debug("%s is not served by the source cache; asking it directly", host)
                with self._meta_lock:
                    self.direct_hosts.add(host)
        return self._session().request(method, url, **kw)

    def _wait_for_host(self, host: str) -> None:
        with self._meta_lock:
            lock = self._host_locks.setdefault(host, threading.Lock())
        share = self.sec_rate_share if host in SEC_HOSTS else self.rate_share
        interval = HOST_INTERVALS.get(host, DEFAULT_INTERVAL) * share
        with lock:
            last = self._host_last.get(host, 0.0)
            delay = last + interval - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._host_last[host] = time.monotonic()

    def _cache_path(self, key: str) -> Path | None:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self.cache_dir / digest[:2] / f"{digest}.json"

    def _cache_read(self, key: str) -> Response | None:
        path = self._cache_path(key)
        if not path or not path.exists():
            return None
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            return None
        if time.time() - data.get("time", 0) > self.ttl:
            return None
        return Response(data["status"], data["url"], data["text"], data.get("headers"), from_cache=True)

    def _cache_write(self, key: str, resp: Response) -> None:
        path = self._cache_path(key)
        if not path or resp.status not in CACHEABLE_STATUSES:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({
                "time": time.time(), "status": resp.status, "url": resp.url,
                "text": resp.text, "headers": resp.headers,
            }), "utf-8")
            tmp.replace(path)
        except OSError as exc:
            log.debug("cache write failed: %s", exc)

    # -- public --------------------------------------------------------
    def get(self, url: str, params: dict | None = None, headers: dict | None = None, *,
            auth: tuple | None = None, use_cache: bool = True, max_bytes: int = 8_000_000,
            timeout: float | None = None, retries: int = 3, user_agent: str | None = None,
            direct: bool = False) -> Response:
        """``direct=True``: a company's own website: never through the source cache's proxy port; through
        its web port when one is set (``web_proxy``), else directly."""
        full_url = url + ("?" + urlencode(params, doseq=True) if params else "")
        hdrs = {"User-Agent": user_agent or self.user_agent}
        if headers:
            hdrs.update(headers)
        cache_key = full_url + "|" + hdrs.get("Accept", "") + "|" + hdrs.get("Range", "")
        if use_cache:
            cached = self._cache_read(cache_key)
            if cached is not None:
                return cached

        host = urlsplit(full_url).hostname or ""
        resp = Response(error="not attempted")
        started = time.monotonic()
        for attempt in range(retries + 1):
            self._wait_for_host(host)
            try:
                with self._send("GET", full_url, direct, headers=hdrs, auth=auth, stream=True,
                                timeout=timeout or self.timeout, allow_redirects=True) as r:
                    chunks, size = [], 0
                    for chunk in r.iter_content(65536):
                        chunks.append(chunk)
                        size += len(chunk)
                        if size >= max_bytes:
                            break
                    raw = b"".join(chunks)
                    encoding = r.encoding or "utf-8"
                    if "json" in r.headers.get("Content-Type", ""):
                        encoding = "utf-8"
                    try:
                        text = raw.decode(encoding, errors="replace")
                    except LookupError:
                        text = raw.decode("utf-8", errors="replace")
                    resp = Response(r.status_code, r.url, text,
                                    {"content-type": r.headers.get("Content-Type", "")})
                    retry_after = r.headers.get("Retry-After")
            except requests.RequestException as exc:
                resp = Response(error=redact(f"{type(exc).__name__}: {exc}")[:300], url=redact(full_url))
                retry_after = None
            if resp.status and resp.status not in RETRY_STATUSES:
                break
            if attempt < retries:
                wait = 2 ** attempt
                if retry_after and str(retry_after).isdigit():
                    wait = int(retry_after)
                    if wait > LONGEST_WAIT:   # a block or a used-up quota: asking again sooner gets the same answer
                        log.debug("not retried: %s asks for a wait of %ss", host, wait)
                        break
                log.debug("retrying %s in %ss (%s)", redact(full_url), wait, resp.describe())
                time.sleep(wait)
        log.debug("GET %s -> %s in %.1fs", redact(full_url)[:200], resp.describe(), time.monotonic() - started)
        if use_cache and resp.status:
            self._cache_write(cache_key, resp)
        return resp

    def post(self, url: str, data: str | bytes, headers: dict | None = None, *, timeout: float | None = None,
             retries: int = 2) -> Response:
        """Uncached POST (used for matching APIs)."""
        hdrs = {"User-Agent": self.user_agent}
        if headers:
            hdrs.update(headers)
        host = urlsplit(url).hostname or ""
        resp = Response(error="not attempted")
        for attempt in range(retries + 1):
            self._wait_for_host(host)
            try:
                r = self._send("POST", url, data=data, headers=hdrs, timeout=timeout or self.timeout)
                resp = Response(r.status_code, r.url, r.text, {"content-type": r.headers.get("Content-Type", "")})
            except requests.RequestException as exc:
                resp = Response(error=f"{type(exc).__name__}: {exc}"[:300], url=url)
            if resp.status and resp.status not in RETRY_STATUSES:
                break
            if attempt < retries:
                time.sleep(2 ** attempt)
        log.debug("POST %s -> %s", url[:200], resp.describe())
        return resp

    def download(self, url: str, dest: Path, max_age_seconds: float, timeout: float = 300) -> Path | None:
        """Stream a (large) file to ``dest`` unless a fresh copy is already there."""
        dest = Path(dest)
        if dest.exists() and time.time() - dest.stat().st_mtime < max_age_seconds:
            return dest
        host = urlsplit(url).hostname or ""
        self._wait_for_host(host)
        tmp = dest.with_suffix(dest.suffix + ".part")
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with self._send("GET", url, headers={"User-Agent": self.user_agent}, stream=True, timeout=timeout) as r:
                if r.status_code != 200:
                    log.debug("download %s -> HTTP %s", url, r.status_code)
                    return dest if dest.exists() else None
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
            tmp.replace(dest)
            return dest
        except (requests.RequestException, OSError) as exc:
            log.debug("download %s failed: %s", url, exc)
            return dest if dest.exists() else None

    def get_range(self, url: str, start: int | None, end: int | None, timeout: float = 120) -> bytes | None:
        """Bytes ``start``..``end`` (inclusive) of a remote file; ``start=None`` means the
        last ``end`` bytes.  Uncached; returns None on failure or if ranges are unsupported."""
        rng = f"bytes=-{end}" if start is None else f"bytes={start}-{end}"
        host = urlsplit(url).hostname or ""
        for attempt in range(3):
            self._wait_for_host(host)
            try:
                r = self._send("GET", url, headers={"User-Agent": self.user_agent, "Range": rng}, timeout=timeout)
            except requests.RequestException as exc:
                log.debug("range %s %s failed: %s", url, rng, exc)
                time.sleep(2 ** attempt)
                continue
            if r.status_code == 206:
                return r.content
            if r.status_code in RETRY_STATUSES:
                time.sleep(2 ** attempt)
                continue
            log.debug("range %s %s -> HTTP %s", url, rng, r.status_code)
            return None
        return None



def source_cache_problem(proxy: str, ca: str | None) -> str:
    """Why the source cache cannot be used, or "". Checked before a run: otherwise every source
    lookup of the run would fail and the result would rest on missing evidence."""
    import socket

    parts = urlsplit(proxy)
    if parts.scheme != "http" or not parts.hostname or not parts.port:
        return f"--source-proxy: not an address like http://127.0.0.1:3128: {proxy}"
    if ca and not Path(ca).is_file():
        return f"--source-ca: no such file: {ca}"
    try:
        socket.create_connection((parts.hostname, parts.port), 5).close()
    except OSError as exc:
        return f"the source cache at {proxy} does not answer ({type(exc).__name__})"
    return ""
