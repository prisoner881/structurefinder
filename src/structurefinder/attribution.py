"""Attribute user-supplied related domains to legal entities (see :mod:`related`)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from . import names
from .models import (DIRECT, INDIRECT, PARENT, SUBSIDIARY, TIER_A, TIER_B, UNSPECIFIED, BrandDomain,
                     BrandOrigin, Claim, DomainFinding, Entity, Evidence, OrgRef, Relationship)
from .related import RelatedDomain, RelatedInput
from .services import Services
from .sources import gleif as gleif_mod

log = logging.getLogger(__name__)

ENTITY = "entity"
SUBSIDIARY_T = "subsidiary"
PARENT_T = "parent"
UNCONFIRMED_ORG = "unconfirmed-organisation"
UNDETERMINED = "undetermined"


@dataclass
class Attribution:
    domain: str
    attributed_to: str            # entity | subsidiary | parent | unconfirmed-organisation | undetermined
    organisation: str | None
    basis: str
    related: RelatedDomain

    def to_dict(self) -> dict:
        d = {"domain": self.domain, "attributed_to": self.attributed_to, "organisation": self.organisation,
             "basis": self.basis, "sources": self.related.sources}
        if self.related.score is not None:
            d["domainfinder_score"] = self.related.score
        return d


def _label(domain: str) -> str:
    return domain.split(".")[0].replace("-", "")


class RelatedAnalyzer:
    def __init__(self, svc: Services, entity: Entity, related: RelatedInput):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.related = related
        self.entity_names = entity.org.all_names()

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
        """Domains from plain lists carry no registrant: look it up (capped)."""
        limit = self.ctx.config.max_related_lookups
        todo = [rd for rd in self.related.domains.values()
                if not rd.registrant_org and not rd.cert_org and not any(s.startswith("domainfinder") for s in rd.sources)]
        for rd in todo[:limit]:
            rd.registrant_org = self.svc.rdap.registrant(rd.domain)
        if len(todo) > limit:
            self.ctx.warn(f"Registrant lookups for related domains were limited to {limit} of {len(todo)} "
                          "(see --max-related-lookups).")

    # -- claims -----------------------------------------------------------------------
    def _is_entity(self, name: str) -> bool:
        return names.any_names_match([name], self.entity_names)

    def claims(self, existing: list[Claim]) -> list[Claim]:
        """Tier-B "domain_ownership" claims for organisations operating group
        domains, plus tier-A GLEIF claims where an organisation's GLEIF parent
        chain leads to the entity."""
        parent_names = [n for c in existing if c.relation == PARENT for n in c.org.all_names()]
        tier_a_names = [n for c in existing if c.evidence.tier == TIER_A and c.relation == SUBSIDIARY
                        for n in c.org.all_names()]
        out: list[Claim] = []
        to_check: dict[str, str] = {}
        for rd in self.related.domains.values():
            op = rd.operator(self.entity_names)
            if not op:
                continue
            name, basis = op
            if self._is_entity(name) or names.any_names_match([name], parent_names):
                continue
            url = f"https://{rd.domain}"
            org = OrgRef(name=name, websites=[url], website_sources={url: "related domain"})
            what = "is registered to" if basis == "registrant" else "carries a TLS certificate issued to"
            out.append(Claim(SUBSIDIARY, UNSPECIFIED, org, Evidence(
                source="domain_ownership", method=f"related-domain:{basis}", tier=TIER_B,
                statement=(f"{rd.domain}, supplied as a domain of the group ({'; '.join(rd.sources)}), "
                           f"{what} {name}."))))
            if not names.any_names_match([name], tier_a_names) and names.has_legal_suffix(name):
                to_check.setdefault(names.canonical(name), name)
        out += self._gleif_upward(list(to_check.values()))
        return out

    def _gleif_upward(self, org_names: list[str]) -> list[Claim]:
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
        for name in org_names[:limit]:
            key = names.canonical(name)
            recs = [r for r in self.svc.gleif.search_by_name(name, quick=True)
                    if any(names.canonical(n) == key for n in gleif_mod.orgref_from_record(r).all_names())]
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
                    url=f"https://search.gleif.org/#/record/{org.lei}")))
                break
        return out

    # -- attribution --------------------------------------------------------------------
    def attribute(self, parents: list[Relationship], subsidiaries: list[Relationship]) -> list[Attribution]:
        """Decide which legal entity operates each related domain.  May attach a
        domain to an accepted subsidiary by name (ownership is already verified)."""
        accepted = [r for r in parents + subsidiaries if r.accepted]
        by_domain = {f.domain: r for r in accepted for f in r.domains}
        out: list[Attribution] = []
        for d, rd in sorted(self.related.domains.items()):
            op = rd.operator(self.entity_names)
            if d in self.entity.domains:
                out.append(Attribution(d, ENTITY, self.entity.org.name, "the analysed entity's own domain", rd))
                continue
            if op and self._is_entity(op[0]):
                out.append(Attribution(d, ENTITY, self.entity.org.name, f"{op[1]} names the entity ({op[0]})", rd))
                continue
            if d in by_domain:
                r = by_domain[d]
                out.append(Attribution(d, PARENT_T if r.relation == PARENT else SUBSIDIARY_T, r.org.name,
                                       f"{op[1]} names {op[0]}" if op else "domain of this organisation", rd))
                continue
            if op:
                match = next((r for r in accepted if names.any_names_match([op[0]], r.org.all_names())), None)
                if match:
                    self._attach(match, d, f"related domain; {op[1]} names {op[0]}")
                    out.append(Attribution(d, PARENT_T if match.relation == PARENT else SUBSIDIARY_T,
                                           match.org.name, f"{op[1]} names {op[0]}", rd))
                else:
                    out.append(Attribution(d, UNCONFIRMED_ORG, op[0],
                                           f"{op[1]} names {op[0]}, which is not confirmed as part of the entity's "
                                           "group (see unconfirmed subsidiaries)", rd))
                continue
            label = _label(d)
            match = next((r for r in accepted if r.relation == SUBSIDIARY and len(label) >= 4
                          and any(names.core(n).replace(" ", "") == label for n in r.org.all_names())), None)
            if match:
                self._attach(match, d, "related domain; domain name matches the organisation's name")
                out.append(Attribution(d, SUBSIDIARY_T, match.org.name, "domain name matches the subsidiary's name", rd))
            elif any(names.core(n).replace(" ", "") == label for n in self.entity_names):
                out.append(Attribution(d, ENTITY, self.entity.org.name, "domain name matches the entity's name", rd))
            else:
                out.append(Attribution(d, UNDETERMINED, None,
                                       "no operating organisation could be identified (registrant hidden or "
                                       "absent, no organisation certificate)", rd))
        return out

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
            if d not in self.entity.domains and op and self._is_entity(op[0]):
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
