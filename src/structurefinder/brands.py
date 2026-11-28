"""Brand / product domains operated by the analysed entity itself.

Subsidiary discovery maps domains to *legal entities*.  Many domains belong to
no subsidiary at all: they are brands, products or services run by the company
directly (facebook.com and threads.net are operated by Meta Platforms, Inc.
itself; Facebook, Inc. is simply Meta's former name).  This module finds them.

Candidates
  * **Wikidata** - official websites (P856) of items the entity owns or
    operates: its brands (P1716), items it is "owner of" (P1830) or that are
    "owned by" it (P127) where the statement indicates control, and
    subsidiaries that Wikidata alone asserted (rejected as legal
    relationships for lack of a second source, but their websites can still
    be checked).
  * **Entity names** - domains derived from the entity's current and former
    names ("Facebook Inc" -> facebook.com).

Verification (:mod:`structurefinder.verify`)
  * **high** confidence: a strong signal - same Microsoft Entra tenant as the
    entity's domain, RDAP registrant is the entity, or the site redirects to
    the entity's domain (or to a brand domain already confirmed as high);
  * **medium** confidence: a medium signal - the site states it is part of
    the entity or names the entity as its operator (a mere mention of the
    entity in the site's text is not enough: an independent body funded by
    the entity, such as Meta's Oversight Board, mentions it too);
  * otherwise a Wikidata candidate is reported as *unconfirmed* (only with
    --show-unconfirmed) and a name-derived guess is dropped.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import domains as dom
from . import jurisdictions, names
from .models import BrandDomain, BrandOrigin, Entity, Relationship
from .services import Services
from .verify import MEDIUM, STRONG, DomainVerifier, Verification

log = logging.getLogger(__name__)

WD_PROP_TEXT = {"P1716": "brand of the entity (P1716)", "P1830": "owned by the entity (P1830)",
                "P127": "owned by the entity (P127)"}


@dataclass
class _Candidate:
    domain: str
    brands: list[str] = field(default_factory=list)
    origins: list[BrandOrigin] = field(default_factory=list)
    from_wikidata: bool = False
    verification: Verification | None = None

    def add(self, brand: str, origin: BrandOrigin, from_wikidata: bool) -> None:
        if brand and brand not in self.brands:
            self.brands.append(brand)
        if origin.detail not in [o.detail for o in self.origins]:
            self.origins.append(origin)
        self.from_wikidata = self.from_wikidata or from_wikidata


def name_domains(name: str, jurisdiction: str | None) -> list[str]:
    """Domains derived from an organisation name ("Facebook Inc" -> facebook.com)."""
    core = names.core(name)
    tokens = core.split()
    if not tokens or len(tokens) > 3 or not names.is_distinctive(core):
        return []
    joined = "".join(tokens)
    if len(joined) < 4 or not joined.isalnum() or joined.isdigit():
        return []
    out = [f"{joined}.com"]
    cc = jurisdictions.cctld(jurisdiction)
    if cc and cc != "com":
        out.append(f"{joined}.{cc}")
    return out


class BrandDomainFinder:
    def __init__(self, svc: Services, entity: Entity, verifier: DomainVerifier, exclude: set[str]):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.verifier = verifier
        self.exclude = set(exclude) | set(entity.domains)

    # -- candidates -------------------------------------------------------------
    def candidates(self, rejected_subsidiaries: list[Relationship]) -> list[_Candidate]:
        found: dict[str, _Candidate] = {}

        def add(domain: str | None, brand: str, origin: BrandOrigin, from_wikidata: bool) -> None:
            if not domain or domain in self.exclude:
                return
            found.setdefault(domain, _Candidate(domain)).add(brand, origin, from_wikidata)

        qid = self.entity.org.wikidata
        if qid:
            for item, props in self.svc.wikidata.owned_items(qid):
                label = item.label or item.qid
                detail = (f'Wikidata: "{label}" ({item.qid}) - '
                          + ", ".join(WD_PROP_TEXT.get(p, p) for p in props))
                for d in item.domains:
                    add(d, label, BrandOrigin("wikidata", detail, f"https://www.wikidata.org/wiki/{item.qid}"), True)

        for r in rejected_subsidiaries:
            if not r.org.wikidata or not r.org.websites:
                continue
            detail = (f'Wikidata: "{r.org.name}" ({r.org.wikidata}) listed as a subsidiary '
                      "(not confirmed as a legal relationship)")
            for url in r.org.websites:
                add(dom.website_domain(url), r.org.name,
                    BrandOrigin("wikidata", detail, f"https://www.wikidata.org/wiki/{r.org.wikidata}"), True)

        for n in self.entity.org.all_names():
            for d in name_domains(n, self.entity.org.jurisdiction):
                add(d, n, BrandOrigin("entity-name", f'derived from the entity name "{n}"'), False)

        ordered = sorted(found.values(), key=lambda c: (not c.from_wikidata, c.domain))
        return ordered

    # -- verification -------------------------------------------------------------
    def _verify(self, cand: _Candidate) -> None:
        cand.verification = self.verifier.verify(cand.domain)

    @staticmethod
    def _grade(cand: _Candidate) -> tuple[str | None, list[str]]:
        v = cand.verification
        if v is None:
            return None, []
        if v.has(STRONG):
            return "high", v.texts(STRONG, MEDIUM)
        if v.has(MEDIUM):
            return "medium", v.texts(MEDIUM)
        return None, []

    def run(self, rejected_subsidiaries: list[Relationship]) -> tuple[list[BrandDomain], list[BrandDomain]]:
        cands = self.candidates(rejected_subsidiaries)
        limit = self.ctx.config.max_brand_lookups
        to_check, skipped = cands[:limit], cands[limit:]
        if to_check:
            with ThreadPoolExecutor(max_workers=max(1, self.ctx.config.workers)) as pool:
                list(pool.map(self._verify, to_check))

        confirmed: list[BrandDomain] = []
        unconfirmed: list[BrandDomain] = []
        graded = {c.domain: self._grade(c) for c in to_check}
        # second pass: a redirect to a brand domain confirmed with high confidence
        high = {d for d, (conf, _s) in graded.items() if conf == "high"}
        for c in to_check:
            if graded[c.domain][0] is None and c.verification and c.verification.final_domain in high:
                graded[c.domain] = ("high", [f"redirects to {c.verification.final_domain}, "
                                             "itself confirmed as the entity's domain"])

        for c in to_check:
            conf, signals = graded[c.domain]
            bd = BrandDomain(domain=c.domain, brands=c.brands, origins=c.origins, signals=signals,
                             confidence=conf)
            if conf:
                confirmed.append(bd)
            elif c.from_wikidata:
                bd.reason = ("no independent confirmation (Entra tenant, RDAP registrant, redirect or "
                             "website statement)")
                unconfirmed.append(bd)
        for c in skipped:
            if c.from_wikidata:
                unconfirmed.append(BrandDomain(domain=c.domain, brands=c.brands, origins=c.origins,
                                               reason="not checked: brand-domain lookup limit reached "
                                                      "(see --max-brand-lookups)"))
        confirmed.sort(key=lambda b: (b.confidence != "high", b.domain))
        return confirmed, unconfirmed
