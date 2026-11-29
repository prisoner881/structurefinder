from structurefinder.aggregate import aggregate, cluster_claims, parent_status
from structurefinder.models import (DIRECT, INDIRECT, PARENT, SUBSIDIARY, TIER_A, TIER_B, TIER_C,
                                    UNSPECIFIED, Claim, Evidence, OrgRef)


def claim(name, source, tier, relation=SUBSIDIARY, level=UNSPECIFIED, **ids):
    jur = ids.pop("jurisdiction", None)
    return Claim(relation, level, OrgRef(name=name, jurisdiction=jur, **ids),
                 Evidence(source=source, method=source, tier=tier, statement="test"))


def by_name(rels):
    return {r.org.name: r for r in rels}


def test_single_tier_a_is_accepted_high():
    r = by_name(aggregate([claim("Acme Widgets, Inc.", "sec", TIER_A)], SUBSIDIARY))
    assert r["Acme Widgets, Inc."].accepted and r["Acme Widgets, Inc."].confidence == "high"


def test_single_tier_b_is_rejected():
    r = aggregate([claim("Acme Widgets", "wikidata", TIER_B)], SUBSIDIARY)[0]
    assert not r.accepted and "single tier-B" in r.reason


def test_two_independent_tier_b_sources_are_accepted_medium():
    rels = aggregate([claim("Acme Widgets", "wikidata", TIER_B),
                      claim("Acme Widgets LLC", "website", TIER_B)], SUBSIDIARY)
    assert len(rels) == 1
    assert rels[0].accepted and rels[0].confidence == "medium"


def test_same_source_family_twice_does_not_count_as_two():
    rels = aggregate([claim("Acme Widgets", "website", TIER_B),
                      claim("Acme Widgets LLC", "website", TIER_B)], SUBSIDIARY)
    assert not rels[0].accepted


def test_tier_c_never_counts():
    rels = aggregate([claim("Acme Widgets", "wikidata", TIER_B),
                      claim("Acme Widgets LLC", "entra", TIER_C)], SUBSIDIARY)
    assert not rels[0].accepted


def test_conflicting_identifiers_are_not_merged():
    clusters = cluster_claims([claim("Acme Ltd", "gleif", TIER_A, lei="LEI1"),
                               claim("Acme Ltd", "gleif", TIER_A, lei="LEI2")])
    assert len(clusters) == 2


def test_different_jurisdictions_are_not_merged_by_name():
    clusters = cluster_claims([claim("Acme Ltd", "sec", TIER_A, jurisdiction="GB"),
                               claim("Acme Ltd", "wikidata", TIER_B, jurisdiction="IE")])
    assert len(clusters) == 2


def test_identifier_merge_and_levels():
    rels = aggregate([
        claim("ACME EUROPE B.V.", "gleif", TIER_A, level=INDIRECT, lei="L1", jurisdiction="NL"),
        claim("Acme Europe", "wikidata", TIER_B, lei="L1", wikidata="Q1"),
        claim("Acme Payments Inc.", "gleif", TIER_B, level=DIRECT, lei="L2"),
        claim("Acme Payments Inc.", "sec", TIER_A, jurisdiction="US-FL"),
    ], SUBSIDIARY)
    r = by_name(rels)
    assert r["Acme Europe"].levels == [INDIRECT] if "Acme Europe" in r else r["ACME EUROPE B.V."].levels == [INDIRECT]
    pay = r["Acme Payments Inc."]
    assert pay.levels == [DIRECT] and pay.accepted and pay.org.lei == "L2"


def test_parent_status():
    accepted = aggregate([claim("Parent Inc.", "gleif", TIER_A, relation=PARENT)], PARENT)
    assert parent_status(accepted, {})["status"] == "has_parent"
    assert parent_status([], {"gleif_direct_reporting_exception": {"reason": "NO_KNOWN_PERSON", "no_parent": True}})[
        "status"] == "no_parent_reported"
    assert parent_status([], {"gleif_direct_reporting_exception": {"reason": "NON_PUBLIC", "no_parent": False}})[
        "status"] == "parent_not_disclosed"
    assert parent_status([], {})["status"] == "none_found"


def test_current_self_reported_gleif_alone_is_medium():
    c = claim("Cerner Corporation", "gleif", TIER_B)
    c.evidence.details["current_self_reported"] = True
    r = aggregate([c], SUBSIDIARY)[0]
    assert r.accepted and r.confidence == "medium"
    stale = claim("Old Sub LLC", "gleif", TIER_B)
    assert not aggregate([stale], SUBSIDIARY)[0].accepted


def test_parent_is_never_also_a_subsidiary():
    from structurefinder.aggregate import drop_contradictions
    from structurefinder.models import Relationship
    ev = Evidence(source="sec", method="sec:exhibit21", tier="A", statement="s")
    parent = Relationship(relation="parent", org=OrgRef(name="United Airlines Holdings, Inc.", lei="L1"),
                          levels=["direct"], confidence="high", evidence=[ev], accepted=True)
    subs = [Relationship(relation="subsidiary", org=OrgRef(name="UNITED AIRLINES HOLDINGS, INC."), levels=["direct"],
                         confidence="high", evidence=[ev], accepted=True),
            Relationship(relation="subsidiary", org=OrgRef(name="Mileage Plus Holdings, LLC"), levels=["direct"],
                         confidence="high", evidence=[ev], accepted=True)]
    assert drop_contradictions([parent], subs) == 1
    assert [s.accepted for s in subs] == [False, True]
    assert "also an accepted parent" in subs[0].reason


def _lei_of(clusters, name):
    return [org.lei for org, members in clusters if any(m.org.name == name for m in members)]


def test_name_only_claim_joins_the_exact_legal_name_not_the_first_core_match():
    clusters = cluster_claims([
        claim("ACME MOBILITY", "gleif", TIER_A, lei="LBG", jurisdiction="BG"),
        claim("Acme Mobility GmbH", "gleif", TIER_A, lei="LDE", jurisdiction="DE"),
        claim("Acme Mobility, Inc.", "gleif", TIER_A, lei="LUS", jurisdiction="US-DE"),
        claim("Acme Mobility GmbH", "domain_ownership", TIER_B),
    ])
    assert len(clusters) == 3
    assert _lei_of(clusters, "Acme Mobility GmbH") == ["LDE"]


def test_name_only_claim_matching_several_clusters_is_kept_apart():
    clusters = cluster_claims([
        claim("ACME MOBILITY", "gleif", TIER_A, lei="LBG", jurisdiction="BG"),
        claim("Acme Mobility", "gleif", TIER_A, lei="LBE", jurisdiction="BE"),
        claim("Acme Mobility AG", "domain_ownership", TIER_B),
    ])
    assert len(clusters) == 3
    rel = [r for r in aggregate([
        claim("ACME MOBILITY", "gleif", TIER_A, lei="LBG", jurisdiction="BG"),
        claim("Acme Mobility", "gleif", TIER_A, lei="LBE", jurisdiction="BE"),
        claim("Acme Mobility AG", "domain_ownership", TIER_B),
    ], SUBSIDIARY) if r.org.name == "Acme Mobility AG"][0]
    assert not rel.accepted


def test_jurisdiction_breaks_a_tie_between_same_named_clusters():
    clusters = cluster_claims([
        claim("Acme Mobility Ltd", "gleif", TIER_A, lei="LGB", jurisdiction="GB"),
        claim("Acme Mobility Ltd", "gleif", TIER_A, lei="LHK", jurisdiction="HK"),
        claim("Acme Mobility Ltd", "sec", TIER_A, jurisdiction="HK"),
    ])
    assert len(clusters) == 2
    hk = [org for org, members in clusters if org.lei == "LHK"][0]
    assert len([m for org, members in clusters if org is hk for m in members]) == 2
