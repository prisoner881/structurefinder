"""Entity resolution: map the input name and/or domain to one legal entity.

The rest of the pipeline is only as good as this step, so it is strict:

* With a domain, the entity must be tied to the domain by an *anchor* - the
  domain is the entity's official website in Wikidata, the website links to
  the entity's Wikidata item, or the website states a UK company number.  A
  weaker anchor (the website states a legal name that exactly matches a
  registry record) is accepted only when it agrees with the supplied name, or
  comes from the site's own schema.org ``legalName`` and no name was given.
* With only a name, the match must be corroborated by at least two
  independent registries/sources sharing an identifier, or be an exact,
  unique legal-name match (including legal form) in GLEIF.
* If no registry can be tied to the domain, the full legal name the company's own
  website or registration states is used, if it fits the domain or the supplied name.
* If more than one candidate survives, the result is "ambiguous" and nothing
  further is reported.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import domains as dom
from . import jurisdictions, names
from .models import Entity, OrgRef
from .services import Services
from .sources import gleif as gleif_mod
from .sources import sec as sec_mod
from .sources.website import SiteInfo, fetch_site, names_owner

# shortest company name a domain label may start with for the copyright-plus-registration rule
MIN_LABEL_PREFIX = 4

STRONG_DOMAIN_ANCHORS = {
    "domain:wikidata-website", "domain:website-jsonld-sameas", "domain:website-uk-company-number",
    "domain:wikidata-website-of-redirect-target",
    # the operator of a product/service item whose website is the domain
    "domain:wikidata-website-operator", "domain:wikidata-website-of-redirect-target-operator",
    # an item found by the name the website gives itself, whose website is the domain
    "domain:wikidata-website-site-name", "domain:wikidata-website-of-redirect-target-site-name",
}
# "Acme IP Holdings, LLC", "Acme Licensing Inc.": holds the trademarks a website names
RIGHTS_HOLDER = re.compile(r"\b(?:IP|intellectual property|licen[cs](?:e|es|ing)|trademarks?)\b", re.I)
# organisations whose full name has no legal form
INSTITUTION = re.compile(r"\b(university|college|colleges|school|schools|school district|isd|academy|seminary|county|borough|"
                         r"township|city of|town of|village of|state of|municipality|library|diocese|church|tribe)\b", re.I)
MAX_REPORTS_READ = 8        # annual reports read to find the listed company behind a domain
ID_SOURCES = {"gleif", "wikidata", "sec", "companies_house"}


@dataclass
class Candidate:
    org: OrgRef
    sources: set[str] = field(default_factory=set)
    anchors: set[str] = field(default_factory=set)
    names_by_source: dict[str, str] = field(default_factory=dict)
    domains: list[str] = field(default_factory=list)

    def absorb(self, other: "Candidate") -> None:
        self.org.absorb(other.org)
        self.sources |= other.sources
        self.anchors |= other.anchors
        for k, v in other.names_by_source.items():
            self.names_by_source.setdefault(k, v)
        for d in other.domains:
            if d not in self.domains:
                self.domains.append(d)

    @property
    def domain_anchors(self) -> set[str]:
        return {a for a in self.anchors if a.startswith("domain:")}

    @property
    def name_anchors(self) -> set[str]:
        return {a for a in self.anchors if a.startswith("name:")}

    def summary(self) -> dict:
        d = self.org.to_dict()
        d["sources"] = sorted(self.sources)
        d["anchors"] = sorted(self.anchors)
        return d


@dataclass
class Resolution:
    status: str  # resolved | ambiguous | unresolved
    entity: Entity | None = None
    candidates: list[Candidate] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    site: SiteInfo | None = None

    def to_dict(self) -> dict:
        d = {"status": self.status}
        if self.notes:
            d["notes"] = self.notes
        if self.status == "ambiguous":
            d["candidates"] = [c.summary() for c in self.candidates]
        return d


def same_entity(a: OrgRef, b: OrgRef) -> bool:
    """Identity test used for merging candidate records from different sources."""
    if a.conflicts_with(b):
        return False
    if a.id_pairs() & b.id_pairs():
        return True
    if jurisdictions.same_registry(a.jurisdiction, b.jurisdiction):
        # identical legal names (with legal form) in the same register
        for x in a.all_names():
            for y in b.all_names():
                if names.has_legal_suffix(x) and names.canonical(x) == names.canonical(y):
                    return True
    return False


def _without_royal(canonical_name: str) -> str:
    return canonical_name.removeprefix("koninklijke ")


def records_consistent(a: OrgRef, b: OrgRef) -> bool:
    """Do two records that share an identifier plausibly describe the same entity?

    Used to vet identifiers taken from Wikidata, where one item sometimes
    conflates a group with its national subsidiaries (e.g. the item "Siemens"
    carrying the LEI and UK company number of Siemens plc).
    """
    canon_a = {names.canonical(n) for n in a.all_names()}
    # the same full legal name, legal form included: consistent even if the recorded
    # countries differ (Wikidata's country is often the head office, not the place of
    # incorporation: "Bunge Limited", Switzerland / BUNGE LIMITED, Bermuda).  The Dutch
    # royal designation is optional ("Koninklijke Ahold Delhaize N.V." / "Ahold Delhaize N.V.")
    royal_a = {_without_royal(c) for c in canon_a if names.has_legal_suffix(c)}
    if any(names.has_legal_suffix(n) and (names.canonical(n) in canon_a
                                          or _without_royal(names.canonical(n)) in royal_a)
           for n in b.all_names()):
        return True
    if not jurisdictions.compatible(a.jurisdiction, b.jurisdiction):
        return False
    if any(names.canonical(n) in canon_a for n in b.all_names()):
        return True
    # identical apart from spacing, legal form included ("ExxonMobil Corporation" /
    # "Exxon Mobil Corporation")
    compact_a = {c.replace(" ", "") for c in canon_a if names.has_legal_suffix(c)}
    if any(names.has_legal_suffix(n) and names.canonical(n).replace(" ", "") in compact_a for n in b.all_names()):
        return True
    # the same words in another order, legal form included (SEC's "HORTON D R INC" for
    # "D.R. Horton, Inc.")
    sorted_a = {" ".join(sorted(c.split())) for c in canon_a if names.has_legal_suffix(c)}
    if any(names.has_legal_suffix(n) and " ".join(sorted(names.canonical(n).split())) in sorted_a
           for n in b.all_names()):
        return True
    # equal apart from legal form: only if both jurisdictions are known
    return bool(a.jurisdiction and b.jurisdiction) and names.any_names_match(a.all_names(), b.all_names())


def merge_candidates(cands: list[Candidate]) -> list[Candidate]:
    out: list[Candidate] = []
    for c in cands:
        out.append(c)
    changed = True
    while changed:
        changed = False
        result: list[Candidate] = []
        for c in out:
            for r in result:
                if same_entity(r.org, c.org):
                    r.absorb(c)
                    changed = True
                    break
            else:
                result.append(c)
        out = result
    return out


def runs_website(sec, cik: str, filer: str, site: SiteInfo) -> bool:
    """Is the website ``site`` ended on the SEC filer's own?  Its annual report gives the
    address, or the website names the filer as its copyright holder (some reports give only
    the investor relations website)."""
    return bool(site.final_domain) and (sec.states_website(cik, site.final_domain) or any(
        names_owner(text, [sec_mod.clean_sec_name(filer)]) for _url, text in site.page_texts))


class Resolver:
    def __init__(self, svc: Services):
        self.svc = svc
        self.ctx = svc.ctx
        self._registered: set[str] = set()   # the domain's registration organisations (canonical)

    # -- candidate builders ---------------------------------------------
    def _from_gleif(self, rec: dict, anchor: str | None = None) -> Candidate:
        org = gleif_mod.orgref_from_record(rec)
        return Candidate(org, {"gleif"}, {anchor} if anchor else set(), {"gleif": org.name})

    def _from_wd(self, item, anchor: str | None = None) -> Candidate:
        org = item.orgref()
        return Candidate(org, {"wikidata"}, {anchor} if anchor else set(),
                         {"wikidata": org.name}, list(item.domains))

    def _from_sec(self, cik: str, anchor: str | None = None) -> Candidate | None:
        org = self.svc.sec.orgref(cik)
        if not org:
            return None
        doms = [d for d in (dom.website_domain(w) for w in org.websites) if d]
        return Candidate(org, {"sec"}, {anchor} if anchor else set(), {"sec": org.name}, doms)

    def _from_ch(self, number: str, anchor: str | None = None) -> Candidate | None:
        org = self.svc.companies_house.orgref(number)
        if not org:
            return None
        return Candidate(org, {"companies_house"}, {anchor} if anchor else set(), {"companies_house": org.name})

    # -- steps --------------------------------------------------------------
    def _domain_candidates(self, domain: str, notes: list[str]) -> tuple[list[Candidate], SiteInfo]:
        wd = self.svc.wikidata
        cands = self._wikidata_by_domain(domain, "domain:wikidata-website")

        site = fetch_site(self.ctx, domain)
        if not site.reachable:
            notes.append(f"Website for {domain} could not be fetched; website evidence unavailable.")
        elif site.redirected_offsite:
            notes.append(f"{domain} redirects to {site.final_domain}; website evidence describes "
                         f"the operator of {site.final_domain}.")
            if not cands and site.final_domain:
                # the whole site moved (kp.org -> kaiserpermanente.org): the target's operator
                cands += self._wikidata_by_domain(site.final_domain, "domain:wikidata-website-of-redirect-target",
                                                  site.site_names)
        if not cands and site.reachable and site.site_names and not site.redirected_offsite:
            cands += self._wikidata_by_domain(domain, "domain:wikidata-website", site.site_names)

        qids = list(dict.fromkeys(q for q, _ in site.wikidata_qids))
        for item in wd.details(qids).values():
            if item.is_org and not item.dissolved:
                cands.append(self._from_wd(item, "domain:website-jsonld-sameas"))

        numbers = list(dict.fromkeys(n for n, _ in site.uk_company_numbers))
        if len(numbers) == 1:
            num = numbers[0]
            c = self._from_ch(num, "domain:website-uk-company-number")
            if c:
                cands.append(c)
            for rec in self.svc.gleif.search_by_registration(num, "GB"):
                cands.append(self._from_gleif(rec, "domain:website-uk-company-number"))
        elif len(numbers) > 1:
            notes.append(f"Website states several UK company numbers ({', '.join(numbers)}); ignored.")

        # one registry lookup per distinct legal name; every kind of statement that
        # gave the name (JSON-LD, copyright line) becomes an anchor
        stated: dict[str, tuple[list[str], list[str]]] = {}
        for lname, how, _url in site.legal_names:
            if not names.has_legal_suffix(lname):
                continue
            spellings, hows = stated.setdefault(names.canonical(lname), ([], []))
            if lname not in spellings:
                spellings.append(lname)
            if how not in hows:
                hows.append(how)
        for key, (spellings, hows) in stated.items():
            anchors = {f"domain:website-legal-name:{h}" for h in hows}
            found, seen_ids = [], set()
            for lname in spellings[:3]:  # "The Fishin' Co." and "The Fishin' Company" search differently
                for rec in self.svc.gleif.search_by_name(lname):
                    if rec["id"] not in seen_ids and any(
                            names.canonical(n) == key for n in gleif_mod.orgref_from_record(rec).all_names()):
                        seen_ids.add(rec["id"])
                        found.append(self._from_gleif(rec))
                for t in self.svc.sec.search_by_name(lname):
                    cik = str(t["cik_str"])
                    if cik not in seen_ids and names.canonical(sec_mod.clean_sec_name(t.get("title"))) == key:
                        seen_ids.add(cik)
                        c = self._from_sec(cik)
                        if c:
                            found.append(c)
            for c in found:
                c.anchors |= anchors
                cands.append(c)
        for c in cands:
            if domain not in c.domains:
                c.domains.insert(0, domain)
        return cands, site

    def _wikidata_by_domain(self, domain: str, anchor: str, names_to_search: list[str] | None = None
                            ) -> list[Candidate]:
        """Organisation items whose official website is on ``domain``:

        * by exact URL;
        * by the domain label, for websites recorded on a subdomain (about.netflix.com).
          If the exact query already found organisations, only items *named* like the
          label are added (harvard.edu must not pull in Harvard College);
        * the single operator/owner of a product or service item listing the domain
          (the streaming service Netflix -> Netflix, Inc.);
        * by ``names_to_search`` (names the website gives itself), keeping items whose
          website is on the domain."""
        wd = self.svc.wikidata
        out: list[Candidate] = []
        seen: set[str] = set()

        def add(item, how: str = anchor) -> None:
            if item.qid not in seen and item.is_org and not item.dissolved:
                seen.add(item.qid)
                out.append(self._from_wd(item, how))

        exact = wd.details(wd.qids_by_website(domain))
        label = domain.split(".")[0].replace("-", "")
        for item in exact.values():
            # a product's item that lists its maker's website, which is named after the maker
            # ("Acme Search" with acme.com): the maker, if it is the only one recorded
            org = item.orgref()
            if (item.is_org and not (org.lei or org.cik or org.ch_number)
                    and not any(names.has_legal_suffix(n) or label in names.label_forms(n, holding=True)
                                for n in org.all_names())):
                makers = [o for o in wd.details(wd.operators(item.qid)).values() if o.is_org and not o.dissolved
                          and any(label in names.label_forms(n, holding=True) for n in o.orgref().all_names())]
                if makers:
                    add(makers[0], anchor + "-operator")
                    continue
            add(item)
        for item in wd.details(wd.qids_by_name(label)).values():
            if domain in item.domains and (not out or any(
                    label in names.label_forms(n) for n in item.orgref().all_names())):
                add(item)
        for item in exact.values():
            if not item.is_org:
                for owner in wd.details(wd.operators(item.qid)).values():
                    add(owner, anchor + "-operator")
        if not out:
            for n in names_to_search or []:
                for item in wd.details(wd.qids_by_name(n)).values():
                    if domain in item.domains:
                        add(item, anchor + "-site-name")
        return out

    def _name_candidates(self, name: str) -> list[Candidate]:
        cands = [self._from_gleif(rec) for rec in self.svc.gleif.search_by_name(name)]
        wd = self.svc.wikidata
        for item in wd.details(wd.qids_by_name(name)).values():
            if item.is_org and not item.dissolved and names.any_names_match([name], item.orgref().all_names()):
                cands.append(self._from_wd(item))
        for t in self.svc.sec.search_by_name(name):
            c = self._from_sec(str(t["cik_str"]))
            if c:
                cands.append(c)
        return cands

    def _consistent(self, org: OrgRef, target: OrgRef, domain: str | None, aliases: dict) -> bool:
        """Does the record an item's identifier points to describe the item?  Besides
        :func:`records_consistent`, the item's own legal-name aliases ("3M Company" on
        the item "3M") count, and so does a record named exactly like the domain
        (CAL-MAINE FOODS, INC. for calmainefoods.com); the jurisdictions must agree."""
        if records_consistent(org, target):
            return True
        if not jurisdictions.compatible(org.jurisdiction, target.jurisdiction):
            return False
        if domain:
            label = dom.registrable_domain(domain).split(".")[0].replace("-", "") if dom.registrable_domain(domain) else ""
            if len(label) >= 3 and any(label in names.label_forms(n, holding=True) for n in target.all_names()):
                return True
        if org.wikidata not in aliases:
            firsts = {names.core(n).split()[:1][0] for n in org.all_names() if names.core(n).split()}
            aliases[org.wikidata] = [a for a in self.svc.wikidata.organisation_aliases(org.wikidata)
                                     if names.core(a).split()[:1] and names.core(a).split()[0] in firsts]
        own = {names.canonical(a) for a in aliases[org.wikidata]}
        return bool(own) and any(names.canonical(n) in own for n in target.all_names())

    def _vet_wikidata_ids(self, cands: list[Candidate], notes: list[str], domain: str | None = None) -> None:
        """Drop identifiers on Wikidata-only candidates that do not match the
        record they point to (name and jurisdiction must agree)."""
        svc = self.svc
        aliases: dict = {}
        for c in cands:
            if c.sources != {"wikidata"}:
                continue
            org = c.org
            if org.lei:
                rec = svc.gleif.record(org.lei)
                target = gleif_mod.orgref_from_record(rec) if rec else None
                if target is None or not self._consistent(org, target, domain, aliases):
                    notes.append(f"Ignored LEI {org.lei} on Wikidata item {org.wikidata} ({org.name}): "
                                 + ("not found in GLEIF." if target is None else
                                    f"it belongs to {target.name} [{target.jurisdiction}]."))
                    org.lei = None
                elif not org.jurisdiction or (target.jurisdiction or "").startswith(org.jurisdiction):
                    org.jurisdiction = target.jurisdiction or org.jurisdiction
            if org.cik and svc.sec.enabled:
                target = svc.sec.orgref(org.cik)
                if target is None or not self._consistent(org, target, domain, aliases):
                    notes.append(f"Ignored SEC CIK {org.cik} on Wikidata item {org.wikidata} ({org.name}).")
                    org.cik = None
            if org.ch_number and not jurisdictions.compatible(org.jurisdiction, "GB"):
                notes.append(f"Ignored UK company number {org.ch_number} on Wikidata item {org.wikidata} "
                             f"({org.name}): the item's country is {org.jurisdiction}.")
                org.ch_number = None

    def _enrich(self, cands: list[Candidate], notes: list[str]) -> list[Candidate]:
        """Follow identifiers across sources so that independent sources can corroborate."""
        svc = self.svc
        extra: list[Candidate] = []
        leis = [c.org.lei for c in cands if c.org.lei and "wikidata" not in c.sources]
        ciks = [c.org.cik for c in cands if c.org.cik and "wikidata" not in c.sources]
        qids = set()
        if leis:
            qids |= set(svc.wikidata.qids_by_identifier("P1278", leis).values())
        if ciks:
            qids |= set(svc.wikidata.qids_by_identifier("P5531", ciks).values())
        for item in svc.wikidata.details(sorted(qids)).values():
            if item.is_org and not item.dissolved:
                extra.append(self._from_wd(item))
        self._vet_wikidata_ids(extra, notes)
        for c in cands:
            if c.org.lei and "gleif" not in c.sources:
                rec = svc.gleif.record(c.org.lei)
                if rec and gleif_mod.record_is_live(rec):
                    extra.append(self._from_gleif(rec))
            if c.org.cik and "sec" not in c.sources:
                s = self._from_sec(c.org.cik)
                if s:
                    extra.append(s)
            if c.org.ch_number and "companies_house" not in c.sources and svc.companies_house.enabled:
                ch = self._from_ch(c.org.ch_number)
                if ch:
                    extra.append(ch)
        return merge_candidates(cands + extra)

    @staticmethod
    def _apply_name_anchors(cands: list[Candidate], name: str | None) -> None:
        if not name:
            return
        target = names.canonical(name)
        for c in cands:
            c.anchors = {a for a in c.anchors if not a.startswith("name:")}
            all_names = c.org.all_names()
            if any(names.canonical(n) == target for n in all_names):
                c.anchors.add("name:exact")
            elif names.any_names_match([name], all_names):
                c.anchors.add("name:core")

    # -- main entry point ------------------------------------------------------
    def resolve(self, name: str | None, domain: str | None, hint_leis: list[str] | None = None,
                seed_orgs: list[str] | None = None) -> Resolution:
        notes: list[str] = []
        cands: list[Candidate] = []
        site = None
        if domain:
            dc, site = self._domain_candidates(domain, notes)
            cands += dc
            # domainfinder's GLEIF match for the same seed domain (a weak anchor,
            # like a legal name stated on the website)
            for lei in dict.fromkeys(hint_leis or []):
                rec = self.svc.gleif.record(lei)
                if rec and gleif_mod.record_is_live(rec):
                    c = self._from_gleif(rec, "domain:domainfinder-gleif")
                    c.domains.insert(0, domain)
                    cands.append(c)
        if name:
            cands += self._name_candidates(name)
        self._vet_wikidata_ids(cands, notes, domain)
        cands = merge_candidates(cands)
        self._mark_registration_org(cands, seed_orgs or [])
        self._registered = {names.canonical(n) for n in seed_orgs or [] if names.has_legal_suffix(n)}
        self._registered.discard("")
        self._apply_name_anchors(cands, name)
        relevant = [c for c in cands if c.anchors]
        relevant = self._enrich(relevant, notes)
        self._apply_name_anchors(relevant, name)

        chosen, status, how = self._select(relevant, name, domain, notes)
        if status == "ambiguous" and domain and site is not None:
            top = self._top_with_redirect_target(chosen, site, domain, notes)
            if top is not None:
                chosen, status, how = [top], "resolved", "domain:top-of-group-with-redirect-target"
        if domain and not name and site is not None:
            listed = self._listed_by_report(cands, site, domain)
            if listed is not None and not (status == "resolved" and chosen[0].org.cik == listed.org.cik):
                before = f" instead of '{chosen[0].org.name}'" if status == "resolved" else ""
                notes.append(f"The annual report of the listed company '{listed.org.name}' gives {domain} "
                             f"as its website; it is used{before}.")
                chosen, status, how = [listed], "resolved", "domain:sec-annual-report-website"
        if status == "resolved" and domain:
            chosen = [self._absorb_consistent(chosen[0], relevant, name, notes)]
        if (status == "ambiguous" and domain and site is not None and site.redirected_offsite
                and not any(c.domain_anchors for c in chosen)):
            bought = [c for c in chosen if self._listed_by_owner_of(site, c)]
            if len(bought) == 1:
                notes.append(f"{domain} forwards to {site.final_domain}; the company that runs this website "
                             f"lists '{bought[0].org.name}' as a subsidiary.")
                bought[0].domains.insert(0, domain)
                chosen, status, how = bought, "resolved", "domain:forwards-to-listing-parent"
        if name and domain and site is not None and site.redirected_offsite and not (
                status == "resolved" and chosen[0].name_anchors):
            sub = self._entry_of_owner(cands, site, domain, name, notes)
            if sub is not None:
                chosen, status, how = [sub], "resolved", "domain:forwards-to-listing-parent"
        if (domain and site is not None and status != "resolved"
                and not any(c.domain_anchors for c in chosen)):
            stated = self._stated_company(cands, site, domain, name, seed_orgs or [], notes)
            if stated is not None:
                chosen, status, how = [stated], "resolved", "domain:stated-legal-name"
        notes[:] = list(dict.fromkeys(notes))
        res = Resolution(status=status, notes=notes, site=site)
        if status == "ambiguous":
            res.candidates = chosen
        elif status == "resolved":
            c = chosen[0]
            if how:
                c.anchors.add(how)
            # A user-supplied full legal name that agrees with the resolved entity
            # (e.g. "Instagram, LLC" for the Wikidata item "Instagram") is kept as an
            # alias so legal-name-based lookups (SEC reverse search) can use it.
            if (name and names.has_legal_suffix(name) and name not in c.org.all_names()
                    and names.any_names_match([name], c.org.all_names())):
                c.org.other_names.append(name)
                notes.append(f"Using the supplied legal name '{name}' as an alias of the resolved entity.")
            res.entity = self._to_entity(c, domain, notes)
        return res

    def _listed_by_owner_of(self, site: SiteInfo, c: Candidate) -> bool:
        """Does the SEC filer that runs the website the domain forwards to list the
        candidate, by its exact legal name, as a subsidiary?"""
        sec = self.svc.sec
        for n in [n for n in c.org.all_names() if names.has_legal_suffix(n)][:2]:
            for cik in sec.filers_listing(n)[:3]:
                sl = sec.subsidiary_list(cik)
                if (sl and any(names.canonical(e.name) == names.canonical(n)
                               and jurisdictions.compatible(e.jurisdiction, c.org.jurisdiction) for e in sl.entries)
                        and runs_website(sec, cik, sl.filer_name, site)):
                    return True
        return False

    def _entry_of_owner(self, cands: list[Candidate], site: SiteInfo, domain: str, name: str,
                        notes: list[str]) -> Candidate | None:
        """A bought company that is in no registry: its domain forwards to the website of an
        SEC filer, and exactly one entry of that filer's own subsidiary list has the
        supplied name (legal form apart).  The filers are those tied to the domain, and
        those that list a company of the supplied name."""
        sec = self.svc.sec
        if not sec.enabled or not names.is_distinctive(names.core(name)):
            return None
        ciks = [c.org.cik for c in cands if c.org.cik and c.domain_anchors] + sec.filers_listing(name)[:3]
        for cik in dict.fromkeys(str(int(k)).zfill(10) for k in ciks):
            sl = sec.subsidiary_list(cik)
            if not sl or not runs_website(sec, cik, sl.filer_name, site):
                continue
            if names.any_names_match([name], [sec_mod.clean_sec_name(sl.filer_name)]):
                return None     # the supplied name is the filer itself
            hits = [e for e in sl.entries if names.core(e.name) == names.core(name)]
            if len(hits) != 1:
                continue
            notes.append(f"{domain} forwards to {site.final_domain}, the website of {sl.filer_name}, whose "
                         f"subsidiary list names '{hits[0].name}'; that company is used.")
            return Candidate(OrgRef(name=hits[0].name, jurisdiction=hits[0].jurisdiction), {"sec"}, set(), {}, [domain])
        return None

    def _stated_company(self, cands: list[Candidate], site: SiteInfo, domain: str, name: str | None,
                        seed_orgs: list[str], notes: list[str]) -> Candidate | None:
        """The company no registry could be tied to, known by the full legal name its own
        website (copyright line, schema.org) or its domain's registration states.

        Brand websites often carry the owner's name, so the stated name must also fit the
        company: it begins with the domain label or with the supplied name.  Large groups
        register domains to a service, licence or trust company of theirs, so a name known
        from the registration must be the label or the supplied name, legal form apart.  A
        company that only holds trademarks or licences is not the one asked for.  Exactly one
        such company may be stated.  The result carries no registry identifiers unless a
        registry record of exactly that name is already among the candidates.  When no such
        legal name is stated, the supplied name itself will do (_plain_name)."""
        said: dict[str, tuple[str, set[str]]] = {}
        trades: dict[str, str] = {}
        for n, anchor in ([(n, f"domain:website-legal-name:{how}") for n, how, _u in site.legal_names]
                          + [(n, "domain:registration-org") for n in seed_orgs]):
            n, trade = names.legal_and_trade(n)
            # "Widget Holdings LLC dba Acme" on acme.com: the trade name has to fit, whole
            fits = self._begins_with(trade, domain, name, whole=True) if trade else self._begins_with(n, domain, name)
            if names.has_legal_suffix(n) and fits and not RIGHTS_HOLDER.search(n):
                if trade:
                    trades[names.canonical(n)] = trade
                said.setdefault(names.canonical(n), (n, set()))[1].add(anchor)
        if not said:
            said = self._named_on_own_pages(site, domain, name)
        if not said:
            said = self._plain_name(site, domain, name, seed_orgs)
        if len(said) != 1:
            return None
        (key, (legal, anchors)), = said.items()
        if (anchors == {"domain:registration-org"} and key not in trades
                and not self._begins_with(legal, domain, name, whole=True)):
            return None
        held = [c for c in cands if c.sources & ID_SOURCES and c.domain_anchors
                and any(names.canonical(n) == key for n in c.org.all_names())]
        where = " and ".join(w for w, on in (
            ("its website", any("website" in a for a in anchors)),
            ("the domain's registration", "domain:registration-org" in anchors)) if on)
        notes.append(f"The company is known as '{legal}' from {where}"
                     + ("." if len(held) == 1 else "; no registry record was tied to it."))
        if len(held) == 1:
            held[0].anchors |= anchors
            return held[0]
        return Candidate(OrgRef(name=legal, other_names=[trades[key]] if key in trades else []),
                         {"website" if "its website" in where else "registrant"}, set(anchors),
                         {}, [domain])

    @classmethod
    def _named_on_own_pages(cls, site: SiteInfo, domain: str, name: str | None) -> dict[str, tuple[str, set[str]]]:
        """The full legal name in the running text of the company's own pages (terms, privacy
        notice, "about us"): the supplied name or the domain label, followed by a legal form.

        A name that is the supplied name or the label, legal form apart, comes first ("Acme
        LLC" before "Acme Payment Services, Inc."); it has to stand there at least twice, a
        longer name three times, and no other name may qualify in the same way: one mention
        can be a headline about another company."""
        if site.redirected_offsite:
            return {}
        found: dict[str, list] = {}
        for text in (t for _u, t in site.page_texts):
            for legal in names.legal_names_in(text, [name, domain.split(".")[0]]):
                if cls._begins_with(legal, domain, name) and not RIGHTS_HOLDER.search(legal):
                    found.setdefault(names.canonical(legal), [legal, 0])[1] += 1
        whole = {k: v for k, (v, n) in found.items() if n >= 2 and cls._begins_with(v, domain, name, whole=True)}
        longer = {k: v for k, (v, n) in found.items() if n >= 3 and k not in whole}
        said = whole or longer
        return {k: (v, {"domain:website-legal-name:own-pages"}) for k, v in said.items()} if len(said) == 1 else {}

    @staticmethod
    def _plain_name(site: SiteInfo, domain: str, name: str | None,
                    seed_orgs: list[str]) -> dict[str, tuple[str, set[str]]]:
        """The supplied name of an institution (college, school district, county), whose legal
        name has no legal form, when the website or the registration gives the same name.  For
        any other name without a legal form it could be a brand, so it stays unidentified."""
        from .affiliation import possible_owners    # it imports from this module

        core = names.core(name) if name else ""
        which = re.sub(r"\b(the|of|community|state|public)\b", " ", INSTITUTION.sub(" ", core))
        if not INSTITUTION.search(core) or len(which.replace(" ", "")) < 3 or possible_owners(name, domain, site, seed_orgs):
            return {}
        own = [] if site.redirected_offsite else ([(n, f"domain:website-legal-name:{how}") for n, how, _u in site.legal_names]
                                                  + [(n, "domain:website-legal-name:site-name") for n in site.site_names])
        anchors = {a for n, a in own + [(n, "domain:registration-org") for n in seed_orgs]
                   if names.core(n) == core and not names.has_legal_suffix(n)}
        return {names.canonical(name): (name, anchors)} if anchors else {}

    @classmethod
    def _begins_with(cls, legal: str, domain: str, name: str | None, *, whole: bool = False) -> bool:
        """Do the first words of a legal name spell the domain label ("Acme Widgets, Inc."
        on acme.com), or do they repeat the supplied name ("Acme" -> "Acme Holdings LLC")?
        whole: all of its words must."""
        words = names.core(legal).split()
        given = names.core(name).split() if name else []
        if len(words) < len(given) and given[:len(words)] == words:
            return False    # "Acme SE" for "Acme Brasil": the group, not the company asked for
        starts = {"".join(words[:i]) for i in range(len(words) if whole else 1, len(words) + 1)}
        labels = cls._label_variants(domain.split(".")[0].replace("-", ""))
        if any(len(s) >= MIN_LABEL_PREFIX and s in labels for s in starts):
            return True
        return bool(given) and names.is_distinctive(" ".join(given)) and (words if whole else words[:len(given)]) == given

    def _listed_by_report(self, cands: list[Candidate], site: SiteInfo, domain: str) -> Candidate | None:
        """The one exchange-listed SEC registrant that is named like a candidate, like the site
        or like the domain, and whose newest annual report gives the domain as its website.
        Similar names only choose whose report is read; the report decides."""
        wanted = {f for n in [n for c in cands for n in c.org.all_names()] + list(site.site_names or [])
                  + [n for n, _how, _url in site.legal_names] for f in names.label_forms(n, broad=True)}
        wanted |= self._label_variants(domain.split(".")[0].replace("-", ""))
        wanted = {w for w in wanted if len(w) >= 3}
        ciks: list[str] = []
        for t in self.svc.sec.tickers():
            cik = str(t["cik_str"])
            if cik not in ciks and wanted & names.label_forms(sec_mod.clean_sec_name(t.get("title")), broad=True):
                ciks.append(cik)
        if len(ciks) > MAX_REPORTS_READ:
            return None
        stated = [cik for cik in ciks if self.svc.sec.states_website(cik, domain)]
        if len(stated) != 1:
            return None
        for c in cands:
            if c.org.cik and int(c.org.cik) == int(stated[0]):
                return c
        found = self._from_sec(stated[0])
        if found is not None and domain not in found.domains:
            found.domains.insert(0, domain)
        return found

    @staticmethod
    def _mark_registration_org(cands: list[Candidate], seed_orgs: list[str]) -> None:
        """The domain's own registration or certificate names, exactly, an organisation the
        website's copyright line also names.  Only corroborates that statement."""
        registered = {names.canonical(n) for n in seed_orgs if names.has_legal_suffix(n)}
        registered.discard("")
        for c in cands:
            if ("domain:website-legal-name:copyright" in c.anchors
                    and registered & {names.canonical(n) for n in c.org.all_names()}):
                c.anchors.add("domain:registration-org")

    REGISTRY_IDS = ("lei", "cik", "ch_number", "rssd", "fdic_cert", "no_orgnr", "dk_cvr")

    def _registered_legal_form(self, winner: Candidate, c: Candidate) -> bool:
        """``c`` is the legal company behind a winner that has no registry identifier and
        no legal form (a Wikidata item for the group or brand: "Acme Group"):
        domainfinder's GLEIF match for the domain is ``c``, the domain's own registration
        names ``c`` exactly, the winner's distinctive name is part of ``c``'s ("acme" in
        "Deutsche Acme AG"), and no GLEIF parent of ``c`` carries that name too."""
        if any(getattr(winner.org, k, None) for k in self.REGISTRY_IDS):
            return False
        if "domain:domainfinder-gleif" not in c.anchors or not c.org.lei:
            return False
        if not (getattr(self, "_registered", None) or set()) & {names.canonical(n) for n in c.org.all_names()}:
            return False
        if any(names.has_legal_suffix(n) for n in winner.org.all_names()):
            return False        # the winner is itself a legal company ("Acme SpA"), not a group item
        theirs = {w for n in c.org.all_names() for w in names.brand_core(n).split()}
        cores = [set(core.split()) for core in (names.brand_core(n) for n in winner.org.all_names())
                 if core and names.is_distinctive(core)]
        if not any(core <= theirs for core in cores):
            return False
        heads = {h for h in (names.head_word(n) for n in winner.org.all_names()) if h}
        # a GLEIF parent that also carries the name (or its distinctive first word:
        # "Acme Sohn AG" above "Acme Pharma GmbH" for "Acme Ingelheim") is the group's top; the domain's
        # registrant is then one of its operating companies, not the group
        for level in ("direct", "ultimate"):
            rec, _rel, _exc = self.svc.gleif.parent(c.org.lei, level)
            if rec:
                pname = ((rec.get("attributes") or {}).get("entity") or {}).get("legalName", {}).get("name", "")
                above = {w for w in names.brand_core(pname).split()}
                if any(core <= above for core in cores) or heads & above:
                    return False
        return True

    def _absorb_consistent(self, winner: Candidate, cands: list[Candidate], name: str | None,
                           notes: list[str]) -> Candidate:
        """Fold other candidates into the winner when they are clearly the same
        organisation (names agree, jurisdictions compatible, no conflicting
        identifiers) and either

        * are also tied to the input domain - e.g. Wikidata's "LinkedIn" and
          GLEIF's "LINKEDIN CORPORATION" named on linkedin.com; or
        * are the *only* record whose legal name exactly equals the supplied
          name - e.g. GLEIF's "Siemens Aktiengesellschaft" for siemens.com
          (Wikidata: "Siemens") with --name "Siemens Aktiengesellschaft".
        """
        exact_named = [c for c in cands if c is not winner and "name:exact" in c.anchors
                       and not c.domain_anchors]
        unique_exact = exact_named[0] if (name and names.has_legal_suffix(name) and len(exact_named) == 1) else None
        for c in cands:
            if c is winner or not (c.domain_anchors or c is unique_exact):
                continue
            if winner.org.conflicts_with(c.org):
                continue
            if not jurisdictions.compatible(winner.org.jurisdiction, c.org.jurisdiction):
                continue
            legal_form = False
            if not names.any_names_match(winner.org.all_names(), c.org.all_names()):
                legal_form = self._registered_legal_form(winner, c)
                if not legal_form:
                    continue
            # one record per registry: never absorb a second LEI/CIK/company number
            if any(getattr(c.org, k) and getattr(winner.org, k) for k in ("lei", "cik", "ch_number", "rssd")):
                continue
            winner.absorb(c)
            why = ("the legal company behind it: the domain is registered to it and domainfinder's "
                   "GLEIF match names it" if legal_form
                   else "same domain and matching name" if c.domain_anchors
                   else "exact match for the supplied legal name")
            notes.append(f"Linked '{c.org.name}' ({', '.join(sorted(c.sources))}) to the entity: {why}.")
        return winner

    def _select(self, cands: list[Candidate], name: str | None, domain: str | None,
                notes: list[str]) -> tuple[list[Candidate], str, str | None]:
        if domain:
            pool = [c for c in cands if c.domain_anchors]
            if name and pool:
                named = [c for c in pool if c.name_anchors]
                # an exact legal-name match beats a match that ignores the legal form
                # ("Broadcom Inc." vs the Wikidata label "Broadcom" of Broadcom Corporation)
                exact = [c for c in named if "name:exact" in c.anchors]
                if exact:
                    named = exact
                if named:
                    pool = named
                else:
                    notes.append(f"The organisation(s) linked to {domain} do not match the name "
                                 f"'{name}'; the domain-linked organisation is used.")
            labels = self._label_variants(domain.split(".")[0].replace("-", ""))

            def named_like_domain(c: Candidate, **kw) -> bool:
                return any(labels & names.label_forms(n, **kw) for n in c.org.all_names())

            def label_starts_with_name(c: Candidate) -> bool:
                # the domain label begins with the company's name ("acmelearning" for Acme, Inc.)
                return any(lab.startswith(f) for n in c.org.all_names()
                           for f in names.label_forms(n, broad=True) if len(f) >= MIN_LABEL_PREFIX
                           for lab in labels)

            def weak_evidence(c: Candidate) -> bool:
                return bool(c.name_anchors or (not name and (
                            c.anchors & {"domain:website-legal-name:jsonld-legalName", "domain:domainfinder-gleif"}
                            # the site's schema.org name and its copyright line agree on a name
                            # that a registry (GLEIF/SEC) holds exactly
                            or {"domain:website-legal-name:copyright", "domain:website-legal-name:jsonld-name"}
                            <= c.anchors
                            # the copyright line and the domain's own registration (RDAP
                            # registrant or certificate organisation) name the same legal
                            # entity, which a registry (GLEIF/SEC) holds exactly, and the
                            # domain is named after it (a subsidiary's or brand's domain is
                            # often registered to the parent and carries its copyright)
                            or ({"domain:website-legal-name:copyright", "domain:registration-org"} <= c.anchors
                                and label_starts_with_name(c))
                            # the copyright holder is named like the domain and is an
                            # exchange-listed SEC filer of exactly that name ("PulteGroup, Inc"
                            # on pultegroup.com)
                            or ("domain:website-legal-name:copyright" in c.anchors and "sec" in c.sources
                                and named_like_domain(c)))))

            strong = [c for c in pool if c.domain_anchors & STRONG_DOMAIN_ANCHORS]
            weak = [c for c in pool if weak_evidence(c)]
            if strong:
                pool = strong
            else:
                pool = weak
            if len(pool) > 1:
                # Tie-break: exactly one candidate whose name *is* the domain label
                # (instagram.com -> "Instagram"; exeloncorp.com -> "Exelon").  Guards against
                # Wikidata items that list a social-media URL as their "official website".
                by_label = [c for c in pool if named_like_domain(c)]
                if len(by_label) > 1:
                    # "Instagram" (the service/brand item) and "Instagram, Inc." listing the same
                    # website are one company: same name apart from the legal form, no
                    # conflicting identifiers
                    # (Wikidata statements making two same-named items each other's parent
                    # contradict each other and do not count: a duplicate "ManpowerGroup" item)
                    merged = (None if self._linked(by_label, drop_mutual_wikidata=True)
                              else self._merge_same_named(by_label))
                    if merged is not None:
                        by_label = [merged]
                if len(by_label) == 1:
                    others = ", ".join(c.org.name for c in pool if c is not by_label[0])
                    notes.append(f"Other organisations also list {domain} as their website ({others}); "
                                 f"chose the one whose name matches the domain.")
                    return by_label, "resolved", "domain:name-matches-domain-label"
            if len(pool) == 1:
                return pool, "resolved", None
            if len(pool) > 1:
                top = self._group_top(pool, notes)
                if top:
                    return [top], "resolved", "domain:top-of-group"
                # several group companies list the domain as their website, and their
                # common parent is tied to the domain on its own weaker evidence
                # (domainfinder's GLEIF match, a legal name on the site, the domain's
                # registration): the parent, if it is the only one
                parent = self._parent_of_listers(pool, [c for c in weak if c not in pool], labels)
                if parent is not None:
                    notes.append(f"Several of its group companies list {domain} as their website "
                                 f"({', '.join(c.org.name for c in pool)}); chose their parent, "
                                 "which the domain itself also points to.")
                    return [parent], "resolved", "domain:parent-of-website-listers"
                # last resort: exactly one candidate is named like the domain once a
                # trailing "Holdings", "Group", "International"... is dropped ("MGM Resorts
                # International" on mgmresorts.com), and no other candidate is its parent
                broad = [c for c in pool if named_like_domain(c, broad=True)]
                if len(broad) == 1 and not self._parent_links(pool)[id(broad[0])]:
                    others = ", ".join(c.org.name for c in pool if c is not broad[0])
                    notes.append(f"Other organisations also list {domain} as their website ({others}); "
                                 f"chose the one whose name matches the domain.")
                    return broad, "resolved", "domain:name-matches-domain-label"
                # a spun-off or renamed company: registries and encyclopedias still tie the old
                # and the new company of the same name to the domain.  Exactly one candidate
                # whose own newest annual report gives the domain as its website is the one
                stated = [c for c in pool if c.org.cik and self.svc.sec.states_website(c.org.cik, domain)]
                if len(stated) == 1:
                    others = ", ".join(c.org.name for c in pool if c is not stated[0])
                    notes.append(f"Other organisations are linked to {domain} too ({others}); the annual "
                                 f"report of '{stated[0].org.name}' gives it as its website.")
                    return stated, "resolved", "domain:sec-annual-report-website"
                notes.append("More than one organisation is linked to the domain.")
                return pool, "ambiguous", None
            if not name:
                notes.append(f"No organisation could be tied to {domain} with sufficient confidence.")
                return [], "unresolved", None
            notes.append(f"No organisation could be tied to {domain}; falling back to the name only.")

        named = [c for c in cands if c.name_anchors]
        corroborated = [c for c in named if len(c.sources & ID_SOURCES) >= 2]
        exact = [c for c in corroborated if "name:exact" in c.anchors]
        pool = exact or corroborated
        if len(pool) == 1:
            # two registries describing the same company say that it exists, not that it is the
            # one asked for: companies of other countries share short names.  With a domain given,
            # the company's own website must be named like it (acme.net for acme.com)
            if not domain or self._same_label(pool[0], domain):
                return pool, "resolved", "name:corroborated-by-identifiers"
            notes.append(f"'{pool[0].org.name}' has the name '{name}', but nothing ties it to {domain}.")
            return pool, "ambiguous", None
        if len(pool) > 1:
            notes.append(f"Several organisations match the name '{name}'.")
            return pool, "ambiguous", None
        exact_gleif = [c for c in named if "name:exact" in c.anchors and "gleif" in c.sources]
        exact_any = [c for c in named if "name:exact" in c.anchors]
        if names.has_legal_suffix(name) and len(exact_gleif) == 1 and len(exact_any) == 1:
            return exact_gleif, "resolved", "name:exact-unique-in-gleif"
        # one exchange-listed SEC registrant of exactly that name: only if its own annual
        # report gives the input domain as its website, since unrelated companies do share
        # exact legal names ("Acme Corporation" of two states)
        exact_sec = [c for c in exact_any if "sec" in c.sources and c.org.cik]
        if (domain and names.has_legal_suffix(name) and len(exact_sec) == 1
                and self.svc.sec.states_website(exact_sec[0].org.cik, domain)):
            notes.append(f"The annual report of '{exact_sec[0].org.name}' gives {domain} as its website.")
            return exact_sec, "resolved", "domain:sec-annual-report-website"
        if named:
            notes.append(f"Organisations matching '{name}' could not be confirmed by a second source "
                         "or a unique exact legal-name match.")
            return named[:10], "ambiguous", None
        notes.append(f"No organisation matching '{name}' was found.")
        return [], "unresolved", None

    @classmethod
    def _same_label(cls, c: Candidate, domain: str) -> bool:
        """Is one of the company's own websites named like ``domain`` under another ending?"""
        def label(d: str) -> str:
            return (dom.registrable_domain(d) or d).split(".")[0].replace("-", "").lower()
        own = {dom.website_domain(u) or "" for u in c.org.websites} | {d for d in c.domains if d != domain}
        return bool(label(domain)) and label(domain) in {label(d) for d in own if d}

    # corporate words some groups append to their name in the domain (exeloncorp.com)
    DOMAIN_LABEL_TAILS = ("corp", "inc", "group", "holdings", "global", "usa", "hq")

    @classmethod
    def _label_variants(cls, label: str) -> set[str]:
        """The domain label, and the label without a trailing corporate word, if at
        least three characters remain ("exeloncorp" -> "exelon")."""
        out = {label}
        for tail in cls.DOMAIN_LABEL_TAILS:
            if label.endswith(tail) and len(label) - len(tail) >= 3:
                out.add(label[:-len(tail)])
        return out

    def _linked(self, cands: list[Candidate], drop_mutual_wikidata: bool = False) -> bool:
        """Is any candidate recorded as another's parent?  (Then they are not one company:
        "Maersk" and its subsidiary "Maersk A/S".)"""
        return any(self._parent_links(cands, drop_mutual_wikidata).values())

    @staticmethod
    def _merge_same_named(cands: list[Candidate]) -> Candidate | None:
        """Fold candidates that are the same company under one record (the one with the
        most identifiers), or return None if any two differ in name or identifiers."""
        def conflict(a: OrgRef, b: OrgRef) -> bool:
            # a brand/service item and the company item are different Wikidata items by
            # nature, so only registry identifiers count here
            ia = {k: v for k, v in a.identifiers().items() if k != "wikidata"}
            ib = {k: v for k, v in b.identifiers().items() if k != "wikidata"}
            return any(k in ib and ib[k] != v for k, v in ia.items())

        for i, a in enumerate(cands):
            for b in cands[i + 1:]:
                if conflict(a.org, b.org) or not names.any_names_match(a.org.all_names(), b.org.all_names()):
                    return None
        best = max(cands, key=lambda c: (len(c.org.identifiers()), names.has_legal_suffix(c.org.name)))
        for c in cands:
            if c is not best:
                best.absorb(c)
        return best

    # -- several companies of one group list the same website ----------------------
    def _parent_links(self, pool: list[Candidate], drop_mutual_wikidata: bool = False
                      ) -> dict[int, dict[int, str]]:
        """For each candidate, the other candidates that are its parent, with the source."""
        links: dict[int, dict[int, str]] = {id(c): {} for c in pool}
        by_lei = {c.org.lei: c for c in pool if c.org.lei}
        by_qid = {c.org.wikidata: c for c in pool if c.org.wikidata}
        ex21 = {id(c): self.svc.sec.subsidiary_list(c.org.cik) for c in pool if c.org.cik}
        for c in pool:
            if c.org.lei:
                for level in ("direct", "ultimate"):
                    rec, _rel, _exc = self.svc.gleif.parent(c.org.lei, level)
                    p = by_lei.get(rec["id"]) if rec else None
                    if p is not None and p is not c:
                        links[id(c)].setdefault(id(p), f"GLEIF {level} parent")
            if c.org.wikidata:
                wd = self.svc.wikidata
                for q, how in wd._related(c.org.wikidata, "parents") + wd._majority_owned(c.org.wikidata, "parents"):
                    p = by_qid.get(q)
                    if p is not None and p is not c:
                        links[id(c)].setdefault(id(p), f"Wikidata {how}")
            legal = {names.canonical(n) for n in c.org.all_names() if names.has_legal_suffix(n)}
            for p in pool:
                sl = ex21.get(id(p))
                if p is c or not sl or not legal:
                    continue
                own = ex21.get(id(c))
                if own and own.accession == sl.accession:
                    continue  # one combined report filed by both: says nothing about who owns whom
                if any(names.canonical(e.name) in legal for e in sl.entries):
                    links[id(c)].setdefault(id(p), f"{sl.filer_name} Exhibit 21")
        # Wikidata statements that make two items each other's parent contradict each
        # other (a duplicate item listing the company as its subsidiary while the
        # company's item lists the duplicate as its parent); on request neither is used
        for c in pool if drop_mutual_wikidata else ():
            for pid, how in list(links[id(c)].items()):
                back = links.get(pid, {}).get(id(c))
                if back and how.startswith("Wikidata") and back.startswith("Wikidata"):
                    del links[id(c)][pid]
                    del links[pid][id(c)]
        return links

    @staticmethod
    def _extends_name(top: Candidate, other: Candidate, *, or_equal: bool = False) -> str | None:
        """``other``'s name is ``top``'s distinctive name with more words ("Verizon" /
        "Verizon South", "American Lung Association" / "... of the Midland States");
        ``or_equal`` also accepts the same distinctive name ("Cargill" / "Cargill SLU")."""
        for a in top.org.all_names():
            ta = names.brand_core(a).split()
            if not ta or not names.is_distinctive(" ".join(ta)):
                continue
            for b in other.org.all_names():
                tb = names.brand_core(b).split()
                if (len(tb) > len(ta) or (or_equal and len(tb) == len(ta))) and tb[:len(ta)] == ta:
                    return a
        return None

    def _parent_of_listers(self, pool: list[Candidate], others: list[Candidate],
                           labels: set[str]) -> Candidate | None:
        """The one candidate among *others* (tied to the domain on weaker evidence) that
        the group companies in *pool* listing the domain as their website belong to.

        At least one of them must be recorded below it (GLEIF, Wikidata or Exhibit 21;
        transitively); each of the rest must be a record without an LEI or SEC CIK
        named as the parent's distinctive name, or the domain label, with more words
        ("Acme (India)", "Acme Italia Holding" on acme.example).  The parent itself
        is recorded below none of them."""
        def named_after(p: Candidate, o: Candidate) -> bool:
            if self._extends_name(p, o):
                return True
            return any(len(t) > 1 and t[0] in labels
                       for t in (names.brand_core(n).split() for n in o.org.all_names()))

        found = []
        for p in others:
            group = pool + [p]
            links = self._parent_links(group)

            def ancestors(c: Candidate) -> set[int]:
                seen, todo = set(), list(links[id(c)])
                while todo:
                    x = todo.pop()
                    if x not in seen:
                        seen.add(x)
                        todo.extend(links.get(x, {}))
                return seen

            if ancestors(p):
                continue
            below = [c for c in pool if id(p) in ancestors(c)]
            rest = [c for c in pool if id(p) not in ancestors(c)]
            if below and all(not c.org.lei and not c.org.cik and named_after(p, c) for c in rest):
                found.append(p)
        return found[0] if len(found) == 1 else None

    def _group_top(self, pool: list[Candidate], notes: list[str]) -> Candidate | None:
        """The top of the group when several of its companies list the domain.

        A candidate is the top if no other candidate is its parent and every other
        candidate is either below it (GLEIF parent, Wikidata parent/owner statement or
        its Exhibit 21; transitively), or a record without an LEI or SEC CIK whose name
        is the top's distinctive name with more words.  Exactly one candidate may qualify.

        Records with identifiers but no recorded parent (foreign subsidiaries that report
        no parent to GLEIF, e.g. Cargill SLU) may also carry the top's distinctive name,
        but only if the top has an LEI or CIK, at least one candidate is recorded below
        it, and no more of them rest on the name alone than are recorded below it."""
        links = self._parent_links(pool)
        # companies whose LEI record GLEIF has retired (merged or dissolved: ADM Mainz
        # GmbH) cannot operate the domain today; they neither block nor become the top,
        # and at least two live candidates must remain
        retired = [c for c in pool if c.org.lei and not c.org.cik and self._lei_retired(c.org.lei)]
        if retired:
            pool = [c for c in pool if all(c is not r for r in retired)]
            if len(pool) < 2:
                return None

        def ancestors(c: Candidate) -> set[int]:
            seen, todo = set(), list(links[id(c)])
            while todo:
                x = todo.pop()
                if x not in seen:
                    seen.add(x)
                    todo.extend(links.get(x, {}))
            return seen

        anc = {id(c): ancestors(c) for c in pool}
        tops = []
        for t in pool:
            if anc[id(t)] or id(t) in anc[id(t)]:
                continue  # it has a parent among the candidates (or a cycle)
            below, by_name, named_with_ids = [], [], []
            for o in pool:
                if o is t:
                    continue
                if id(t) in anc[id(o)]:
                    below.append(o)
                elif not o.org.lei and not o.org.cik and self._extends_name(t, o):
                    by_name.append(o)
                elif anc[id(o)] or not self._extends_name(t, o, or_equal=True):
                    break  # it has another parent among the candidates, or another name
                else:
                    named_with_ids.append(o)
            else:
                if named_with_ids and not (
                        (t.org.lei or t.org.cik) and below and len(named_with_ids) + len(by_name) <= len(below)):
                    continue
                tops.append((t, below, by_name + named_with_ids))
        if len(tops) != 1:
            return None
        t, below, by_name = tops[0]
        how = []
        for o in below:
            src = links[id(o)].get(id(t)) or "via another candidate"
            how.append(f"{o.org.name} ({src})")
        how += [f"{o.org.name} (name extends '{self._extends_name(t, o)}', no identifiers of its own)"
                if not o.org.lei and not o.org.cik else
                f"{o.org.name} (same name '{self._extends_name(t, o, or_equal=True)}', no parent recorded)"
                for o in by_name]
        notes.append(f"Several companies of one group list this domain; chose the top of the group, "
                     f"{t.org.name.rstrip('.')}. The others are below it: " + "; ".join(how) + ".")
        if retired:
            notes.append("Set aside (LEI record retired in GLEIF): "
                         + ", ".join(f"{c.org.name} ({c.org.lei})" for c in retired) + ".")
        return t

    def _top_with_redirect_target(self, pool: list[Candidate], site: SiteInfo, domain: str,
                                  notes: list[str]) -> Candidate | None:
        """The domain redirects to another site, and several companies list the domain
        itself (kochind.com -> kochinc.com: only Koch subsidiaries list kochind.com).  The
        organisations listing the redirect target join the candidates and the top-of-group
        rule is tried again; it must pick one of them."""
        if not (site.redirected_offsite and site.final_domain and site.final_domain != domain):
            return None
        extra = self._wikidata_by_domain(site.final_domain, "domain:wikidata-website-of-redirect-target",
                                         site.site_names)
        if not extra:
            return None
        self._vet_wikidata_ids(extra, notes, site.final_domain)
        extra = self._enrich(merge_candidates(extra), notes)
        for c in extra:
            if domain not in c.domains:
                c.domains.insert(0, domain)
        combined = merge_candidates(list(pool) + extra)
        attempt: list[str] = []
        top = self._group_top(combined, attempt)
        if top is None or not any(top is c or top.org.id_pairs() & c.org.id_pairs() for c in extra):
            return None
        notes[:] = [n for n in notes if n != "More than one organisation is linked to the domain."]
        notes.append(f"{domain} redirects to {site.final_domain}, whose operator {top.org.name} was added "
                     "to the candidates.")
        notes.extend(attempt)
        return top

    def _lei_retired(self, lei: str) -> bool:
        rec = self.svc.gleif.record(lei)
        return bool(rec) and not gleif_mod.record_is_live(rec)

    def _link_sec(self, c: Candidate) -> None:
        """If the entity has no SEC CIK, look its exact legal name up in SEC's
        company list; keep the CIK only if exactly one filer matches and its
        state of incorporation is compatible."""
        if c.org.cik or not self.svc.sec.enabled:
            return
        found = {}
        for n in c.org.all_names():
            if not names.has_legal_suffix(n):
                continue
            key = names.canonical(n)
            for t in self.svc.sec.search_by_name(n):
                if names.canonical(sec_mod.clean_sec_name(t.get("title"))) != key:
                    continue
                ref = self.svc.sec.orgref(str(t["cik_str"]))
                if ref and jurisdictions.compatible(ref.jurisdiction, c.org.jurisdiction):
                    found[ref.cik] = ref
        if len(found) == 1:
            ref = next(iter(found.values()))
            c.org.absorb(ref)
            c.sources.add("sec")

    @staticmethod
    def _same_or_extended_name(item_names: list[str], other: str) -> bool:
        """``other`` is one of the item's distinctive names, possibly with more words
        ("Nutrien Ltd." for "Nutrien", "Bunge Global SA" for "Bunge")."""
        tb = names.brand_core(other).split()
        for a in item_names:
            ta = names.brand_core(a).split()
            if ta and names.is_distinctive(" ".join(ta)) and tb[:len(ta)] == ta:
                return True
        return False

    def _link_sec_by_ticker(self, c: Candidate, notes: list[str]) -> None:
        """Link the SEC registrant trading under the item's current US stock ticker
        (Wikidata P414/P249, looked up in SEC's ticker file), if exactly one ticker
        resolves to a registrant whose name is the item's name (or extends it).

        An item without a CIK gets it.  An item whose CIK is no longer exchange-listed
        (a predecessor: Cushman & Wakefield, Inc. for Cushman & Wakefield Ltd.) gets the
        listed registrant's CIK instead; its LEI is dropped unless it is consistent with
        the new registrant, so that the LEI can be looked up again by the SEC name."""
        sec = self.svc.sec
        if not c.org.wikidata or not sec.enabled or not sec.tickers():
            return
        found: dict[str, str] = {}
        for ticker in self.svc.wikidata.us_tickers(c.org.wikidata):
            t = sec.by_ticker(ticker)
            if t and self._same_or_extended_name(c.org.all_names(), sec_mod.clean_sec_name(t.get("title"))):
                found.setdefault(str(t["cik_str"]).zfill(10), ticker)
        if len(found) != 1:
            return
        cik, ticker = next(iter(found.items()))
        old = c.org.cik
        if old and (old.zfill(10) == cik or sec.is_listed(old)):
            return
        ref = sec.orgref(cik)
        if not ref or not jurisdictions.compatible(ref.jurisdiction, c.org.jurisdiction):
            return
        c.org.cik = cik
        if old:
            notes.append(f"Replaced SEC CIK {old} (no longer exchange-listed) with {cik} ({ref.name}), "
                         f"the registrant trading under the item's ticker {ticker}.")
            if c.org.jurisdiction and len(c.org.jurisdiction) > 2 and not ref.jurisdiction:
                c.org.jurisdiction = c.org.jurisdiction[:2]  # the state came from the old filer
            if c.org.lei:
                rec = self.svc.gleif.record(c.org.lei)
                lei_ref = gleif_mod.orgref_from_record(rec) if rec else None
                if not lei_ref or not records_consistent(ref, lei_ref):
                    notes.append(f"Dropped LEI {c.org.lei} ({lei_ref.name if lei_ref else 'unknown'}): "
                                 f"not consistent with {ref.name}.")
                    c.org.lei = None
                    c.sources.discard("gleif")
                    c.names_by_source.pop("gleif", None)
        else:
            notes.append(f"Linked SEC CIK {cik} ({ref.name}) by the item's stock ticker {ticker}.")
        c.org.absorb(ref)
        c.sources.add("sec")
        c.names_by_source["sec"] = ref.name

    def _link_gleif(self, c: Candidate, sec_names: list[str]) -> None:
        """If the entity has no LEI, look its exact legal names up in GLEIF ("Siemens AG"
        for the item "Siemens"); keep the LEI only if exactly one live record matches and
        its jurisdiction is compatible.  An entity with an SEC CIK is looked up by its SEC
        name only, so that the LEI and the CIK belong to the same company."""
        if c.org.lei:
            return
        legal = [n for n in (sec_names if c.org.cik else c.org.all_names()) if names.has_legal_suffix(n)]
        found = {}
        for n in dict.fromkeys(legal):
            key = names.canonical(n)
            for rec in self.svc.gleif.search_by_name(n, quick=True):
                ref = gleif_mod.orgref_from_record(rec)
                if not any(names.canonical(x) == key for x in ref.all_names()):
                    continue
                if jurisdictions.compatible(ref.jurisdiction, c.org.jurisdiction) and not c.org.conflicts_with(ref):
                    found[ref.lei] = ref
        if len(found) == 1:
            ref = next(iter(found.values()))
            c.org.absorb(ref)
            c.sources.add("gleif")
            c.names_by_source.setdefault("gleif", ref.name)

    def _to_entity(self, c: Candidate, domain: str | None, notes: list[str] | None = None) -> Entity:
        self._link_sec_by_ticker(c, notes if notes is not None else [])
        self._link_sec(c)
        if c.org.wikidata:
            for alias in self.svc.wikidata.organisation_aliases(c.org.wikidata):
                # only aliases that share the entity's core name ("Dell Computer
                # Corporation" for Dell Inc.), never unrelated brands
                if alias not in c.org.all_names() and any(
                        names.core(alias).split()[:1] == names.core(n).split()[:1] for n in c.org.all_names()):
                    c.org.other_names.append(alias)
        sec_names = []
        if c.org.cik and self.svc.sec.enabled:
            ref = self.svc.sec.orgref(c.org.cik)
            sec_names = [ref.name] if ref else []
        self._link_gleif(c, sec_names)
        nbs = c.names_by_source
        c.org.name = names.display_name(nbs.get("sec"), nbs.get("companies_house"), nbs.get("gleif"),
                                        nbs.get("wikidata"), c.org.name)
        doms = list(c.domains)
        for w in c.org.websites:
            d = dom.website_domain(w)
            if d and d not in doms:
                doms.append(d)
        if domain and domain not in doms and c.domain_anchors:
            doms.insert(0, domain)
        return Entity(org=c.org, domains=doms, anchors=sorted(c.anchors), sources=sorted(c.sources))
