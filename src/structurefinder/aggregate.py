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

from . import jurisdictions, matching, names
from .models import (DIRECT, INDIRECT, PARENT, SUBSIDIARY, TIER_A, TIER_B, ULTIMATE, UNSPECIFIED, Claim,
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


def _pick_cluster(claim_org: OrgRef, matches: list[tuple[OrgRef, list[Claim]]]):
    """The one cluster a claim belongs to when several would accept it, or None.

    A claim that names "Acme Mobility GmbH" matches every "Acme Mobility ..." in the
    group by core name; joining the first of them would attach the claim (and its
    domains) to an arbitrary company.  Ties are broken by a shared identifier, then
    the exact jurisdiction, then the exact name including the legal form; if none of
    these singles out one cluster the claim is kept apart."""
    if len(matches) <= 1:
        return matches[0] if matches else None
    tests = (
        lambda org: bool(org.id_pairs() & claim_org.id_pairs()),
        lambda org: bool(claim_org.jurisdiction) and org.jurisdiction == claim_org.jurisdiction,
        lambda org: bool({names.canonical(n) for n in org.all_names() if n}
                         & {names.canonical(n) for n in claim_org.all_names() if n}),
    )
    for test in tests:
        hits = [m for m in matches if test(m[0])]
        if len(hits) == 1:
            return hits[0]
        if hits:
            matches = hits
    return None


def cluster_claims(claims: list[Claim]) -> list[tuple[OrgRef, list[Claim]]]:
    # Seed clusters with the strongest, best-identified claims first.
    ordered = sorted(claims, key=lambda c: (c.evidence.tier, -len(c.org.identifiers())))
    clusters: list[tuple[OrgRef, list[Claim]]] = []
    for claim in ordered:
        target = _pick_cluster(claim.org, [m for m in clusters if same_counterparty(m[0], claim.org)])
        if target is not None:
            target[0].absorb(claim.org)
            target[1].append(claim)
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


# subsidiaries listed for further research: accepted on a tier-A source AND supported by at
# least this many independent source families (tier A or B)
RESEARCH_MIN_FAMILIES = 2


def source_families(rel: Relationship) -> list[str]:
    """The independent source families (tier A or B) that support a relationship."""
    return sorted({e.source for e in rel.evidence if e.tier in (TIER_A, TIER_B)})


def needs_domain_research(rel: Relationship) -> bool:
    """An accepted subsidiary whose ownership is beyond doubt but for which no domain was
    found: high confidence (a tier-A source) and at least two independent source families
    (e.g. GLEIF and SEC Exhibit 21).  It belongs to the entity; its domain needs research."""
    return (rel.accepted and rel.relation == SUBSIDIARY and not rel.domains
            and rel.confidence == "high" and len(source_families(rel)) >= RESEARCH_MIN_FAMILIES)


def decide(relation: str, org: OrgRef, claims: list[Claim]) -> Relationship:
    evidence = [c.evidence for c in claims]
    tier_a = {e.source for e in evidence if e.tier == TIER_A}
    tier_ab = {e.source for e in evidence if e.tier in (TIER_A, TIER_B)}
    org.name = _display_name(org, claims)
    current_gleif = any(e.source == "gleif" and e.details.get("current_self_reported") for e in evidence)
    if tier_a:
        accepted, confidence, reason = True, "high", ""
    elif len(tier_ab) >= 2:
        accepted, confidence, reason = True, "medium", ""
    elif current_gleif:
        # a current self-reported GLEIF relationship (active, published, updated
        # within 18 months) is accepted on its own at medium confidence
        accepted, confidence, reason = True, "medium", ""
    else:
        accepted, confidence = False, None
        reason = ("supported only by a single tier-B source (" + ", ".join(sorted(tier_ab)) + ")"
                  if tier_ab else "no tier-A or tier-B support")
    evidence.sort(key=lambda e: (e.tier, e.source))
    return Relationship(relation=relation, org=org, levels=_levels(relation, claims),
                        confidence=confidence, evidence=evidence, accepted=accepted, reason=reason)


def _may_fuzzy_merge(x, y) -> bool:
    """Guards against merging records the sources themselves keep apart."""
    (org_a, members_a, _), (org_b, members_b, _) = x, y
    # an authoritative list (an Exhibit 21, GLEIF) names distinct entities separately
    a_sources = {c.evidence.source for c in members_a if c.evidence.tier == TIER_A}
    b_sources = {c.evidence.source for c in members_b if c.evidence.tier == TIER_A}
    if a_sources & b_sources:
        return False
    # identical core names with different legal forms are different entities
    # ("Aerohive Networks, Inc." and "Aerohive Networks, LLC")
    for na in org_a.all_names():
        for nb in org_b.all_names():
            ca, sa = names.split_suffix(na)
            cb, sb = names.split_suffix(nb)
            if ca == cb and sa and sb and sa != sb:
                return False
    return True


def merge_fuzzy(clusters: list[tuple[OrgRef, list[Claim]]], permid=None) -> list[tuple[OrgRef, list[Claim], list[str]]]:
    """Second pass: merge clusters whose names are similar (>= FUZZY_THRESHOLD)
    *and* independently corroborated (same register, shared website, same PermID)."""
    out = [(org, members, []) for org, members in clusters]
    i = 0
    while i < len(out):
        j = i + 1
        while j < len(out):
            a, b = out[i][0], out[j][0]
            score = matching.best_similarity(a.all_names(), b.all_names())
            reason = None
            if score >= matching.FUZZY_THRESHOLD and _may_fuzzy_merge(out[i], out[j]):
                reason = matching.corroboration(a, b, permid)
            if reason:
                note = f"'{b.name}' matched to '{a.name}' (name similarity {score:.0f}; {reason})"
                a.absorb(b)
                out[i][1].extend(out[j][1])
                out[i][2].extend(out[j][2] + [note])
                del out[j]
            else:
                j += 1
        i += 1
    return out


def aggregate(claims: list[Claim], relation: str, permid=None) -> list[Relationship]:
    clusters = merge_fuzzy(cluster_claims([c for c in claims if c.relation == relation]), permid)
    rels = []
    for org, members, notes in clusters:
        r = decide(relation, org, members)
        r.match_notes = notes
        rels.append(r)
    accepted = [r for r in rels if r.accepted]
    for r in rels:
        if r.accepted:
            continue
        best = max(((matching.best_similarity(r.org.all_names(), a.org.all_names()), a) for a in accepted),
                   key=lambda t: t[0], default=(0.0, None))
        if best[1] is not None and best[0] >= matching.POSSIBLE_THRESHOLD:
            r.possible_match = (f"{best[1].org.name} (name similarity {best[0]:.0f}; not corroborated by an "
                                "identifier, the same register or a shared website)")
    rels.sort(key=lambda r: (not r.accepted, r.confidence != "high", r.org.name.lower()))
    return rels


def drop_contradictions(parents: list[Relationship], subsidiaries: list[Relationship]) -> int:
    """An organisation accepted as the entity's parent cannot also be its subsidiary.

    This happens with combined annual reports: United Airlines, Inc. files one 10-K
    with its holding company, whose Exhibit 21 starts with "United Airlines Holdings,
    Inc." itself.  Such subsidiary claims are rejected."""
    accepted_parents = [p for p in parents if p.accepted]
    n = 0
    for s in subsidiaries:
        if s.accepted and any(same_counterparty(s.org, p.org) for p in accepted_parents):
            s.accepted, s.confidence = False, None
            s.reason = ("also an accepted parent of the entity (e.g. the holding company heading a combined "
                        "annual report's subsidiary list), so not reported as a subsidiary")
            n += 1
    return n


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
