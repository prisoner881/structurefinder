"""Collect parent/subsidiary claims about a resolved entity from every source."""

from __future__ import annotations

import logging
import re

from . import domains as dom
from . import jurisdictions, names
from .models import (DIRECT, INDIRECT, PARENT, SUBSIDIARY, TIER_A, TIER_B, TIER_C, ULTIMATE, UNSPECIFIED,
                     BrandHint, BrandOrigin, Claim, Entity, Evidence, OrgRef)
from .resolve import runs_website
from .services import Services
from .sources import cms as cms_mod
from .sources import fdic as fdic_mod
from .sources import gleif as gleif_mod
from .sources import ownerlist
from .sources.website import SiteInfo, names_owner

log = logging.getLogger(__name__)

GLEIF_RECORD_URL = "https://search.gleif.org/#/record/{lei}"
FERC1_URL = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/stable/ferc1_xbrl.sqlite.zip"
WIKIDATA_URL = "https://www.wikidata.org/wiki/{qid}"
WD_PROPS = {"P749": "parent organization (P749)", "P355": "has subsidiary (P355)",
            "P127": "owned by (P127) as sole or majority owner"}

MAX_PARENTS_CHECKED = 3   # supposed parents whose own website is read


def _is_self(entity: Entity, org: OrgRef) -> bool:
    e = entity.org
    if e.id_pairs() & org.id_pairs():
        return True
    return names.any_names_match(e.all_names(), org.all_names(), allow_missing_suffix=False)


class Collector:
    def __init__(self, svc: Services, entity: Entity, site: SiteInfo | None):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.site = site
        self.claims: list[Claim] = []
        self.parent_info: dict = {}
        self.brand_hints: list[BrandHint] = []

    def add(self, relation: str, level: str, org: OrgRef, ev: Evidence) -> None:
        if not org.name or _is_self(self.entity, org):
            return
        self.claims.append(Claim(relation, level, org, ev))

    def run(self) -> tuple[list[Claim], dict]:
        steps = [self.gleif_parents, self.companies_house_parents, self.wikidata_relations,
                 self.website_statements, self.sec_reverse_parents, self.gleif_children,
                 self.sec_children, self.fdic_relations, self.nic_relations, self.cms_relations,
                 self.irs990_relations, self.sam_parents,
                 self.norway_relations, self.denmark_relations,
                 self.fcc_relations, self.brokercheck_parents, self.ferc_relations,
                 self.owner_named_by_website, self.listed_by_parent]  # last: they check the parents the others claim
        self.ctx.progress.stage(2, "Asking the sources about owners and subsidiaries", len(steps))
        for step in steps:
            self.ctx.progress.advance(0 if step is steps[0] else 1)
            self.ctx.progress.count("Statements collected", len(self.claims))
            try:
                step()
            except Exception as exc:  # one failing source must not sink the run
                log.exception("collector step %s failed", step.__name__)
                self.ctx.error(step.__name__, f"unexpected error: {exc}")
        return self.claims, self.parent_info

    # -- parents ---------------------------------------------------------------
    def gleif_parents(self) -> None:
        lei = self.entity.org.lei
        if not lei:
            return
        for level in (DIRECT, ULTIMATE):
            rec, rel, exc = self.svc.gleif.parent(lei, level)
            if rec and rel:
                tier, note = gleif_mod.relationship_tier(rel)
                if not tier or not gleif_mod.record_is_live(rec):
                    self.parent_info[f"gleif_{level}_discarded"] = note if not tier else "parent LEI not live"
                    continue
                reg = rel["attributes"].get("registration", {})
                self.add(PARENT, level, gleif_mod.orgref_from_record(rec), Evidence(
                    source="gleif", method=f"gleif:{level}-parent-relationship", tier=tier,
                    statement=f"GLEIF Level 2 data: {level} accounting-consolidation parent ({note}).",
                    url=GLEIF_RECORD_URL.format(lei=lei), as_of=(reg.get("lastUpdateDate") or "")[:10] or None,
                    details={"corroboration_documents": reg.get("corroborationDocuments"),
                             **({"current_self_reported": True}
                                if tier == TIER_B and gleif_mod.is_current_self_reported(rel) else {})}))
            elif exc:
                self.parent_info[f"gleif_{level}_reporting_exception"] = gleif_mod.reporting_exception_summary(exc)

    def companies_house_parents(self) -> None:
        number = self.entity.org.ch_number
        ch = self.svc.companies_house
        if not number or not ch.enabled:
            return
        for org, natures, url in ch.corporate_controllers(number):
            self.add(PARENT, DIRECT, org, Evidence(
                source="companies_house", method="companies-house:psc", tier=TIER_A,
                statement="UK Companies House PSC register: corporate entity with "
                          + ", ".join(natures) + ".",
                url=url))

    def wikidata_relations(self) -> None:
        qid = self.entity.org.wikidata
        if not qid:
            return
        wd = self.svc.wikidata
        for direction, relation in (("parents", PARENT), ("children", SUBSIDIARY)):
            found = wd.related_orgs(qid, direction)
            # membership networks: P749/P355 between a network and its member firms
            # record membership, not ownership (a hint only); "owned by" still counts
            parents_networks = wd.networks([it.qid for it, _ in found]) if direction == "parents" else set()
            entity_network = direction == "children" and wd.is_network(qid)
            for item, props in found:
                statement = "Wikidata statement(s): " + ", ".join(WD_PROPS.get(p, p) for p in props) + "."
                tier = TIER_B
                if (entity_network or item.qid in parents_networks) and set(props) <= {"P749", "P355"}:
                    tier = TIER_C
                    statement += (" The " + ("analysed entity" if entity_network else "parent")
                                  + " is a membership network of independent firms, so this records membership, "
                                  "not ownership.")
                self.add(relation, UNSPECIFIED, item.orgref(), Evidence(
                    source="wikidata", method="wikidata:" + "+".join(props), tier=tier,
                    statement=statement, url=WIKIDATA_URL.format(qid=qid)))

    def website_statements(self) -> None:
        site = self.site
        if not site or not site.reachable:
            return
        # Only use the site if resolution tied it to the entity (not after a
        # name-only fallback), and not if it redirects to some other operator.
        if site.domain not in self.entity.domains:
            return
        if site.redirected_offsite and site.final_domain not in self.entity.domains:
            return
        seen = set()
        for pname, method, snippet, url in site.parent_statements:
            key = (names.canonical(pname), method)
            if key in seen:
                continue
            seen.add(key)
            self.add(PARENT, UNSPECIFIED, OrgRef(name=pname), Evidence(
                source="website", method=f"website:{method}", tier=TIER_B,
                statement=f'Company website states: "{snippet[:240]}"', url=url))
        for sname, url in site.sub_organizations:
            self.add(SUBSIDIARY, UNSPECIFIED, OrgRef(name=sname), Evidence(
                source="website", method="website:jsonld-subOrganization", tier=TIER_B,
                statement="Company website schema.org data lists it as a subOrganization.", url=url))

    def owner_named_by_website(self) -> None:
        """A second, independent source for a parent: the company's own website.

        * A parent another source claims is supported when the company's website names it
          as copyright holder or as owner ("a Globex company").
        * A new parent is claimed only when three facts agree: the company's domain
          forwards to another website, that website names an organisation as its copyright
          holder, and the company's domain is registered to that organisation.  The
          registrant alone never counts: a company sold or spun off often keeps domains
          in its former parent's name for years."""
        site = self.site
        if not site or not site.reachable or site.domain not in self.entity.domains:
            return
        forwarded = f"{site.domain} forwards to {site.final_domain}. " if site.redirected_offsite else ""

        def passage(org: OrgRef) -> tuple[str, str] | None:
            own = {names.canonical(n) for n in self.entity.org.all_names()}
            wanted = [n for n in org.all_names() if names.canonical(n) not in own]
            for url, text in site.page_texts:
                if found := names_owner(text, wanted):
                    return found, url
            return None

        def support(org: OrgRef, found: tuple[str, str]) -> None:
            self.add(PARENT, UNSPECIFIED, org, Evidence(
                source="website", method="website:names-owner", tier=TIER_B,
                statement=f'{forwarded}The website names it as owner or copyright holder: "{found[0][:200]}"',
                url=found[1]))

        claimed: list[OrgRef] = []
        for c in list(self.claims):
            if c.relation != PARENT or c.evidence.tier == TIER_C or c.evidence.source == "website":
                continue
            if any(c.org.id_pairs() & o.id_pairs() or names.any_names_match(c.org.all_names(), o.all_names())
                   for o in claimed):
                continue
            claimed.append(c.org)
            if found := passage(c.org):
                support(OrgRef(**{**c.org.__dict__, "other_names": list(c.org.other_names),
                                  "websites": list(c.org.websites),
                                  "website_sources": dict(c.org.website_sources)}), found)
        if not site.redirected_offsite:
            return
        registrant = self.svc.rdap.registrant(site.domain)
        if not registrant:
            return
        org = OrgRef(name=registrant)
        if (_is_self(self.entity, org) or names.any_names_match(self.entity.org.all_names(), [registrant])
                or any(names.any_names_match(o.all_names(), [registrant]) for o in claimed)
                or any(c.relation == SUBSIDIARY and names.any_names_match(c.org.all_names(), [registrant])
                       for c in self.claims)):
            return
        if found := passage(org):
            support(org, found)
            self.add(PARENT, UNSPECIFIED, OrgRef(name=registrant), Evidence(
                source="registrant", method="rdap:registrant-of-forwarded-domain", tier=TIER_B,
                statement=f"{site.domain} is registered to {registrant}, whose website it forwards to."))

    def listed_by_parent(self) -> None:
        """A second, independent source for a parent only one source names: the supposed
        parent's own website lists the company among its companies or brands."""
        groups: list[tuple[OrgRef, set[str]]] = []
        for c in self.claims:
            if c.relation != PARENT or c.evidence.tier == TIER_C:
                continue
            for org, families in groups:
                if c.org.id_pairs() & org.id_pairs() or names.any_names_match(c.org.all_names(), org.all_names()):
                    families.add(c.evidence.source if c.evidence.tier != TIER_A else TIER_A)
                    break
            else:
                groups.append((c.org, {c.evidence.source if c.evidence.tier != TIER_A else TIER_A}))
        open_ = [org for org, families in groups if len(families) == 1 and TIER_A not in families
                 and not _is_self(self.entity, org)]
        # one source naming several different parents describes a joint venture or former owners
        several = {f for f in {next(iter(fs)) for _o, fs in groups if len(fs) == 1}
                   if f != "website" and sum(f in fs for _o, fs in groups) > 1}
        open_ = [org for org in open_ if not any(org is o and fs & several for o, fs in groups)]
        for org in open_[:MAX_PARENTS_CHECKED]:
            for domain in self._parent_domains(org):
                if domain in self.entity.domains:
                    continue
                if found := ownerlist.listed_by(self.ctx, domain, self.entity.domains, self.entity.org.all_names()):
                    self.add(PARENT, UNSPECIFIED, OrgRef(**{**org.__dict__, "other_names": list(org.other_names),
                                                            "websites": list(org.websites),
                                                            "website_sources": dict(org.website_sources)}), Evidence(
                        source="parent_website", method="website:parent-lists-company", tier=TIER_B,
                        statement=f"The website of {org.name} ({domain}) presents {found[1]} as one of its own companies or brands.",
                        url=found[0]))
                    break

    def _parent_domains(self, org: OrgRef) -> list[str]:
        """The website of a supposed parent: as recorded with it, else of the one Wikidata
        organisation of that name, else the .com domain of its name.  A wrong guess does no
        harm: the website found there must present the company as its own."""
        found = list(dict.fromkeys(d for d in (dom.website_domain(w) for w in org.websites) if d))
        if not found:
            wd = self.svc.wikidata
            items = [i for i in wd.details(wd.qids_by_name(org.name)).values() if i.is_org and not i.dissolved
                     and i.domains and names.any_names_match([org.name], i.orgref().all_names())]
            if len(items) == 1:
                found = items[0].domains
        if not found:
            found = [f"{label}.com" for label in sorted(names.label_forms(org.name), key=len, reverse=True) if len(label) >= 5]
        return found[:2]

    def sec_reverse_parents(self) -> None:
        sec = self.svc.sec
        if not sec.enabled or not self.ctx.config.reverse_sec_search:
            return
        e = self.entity.org
        # Exact legal names (with legal form) first; then, for entities known only
        # by a plain name such as Wikidata's "LinkedIn", the core name.  Core-name
        # matches are always tier B, so they need an independent second source.
        searches: list[tuple[str, bool]] = []
        seen_exact, seen_core = set(), set()
        for n in e.all_names():
            key = names.canonical(n)
            if names.has_legal_suffix(n) and key not in seen_exact:
                seen_exact.add(key)
                searches.append((n, True))
        for n in e.all_names():
            c = names.core(n)
            if (not names.has_legal_suffix(n) and len(c) >= 4 and names.is_distinctive(c)
                    and c not in seen_core):
                seen_core.add(c)
                searches.append((n, False))
        done_ciks: set[str] = set()
        own_filings = self._own_accessions()
        for search_name, exact in sorted(searches, key=lambda s: not s[1])[:4]:
            key = names.canonical(search_name)
            for cik in sec.filers_listing(search_name):
                if cik in done_ciks or (e.cik and int(cik) == int(e.cik)):
                    continue
                sl = sec.subsidiary_list(cik)
                if not sl or sl.accession in own_filings:
                    # a combined report filed by the entity together with another registrant
                    # (e.g. a holding company and its utility) lists the holding company's
                    # subsidiaries, not the co-registrant's
                    continue
                for entry in sl.entries:
                    if exact:
                        if names.canonical(entry.name) != key:
                            continue
                    elif not names.names_match(entry.name, search_name):
                        continue
                    if not jurisdictions.compatible(entry.jurisdiction, e.jurisdiction):
                        continue
                    same_reg = exact and jurisdictions.same_registry(entry.jurisdiction, e.jurisdiction)
                    if exact:
                        basis = ("; same legal name in the same company register." if same_reg else
                                 "; jurisdiction could not be confirmed, so this is name-based only.")
                    else:
                        basis = f"; matched on the name '{search_name}' without legal form, so this is name-based only."
                    org = sec.orgref(cik) or OrgRef(name=sl.filer_name, cik=sl.cik)
                    self.add(PARENT, UNSPECIFIED, org, Evidence(
                        source="sec", method="sec:exhibit21-reverse", tier=TIER_A if same_reg else TIER_B,
                        statement=(f"{sl.filer_name} lists '{entry.name}'"
                                   + (f" ({entry.jurisdiction_text})" if entry.jurisdiction_text else "")
                                   + f" as a subsidiary in its {sl.form} {sl.exhibit_type} filed {sl.filing_date}"
                                   + basis),
                        url=sl.url, as_of=sl.filing_date))
                    if self._forwards_to_filer(cik, sl.filer_name):
                        self.add(PARENT, UNSPECIFIED, org, Evidence(
                            source="website", method="website:forwards-to-parent", tier=TIER_B,
                            statement=(f"{self.site.domain} forwards to {self.site.final_domain}, the website of "
                                       f"{sl.filer_name}."),
                            url=self.site.final_url))
                    done_ciks.add(cik)
                    break

    def _forwards_to_filer(self, cik: str, filer: str) -> bool:
        site = self.site
        return bool(site and site.reachable and site.redirected_offsite and site.domain in self.entity.domains
                    and runs_website(self.svc.sec, cik, filer, site))

    # -- subsidiaries ------------------------------------------------------------
    def _own_accessions(self) -> set[str]:
        e = self.entity.org
        if not e.cik:
            return set()
        sub = self.svc.sec.submissions(e.cik) or {}
        return set((sub.get("filings") or {}).get("recent", {}).get("accessionNumber") or [])

    def gleif_children(self) -> None:
        lei = self.entity.org.lei
        if not lei:
            return
        cap = self.ctx.config.max_children_per_source
        direct = self.svc.gleif.children(lei, DIRECT, cap)
        direct_ids = {rec["id"] for rec, _ in direct}
        ultimate = [(r, rel) for r, rel in self.svc.gleif.children(lei, ULTIMATE, cap) if r["id"] not in direct_ids]
        for pairs, level in ((direct, DIRECT), (ultimate, INDIRECT)):
            for rec, rel in pairs:
                if not gleif_mod.record_is_live(rec):
                    continue
                tier, note = gleif_mod.relationship_tier(rel)
                if not tier:
                    continue
                reg = rel["attributes"].get("registration", {})
                org = gleif_mod.orgref_from_record(rec)
                self.add(SUBSIDIARY, level, org, Evidence(
                    source="gleif", method=f"gleif:{'direct' if level == DIRECT else 'ultimate'}-child-relationship",
                    tier=tier,
                    statement=f"GLEIF Level 2 data: consolidated by the entity as a {level} subsidiary ({note}).",
                    url=GLEIF_RECORD_URL.format(lei=org.lei), as_of=(reg.get("lastUpdateDate") or "")[:10] or None,
                    details={"current_self_reported": True}
                    if tier == TIER_B and gleif_mod.is_current_self_reported(rel) else {}))

    def sec_children(self) -> None:
        cik = self.entity.org.cik
        if not cik or not self.svc.sec.enabled:
            return
        sl = self.svc.sec.subsidiary_list(cik)
        if not sl:
            self.parent_info["sec_exhibit21"] = "no recent subsidiary exhibit found"
            return
        for entry in sl.entries:
            details = {}
            if entry.percent is not None:
                details["percent_owned"] = entry.percent
            self.add(SUBSIDIARY, UNSPECIFIED, OrgRef(name=entry.name, jurisdiction=entry.jurisdiction), Evidence(
                source="sec", method="sec:exhibit21", tier=TIER_A,
                statement=(f"Listed as a subsidiary in {sl.filer_name}'s {sl.form} {sl.exhibit_type} "
                           f"filed {sl.filing_date}"
                           + (f" (jurisdiction: {entry.jurisdiction_text})" if entry.jurisdiction_text else "") + "."),
                url=sl.url, as_of=sl.filing_date, details=details))

    # -- US banking regulators -------------------------------------------------
    def fdic_relations(self) -> None:
        """FDIC BankFind: banks held by the entity (if it is a bank holding
        company) or the entity's holding company (if it is a bank), plus merged
        predecessor banks and former holding-company names as brand hints."""
        e = self.entity.org
        if e.jurisdiction and not e.jurisdiction.startswith("US"):
            return
        fdic = self.svc.fdic
        names_ = e.all_names()
        group_certs: list[str] = []
        hc = fdic.holding_company_rssd(names_)
        if hc and not (e.rssd and e.rssd != hc[0]):
            rssd, hc_name = hc
            e.rssd = rssd
            for bank in fdic.banks_of_holding_company(rssd):
                org = OrgRef(name=bank.name, rssd=bank.rssd, fdic_cert=bank.cert,
                             jurisdiction=f"US-{bank.state}" if bank.state else None)
                if bank.website:
                    org.websites.append(bank.website)
                    org.website_sources[bank.website] = "FDIC"
                self.add(SUBSIDIARY, UNSPECIFIED, org, Evidence(
                    source="fdic", method="fdic:regulatory-high-holder", tier=TIER_A,
                    statement=(f"FDIC BankFind: {bank.name} (FDIC cert {bank.cert}) is held by {hc_name} "
                               f"(RSSD {rssd}) as its top-tier holding company."),
                    url=f"{fdic_mod.BASE}/institutions?filters=CERT:{bank.cert}"))
                group_certs.append(bank.cert)
            for former in fdic.former_holding_company_names(rssd):
                if not any(names.names_match(fdic_mod.expand(former), n) for n in names_):
                    self.brand_hints.append(BrandHint(
                        origin=BrandOrigin("fdic", f'FDIC: former name of the holding company "{former}"'),
                        brand=former, name=fdic_mod.expand(former)))
        else:
            bank = fdic.find_bank(names_, e.jurisdiction)
            if bank:
                e.fdic_cert = e.fdic_cert or bank.cert
                e.rssd = e.rssd or bank.rssd
                group_certs.append(bank.cert)
                if fdic_mod.is_share_plan(bank.hc_name):
                    self.ctx.warn(f"FDIC names {fdic_mod.expand(bank.hc_name)} as the top holder of {bank.name}: "
                                  "a shareholder, not reported as a parent company.")
                elif bank.hc_name and bank.hc_rssd:
                    self.add(PARENT, ULTIMATE, OrgRef(name=fdic_mod.expand(bank.hc_name), rssd=bank.hc_rssd), Evidence(
                        source="fdic", method="fdic:regulatory-high-holder", tier=TIER_A,
                        statement=(f"FDIC BankFind: {bank.name} (FDIC cert {bank.cert}) is held by "
                                   f"{bank.hc_name} (RSSD {bank.hc_rssd}) as its top-tier holding company."),
                        url=f"{fdic_mod.BASE}/institutions?filters=CERT:{bank.cert}"))
                if bank.website:
                    self.brand_hints.append(BrandHint(
                        origin=BrandOrigin("fdic", f"FDIC: website of {bank.name}"), brand=bank.name, url=bank.website))
        for cert in group_certs[:5]:
            for p in fdic.predecessors(cert, limit=30):
                self.brand_hints.append(BrandHint(
                    origin=BrandOrigin("fdic", f"FDIC: {p.name} merged into {p.acquirer} on {p.date}",
                                       f"{fdic_mod.BASE}/history?filters=ACQ_CERT:{cert}"),
                    brand=p.name, name=p.name))

    def nic_relations(self) -> None:
        """Federal Reserve NIC (local bulk files): controlling parents and all
        controlled organisations of the entity."""
        nic = self.svc.nic
        if not nic.enabled:
            return
        e = self.entity.org
        rssd = nic.rssd_for(lei=e.lei, rssd=e.rssd)
        if not rssd:
            return
        e.rssd = e.rssd or rssd
        me = nic.org(rssd)
        url = "https://www.ffiec.gov/npw/Institution/Profile/" + rssd

        def ref(o) -> OrgRef:
            org = OrgRef(name=o.name, rssd=o.rssd, lei=o.lei, jurisdiction=o.jurisdiction)
            if o.url:
                u = o.url if "://" in o.url else f"https://{o.url}"
                org.websites.append(u)
                org.website_sources[u] = "Fed NIC"
            return org

        for p in nic.controllers(rssd):
            self.add(PARENT, DIRECT, ref(p), Evidence(
                source="fed_nic", method="nic:control", tier=TIER_A,
                statement=f"Federal Reserve NIC: {p.name} (RSSD {p.rssd}) controls {me.name if me else rssd}.",
                url=url))
        for o, depth in nic.controlled(rssd, self.ctx.config.max_children_per_source):
            self.add(SUBSIDIARY, DIRECT if depth == 1 else INDIRECT, ref(o), Evidence(
                source="fed_nic", method="nic:control", tier=TIER_A,
                statement=(f"Federal Reserve NIC: controlled by {me.name if me else rssd}"
                           + (" directly." if depth == 1 else f" indirectly ({depth} levels down).")),
                url=url))

    # -- healthcare: CMS enrolment ownership ------------------------------------------
    def cms_relations(self) -> None:
        """Medicare-enrolled providers owned by the entity, and owners of the
        entity if it is itself such a provider (CMS "All Owners" data)."""
        e = self.entity.org
        if e.jurisdiction and not e.jurisdiction.startswith("US"):
            return
        cms = self.svc.cms
        names_ = e.all_names()
        for row in cms_mod.strongest(cms.owned_by(names_), lambda r: (r.provider_id or r.provider, r.dataset)):
            if not row.provider or cms_mod.public_body(row.provider):
                continue
            pct = f"{row.percent:g}%" if row.percent is not None else "no percentage stated"
            self.add(SUBSIDIARY, DIRECT if row.direct else INDIRECT, OrgRef(name=row.provider), Evidence(
                source="cms", method="cms:all-owners", tier=TIER_A if row.controlling else TIER_B,
                statement=(f"CMS {row.dataset} enrolment data: {row.owner} holds a {row.role.lower()} "
                           f"({pct}) in {row.provider}."),
                url=f"https://data.cms.gov/data-api/v1/dataset/{cms_mod.DATASETS[row.dataset]}/data",
                details={"pecos_associate_id": row.provider_id, "percent_owned": row.percent}))
        for row in cms_mod.strongest(cms.owners_of(names_), lambda r: r.owner_id or r.owner):
            pct = f"{row.percent:g}%" if row.percent is not None else "no percentage stated"
            self.add(PARENT, DIRECT if row.direct else UNSPECIFIED, OrgRef(name=row.owner), Evidence(
                source="cms", method="cms:all-owners", tier=TIER_A if row.controlling else TIER_B,
                statement=(f"CMS {row.dataset} enrolment data: {row.owner} holds a {row.role.lower()} "
                           f"({pct}) in {row.provider}."),
                url=f"https://data.cms.gov/data-api/v1/dataset/{cms_mod.DATASETS[row.dataset]}/data",
                details={"pecos_associate_id": row.owner_id, "percent_owned": row.percent}))

    # -- non-profits: IRS Form 990 Schedule R -----------------------------------------
    def irs990_relations(self) -> None:
        """Organisations a US non-profit reports controlling on Schedule R of its
        latest Form 990 (disregarded entities, controlled tax-exempt organisations,
        majority-owned or controlled taxable partnerships and corporations)."""
        e = self.entity.org
        if not self.ctx.config.irs990 or (e.jurisdiction and not e.jurisdiction.startswith("US")):
            return
        irs = self.svc.irs990
        found = (e.ein, e.name) if e.ein else irs.find_ein(e.all_names(), e.jurisdiction)
        if not found:
            return
        ein, filer = found
        e.ein = e.ein or ein
        sched = irs.schedule_r(ein)
        if not sched:
            return
        period = f"{sched.tax_period[:4]}-{sched.tax_period[4:]}" if len(sched.tax_period) == 6 else sched.tax_period
        url = f"https://projects.propublica.org/nonprofits/organizations/{int(ein)}"
        me = sched.filer_name or filer
        seen = set()
        for r in sched.related:
            if not r.controlled or (r.ein and r.ein == ein):
                continue
            key = r.ein or names.canonical(r.name)
            if key in seen:
                continue
            seen.add(key)
            direct = (not r.direct_controller
                      or names.any_names_match([r.direct_controller], e.all_names() + [me]))
            label = {"disregarded": "disregarded entity (Part I)",
                     "tax-exempt": "controlled related tax-exempt organisation (Part II)",
                     "partnership": "related partnership (Part III)",
                     "corporation": "related corporation/trust (Part IV)"}[r.part]
            share = f", {r.percent:g}% owned" if r.percent is not None and r.part != "disregarded" else ""
            via = "" if direct else f", via {r.direct_controller}"
            jur = r.domicile if r.domicile else None
            self.add(SUBSIDIARY, DIRECT if direct else INDIRECT,
                     OrgRef(name=r.name, ein=r.ein, jurisdiction=jur), Evidence(
                         source="irs990", method="irs990:schedule-r", tier=TIER_A,
                         statement=(f"IRS Form 990 Schedule R of {me} (EIN {ein}, tax period {period}): "
                                    f"{r.name} listed as {label}{share}{via}."),
                         url=url, as_of=period,
                         details={"ein": r.ein, "part": r.part, "percent_owned": r.percent,
                                  "irs_object_id": sched.object_id}))

    # -- federal contractors: SAM.gov owner representations -----------------------------
    def sam_parents(self) -> None:
        """Immediate and highest-level owners an active SAM.gov registration of the
        entity reports (self-reported, tier B).  Registrations that disagree on the
        owner are ignored."""
        sam = self.svc.sam
        e = self.entity.org
        if not sam.enabled or (e.jurisdiction and not e.jurisdiction.startswith("US")):
            return
        regs = sam.registrations(e.name, e.jurisdiction)
        for level, sf_level in (("immediate", DIRECT), ("highest", ULTIMATE)):
            owners = {}
            for r in regs:
                for o in r.owners:
                    if o.level == level:
                        owners.setdefault(names.canonical(o.name), (o, r))
            if len(owners) != 1:
                if len(owners) > 1:
                    self.ctx.warn(f"SAM.gov registrations of {e.name} name different {level} owners; ignored")
                continue
            o, r = next(iter(owners.values()))
            self.add(PARENT, sf_level, OrgRef(name=o.name), Evidence(
                source="sam", method="sam:entity-registration", tier=TIER_B,
                statement=(f"SAM.gov registration of {r.name} (UEI {r.uei or '?'}, CAGE {r.cage or '?'}) reports "
                           f"{o.name}{f' (CAGE {o.cage})' if o.cage else ''} as its {level} owner."),
                url="https://sam.gov/search/?keywords=" + (r.uei or ""),
                details={"uei": r.uei, "owner_cage": o.cage, "owner_uei": o.uei}))

    # -- Norway: Brønnøysund + shareholder register -------------------------------------
    def norway_relations(self) -> None:
        """Owners above 50% and companies held above 50% in the Norwegian shareholder
        register (local file), for a Norwegian entity identified exactly in Brreg."""
        e = self.entity.org
        if not (e.jurisdiction or "").startswith("NO"):
            return
        nor = self.svc.norway
        if not e.no_orgnr:
            unit = nor.find(e.all_names())
            if not unit:
                return
            e.no_orgnr = unit.orgnr
        owners, holdings = nor.scan(e.no_orgnr)
        url = f"https://w2.brreg.no/enhet/sok/detalj.jsp?orgnr={e.no_orgnr}"
        for h in owners:
            if h.percent <= 50:
                continue
            org = OrgRef(name=h.holder, no_orgnr=h.holder_id if h.holder_is_org else None,
                         jurisdiction=h.holder_jurisdiction)
            self.add(PARENT, DIRECT, org, Evidence(
                source="no_register", method="no:shareholder-register", tier=TIER_A,
                statement=f"Norwegian shareholder register: {h.holder} holds {h.percent:.1f}% of the shares of {h.company or e.name}.",
                url=url, details={"percent_owned": round(h.percent, 2), "holder_id": h.holder_id or None}))
        lookups = 0
        for h in sorted(holdings, key=lambda x: -x.percent):
            if h.percent <= 50:
                continue
            org = OrgRef(name=h.company, no_orgnr=h.company_orgnr, jurisdiction="NO")
            if lookups < 50:  # stated website and current legal name from Brreg
                lookups += 1
                unit = nor.unit(h.company_orgnr)
                if unit:
                    org.name = unit.name or org.name
                    org.other_names.extend(n for n in unit.former_names if n)
                    if unit.website:
                        site = unit.website if "://" in unit.website else f"https://{unit.website}"
                        org.websites.append(site)
                        org.website_sources[site] = "Brønnøysund Register Centre"
            self.add(SUBSIDIARY, DIRECT, org, Evidence(
                source="no_register", method="no:shareholder-register", tier=TIER_A,
                statement=f"Norwegian shareholder register: {e.name} holds {h.percent:.1f}% of the shares of {h.company}.",
                url=f"https://w2.brreg.no/enhet/sok/detalj.jsp?orgnr={h.company_orgnr}",
                details={"percent_owned": round(h.percent, 2), "no_orgnr": h.company_orgnr}))

    # -- Denmark: CVR legal-owner register ----------------------------------------------
    def denmark_relations(self) -> None:
        """Legal owners of a Danish entity and companies it owns, from the CVR
        legal-owner register (needs CVR credentials)."""
        e = self.entity.org
        cvr = self.svc.cvr
        if not cvr.enabled or not (e.jurisdiction or "").startswith("DK"):
            return
        me = cvr.by_cvr(e.dk_cvr) if e.dk_cvr else cvr.find(e.all_names())
        if not me:
            return
        e.dk_cvr = me.cvr
        url = f"https://datacvr.virk.dk/enhed/virksomhed/{me.cvr}"

        def tier(share: float) -> str:
            return TIER_A if share > 0.5 + 1e-9 else TIER_B

        for o in me.owners:
            if o.kind == "PERSON" or o.share < 0.5 - 1e-9:
                continue
            self.add(PARENT, DIRECT, OrgRef(name=o.name, dk_cvr=o.cvr, jurisdiction="DK" if o.cvr else None), Evidence(
                source="dk_cvr", method="dk:cvr-legal-owners", tier=tier(o.share),
                statement=f"Danish CVR legal-owner register: {o.name} owns at least {o.share * 100:.4g}% of {me.name}.",
                url=url, details={"ownership_band_lower_bound": o.share, "owner_cvr": o.cvr}))
        for c, o in cvr.owned_by(me.cvr, self.ctx.config.max_children_per_source):
            if o.share < 0.5 - 1e-9 or c.cvr == me.cvr:
                continue
            org = OrgRef(name=c.name, dk_cvr=c.cvr, jurisdiction="DK")
            if c.website:
                site = c.website if "://" in c.website else f"https://{c.website}"
                org.websites.append(site)
                org.website_sources[site] = "Danish CVR"
            self.add(SUBSIDIARY, DIRECT, org, Evidence(
                source="dk_cvr", method="dk:cvr-legal-owners", tier=tier(o.share),
                statement=f"Danish CVR legal-owner register: {me.name} owns at least {o.share * 100:.4g}% of {c.name}.",
                url=f"https://datacvr.virk.dk/enhed/virksomhed/{c.cvr}",
                details={"ownership_band_lower_bound": o.share, "dk_cvr": c.cvr}))

    # -- telecoms: FCC ULS ownership disclosures ---------------------------------------
    def fcc_relations(self) -> None:
        """Interests above 50% disclosed in current FCC ownership filings (Forms 602/175)
        made by or naming the entity.  The record layout is inferred, so tier B."""
        if not self.ctx.config.fcc:
            return
        idx = self.svc.fcc.index()
        e = self.entity.org
        frn = idx.frn_for(e.all_names()) if idx else None
        if not frn:
            return
        url = "https://data.fcc.gov/download/pub/uls/complete/owner.zip"
        seen = set()
        for o in idx.owners(frn):
            if o.description != "entity" or not o.percent or o.percent <= 50 or o.holder_frn in seen:
                continue
            seen.add(o.holder_frn)
            self.add(PARENT, UNSPECIFIED, OrgRef(name=o.holder), Evidence(
                source="fcc", method="fcc:uls-ownership", tier=TIER_B,
                statement=(f"FCC ownership filing of {o.held} (form {o.filing.form}, {o.filing.date:%Y-%m-%d}): "
                           f"{o.holder} holds a {o.percent:g}% interest."),
                url=url, as_of=f"{o.filing.date:%Y-%m-%d}",
                details={"holder_frn": o.holder_frn, "filer_frn": frn, "percent": o.percent}))
        seen = set()
        for h in idx.holdings(frn):
            if not h.percent or h.percent <= 50:
                continue
            key = h.held_frn or names.canonical(h.held)
            if key in seen:
                continue
            seen.add(key)
            where = {"D": f"ownership filing of {h.held}", "F": f"ownership filing of {h.holder}",
                     "H": f"ownership filing of {h.filing.name}"}[h.record]
            self.add(SUBSIDIARY, UNSPECIFIED, OrgRef(name=h.held), Evidence(
                source="fcc", method="fcc:uls-ownership", tier=TIER_B,
                statement=(f"FCC {where} (form {h.filing.form}, {h.filing.date:%Y-%m-%d}): {h.holder} holds a "
                           f"{h.percent:g}% interest in {h.held}."),
                url=url, as_of=f"{h.filing.date:%Y-%m-%d}",
                details={"frn": h.held_frn, "holder_frn": frn, "percent": h.percent}))

    # -- broker-dealers: FINRA BrokerCheck ------------------------------------------------
    def brokercheck_parents(self) -> None:
        """Organisation owners of the entity if it is an active US broker-dealer
        (Form BD Schedules A/B, no percentages: tier B)."""
        e = self.entity.org
        if not self.ctx.config.brokercheck or (e.jurisdiction and not e.jurisdiction.startswith("US")):
            return
        bc = self.svc.brokercheck
        firm = bc.find(e.all_names())
        if not firm:
            return
        owners, formed = bc.report(firm.crd)
        if not jurisdictions.compatible(formed, e.jurisdiction):
            return
        url = f"https://brokercheck.finra.org/firm/summary/{firm.crd}"
        for o in owners:
            self.add(PARENT, DIRECT if o.direct else UNSPECIFIED, OrgRef(name=o.name), Evidence(
                source="brokercheck", method="finra:brokercheck-owners", tier=TIER_B,
                statement=(f"FINRA BrokerCheck: {o.name} is a {'direct' if o.direct else 'indirect'} owner "
                           f"({o.position.lower()}) of {firm.name} (CRD {firm.crd})."),
                url=url, details={"crd": firm.crd, "owner_crd": o.crd}))

    # -- electric utilities: FERC Form 1 (PUDL) -----------------------------------------
    def ferc_relations(self) -> None:
        """Companies a FERC Form 1 respondent controls (schedule 103), and respondents
        whose control statement (schedule 102) names the entity.  Runs last so the
        respondent's own control statement can corroborate parents found by others."""
        ferc = self.svc.ferc
        if not ferc.enabled:
            return
        e = self.entity.org
        me = ferc.find(e.all_names(), e.lei)
        if me:
            url = FERC1_URL
            for c in ferc.controlled(me):
                if c.voting_pct is not None and c.voting_pct <= 50:
                    continue
                name = re.split(r"\s*\n|\s+\(", c.name)[0].strip()
                tier = TIER_A if c.voting_pct is not None else TIER_B
                pct = f"{c.voting_pct:g}% of voting stock" if c.voting_pct is not None else "no percentage stated"
                self.add(SUBSIDIARY, UNSPECIFIED, OrgRef(name=name), Evidence(
                    source="ferc", method="ferc1:corporations-controlled", tier=tier,
                    statement=f"FERC Form 1 of {me.name} ({me.year}), corporations controlled by respondent: {name} ({pct}).",
                    url=url, as_of=str(me.year), details={"voting_stock_percent": c.voting_pct}))
            text = ferc.control_text(me)
            if text:
                for claim in [c for c in self.claims if c.relation == PARENT]:
                    for n in claim.org.all_names():
                        sentence = ferc.mentions_control(text, n)
                        if sentence:
                            self.add(PARENT, UNSPECIFIED, OrgRef(name=n), Evidence(
                                source="ferc", method="ferc1:control-over-respondent", tier=TIER_B,
                                statement=f"FERC Form 1 of {me.name} ({me.year}), control over respondent: \"{sentence[:300]}\"",
                                url=url, as_of=str(me.year)))
                            break
        for r, sentence in ferc.controlled_by_name(e.all_names(), exclude=me.entity_id if me else None):
            self.add(SUBSIDIARY, UNSPECIFIED, OrgRef(name=r.name, lei=r.lei), Evidence(
                source="ferc", method="ferc1:control-over-respondent", tier=TIER_B,
                statement=f"FERC Form 1 of {r.name} ({r.year}), control over respondent: \"{sentence[:300]}\"",
                url=FERC1_URL, as_of=str(r.year), details={"ferc_respondent_id": r.entity_id}))

