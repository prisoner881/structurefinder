"""Attribute user-supplied related domains to legal entities (see :mod:`related`)."""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from . import contacts, jurisdictions, names
from .models import (DIRECT, INDIRECT, PARENT, SUBSIDIARY, TIER_A, TIER_B, TIER_C, UNSPECIFIED, BrandDomain,
                     BrandOrigin, Claim, DomainFinding, Entity, Evidence, OrgRef, Relationship)
from .related import RelatedDomain, RelatedInput
from .services import Services
from .sources import gleif as gleif_mod

log = logging.getLogger(__name__)

ENTITY = "entity"
SUBSIDIARY_T = "subsidiary"
PARENT_T = "parent"
GROUP_T = "group"
UNCONFIRMED_ORG = "unconfirmed-organisation"
UNDETERMINED = "undetermined"


@dataclass
class Attribution:
    domain: str
    attributed_to: str            # entity | subsidiary | parent | group | unconfirmed-organisation | undetermined
    organisation: str | None
    basis: str
    related: RelatedDomain

    def to_dict(self) -> dict:
        d = {"domain": self.domain, "attributed_to": self.attributed_to, "organisation": self.organisation,
             "basis": self.basis, "sources": self.related.sources}
        if self.related.score is not None:
            d["domainfinder_score"] = self.related.score
        return d


# research registers name national branches so: "Widget (United States)"
_COUNTRY_NOTE = re.compile(r"\s*\((?:United States|United Kingdom|Canada|Germany|France|Ireland|Netherlands|Switzerland|"
                           r"Japan|Australia|India|China|Italy|Spain|Sweden|Brazil|Mexico)\)\s*$", re.I)


def _telling(core: str) -> bool:
    """A name two strangers are unlikely to share: two words, or one long one."""
    return names.is_distinctive(core) and (len(core.split()) >= 2 or len(core) >= 7)


def listed_names(sl) -> set[str]:
    return {names.canonical(x.name) for x in sl.entries}


def _label(domain: str) -> str:
    return domain.split(".")[0].replace("-", "")


class RelatedAnalyzer:
    def __init__(self, svc: Services, entity: Entity, related: RelatedInput,
                 predecessors: list[tuple[str, str]] | None = None):
        """``predecessors``: (name, description) of organisations that merged into
        the entity or that it replaced, and its former names.  Their domains
        belong to the entity; they must never become subsidiary claims."""
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.related = related
        self.entity_names = entity.org.all_names()
        self.predecessors = list(predecessors or [])
        # the entity's domains, business phone and head-office addresses, for registration
        # contacts (set by the pipeline; None disables contact evidence)
        self.contact_profile: contacts.ContactProfile | None = None
        # the entity is a membership network of independent firms (set by the pipeline):
        # member firms register the network's domains, so that is no sign of ownership
        self.network = False

    # -- preparation ------------------------------------------------------------
    def warnings(self) -> list[str]:
        out = []
        for run in self.related.runs:
            if run.seed and run.seed not in self.entity.domains:
                out.append(f"domainfinder file {run.path} is for seed {run.seed}, not one of the entity's "
                           f"domains ({', '.join(self.entity.domains) or '-'}); its domains are used anyway.")
            if run.parent_warning:
                out.append(f"domainfinder ({run.path}): {run.parent_warning}")
            if run.root_warning:
                out.append(f"domainfinder ({run.path}): {run.root_warning}")
        if self.related.skipped_entries:
            out.append(f"Skipped {len(self.related.skipped_entries)} related-domain entries that are not domain "
                       f"names (e.g. {self.related.skipped_entries[0]!r}).")
        return out

    def enrich_from_rdap(self) -> None:
        """Look up the registrant of domains that carry no organisation name
        (plain-list domains, and domainfinder results whose fingerprint has
        none), capped by --max-related-lookups."""
        limit = self.ctx.config.max_related_lookups
        todo = [rd for rd in self.related.domains.values() if not rd.registrant_org and not rd.cert_org]

        def lookup(rd: RelatedDomain) -> None:
            rd.registrant_org = self.svc.rdap.registrant(rd.domain)
            if rd.contacts is None and not rd.registrant_org:
                rd.contacts = self.svc.rdap.contacts(rd.domain)   # same RDAP records, no extra request

        with ThreadPoolExecutor(max_workers=max(1, self.ctx.config.workers)) as pool:
            list(pool.map(lookup, todo[:limit]))
        if len(todo) > limit:
            self.ctx.warn(f"Registrant lookups for related domains were limited to {limit} of {len(todo)} "
                          "(see --max-related-lookups).")

    # -- claims -----------------------------------------------------------------------
    def _is_entity(self, name: str) -> bool:
        return names.any_names_match([name], self.entity_names)

    def _predecessor(self, name: str) -> str | None:
        """Description of the predecessor/former name ``name`` matches, if any."""
        for pname, detail in self.predecessors:
            if names.any_names_match([name], [pname]):
                return detail
        return None

    def claims(self, existing: list[Claim]) -> list[Claim]:
        """Tier-B "domain_ownership" claims for organisations operating group
        domains, plus tier-A GLEIF claims where an organisation's GLEIF parent
        chain leads to the entity."""
        parent_names = [n for c in existing if c.relation == PARENT for n in c.org.all_names()]
        tier_a_names = [n for c in existing if c.evidence.tier == TIER_A and c.relation == SUBSIDIARY
                        for n in c.org.all_names()]
        out: list[Claim] = []
        to_check: dict[str, str] = {}
        # one claim per organisation, listing all its domains
        groups: dict[str, dict] = {}
        for d, rd in sorted(self.related.domains.items()):
            op = rd.operator(self.entity_names)
            if not op:
                continue
            name, basis = op
            if self._is_entity(name) or names.any_names_match([name], parent_names) or self._predecessor(name):
                continue
            if not names.looks_like_organisation(name):
                continue  # e.g. a private individual's name: not evidence of a subsidiary
            core_name = names.core(name)
            local = jurisdictions.local_presence_country(d)
            if (names.is_distinctive(core_name) and (len(core_name.split()) >= 2 or len(core_name) >= 6)
                    and len({names.canonical(c.org.name) for c in existing
                             if c.evidence.tier == TIER_A and c.relation == SUBSIDIARY
                             and (jurisdictions.compatible(c.org.jurisdiction, local)
                                  or names.canonical(c.org.name) == names.canonical(name))
                             and any(names.core(n) == core_name for n in c.org.all_names())}) == 1):
                continue  # a known subsidiary under an earlier legal form; attributed later
            g = groups.setdefault((names.canonical(name), local),
                                  {"name": name, "basis": basis, "local": local, "domains": [], "sources": []})
            g["domains"].append(d)
            for s in rd.sources:
                if s not in g["sources"]:
                    g["sources"].append(s)
        for g in groups.values():
            name, doms = g["name"], g["domains"]
            urls = [f"https://{d}" for d in doms]
            org = OrgRef(name=name, websites=urls, website_sources={u: "related domain" for u in urls})
            local = g["local"]
            if local and not any(names.canonical(c.org.name) == names.canonical(name)
                                 and not jurisdictions.compatible(c.org.jurisdiction, local) for c in existing):
                # a registrant under a local-presence TLD (.ca, .com.au, ...) is a company of that
                # country, unless it bears the exact name of a known foreign group company
                # (trademark exception); it must not merge with a foreign namesake
                org.jurisdiction = local
            what = "registered to" if g["basis"] == "registrant" else "carrying a TLS certificate issued to"
            listed = ", ".join(doms[:5]) + (f" and {len(doms) - 5} more" if len(doms) > 5 else "")
            out.append(Claim(SUBSIDIARY, UNSPECIFIED, org, Evidence(
                source="domain_ownership", method=f"related-domain:{g['basis']}",
                tier=TIER_C if self.network else TIER_B,
                statement=(f"{len(doms)} domain(s) supplied as the group's are {what} {name}: {listed} "
                           f"({'; '.join(g['sources'][:3])})."
                           + (" The analysed entity is a membership network of independent firms, whose "
                              "member firms register its domains: not a sign of ownership." if self.network
                              else "")),
                details={"domains": doms})))
            if not names.any_names_match([name], tier_a_names) and names.has_legal_suffix(name):
                to_check.setdefault((names.canonical(name), org.jurisdiction), (name, org.jurisdiction))
        out += self._gleif_upward(list(to_check.values()))
        return out

    def listed_parent(self) -> list[Claim]:
        """A parent from an SEC registrant's subsidiary list, for an entity whose own name
        does not find it: it is known by a brand name or under another legal form ("Widget
        Company" on the website, "Widget Corporation" in the filing).

        A name alone is not enough, as strangers share names.  The same list must also hold a
        second organisation that operates the entity's domains: one with another name, or the
        registrant itself.  Both facts are tier B, from two source families."""
        sec, e = self.svc.sec, self.entity.org
        if self.network or not sec.enabled or not self.ctx.config.reverse_sec_search:
            return []
        own_cores = {c for c in (names.core(_COUNTRY_NOTE.sub("", n)) for n in self.entity_names) if _telling(c)}
        holders: dict[str, tuple[str, list[str]]] = {}
        for d, rd in sorted(self.related.domains.items()):
            op = rd.operator(self.entity_names)
            if op and names.has_legal_suffix(op[0]) and names.is_distinctive(names.core(op[0])):
                holders.setdefault(names.canonical(op[0]), (op[0], []))[1].append(d)
        others = {k: v for k, v in holders.items() if names.core(v[0]) not in own_cores}
        if not own_cores or not others:
            return []
        own = [v[0] for k, v in holders.items() if k not in others] + [
            n for n in self.entity_names if names.has_legal_suffix(n)]
        searches = list(dict.fromkeys(own[:2] + sorted(own_cores)[:2]))
        own_filings = set()
        if e.cik:
            recent = ((sec.submissions(e.cik) or {}).get("filings") or {}).get("recent", {})
            own_filings = set(recent.get("accessionNumber") or [])
        found = []
        for cik in dict.fromkeys(c for q in searches for c in sec.filers_listing(q)):
            sl = None if e.cik and int(cik) == int(e.cik) else sec.subsidiary_list(cik)
            if not sl or sl.accession in own_filings or names.core(sl.filer_name) in own_cores:
                continue
            entry = next((x for x in sl.entries if names.core(x.name) in own_cores
                          and jurisdictions.compatible(x.jurisdiction, e.jurisdiction)), None)
            listed = listed_names(sl)
            second = [(k, *v) for k, v in others.items()
                      if k in listed or names.names_match(v[0], sl.filer_name, allow_missing_suffix=False)]
            if entry and second:
                found.append((sl.filing_date, cik, sl, entry, max(second, key=lambda x: len(x[2]))))
        if not found:
            return []
        _, cik, sl, entry, (key, holder, doms) = max(found, key=lambda x: x[0])
        org = sec.orgref(cik) or OrgRef(name=sl.filer_name, cik=sl.cik)
        listed_as = (f"{holder}, which {sl.filer_name} lists as a subsidiary too" if key in listed_names(sl)
                     else f"{holder}, the listed company itself")
        return [
            Claim(PARENT, UNSPECIFIED, org, Evidence(
                source="sec", method="sec:exhibit21-reverse", tier=TIER_B,
                statement=(f"{sl.filer_name} lists '{entry.name}' as a subsidiary in its {sl.form} {sl.exhibit_type} "
                           f"filed {sl.filing_date}; matched on the name without its legal form."),
                url=sl.url, as_of=sl.filing_date)),
            Claim(PARENT, UNSPECIFIED, org, Evidence(
                source="domain_ownership", method="related-domain:held-by-listed-group", tier=TIER_B,
                statement=(f"{len(doms)} domain(s) supplied as the entity's are held by {listed_as}: "
                           + ", ".join(doms[:5]) + (f" and {len(doms) - 5} more" if len(doms) > 5 else "") + "."),
                details={"domains": doms}))]

    def _gleif_upward(self, org_names: list[tuple[str, str | None]]) -> list[Claim]:
        """For organisations named on group domains: does GLEIF show their parent
        chain leading to the entity?  (Tier A when the relationship is corroborated.)"""
        lei = self.entity.org.lei
        if not lei:
            return []
        out: list[Claim] = []
        limit = self.ctx.config.max_related_orgs
        if len(org_names) > limit:
            self.ctx.warn(f"GLEIF checks for organisations named on related domains were limited to {limit} "
                          f"of {len(org_names)} (see --max-related-orgs).")
        for name, juris in org_names[:limit]:
            key = names.canonical(name)
            recs = [r for r in self.svc.gleif.search_by_name(name, quick=True)
                    if any(names.canonical(n) == key for n in gleif_mod.orgref_from_record(r).all_names())
                    and jurisdictions.compatible(gleif_mod.orgref_from_record(r).jurisdiction, juris)]
            if len(recs) != 1:
                continue
            org = gleif_mod.orgref_from_record(recs[0])
            if org.lei == lei:
                continue
            for level in ("direct", "ultimate"):
                parent, rel, _exc = self.svc.gleif.parent(org.lei, level)
                if not parent or not rel or parent.get("id") != lei:
                    continue
                tier, note = gleif_mod.relationship_tier(rel)
                if not tier:
                    break
                out.append(Claim(SUBSIDIARY, DIRECT if level == "direct" else INDIRECT, org, Evidence(
                    source="gleif", method=f"gleif:{level}-parent-relationship (via related domain)", tier=tier,
                    statement=(f"GLEIF Level 2 data: the {level} accounting-consolidation parent of {org.name} "
                               f"(named on a related domain) is the analysed entity ({note})."),
                    url=f"https://search.gleif.org/#/record/{org.lei}",
                    details={"current_self_reported": True}
                    if tier == TIER_B and gleif_mod.is_current_self_reported(rel) else {})))
                break
        return out

    # -- attribution --------------------------------------------------------------------
    def attribute(self, parents: list[Relationship], subsidiaries: list[Relationship],
                  group: list[Relationship] | None = None) -> list[Attribution]:
        """Decide which legal entity operates each related domain.  May attach a
        domain to an accepted subsidiary (ownership is already verified).

        Order: exact name matches before matches that ignore the legal form
        (so registrant "Broadcom Corporation" goes to the subsidiary Broadcom
        Corporation, not to Broadcom Inc. whose Wikidata label is "Broadcom");
        then predecessors; then, for domains with no usable organisation name,
        where the website redirects to, and finally the domain name itself."""
        group = [r for r in (group or []) if r.accepted]
        group_ids = {id(r) for r in group}
        accepted = [r for r in parents + subsidiaries if r.accepted] + group
        by_domain = {f.domain: r for r in accepted for f in r.domains}
        entity_canon = {names.canonical(n) for n in self.entity_names}
        out: list[Attribution] = []

        def fits(r: Relationship, d: str, exact_name: str | None = None) -> bool:
            """Could ``r`` hold ``d``?  Under a local-presence TLD only a company of that
            country can, or a foreign one under its exact current name (trademark exception)."""
            local = jurisdictions.local_presence_country(d)
            if not local or jurisdictions.compatible(r.org.jurisdiction, local):
                return True
            return exact_name is not None and names.canonical(r.org.name) == names.canonical(exact_name)

        def unique(matches: list[Relationship]) -> Relationship | None:
            ids = {id(r) for r in matches}
            return matches[0] if len(ids) == 1 else None

        def renamed(name: str, d: str) -> Relationship | None:
            """An accepted relationship that is evidently the same company after a
            change of legal form ("Fiserv Solutions Inc." -> "Fiserv Solutions,
            LLC"): identical, distinctive core name, and the only one with it."""
            core_name = names.core(name)
            if not (names.is_distinctive(core_name) and (len(core_name.split()) >= 2 or len(core_name) >= 6)):
                return None
            return unique([r for r in accepted if fits(r, d)
                           and any(names.core(n) == core_name for n in r.org.all_names())])

        def rel_kind(r: Relationship) -> str:
            if id(r) in group_ids:
                return GROUP_T
            return PARENT_T if r.relation == PARENT else SUBSIDIARY_T

        def to_rel(d: str, rd: RelatedDomain, r: Relationship, basis: str) -> None:
            self._attach(r, d, f"related domain; {basis}")
            out.append(Attribution(d, rel_kind(r), r.org.name, basis, rd))

        def to_entity(d: str, rd: RelatedDomain, basis: str) -> None:
            out.append(Attribution(d, ENTITY, self.entity.org.name, basis, rd))

        own_refs = set(self.entity_domains()) if self.contact_profile else set()

        def by_contacts(d: str, rd: RelatedDomain) -> bool:
            """Place a domain whose registrant names no organisation by its registration
            contacts: an e-mail address at the entity's (or one accepted organisation's)
            domain, or the entity's business phone or head-office address."""
            if not self.contact_profile or not rd.contacts:
                return False
            sig = contacts.signals(rd.contacts, self.contact_profile, own_refs)
            strong = [t for s, t in sig if s == "strong"]
            if strong:
                to_entity(d, rd, strong[0])
                return True
            hits = sorted(e for e in contacts.email_domains(rd.contacts, self.entity_names) if e in by_domain)
            rel = unique([by_domain[e] for e in hits])
            if rel is not None:
                to_rel(d, rd, rel, f"registration contact e-mail address at {hits[0]} (RDAP), a domain of "
                                   "this organisation")
                return True
            medium = [t for s, t in sig if s == "medium"]
            if medium:
                to_entity(d, rd, "; ".join(medium))
                return True
            return False

        for d, rd in sorted(self.related.domains.items()):
            if d in self.entity.domains:
                to_entity(d, rd, "the analysed entity's own domain")
                continue
            op = rd.operator(self.entity_names)
            # The domain is the group's (that is established); when it is named after exactly one
            # subsidiary, it is that subsidiary's, whoever in the group registered it or hosts it.
            named_sub = (None if d in by_domain
                         else self._named_sub(d, [r for r in accepted if fits(r, d)], group_ids))
            if op:
                name, basis = op
                said = f"{basis} names {name}"
                key = names.canonical(name)
                exact_rel = next((r for r in accepted if fits(r, d, name)
                                  and key in {names.canonical(n) for n in r.org.all_names()}), None)
                central = key in entity_canon or self._is_entity(name)
                sub_rel = (self._central_registration_sub(d, by_domain, [r for r in accepted if fits(r, d)],
                                                          group_ids) if central else None)
                if sub_rel is not None:
                    # a group registers its subsidiaries' domains centrally: a domain found for
                    # a subsidiary, or named after exactly one subsidiary, is that subsidiary's
                    to_rel(d, rd, sub_rel, f"{said} (central registration); "
                                           + ("domain of this subsidiary" if by_domain.get(d) is sub_rel
                                              else "domain name matches the subsidiary's name"))
                elif key in entity_canon:
                    to_entity(d, rd, f"{basis} names the entity ({name})")
                elif exact_rel:
                    if named_sub is not None and named_sub is not exact_rel and exact_rel.relation == SUBSIDIARY:
                        to_rel(d, rd, named_sub, f"{said}, another company of the group; domain name matches "
                                                 "the subsidiary's name")
                    else:
                        to_rel(d, rd, exact_rel, said)
                elif self._predecessor(name):
                    to_entity(d, rd, f"{said}, a predecessor or former name ({self._predecessor(name)})")
                elif self._is_entity(name):
                    to_entity(d, rd, f"{basis} names the entity ({name})")
                elif d in by_domain:
                    to_rel(d, rd, by_domain[d], said)
                elif (core_rel := unique([r for r in accepted
                                          if fits(r, d) and names.any_names_match([name], r.org.all_names())])):
                    to_rel(d, rd, core_rel, said)
                elif (renamed_rel := renamed(name, d)):
                    to_rel(d, rd, renamed_rel, f"{said} (same name, different legal form: presumably a change of "
                                               "legal form)")
                elif not names.looks_like_organisation(name):
                    if named_sub is not None:
                        to_rel(d, rd, named_sub, "domain name matches the subsidiary's name")
                        continue
                    if by_contacts(d, rd):
                        continue
                    out.append(Attribution(d, UNDETERMINED, None,
                                           f"{basis} '{name}' does not identify an organisation", rd))
                else:
                    out.append(Attribution(d, UNCONFIRMED_ORG, name,
                                           f"{said}, which is not confirmed as part of the entity's group "
                                           "(see unconfirmed subsidiaries)", rd))
                continue
            if d in by_domain:
                to_rel(d, rd, by_domain[d], "domain of this organisation")
                continue
            final = rd.final_domain
            if named_sub is not None:
                to_rel(d, rd, named_sub, "domain name matches the subsidiary's name"
                       + (f"; website redirects to {final}" if final and final != d else ""))
                continue
            if final and final != d and final in self.entity.domains:
                to_entity(d, rd, f"website redirects to the entity's domain {final}")
                continue
            if final and final != d and final in by_domain:
                to_rel(d, rd, by_domain[final], f"website redirects to {final}")
                continue
            if by_contacts(d, rd):
                continue
            label = _label(d)

            def label_matches(org_names: list[str]) -> bool:
                return len(label) >= 2 and any(label in (names.core(n).replace(" ", ""),
                                                         names.brand_core(n).replace(" ", "")) for n in org_names)

            if label_matches(self.entity_names):
                to_entity(d, rd, "domain name matches the entity's name")
                continue
            subs = [r for r in accepted if r.relation == SUBSIDIARY and id(r) not in group_ids
                    and label_matches(r.org.all_names())]
            local_subs = [r for r in subs if fits(r, d)]
            if subs and not local_subs:
                to_entity(d, rd, "domain name matches a group company of another jurisdiction ("
                          + ", ".join(dict.fromkeys(r.org.name for r in subs[:3]))
                          + "), but its registry admits only registrants established in "
                          f"{jurisdictions.local_presence_country(d)}; treated as a group domain")
                continue
            subs = local_subs
            if len({id(r) for r in subs}) == 1:
                to_rel(d, rd, subs[0], "domain name matches the subsidiary's name")
            elif subs:
                to_entity(d, rd, "domain name matches several group companies ("
                          + ", ".join(dict.fromkeys(r.org.name for r in subs[:4])) + "); treated as a group domain")
            else:
                out.append(Attribution(d, UNDETERMINED, None,
                                       "no operating organisation could be identified (registrant hidden or "
                                       "absent, no organisation certificate, no redirect to a known domain)", rd))
        return out

    def _central_registration_sub(self, d: str, by_domain: dict, accepted: list[Relationship],
                                  group_ids: set[int]) -> Relationship | None:
        """The subsidiary a domain registered to the entity belongs to: the subsidiary it was
        found for, or the only subsidiary whose name the domain name is (and not the entity's)."""
        r = by_domain.get(d)
        if r is not None and r.relation == SUBSIDIARY and id(r) not in group_ids:
            return r
        return self._named_sub(d, accepted, group_ids)

    def _named_sub(self, d: str, accepted: list[Relationship], group_ids: set[int]) -> Relationship | None:
        """The only subsidiary whose name the domain name is, unless it is the entity's name too."""
        label = _label(d)
        if len(label) < 4:
            return None

        def named(org_names: list[str]) -> bool:
            return any(label in (names.core(n).replace(" ", ""), names.brand_core(n).replace(" ", ""))
                       for n in org_names)

        if named(self.entity_names):
            return None
        subs = {id(r): r for r in accepted
                if r.relation == SUBSIDIARY and id(r) not in group_ids and named(r.org.all_names())}
        return next(iter(subs.values())) if len(subs) == 1 else None

    @staticmethod
    def _attach(rel: Relationship, domain: str, note: str) -> None:
        if any(f.domain == domain for f in rel.domains):
            return
        rel.domains.append(DomainFinding(domain=domain, method="related domain", note=note))
        rel.domain_status = "found"
        rel.domain_notice = None

    def entity_domains(self, attributions: list[Attribution] | None = None) -> list[str]:
        """Related domains operated by the entity itself (by name), for use as
        verification reference points."""
        out = []
        for d, rd in self.related.domains.items():
            op = rd.operator(self.entity_names)
            if d not in self.entity.domains and op and (self._is_entity(op[0]) or self._predecessor(op[0])):
                out.append(d)
        return out

    @staticmethod
    def brand_domains(attributions: list[Attribution]) -> list[BrandDomain]:
        out = []
        for a in attributions:
            if a.attributed_to != ENTITY or a.basis == "the analysed entity's own domain":
                continue
            signals = [f"supplied as a group domain ({'; '.join(a.related.sources)})", a.basis]
            by_name_only = a.basis == "domain name matches the entity's name"
            out.append(BrandDomain(domain=a.domain, brands=[a.organisation] if a.organisation else [],
                                   origins=[BrandOrigin("related-domain", "; ".join(a.related.sources))],
                                   signals=signals, confidence="medium" if by_name_only else "high"))
        return out
