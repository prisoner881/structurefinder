"""Domain helpers."""

from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import tldextract


def _extractor(private: bool) -> tldextract.TLDExtract:
    """The public-suffix list: the file named by STRUCTUREFINDER_SUFFIX_LIST (in
    publicsuffix.org's format), otherwise the snapshot bundled with tldextract.
    Never fetched live."""
    path = os.environ.get("STRUCTUREFINDER_SUFFIX_LIST")
    if path and not Path(path).is_file():
        raise SystemExit(f"STRUCTUREFINDER_SUFFIX_LIST: no such file: {path}")
    urls = (Path(path).resolve().as_uri(),) if path else ()
    return tldextract.TLDExtract(suffix_list_urls=urls, cache_dir=None, include_psl_private_domains=private)


_EXTRACT = _extractor(private=False)
# With the list's private section: endings such as eu.com or uk.com, under which
# anybody can register a name.
_EXTRACT_PRIVATE = _extractor(private=True)

# Hosting / social platforms: a URL on one of these identifies a page on a
# shared service, not a domain the organisation controls.
SHARED_PLATFORMS = frozenset("""
facebook.com fb.com linkedin.com twitter.com x.com instagram.com youtube.com
github.com github.io gitlab.com medium.com wordpress.com blogspot.com wixsite.com
squarespace.com weebly.com tumblr.com google.com sites.google.com myshopify.com
crunchbase.com bloomberg.com wikipedia.org wikidata.org yelp.com glassdoor.com
angel.co wellfound.com notion.site carrd.co webflow.io herokuapp.com vercel.app
netlify.app azurewebsites.net cloudfront.net amazonaws.com godaddysites.com
""".split())


# Not part of the public DNS (Tor, I2P, blockchain names, local)
SPECIAL_USE_TLDS = frozenset({"onion", "i2p", "bit", "eth", "local", "localhost", "test", "invalid", "example"})


def registrable_domain(value: str | None) -> str | None:
    """Return the registrable domain ("example.co.uk") of a URL or hostname.

    A name under a privately run public ending is a domain of its own
    ("example.eu.com", not "eu.com": the ending belongs to its operator, not to
    the organisation).  Two exceptions give the shorter name: the ending itself
    (its operator's domain) and pages on a listed shared platform, which are
    recognised by the platform's name."""
    if not value:
        return None
    value = value.strip().lower()
    if "://" not in value:
        value = "http://" + value
    try:
        host = urlsplit(value).hostname
    except ValueError:
        return None
    if not host:
        return None
    ext = _EXTRACT(host)
    if not ext.domain or not ext.suffix:
        return None
    if ext.suffix.split(".")[-1] in SPECIAL_USE_TLDS:
        return None
    dom = f"{ext.domain}.{ext.suffix}"
    if dom not in SHARED_PLATFORMS:
        private = _EXTRACT_PRIVATE(host)
        if private.domain and private.suffix:
            return f"{private.domain}.{private.suffix}"
    return dom


def normalize_input_domain(value: str | None) -> str | None:
    return registrable_domain(value)


def website_domain(url: str | None) -> str | None:
    """Registrable domain for an organisation's stated website URL.

    Returns None for URLs that point at a profile on a shared platform
    (e.g. ``https://www.facebook.com/acme``) rather than an owned domain.
    """
    dom = registrable_domain(url)
    if not dom:
        return None
    if dom in SHARED_PLATFORMS:
        path = urlsplit(url if "://" in url else "http://" + url).path or "/"
        # A bare platform URL ("https://www.instagram.com/") is the platform's
        # own site; anything with a path is someone's profile page.
        if re.sub(r"^/([a-z]{2}(-[a-z]{2})?/?)?", "", path.lower()).strip("/"):
            return None
    return dom


def url_variants(domain: str) -> list[str]:
    """Spellings of a homepage URL as they commonly appear in Wikidata."""
    out = []
    for scheme in ("https", "http"):
        for host in (domain, f"www.{domain}"):
            out.append(f"{scheme}://{host}")
            out.append(f"{scheme}://{host}/")
    return out


def is_shared_platform(domain: str | None) -> bool:
    return bool(domain) and domain in SHARED_PLATFORMS
