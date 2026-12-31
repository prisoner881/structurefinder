"""Find a web domain for each accepted parent/subsidiary.

1. **Stated websites** - the organisation's official website in Wikidata
   (found via its Wikidata item, or by looking its LEI/CIK up in Wikidata).
2. **Guess and verify** - for organisations without a stated website, try a
   few domains derived from the name (``Acme Widgets LLC`` -> ``acmewidgets.com``
   plus a country-code TLD for its jurisdiction).  A guessed domain is kept
   only if at least one verification signal holds:

   a strong or medium signal from :mod:`structurefinder.verify` holds (same
   Entra tenant, RDAP registrant, redirect to the entity's domain, the site
   states it is part of the entity or names it as operator, or the site shows
   the organisation's full legal name *and* names the analysed entity).

If no domain is found the relationship is still reported, with the notice
"Domain could not be obtained."
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

from . import domains as dom
from . import jurisdictions, names
from .models import NOTICE_NO_DOMAIN, NOTICE_NOT_ATTEMPTED, DomainFinding, Entity, OrgRef, Relationship
from .resolve import records_consistent
from .services import Services
from .verify import MEDIUM, STRONG, DomainVerifier

log = logging.getLogger(__name__)
BRANCH = re.compile(r"\b(branch|branch office|succursale|sucursal|zweigniederlassung|niederlassung|分公司)\b", re.I)


def guess_candidates(org: OrgRef) -> list[str]:
    core_name = names.core(org.name)
    tokens = core_name.split()
    if not tokens or len(tokens) > 3:
        return []
    joined = "".join(tokens)
    if len(joined) < 4 or not joined.isalnum() or joined.isdigit():
        return []
    if not names.is_distinctive(core_name):
        return []
    out = [f"{joined}.com"]
    cc = jurisdictions.cctld(org.jurisdiction)
    if cc and cc != "com":
        out.append(f"{joined}.{cc}")
    # the brand behind the name: "Aerohive Networks, Inc." -> aerohive.com
    brand = names.brand_core(org.name).replace(" ", "")
    if brand != joined and len(brand) >= 4 and brand.isalnum() and names.is_distinctive(brand):
        out.append(f"{brand}.com")
    if len(tokens) > 1:
        out.append(f"{'-'.join(tokens)}.com")
    return out[:4]


class DomainFinder:
    def __init__(self, svc: Services, entity: Entity, verifier: DomainVerifier | None = None):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.verifier = verifier or DomainVerifier(svc, entity)
        self.entity_domains = self.verifier.entity_domains
        self.own_domains = self.verifier.own_domains

    def verify_guess(self, domain: str, org: OrgRef) -> list[str]:
        """Signals for a guessed domain; empty if it should not be used.
        Weak signals (a bare mention of the entity) are not enough."""
        return self.verifier.verify(domain, org).texts(STRONG, MEDIUM)

    # -- main ----------------------------------------------------------------------
    def _stated_domains(self, rels: list[Relationship]) -> None:
        wd = self.svc.wikidata
        leis = [r.org.lei for r in rels if r.org.lei and not r.org.wikidata]
        ciks = [r.org.cik for r in rels if r.org.cik and not r.org.wikidata]
        by_lei = wd.qids_by_identifier("P1278", leis) if leis else {}
        by_cik = wd.qids_by_identifier("P5531", ciks) if ciks else {}
        found_qid = {id(r): by_lei.get(r.org.lei or "") or by_cik.get(r.org.cik or "") for r in rels
                     if not r.org.wikidata}
        details = wd.details([q for q in [r.org.wikidata for r in rels] + list(found_qid.values()) if q])
        for r in rels:
            item = details.get(r.org.wikidata or found_qid.get(id(r)) or "")
            if item and not self._item_matches(item, r.org):
                item = None
            elif item and not r.org.wikidata:
                # only adopt a QID found via LEI/CIK once the item is confirmed to be
                # this organisation (items sometimes carry a subsidiary's LEI)
                r.org.wikidata = item.qid
            urls = list(r.org.websites) + (item.websites if item else [])
            seen = []
            for url in urls:
                d = dom.website_domain(url)
                if d and d not in seen:
                    seen.append(d)
            for d in seen:
                note = "same domain as the analysed entity" if d in self.own_domains else None
                srcs = sorted({r.org.website_sources.get(u, "Wikidata") for u in urls if dom.website_domain(u) == d})
                r.domains.append(DomainFinding(domain=d, method=f"stated-website ({', '.join(srcs)})", note=note))

    @staticmethod
    def _item_matches(item, org: OrgRef) -> bool:
        """Only use a Wikidata item's website for ``org`` if the item really is
        that organisation: identifiers must not conflict and names must agree."""
        if org.lei and item.lei and org.lei != item.lei:
            return False
        if org.cik and item.cik and org.cik != item.cik:
            return False
        return records_consistent(item.orgref(), org)

    def _guess_one(self, r: Relationship) -> None:
        for cand in guess_candidates(r.org):
            if cand in self.own_domains:
                continue
            signals = self.verify_guess(cand, r.org)
            if signals:
                r.domains.append(DomainFinding(domain=cand, method="guessed-and-verified", signals=signals))
                return

    def _guess_and_report(self, rel: Relationship) -> None:
        self._guess_one(rel)
        for f in rel.domains:
            self.ctx.progress.found(f.domain, "domain", rel.org.name)
        self.ctx.progress.advance()

    def run(self, rels: list[Relationship], max_lookups: int | None = None, skip_branches: bool = False) -> None:
        rels = [r for r in rels if r.accepted]
        if not rels:
            return
        self._stated_domains(rels)
        # cheap extra corroboration for stated domains (no site fetch)
        def corroborate(r: Relationship) -> None:
            for f in r.domains:
                if f.domain not in self.own_domains:
                    f.signals.extend(self.verifier.verify(f.domain, r.org, fetch=False,
                                                          stop_at_strong=False).texts())
        with ThreadPoolExecutor(max_workers=max(1, self.ctx.config.workers)) as pool:
            list(pool.map(corroborate, rels))

        todo = [r for r in rels if not r.domains]
        if skip_branches:  # branch offices share their company's domain; guessing one is wasted effort
            todo = [r for r in todo if not BRANCH.search(r.org.name)]
        cfg = self.ctx.config
        cap = cfg.max_domain_lookups if max_lookups is None else max_lookups
        attempt = todo[:cap] if cfg.domain_guessing else []
        skipped = {id(r) for r in (todo[cap:] if cfg.domain_guessing else [])}
        if attempt:
            with ThreadPoolExecutor(max_workers=max(1, cfg.workers)) as pool:
                self.ctx.progress.advance(len(rels) - len(attempt))
                list(pool.map(self._guess_and_report, attempt))
        for r in rels:
            if r.domains:
                r.domain_status = "found"
                r.domain_notice = None
            elif id(r) in skipped:
                r.domain_status = "not_attempted"
                r.domain_notice = NOTICE_NOT_ATTEMPTED
            else:
                r.domain_status = "not_found"
                r.domain_notice = NOTICE_NO_DOMAIN
