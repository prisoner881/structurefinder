"""Cluster claims by counterparty and apply the acceptance rules.

Acceptance rules (the heart of the conservative design):

* a counterparty is accepted with **high** confidence if at least one tier-A
  source supports the relationship;
* it is accepted with **medium** confidence if at least two *independent*
  source families (e.g. Wikidata and the company website) support it at tier B
  or better;
* anything else is rejected (and only shown with ``--show-unconfirmed``).

Tier-C evidence never counts.
"""

from __future__ import annotations

from . import jurisdictions, names
from .models import (DIRECT, INDIRECT, PARENT, TIER_A, TIER_B, ULTIMATE, UNSPECIFIED, Claim,
                     OrgRef, Relationship)

SOURCE_NAME_PRIORITY = {"sec": 0, "companies_house": 1, "gleif": 2, "wikidata": 3, "website": 4}


def same_counterparty(a: OrgRef, b: OrgRef) -> bool:
    if a.conflicts_with(b):
        return False
    if a.id_pairs() & b.id_pairs():
        return True
    if not jurisdictions.compatible(a.jurisdiction, b.jurisdiction):
        return False
    return names.any_names_match(a.all_names(), b.all_names())


def cluster_claims(claims: list[Claim]) -> list[tuple[OrgRef, list[Claim]]]:
    # Seed clusters with the strongest, best-identified claims first.
    ordered = sorted(claims, key=lambda c: (c.evidence.tier, -len(c.org.identifiers())))
    clusters: list[tuple[OrgRef, list[Claim]]] = []
    for claim in ordered:
        for org, members in clusters:
            if same_counterparty(org, claim.org):
                org.absorb(claim.org)
                members.append(claim)
                break
        else:
            clusters.append((OrgRef(**{**claim.org.__dict__, "other_names": list(claim.org.other_names),
                                       "websites": list(claim.org.websites),
                                       "website_sources": dict(claim.org.website_sources)}), [claim]))
    return clusters


def _levels(relation: str, claims: list[Claim]) -> list[str]:
    levels = {c.level for c in claims if c.evidence.tier in (TIER_A, TIER_B)}
    if relation == PARENT:
        out = [lv for lv in (DIRECT, ULTIMATE) if lv in levels]
    else:
        out = [DIRECT] if DIRECT in levels else [INDIRECT] if INDIRECT in levels else []
    return out or [UNSPECIFIED]


def _display_name(org: OrgRef, claims: list[Claim]) -> str:
    by_source = sorted(claims, key=lambda c: SOURCE_NAME_PRIORITY.get(c.evidence.source, 9))
    return names.display_name(*[c.org.name for c in by_source], org.name)


def decide(relation: str, org: OrgRef, claims: list[Claim]) -> Relationship:
    evidence = [c.evidence for c in claims]
    tier_a = {e.source for e in evidence if e.tier == TIER_A}
    tier_ab = {e.source for e in evidence if e.tier in (TIER_A, TIER_B)}
    org.name = _display_name(org, claims)
    if tier_a:
        accepted, confidence, reason = True, "high", ""
    elif len(tier_ab) >= 2:
        accepted, confidence, reason = True, "medium", ""
    else:
        accepted, confidence = False, None
        reason = ("supported only by a single tier-B source (" + ", ".join(sorted(tier_ab)) + ")"
                  if tier_ab else "no tier-A or tier-B support")
    evidence.sort(key=lambda e: (e.tier, e.source))
    return Relationship(relation=relation, org=org, levels=_levels(relation, claims),
                        confidence=confidence, evidence=evidence, accepted=accepted, reason=reason)


def aggregate(claims: list[Claim], relation: str) -> list[Relationship]:
    rels = [decide(relation, org, members)
            for org, members in cluster_claims([c for c in claims if c.relation == relation])]
    rels.sort(key=lambda r: (not r.accepted, r.confidence != "high", r.org.name.lower()))
    return rels


def parent_status(parents: list[Relationship], parent_info: dict) -> dict:
    accepted = [p for p in parents if p.accepted]
    if accepted:
        return {"status": "has_parent"}
    for level in ("direct", "ultimate"):
        exc = parent_info.get(f"gleif_{level}_reporting_exception")
        if exc and exc.get("no_parent"):
            return {"status": "no_parent_reported",
                    "detail": f"GLEIF {level}-parent reporting exception: {exc.get('reason')}"}
    for level in ("direct", "ultimate"):
        exc = parent_info.get(f"gleif_{level}_reporting_exception")
        if exc:
            return {"status": "parent_not_disclosed",
                    "detail": f"GLEIF {level}-parent reporting exception: {exc.get('reason')}"}
    return {"status": "none_found",
            "detail": "No parent was found with sufficient evidence. This is not proof that none exists."}
