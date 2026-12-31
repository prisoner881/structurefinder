"""Related domains supplied by the user: domainfinder results and plain lists.

These domains have already been verified as belonging to the analysed
company's group (domainfinder's ``owned`` section: high confidence, strong
evidence).  structurefinder does not re-verify that ownership.  Its job is to
work out **which legal entity operates each domain** and to use that:

* a domain registered to (or certified for) the analysed entity is one of its
  own (brand) domains;
* a domain registered to a known subsidiary becomes that subsidiary's domain;
* a domain registered to an organisation not yet known is a *lead*: it adds a
  tier-B "domain_ownership" claim that the organisation is a subsidiary (so a
  second independent source is still needed), and the organisation is looked
  up in GLEIF to see whether its parent chain leads to the analysed entity;
* a domain registered to the entity's parent is attributed to the parent and
  never turned into a subsidiary claim;
* anything else is listed as "operating entity not determined".

domainfinder's ``needs_review`` and ``rejected`` sections are ignored: their
confidence is too low to operate on.
"""

from __future__ import annotations

import csv
import io
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import domains as dom
from . import names
from .contacts import DomainContacts, contacts_from_domainfinder

log = logging.getLogger(__name__)

# Organisation names that describe a registrar, brand-protection service,
# privacy proxy, domain reseller or infrastructure provider rather than the domain's operator.
_NOT_OPERATORS = re.compile(
    r"\b(?:markmonitor|csc corporate domains|corporation service company|safenames|com laude|"
    r"brandsight|clarivate|domain(?:s)? by proxy|whoisguard|contact privacy|perfect privacy|"
    r"dnstination|domain(?:s)? under protection|domain protection services|privacy ?guardian|domain licenses|"
    r"whois privacy|proxy protection|super privacy|identity shield|registration private|"
    r"privacy service|redacted|withheld|data protected|identity protection|registrar|"
    r"cloudflare|akamai|fastly|amazon(?:\.com)?(?: web services)?|google (?:llc|trust services)|"
    r"microsoft corporation|digicert|sectigo|let'?s encrypt|globalsign|entrust|godaddy|"
    r"csc digital brand services|hugedomains(?:\.com)?|buydomains(?:\.com)?|namebright(?:\.com)?|turncommerce|dropcatch(?:\.com)?|"
    r"automattic|wix\.com|squarespace|shopify|hubspot|salesforce|incapsula|imperva|zscaler)\b",
    re.I)


def is_operator_name(name: str | None, entity_names: list[str] | None = None) -> bool:
    """True if ``name`` can be taken as the organisation operating a domain.
    Registrars, privacy proxies and infrastructure providers are not, unless
    that provider is the analysed entity itself (Microsoft's own domains)."""
    if not name or not name.strip():
        return False
    if entity_names and names.any_names_match([name], entity_names):
        return True
    if _NOT_OPERATORS.search(name):
        return False
    core = names.core(name)
    # short names are fine with a legal form ("CA, Inc."), not on their own
    return names.is_distinctive(core) or (names.has_legal_suffix(name) and len(core.replace(" ", "")) >= 2)


def trim_org_name(name: str) -> str:
    """Drop a trailing description after a complete legal name
    ("ADP Brasil LTDA - Sede ADP Labs" -> "ADP Brasil LTDA")."""
    name = " ".join(name.split())
    for sep in (" - ", " | ", " / ", " (", ", c/o "):
        head = name.split(sep, 1)[0].strip(" ,")
        if head != name and names.has_legal_suffix(head) and names.is_distinctive(names.core(head)):
            return head
    return name


@dataclass
class RelatedDomain:
    domain: str
    sources: list[str] = field(default_factory=list)       # human-readable provenance
    registrant_org: str | None = None
    cert_org: str | None = None
    score: int | None = None                                 # best domainfinder score
    final_domain: str | None = None                          # where its website ends up
    contacts: DomainContacts | None = None                   # registration contacts (RDAP)

    def operator(self, entity_names: list[str] | None = None) -> tuple[str, str] | None:
        """(name, basis) of the organisation operating the domain, if known.
        The registrant comes first; a certificate's organisation is used only
        when the registration names none (certificates may be a vendor's)."""
        if is_operator_name(self.registrant_org, entity_names):
            return trim_org_name(self.registrant_org), "registrant"
        if is_operator_name(self.cert_org, entity_names):
            return trim_org_name(self.cert_org), "certificate"
        return None

    def merge(self, other: "RelatedDomain") -> None:
        for s in other.sources:
            if s not in self.sources:
                self.sources.append(s)
        self.registrant_org = self.registrant_org or other.registrant_org
        self.cert_org = self.cert_org or other.cert_org
        self.final_domain = self.final_domain or other.final_domain
        self.contacts = self.contacts or other.contacts
        if other.score is not None and (self.score is None or other.score > self.score):
            self.score = other.score


@dataclass
class DomainfinderRun:
    path: str
    seed: str | None
    gleif: dict | None
    parent_warning: str | None
    root_warning: str | None
    owned: int
    ignored_review: int
    ignored_low_score: int = 0
    # organisation named by the seed domain's own registration (RDAP registrant) or
    # TLS certificate, as domainfinder recorded it (privacy proxies excluded)
    seed_orgs: list[str] = field(default_factory=list)


@dataclass
class RelatedInput:
    domains: dict[str, RelatedDomain] = field(default_factory=dict)
    runs: list[DomainfinderRun] = field(default_factory=list)
    lists: list[str] = field(default_factory=list)
    skipped_entries: list[str] = field(default_factory=list)

    def add(self, rd: RelatedDomain) -> None:
        if rd.domain in self.domains:
            self.domains[rd.domain].merge(rd)
        else:
            self.domains[rd.domain] = rd

    def __bool__(self) -> bool:
        return bool(self.domains)


def _fingerprint_names(item: dict) -> tuple[str | None, str | None, str | None]:
    fp = item.get("fingerprint") or {}
    rdap = fp.get("rdap") or {}
    cert = fp.get("cert") or {}
    web = fp.get("web") or {}
    final = dom.registrable_domain(web.get("final_url")) if web.get("final_url") else None
    return (rdap.get("registrant_org") or None, cert.get("subject_org") or None, final)


DEFAULT_MIN_SCORE = 70


def load_domainfinder(path: str, into: RelatedInput, min_score: int = DEFAULT_MIN_SCORE) -> DomainfinderRun:
    """Read a domainfinder JSON file (``-o results.json``).  Only ``owned``
    domains with a score of at least ``min_score`` are kept (domainfinder's
    owned list can hold lower scores, e.g. attested domains or a lowered
    threshold)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "owned" not in data:
        raise ValueError(f"{path} is not domainfinder JSON output (no 'owned' section)")
    owned = data.get("owned") or []
    used = low = 0
    for item in owned:
        domain = dom.registrable_domain(item.get("domain_ascii") or item.get("domain"))
        if not domain:
            continue
        score = item.get("score")
        if not isinstance(score, (int, float)) or score < min_score:
            low += 1
            continue
        used += 1
        reg, cert, final = _fingerprint_names(item)
        contacts = contacts_from_domainfinder((item.get("fingerprint") or {}).get("rdap"))
        into.add(RelatedDomain(domain=domain, sources=[f"domainfinder {Path(path).name} (score {item.get('score')})"],
                               registrant_org=reg, cert_org=cert, score=item.get("score"), final_domain=final,
                               contacts=contacts))
    root = data.get("root_check") or {}
    run = DomainfinderRun(
        path=path, seed=dom.registrable_domain(data.get("seed_ascii") or data.get("seed")),
        gleif=data.get("gleif") if isinstance(data.get("gleif"), dict) else None,
        parent_warning=data.get("parent_warning") or None,
        root_warning=(root.get("headline") or "root check: " + str(root.get("status"))) if root.get("status") not in (None, "ok") else None,
        owned=used, ignored_review=len(data.get("needs_review") or []), ignored_low_score=low,
        seed_orgs=[n for n in ((data.get("seed_fingerprint") or {}).get("org_names") or [])
                   if isinstance(n, str) and n.strip()])
    into.runs.append(run)
    return run


def parse_domain_list(text: str) -> tuple[list[str], list[str]]:
    """Domains from a comma/newline separated list (CSV quoting, '#' comments).
    Returns (registrable domains, skipped entries)."""
    out, skipped = [], []
    lines = [ln.split("#", 1)[0] for ln in text.splitlines()]
    for row in csv.reader(io.StringIO("\n".join(lines))):
        for cell in row:
            cell = cell.strip()
            if not cell:
                continue
            d = dom.registrable_domain(cell) if re.search(r"[A-Za-z]", cell) else None
            if d and d not in out:
                out.append(d)
            elif not d:
                skipped.append(cell)
    return out, skipped


def load_list(path: str, into: RelatedInput) -> int:
    text = Path(path).read_text(encoding="utf-8-sig") if path != "-" else __import__("sys").stdin.read()
    found, skipped = parse_domain_list(text)
    for d in found:
        into.add(RelatedDomain(domain=d, sources=[f"list {Path(path).name if path != '-' else 'stdin'}"]))
    into.lists.append(path)
    into.skipped_entries.extend(skipped)
    return len(found)


def load_inputs(domainfinder_files: list[str], list_files: list[str], inline: list[str],
                min_score: int = DEFAULT_MIN_SCORE) -> RelatedInput:
    ri = RelatedInput()
    for p in domainfinder_files:
        load_domainfinder(p, ri, min_score)
    for p in list_files:
        load_list(p, ri)
    for chunk in inline:
        found, skipped = parse_domain_list(chunk)
        for d in found:
            ri.add(RelatedDomain(domain=d, sources=["command line"]))
        ri.skipped_entries.extend(skipped)
    return ri
