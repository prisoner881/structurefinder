"""Find a web domain for each accepted parent/subsidiary.

1. **Stated websites** - the organisation's official website in Wikidata
   (found via its Wikidata item, or by looking its LEI/CIK up in Wikidata).
2. **Guess and verify** - for organisations without a stated website, try a
   few domains derived from the name (``Acme Widgets LLC`` -> ``acmewidgets.com``
   plus a country-code TLD for its jurisdiction).  A guessed domain is kept
   only if at least one verification signal holds:

   * it is in the same Microsoft Entra tenant as the analysed entity's domain;
   * it redirects to one of the analysed entity's domains;
   * the site states that it is a subsidiary of / part of the analysed entity;
   * the site shows the organisation's full legal name (with legal form) *and*
     names the analysed entity.

If no domain is found the relationship is still reported, with the notice
"Domain could not be obtained."
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from . import domains as dom
from . import jurisdictions, names
from .models import NOTICE_NO_DOMAIN, NOTICE_NOT_ATTEMPTED, DomainFinding, Entity, OrgRef, Relationship
from .resolve import records_consistent
from .services import Services
from .sources.website import fetch_site

log = logging.getLogger(__name__)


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
    if len(tokens) > 1:
        out.append(f"{'-'.join(tokens)}.com")
    return out[:3]


class DomainFinder:
    def __init__(self, svc: Services, entity: Entity):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.entity_domains = set(entity.domains)
        self.entity_tenants = {t for t in (svc.entra.tenant_id(d) for d in entity.domains[:5]) if t}
        self._entity_names = entity.org.all_names()
        # loose mentions of the entity: distinctive multi-word or long cores
        self._entity_cores = set()
        for n in self._entity_names:
            c = names.core(n)
            if names.is_distinctive(c) and (len(c.split()) >= 2 or len(c) >= 6):
                self._entity_cores.add(c)

    # -- signals -----------------------------------------------------------------
    def _mentions_entity(self, text: str) -> bool:
        if any(names.text_contains_name(text, n) for n in self._entity_names):
            return True
        return any(f" {c} " in text for c in self._entity_cores)

    def _states_entity_parent(self, site) -> bool:
        return any(names.any_names_match([p], self._entity_names) or names.core(p) in self._entity_cores
                   for p, _m, _s, _u in site.parent_statements)

    def tenant_signal(self, domain: str) -> str | None:
        if not self.entity_tenants:
            return None
        t = self.svc.entra.tenant_id(domain)
        if t and t in self.entity_tenants:
            return "same Microsoft Entra tenant as the analysed entity's domain"
        return None

    def verify_guess(self, domain: str, org: OrgRef) -> list[str]:
        t = self.tenant_signal(domain)
        if t:
            return [t]  # conclusive on its own; no need to fetch the site
        signals: list[str] = []
        site = fetch_site(self.ctx, domain, max_extra_pages=2, quick=True)
        if not site.reachable:
            return signals
        if site.redirected_offsite:
            if site.final_domain in self.entity_domains:
                signals.append(f"redirects to the analysed entity's domain {site.final_domain}")
            return signals  # content describes some other site
        if self._states_entity_parent(site):
            signals.append("website states it is part of the analysed entity")
        text = site.normalized_text
        legal = [n for n in org.all_names() if names.has_legal_suffix(n)]
        if any(names.text_contains_name(text, n) for n in legal) and self._mentions_entity(text):
            signals.append("website shows the organisation's legal name and names the analysed entity")
        return signals

    # -- main ----------------------------------------------------------------------
    def _stated_domains(self, rels: list[Relationship]) -> None:
        wd = self.svc.wikidata
        leis = [r.org.lei for r in rels if r.org.lei and not r.org.wikidata]
        ciks = [r.org.cik for r in rels if r.org.cik and not r.org.wikidata]
        by_lei = wd.qids_by_identifier("P1278", leis) if leis else {}
        by_cik = wd.qids_by_identifier("P5531", ciks) if ciks else {}
        for r in rels:
            if not r.org.wikidata:
                r.org.wikidata = by_lei.get(r.org.lei or "") or by_cik.get(r.org.cik or "")
        details = wd.details([r.org.wikidata for r in rels if r.org.wikidata])
        for r in rels:
            item = details.get(r.org.wikidata or "")
            if item and not self._item_matches(item, r.org):
                item = None
            urls = list(r.org.websites) + (item.websites if item else [])
            seen = []
            for url in urls:
                d = dom.website_domain(url)
                if d and d not in seen:
                    seen.append(d)
            for d in seen:
                note = "same domain as the analysed entity" if d in self.entity_domains else None
                r.domains.append(DomainFinding(domain=d, method="stated-website (Wikidata)", note=note))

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
            if cand in self.entity_domains:
                continue
            signals = self.verify_guess(cand, r.org)
            if signals:
                r.domains.append(DomainFinding(domain=cand, method="guessed-and-verified", signals=signals))
                return

    def run(self, rels: list[Relationship]) -> None:
        rels = [r for r in rels if r.accepted]
        if not rels:
            return
        self._stated_domains(rels)
        # cheap extra corroboration for stated domains
        for r in rels:
            for f in r.domains:
                if f.domain not in self.entity_domains:
                    sig = self.tenant_signal(f.domain)
                    if sig:
                        f.signals.append(sig)

        todo = [r for r in rels if not r.domains]
        cfg = self.ctx.config
        attempt = todo[: cfg.max_domain_lookups] if cfg.domain_guessing else []
        skipped = {id(r) for r in (todo[cfg.max_domain_lookups:] if cfg.domain_guessing else [])}
        if attempt:
            with ThreadPoolExecutor(max_workers=max(1, cfg.workers)) as pool:
                list(pool.map(self._guess_one, attempt))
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
