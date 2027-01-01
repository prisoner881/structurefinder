"""Does a supposed parent list the company on its own website as one of its businesses?

A company's statement about its parent and the parent's own list of companies come from two
different parties.  Only pages on which an organisation presents its own companies or brands
count: a link on any other page can be to a customer, a partner or a supplier.  Portfolio
pages of investors are left out: they list minority stakes and companies already sold."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .. import domains as dom
from .. import names
from ..context import Context

MAX_PAGES = 4
# words of the address or the link text of a page that lists an organisation's own companies
_OWN = re.compile(r"\b(?:(?:our|group|operating|member|sister|affiliated|subsidiary)[\s_-]+(?:companies|brands|businesses)"
                  r"|(?:companies|brands|subsidiaries|businesses|business[\s_-]+units|divisions|family[\s_-]+of[\s_-]+(?:companies|brands)"
                  r"|group[\s_-]+structure|tochtergesellschaften|marken|filiales|marques|empresas|marcas))\b", re.I)
_OTHER = re.compile(r"\b(?:portfolio|investments?|customers?|clients?|partners?|vendors?|suppliers?|case[\s_-]+stud(?:y|ies)|news|blog|"
                    r"press|events?|careers?|jobs?|marketplace|integrations?|resources?|directory|former|exited|for[\s_-]+(?:companies|"
                    r"brands|businesses))\b", re.I)


def _soup(ctx: Context, url: str):
    r = ctx.http.get(url, user_agent=ctx.config.web_user_agent, direct=True, timeout=ctx.config.website_timeout,
                     retries=0, max_bytes=3_000_000, headers={"Accept": "text/html,application/xhtml+xml"})
    if not r.ok or "html" not in r.headers.get("content-type", "html"):
        return None, url
    return BeautifulSoup(r.text, "lxml"), r.url


def _links(soup, url: str) -> list[tuple[str, str]]:
    out = []
    for a in soup.find_all("a", href=True):
        try:
            href = urljoin(url, a["href"]).split("#")[0]
            urlsplit(href)
        except ValueError:
            continue
        if href.startswith("http"):
            out.append((href, a.get_text(" ", strip=True)))
    return out


def is_own_list(path: str, text: str = "") -> bool:
    """Does a page's address (or the text of the link to it) say that it presents the
    organisation's own companies or brands?"""
    last = [p for p in path.split("/") if p]
    words = " ".join(last[-2:]).replace("_", " ").replace("-", " ")
    words = re.sub(r"\.\w{2,5}$", "", words)
    if _OTHER.search(words) or _OTHER.search(text) or len(text) > 60:
        return False
    return bool(_OWN.search(words) or _OWN.search(text))


def listed_by(ctx: Context, parent_domain: str, own_domains: list[str], own_names: list[str] = ()) -> tuple[str, str] | None:
    """(page, what was found) where the supposed parent's website presents the company as its
    own, or None: a link to one of ``own_domains`` on its home page or on a page listing its
    companies or brands; on such a page also the company's name.

    Made to check a parent another source already names, never to discover one."""
    wanted = {d.lower() for d in own_domains} - {parent_domain}
    if not wanted:
        return None
    for start in (f"https://{parent_domain}/", f"https://www.{parent_domain}/"):
        soup, url = _soup(ctx, start)
        if soup:
            break
    if not soup:
        return None
    home = dom.registrable_domain(url)
    if home in wanted:          # the supposed parent's domain leads to the company itself
        return None
    pages: list[str] = []
    links = _links(soup, url)
    for href, text in links:
        if dom.registrable_domain(href) in wanted and not _OTHER.search(text):
            return url, href
        if dom.registrable_domain(href) == home and href not in pages and is_own_list(urlsplit(href).path, text):
            pages.append(href)
    for page in pages[:MAX_PAGES]:
        soup, url = _soup(ctx, page)
        if not soup or dom.registrable_domain(url) != home:
            continue
        for href, _text in _links(soup, url):
            if dom.registrable_domain(href) in wanted:
                return url, href
        for tag in soup(["script", "style", "noscript", "svg", "template"]):
            tag.decompose()
        text = names.normalize_text(soup.get_text(" ", strip=True))
        for n in own_names:
            # one common word ("Ratio") on a long page proves nothing
            if (len(names.core(n).split()) > 1 or names.has_legal_suffix(n)) and names.text_contains_name(text, n, require_suffix=False):
                return url, n
    return None
