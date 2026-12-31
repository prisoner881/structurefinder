"""Extract corporate-structure statements from an organisation's own website.

Fetches the homepage and a few legal/about pages (imprint, legal notice,
terms, privacy, about) and extracts:

* schema.org JSON-LD Organization data (name, legalName, parentOrganization,
  subOrganization, sameAs -> Wikidata links);
* explicit control statements ("a wholly-owned subsidiary of X",
  "A X Company", German "Tochtergesellschaft der X");
* UK company registration numbers (UK law requires these on company websites);
* the copyright holder.

Everything from a website is at most tier B.
"""

from __future__ import annotations

import html as html_lib
import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .. import domains as dom
from .. import names
from ..context import Context

_NAME = r"(?:[A-Z0-9][\w&'’.\-]*)(?:(?:\s|,\s?)(?:[A-Z0-9][\w&'’.\-]*|&|and|of|de|du|des|la|le|the|und|y))*"
CONTROL_PATTERNS = [
    ("subsidiary-of", re.compile(
        r"\b(?:an?|the)\s+(?:(?:wholly|majority|fully|indirect|direct|indirectly|directly)[\s\-]+(?:owned[\s\-]+)?)*"
        r"(?:operating\s+)?subsidiary\s+of\s+(?P<p>" + _NAME + ")")),
    ("owned-by", re.compile(r"\b(?:is|are)\s+(?:a\s+)?(?:wholly|majority)[\s\-]owned\s+by\s+(?P<p>" + _NAME + ")")),
    ("a-x-company", re.compile(r"(?:^|[\s,(|\-–—])(?:An?|AN?)\s+(?P<p>(?:[A-Z][\w&'’.\-]*\s){1,4})Company\b")),
    ("tochtergesellschaft", re.compile(
        r"\b(?:eine?\s+)?(?:hundertprozentige\s+)?Tochter(?:gesellschaft|unternehmen|firma)\s+(?:der|des|von)\s+(?P<p>" + _NAME + ")")),
]
# Ownership phrases in trademark notices describe the marks, not the site
# operator ("Zelle and the Zelle related marks are wholly owned by Early
# Warning Services, LLC and are used herein under license").
_TRADEMARK_CONTEXT = re.compile(r"\b(?:marks?|trademarks?|trade\s+names?|service\s+marks?|logos?|copyrights?|patents?|"
                                r"under\s+licen[cs]e)\b|[\u00ae\u2122\u2120]", re.I)
_NEGATION = re.compile(r"\b(?:not|no longer|formerly|previously|nicht|kein)\b[^.]{0,40}$", re.I)
_UK_CONTEXT = re.compile(r"england|wales|scotland|northern ireland|companies house|united kingdom|registered office", re.I)
_UK_NUMBER = re.compile(
    r"(?:company|registration|registered|reg\.?)\s*(?:no\.?|number|num\.?|nr\.?)\s*[:#.]?\s*"
    r"(?P<n>(?:SC|NI|OC|SO|NC|R0|FC|SF|NF|LP|SL|NL|IP|SP|RC|ZC)?\s?\d{6,8})\b", re.I)
_COPYRIGHT = re.compile(
    r"(?:(?:©|\(c\)|copyright)\s*)+(?:(?:19|20)\d{2}\s*(?:[-–—]\s*(?:19|20)?\d{2,4})?\s*,?\s*)?"
    r"(?P<n>[A-Z][\w&'’.,\- ]{1,80}?)(?=\s*(?:\.\s|All rights|\||$|\s{2,}|·|•|;))", re.I)

LEGAL_LINK_KEYWORDS = [
    ("impressum", 0), ("imprint", 0), ("legal-notice", 1), ("legal notice", 1), ("mentions-legales", 1),
    ("aviso-legal", 1), ("legal", 2), ("about-us", 3), ("about", 3), ("company", 4), ("corporate", 4),
    ("terms", 5), ("privacy", 6),
]
ORG_TYPES = ("organization", "corporation", "business", "company", "ngo")
STOP_TRAILING = {"and", "of", "de", "du", "des", "la", "le", "the", "und", "y", "a", "an"}


@dataclass
class SiteInfo:
    domain: str
    reachable: bool = False
    final_url: str | None = None
    final_domain: str | None = None
    pages: list[str] = field(default_factory=list)
    legal_names: list[tuple[str, str, str]] = field(default_factory=list)       # (name, how, url)
    parent_statements: list[tuple[str, str, str, str]] = field(default_factory=list)  # (name, method, snippet, url)
    sub_organizations: list[tuple[str, str]] = field(default_factory=list)       # (name, url)
    uk_company_numbers: list[tuple[str, str]] = field(default_factory=list)      # (number, url)
    wikidata_qids: list[tuple[str, str]] = field(default_factory=list)           # (qid, url)
    site_names: list[str] = field(default_factory=list)  # names the home page gives itself (og:site_name, ...)
    normalized_text: str = " "
    page_texts: list[tuple[str, str]] = field(default_factory=list)  # (url, text as written)

    @property
    def redirected_offsite(self) -> bool:
        return bool(self.final_domain) and self.final_domain != self.domain


def _clean_name(raw: str) -> str:
    raw = re.sub(r"\s+", " ", raw)
    raw = re.split(r"(?<!\b[A-Z])\.\s+(?=[A-Z])", raw)[0]  # stop at the end of the sentence, not at an initial ("J. Doe")
    raw = raw.strip(" ,;:-")
    raw = re.split(r",\s+(?=[a-z])", raw)[0]
    tokens = raw.split()[:10]
    while tokens and tokens[-1].lower().strip(",.") in STOP_TRAILING:
        tokens.pop()
    name = " ".join(tokens).strip(" ,;:-")
    # keep the period of abbreviations ("Inc.", "S.A."), drop a sentence-final one
    if name.endswith(".") and not (names.has_legal_suffix(name) and len(name.split()[-1]) <= 5):
        name = name[:-1]
    return name


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


_PLACE_NAME = re.compile(r"\b(?:headquarters|hq|branch|branches|office|offices|location|locations|store|stores|"
                         r"campus|atm|showroom|warehouse|plant|factory)\b", re.I)
_PLACE_URL = re.compile(r"/(?:branch|branches|location|locations|store|stores|office|offices|atm|find-us)(?:/|#|$)", re.I)


def _is_place(node: dict) -> bool:
    """True for schema.org nodes describing a physical location (a branch, an
    office, a store) rather than an organisation - sites often list their
    branches as "subOrganization"."""
    if any(k in node for k in ("geo", "openingHours", "openingHoursSpecification", "hasMap")):
        return True
    for key in ("@id", "url"):
        if isinstance(node.get(key), str) and _PLACE_URL.search(node[key]):
            return True
    name = node.get("legalName") or node.get("name")
    return isinstance(name, str) and bool(_PLACE_NAME.search(name)) and not node.get("legalName")


def _names_of(value) -> list[str]:
    out = []
    for v in _as_list(value):
        if isinstance(v, dict) and _is_place(v):
            continue
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            for key in ("legalName", "name"):
                if isinstance(v.get(key), str):
                    out.append(v[key])
                    break
    return out


def _walk_jsonld(node, out: list[dict]) -> None:
    if isinstance(node, list):
        for n in node:
            _walk_jsonld(n, out)
    elif isinstance(node, dict):
        types = " ".join(str(t) for t in _as_list(node.get("@type"))).lower()
        if any(t in types for t in ORG_TYPES):
            out.append(node)
        for key in ("@graph", "publisher", "author", "provider", "brand", "creator"):
            if key in node:
                _walk_jsonld(node[key], out)


def _sentence_around(text: str, start: int, end: int) -> str:
    """The sentence containing text[start:end] (bounded to 300 characters each way)."""
    lo = max(0, start - 300)
    before = text[lo:start]
    cut = max(before.rfind(". "), before.rfind("! "), before.rfind("? "))
    if cut >= 0:
        lo += cut + 2
    hi = min(len(text), end + 300)
    after = text[end:hi]
    stop = re.search(r"[.!?](?:\s|$)", after)
    if stop:
        hi = end + stop.end()
    return text[lo:hi]


def extract(html: str, url: str, info: SiteInfo) -> tuple[str, list[str]]:
    """Add facts from one page to ``info``; return (page text, candidate legal-page links)."""
    soup = BeautifulSoup(html, "lxml")
    orgs: list[dict] = []
    for script in soup.find_all("script", attrs={"type": re.compile("ld\\+json", re.I)}):
        try:
            _walk_jsonld(json.loads(script.string or script.get_text() or ""), orgs)
        except (ValueError, TypeError):
            continue
    is_home = len(info.pages) == 1
    if is_home:
        found = [m.get("content") for m in soup.find_all("meta", attrs={"property": "og:site_name"})]
        found += [m.get("content") for m in soup.find_all("meta", attrs={"name": "application-name"})]
        found += [o.get("name") for o in orgs if isinstance(o.get("name"), str)]
        for n in found:
            n = html_lib.unescape(n or "").strip()
            if n and len(n) <= 80 and n not in info.site_names:
                info.site_names.append(n)
    for org in orgs:
        if is_home or org.get("legalName"):
            for key in ("legalName", "name"):
                if isinstance(org.get(key), str) and org[key].strip():
                    # JSON-LD text is sometimes HTML-escaped ("The Fishin&#039; Co.")
                    info.legal_names.append((html_lib.unescape(org[key]).strip(), f"jsonld-{key}", url))
                    break
        for p in _names_of(org.get("parentOrganization")):
            info.parent_statements.append((p.strip(), "jsonld-parentOrganization", "parentOrganization", url))
        for s in _names_of(org.get("subOrganization")):
            info.sub_organizations.append((s.strip(), url))
        for same in _as_list(org.get("sameAs")):
            m = re.search(r"wikidata\.org/(?:wiki|entity)/(Q\d+)", str(same))
            if m:
                info.wikidata_qids.append((m.group(1), url))

    links = []
    for a in soup.find_all("a", href=True):
        try:
            href = urljoin(url, a["href"])
            link_path = urlsplit(href).path
        except ValueError:   # malformed link, such as "http://[link]": skip it, keep the page
            continue
        if not href.startswith("http"):
            continue
        if dom.registrable_domain(href) != (info.final_domain or info.domain):
            continue
        label = (a.get_text(" ", strip=True) + " " + link_path).lower()
        for kw, prio in LEGAL_LINK_KEYWORDS:
            if kw in label:
                links.append((prio, href.split("#")[0]))
                break

    for tag in soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))

    for method, pattern in CONTROL_PATTERNS:
        for m in pattern.finditer(text):
            if _NEGATION.search(text[max(0, m.start() - 60): m.start() + 1]):
                continue
            if _TRADEMARK_CONTEXT.search(_sentence_around(text, m.start(), m.end())):
                continue
            name = _clean_name(m.group("p"))
            if name and names.is_distinctive(names.core(name)):
                snippet = text[max(0, m.start() - 80): m.end() + 40].strip()
                info.parent_statements.append((name, method, snippet, url))

    for m in _UK_NUMBER.finditer(text):
        window = text[max(0, m.start() - 250): m.end() + 250]
        if _UK_CONTEXT.search(window):
            num = m.group("n").replace(" ", "").upper()
            num = num.zfill(8) if num.isdigit() else num
            if (num, url) not in info.uk_company_numbers:
                info.uk_company_numbers.append((num, url))

    for m in _COPYRIGHT.finditer(text[-4000:] if len(text) > 4000 else text):
        name = _clean_name(m.group("n"))
        if name and names.has_legal_suffix(name):
            info.legal_names.append((name, "copyright", url))

    return text, [h for _, h in sorted(links)]


_YEARS = r"(?:\s*,?\s*(?:19|20)\d{2}(?:\s*[-–—]\s*(?:(?:19|20)?\d{2}|present))?)*\s*,?\s*(?:by\s+)?"
# what may follow the holder's name in a page footer; any other word may continue the name
# ("© Acme Energy" is not a notice of Acme)
_FOOTER_WORDS = (r"(?i:all|privacy|terms|legal|cookies?|site|sitemap|contact|do|your|careers?|accessibility|trademarks?|"
                 r"rights|and\s+its|or\s+its|and/or|registered|imprint|impressum|security|about|help|conditions|disclaimer)\b")
_LEGAL_TAIL = (r"(?:,?\s+(?i:inc|incorporated|corp|corporation|company|co|llc|l\.l\.c|ltd|limited|plc|ag|se|sa|s\.a|nv|n\.v|"
               r"bv|b\.v|gmbh|lp|l\.p|holdings?|group|international)\b\.?)*")


def names_owner(text: str, owner_names: list[str]) -> str | None:
    """The passage in which a page names one of ``owner_names`` as its copyright holder
    ("© 2026 Acme, Inc.") or as the company's owner ("Widget LLC, an Acme company").

    Made to check an owner another source already suggests, never to discover one:
    web agencies and platforms also print their name on their customers' sites."""
    for name in owner_names:
        brand = re.sub(r"\s+", " ", name).strip()
        while (cut := re.sub(_LEGAL_TAIL + r"$", "", brand).strip(" ,.")) and cut != brand:
            brand = cut
        if len(brand) < 3 or not names.is_distinctive(names.core(brand)):
            continue
        b = re.escape(brand).replace(r"\ ", r"\s+")
        holder = re.compile(r"(?:©|\(c\)|\bcopyright\b)\s*(?:©|\(c\))?" + _YEARS + r"(?:the\s+)?" + b + _LEGAL_TAIL
                            + r"(?=\s*(?:$|[^\w\s&'’\-]|(?:19|20)\d{2}\b|" + _FOOTER_WORDS + r"))", re.I)
        member = re.compile(r"\ban?\s+" + b + r"\s+(?:group\s+)?(?:company|business|brand)\b", re.I)
        for pattern in (holder, member):
            for m in pattern.finditer(text):
                if pattern is member and (_NEGATION.search(text[max(0, m.start() - 60): m.start() + 1])
                                          or re.match(r"\s+(?:that|which|we|whose|like|such)\b", text[m.end():])):
                    continue
                return text[max(0, m.start() - 60): m.end() + 30].strip()
    return None


def fetch_site(ctx: Context, domain: str, max_extra_pages: int = 4, quick: bool = False) -> SiteInfo:
    """Fetch and analyse a site.  ``quick`` (used when verifying guessed domains,
    many of which do not answer) uses a short timeout and no retries."""
    info = SiteInfo(domain=domain)
    texts = []
    timeout = min(8.0, ctx.config.website_timeout) if quick else ctx.config.website_timeout
    retries = 0 if quick else 1
    resp = None
    for start in (f"https://{domain}/", f"https://www.{domain}/"):
        resp = ctx.http.get(start, user_agent=ctx.config.web_user_agent, direct=True, timeout=timeout,
                            retries=retries, max_bytes=3_000_000, headers={"Accept": "text/html,application/xhtml+xml"})
        if resp.ok and "html" in resp.headers.get("content-type", "html"):
            break
        if quick and resp.status == 0 and "Timeout" in (resp.error or ""):
            break  # the bare domain hangs; www.<domain> almost always behaves the same
    if not resp or not resp.ok:
        return info
    info.reachable = True
    info.final_url = resp.url
    info.final_domain = dom.registrable_domain(resp.url)
    info.pages.append(resp.url)
    text, links = extract(resp.text, resp.url, info)
    texts.append(text)
    info.page_texts.append((resp.url, text))
    to_visit = []
    for link in links:
        if link not in to_visit and link not in info.pages:
            to_visit.append(link)
    for link in to_visit[:max_extra_pages]:
        r = ctx.http.get(link, user_agent=ctx.config.web_user_agent, direct=True, timeout=timeout,
                         retries=retries, max_bytes=3_000_000, headers={"Accept": "text/html,application/xhtml+xml"})
        if not r.ok or "html" not in r.headers.get("content-type", "html"):
            continue
        if dom.registrable_domain(r.url) != info.final_domain:
            continue
        info.pages.append(r.url)
        t, _ = extract(r.text, r.url, info)
        texts.append(t)
        info.page_texts.append((r.url, t))
    info.normalized_text = names.normalize_text(" \n ".join(texts))
    ctx.mark("website", "ok")
    return info
