"""Possible owner of a company that could not be identified.

Small companies, brands and bought companies are in no public registry, so a run
often ends "unresolved" although its website says whose it is.  This module
reports those statements.  They are leads with their evidence, never accepted
parents: identification, ``parents`` and ``subsidiaries`` do not use them.

Three kinds of evidence:

* ``forwards``: the domain forwards to another organisation's website.  A page
  *within* that website ("/locations/acme-tools/") presents the company as part
  of it.  Its front page can also mean a new name of the same company.
* ``states``: the company's own website calls it another company's subsidiary or
  "a Globex company".
* ``registered``: the domain's registration or certificate (today's, or else the one an
  earlier scan saw) names a company with another name; stronger when the website names that
  company too.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from . import domains as dom
from . import names
from .resolve import RIGHTS_HOLDER
from .sources.website import SiteInfo, names_owner

if TYPE_CHECKING:
    from .history import Holder

# besides names.ORGANISATION_WORDS: enough to tell a registrant from a private person
_BUSINESS = re.compile(r"[&+]|\b(?:manufacturing|mfg|industries|products|systems|solutions|technolog\w+|brands?|media|"
                       r"payments|foods?|energy|software|networks?|labs?|studios?|laborator\w+)\b", re.I)
PART = "part_of"                    # subsidiary, brand or product
RENAMED = "renamed_or_part_of"      # the front page does not tell which
_LOCALE = re.compile(r"[a-z]{2}(?:[-_][a-z]{2,4})?", re.I)
_NOTICE = re.compile(r"^(?:(?:©|\(c\)|copyrights?)\s*)+(?:(?:19|20)\d{2}[\s,\-–]*)*", re.I)
# "We operate a World Class Energy Company" praises, it does not name an owner
_PRAISE = re.compile(r"\b(?:operat\w*|run|running|build\w*|becom\w*|creat\w*|lead\w*|own)\s+(?:an?\s+)?$", re.I)
_FRONT = re.compile(r"(?:index|home|default|main|start|welcome)(?:\.\w{2,5})?", re.I)


@dataclass
class PossibleOwner:
    organisation: str | None
    domain: str | None
    relationship: str
    evidence: list[tuple[str, str]] = field(default_factory=list)   # (kind, statement)
    weak: bool = False

    @property
    def confidence(self) -> str:
        if len({k for k, _ in self.evidence}) > 1 and self.relationship == PART:
            return "high"
        return "low" if self.weak else "medium"

    def to_dict(self) -> dict:
        return {"organisation": self.organisation, "domain": self.domain, "relationship": self.relationship,
                "confidence": self.confidence,
                "evidence": [{"kind": k, "statement": s} for k, s in self.evidence]}


def _squash(text: str | None) -> str:
    # "&" and "and" are often left out of a domain
    return re.sub(r"\band\b|[^a-z0-9]", "", names.canonical(text) if text else "")


def _label(domain: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (domain or "").split(".")[0].lower())


def is_inner_page(url: str | None) -> bool:
    """The address leads into a website, not to its front page or a language's front page."""
    parts = [p for p in urlsplit(url or "").path.split("/") if p]
    while parts and (_LOCALE.fullmatch(parts[0]) or _FRONT.fullmatch(parts[0])):
        parts.pop(0)
    return bool(parts)


def offers_domain(url: str | None, domain: str) -> bool:
    """A sale or parking page: the address it forwards to carries the domain itself."""
    s = urlsplit(url or "")
    return domain.lower() in f"{s.path}?{s.query}#{s.fragment}".lower()


def abbreviates(short: str, org: str) -> bool:
    """``short`` is put together from the beginnings of the organisation's words, in order:
    "gfe" and "globfood" for "Globex Food Enterprises, Inc."."""
    words = [w for w in (re.sub(r"[^a-z0-9]", "", w) for w in re.split(r"[\s\-/]+", names.canonical(org))) if w]
    reached = {0}                       # how much of ``short`` the words so far can spell
    for i, w in enumerate(words):
        new = set() if i == 0 else set(reached)          # the first word must take part ("the" is gone already)
        for at in reached:
            n = 0
            while n < len(w) and at + n < len(short) and w[n] == short[at + n]:
                n += 1
                new.add(at + n)
        if not new:
            return False
        reached = new
    return len(short) > 1 and len(short) in reached


def same_company(org: str, own: list[str]) -> bool:
    """``org`` may be the company itself under a longer, shorter or older name.  Said generously:
    a doubtful name is left out rather than reported as an owner."""
    o = _squash(org)
    first = _squash(org.split()[0]) if org.split() else ""
    core = _squash(names.core(org)) or o
    for name in own:
        n = _squash(name)
        if not n:
            continue
        if n in o or core in n or abbreviates(n, org) or (len(first) > 3 and n.startswith(first)):
            return True
        head = _squash(name.split()[0]) if " " in name else ""
        if len(head) > 3 and o.startswith(head):
            return True
    return False


def named_like(org: str, domain: str | None) -> bool:
    """The website's domain begins with the organisation's name, or the reverse."""
    label, core = _label(domain), _squash(names.core(org))
    return min(len(label), len(core)) > 3 and (label.startswith(core) or core.startswith(label))


def possible_owners(name: str | None, domain: str | None, site: SiteInfo | None,
                    registered: list[str], earlier: Holder | None = None) -> list[PossibleOwner]:
    if not domain or site is None:
        return []
    own = [n for n in (name, _label(domain)) if n]
    out: list[PossibleOwner] = []

    def usable(org: str) -> bool:
        return (bool(org) and not dom.registrable_domain(org) and not RIGHTS_HOLDER.search(org)
                and names.is_distinctive(names.core(org)) and not same_company(org, own))

    def add(org: str | None, target: str | None, rel: str, kind: str, statement: str, weak: bool = False) -> None:
        for p in out:
            if org and (names.names_match(org, p.organisation) if p.organisation else named_like(org, p.domain)):
                p.organisation = p.organisation or org
                p.evidence.append((kind, statement))
                p.weak = p.weak and weak
                return
        out.append(PossibleOwner(org, target, rel, [(kind, statement)], weak))

    if site.redirected_offsite:
        target = site.final_domain
        if (offers_domain(site.final_url, domain) or dom.is_shared_platform(target)
                or _label(target) == _label(domain)):
            return []
        inner = is_inner_page(site.final_url)
        holders = {names.canonical(n): n for n, _, _ in site.legal_names if usable(n) and names.has_legal_suffix(n)}
        org = next(iter(holders.values())) if len(holders) == 1 else next(
            (n for n in site.site_names if usable(n) and named_like(n, target)), None)
        add(org, target, PART if inner else RENAMED, "forwards",
            f"{domain} forwards to {site.final_url}" + (
                ", a page within another organisation's website" if inner else
                ", another website's front page: a new name of the same company, or its owner"), weak=not inner)
    else:
        for org, method, snippet, url in site.parent_statements:
            before = snippet[:max(snippet.find(org), 0)]
            if not usable(org) or _PRAISE.search(before):
                continue
            slogan = method == "a-x-company"
            # "Acme India, a subsidiary of Acme" in a director's biography is about another company
            if not (slogan or method.startswith("jsonld")) and not any(n in _squash(before) for n in map(_squash, own) if n):
                continue
            add(org, None, PART, "states", f"{url} says: \"{snippet}\"", weak=slogan)

    text = "\n".join(t for _, t in site.page_texts)
    known = [n for n in registered if not (earlier and n == earlier.organisation)]
    itself = any(same_company(n, own) and names.has_legal_suffix(n) for n in registered)
    for org in dict.fromkeys(_NOTICE.sub("", n).strip() for n in known + ([earlier.organisation] if earlier else [])):
        if not usable(org):
            continue
        if not (names.looks_like_organisation(org) or _BUSINESS.search(org) or len(org.split()) == 1):
            continue    # a private person who registered it
        passage = names_owner(text, [org])
        if itself and not passage:
            continue    # the company's own legal name is known: the other one may be a former owner or a supplier
        add(org, None, PART, "registered", (earlier.describe(domain) if earlier and org == earlier.organisation else
                                       f"the registration, certificate or website notice of {domain} names {org}")
            + (f"; the website {'it forwards to' if site.redirected_offsite else 'there'} says: \"{passage}\"" if passage else ""), weak=not passage)
    return out
