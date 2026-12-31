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
from .models import BrandDomain, BrandHint, BrandOrigin, Entity, Relationship
from .services import Services
from .verify import MEDIUM, STRONG, DomainVerifier, Verification

log = logging.getLogger(__name__)

WD_PROP_TEXT = {"P1716": "brand of the entity (P1716)", "P1830": "owned by the entity (P1830)",
                "P127": "owned by the entity (P127)", "P1365": "replaced by the entity (P1365)",
                "P1366": "replaced by the entity (P1366)", "P155": "predecessor of the entity (P155)",
                "P156": "predecessor of the entity (P156)", "P7888": "merged into the entity (P7888)"}

# trailing words dropped for an extra, shorter candidate ("SunTrust Bank" -> suntrust.com)
_GENERIC_TAIL = names.GENERIC_TAIL


@dataclass
class _Candidate:
    domain: str
    brands: list[str] = field(default_factory=list)
    origins: list[BrandOrigin] = field(default_factory=list)
    stated: bool = False   # a source states this website (vs. a domain derived from a name)
    verification: Verification | None = None

    def add(self, brand: str, origin: BrandOrigin, stated: bool) -> None:
        if brand and brand not in self.brands:
            self.brands.append(brand)
        if origin.detail not in [o.detail for o in self.origins]:
            self.origins.append(origin)
        self.stated = self.stated or stated


def name_domains(name: str, jurisdiction: str | None) -> list[str]:
    """Domains derived from an organisation name ("Facebook Inc" -> facebook.com,
    "SunTrust Bank" -> suntrustbank.com and suntrust.com)."""
    tokens = names.core(name).split()
    variants = [tokens]
    if "and" in tokens[1:-1]:  # "BB&T" -> "bb and t": also try "bbt"
        variants.append([t for t in tokens if t != "and"])
    short = list(tokens)
    if short[-2:] == ["national", "association"]:
        short = short[:-2]
    while len(short) > 1 and short[-1] in _GENERIC_TAIL:
        short = short[:-1]
    if short != tokens and short not in variants:
        variants.append(short)
    out: list[str] = []
    cc = jurisdictions.cctld(jurisdiction)
    for toks in variants:
        core = " ".join(toks)
        if not toks or len(toks) > 3 or not names.is_distinctive(core):
            continue
        joined = "".join(toks)
        # 3 letters is allowed (ibm.com, bbt.com): brand candidates are always verified
        if len(joined) < 3 or not joined.isalnum() or joined.isdigit():
            continue
        for d in [f"{joined}.com"] + ([f"{joined}.{cc}"] if cc and cc != "com" else []):
            if d not in out:
                out.append(d)
    return out


class BrandDomainFinder:
    def __init__(self, svc: Services, entity: Entity, verifier: DomainVerifier, exclude: set[str]):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.verifier = verifier
        self.exclude = set(exclude) | set(entity.domains)

    # -- candidates -------------------------------------------------------------
    def candidates(self, rejected_subsidiaries: list[Relationship],
                   hints: list[BrandHint] | None = None) -> list[_Candidate]:
        """Candidates in priority order (the lookup limit keeps the first ones):
        stated websites first, then domains derived from names."""
        found: dict[str, _Candidate] = {}
        hints = hints or []

        def add(domain: str | None, brand: str, origin: BrandOrigin, stated: bool) -> None:
            if not domain or domain in self.exclude:
                return
            found.setdefault(domain, _Candidate(domain)).add(brand, origin, stated)

        qid = self.entity.org.wikidata
        if qid:
            wd = self.svc.wikidata
            for item, props in wd.owned_items(qid) + wd.predecessors(qid):
                label = item.label or item.qid
                detail = (f'Wikidata: "{label}" ({item.qid}) - '
                          + ", ".join(WD_PROP_TEXT.get(p, p) for p in props))
                origin = BrandOrigin("wikidata", detail, f"https://www.wikidata.org/wiki/{item.qid}")
                for d in item.domains:
                    add(d, label, origin, True)
                if not item.domains:  # e.g. a predecessor without a recorded website
                    hints = hints + [BrandHint(origin=origin, brand=label, name=label)]

        for h in hints:
            if h.url:
                add(dom.website_domain(h.url), h.brand, h.origin, True)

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

        # names supplied by other sources (former names, merged predecessors), in
        # the order given (FDIC predecessors are most recent first)
        for h in hints:
            if h.name and not h.url:
                for d in name_domains(h.name, self.entity.org.jurisdiction):
                    add(d, h.brand, h.origin, False)

        # stable sort: stated websites first, otherwise keep insertion order
        return sorted(found.values(), key=lambda c: not c.stated)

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

    def run(self, rejected_subsidiaries: list[Relationship],
            hints: list[BrandHint] | None = None) -> tuple[list[BrandDomain], list[BrandDomain]]:
        cands = self.candidates(rejected_subsidiaries, hints)
        limit = self.ctx.config.max_brand_lookups
        to_check, skipped = cands[:limit], cands[limit:]
        if to_check:
            with ThreadPoolExecutor(max_workers=max(1, self.ctx.config.workers)) as pool:
                self.ctx.progress.set(total=len(to_check))

                def verify(c):
                    self._verify(c)
                    self.ctx.progress.advance()

                list(pool.map(verify, to_check))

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
            elif c.stated:
                bd.reason = ("no independent confirmation (Entra tenant, RDAP registrant, redirect or "
                             "website statement)")
                unconfirmed.append(bd)
        for c in skipped:
            if c.stated:
                unconfirmed.append(BrandDomain(domain=c.domain, brands=c.brands, origins=c.origins,
                                               reason="not checked: brand-domain lookup limit reached "
                                                      "(see --max-brand-lookups)"))
        confirmed.sort(key=lambda b: (b.confidence != "high", b.domain))
        return confirmed, unconfirmed
