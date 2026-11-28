from structurefinder.models import OrgRef
from structurefinder.resolve import Candidate, Resolver, merge_candidates, same_entity


def cand(name, sources, anchors=(), **kw):
    return Candidate(OrgRef(name=name, **kw), set(sources), set(anchors))


def select(cands, name, domain):
    resolver = Resolver.__new__(Resolver)  # _select needs no services
    notes = []
    chosen, status, how = resolver._select(cands, name, domain, notes)
    return chosen, status, how, notes


def test_same_entity_rules():
    assert same_entity(OrgRef("A", lei="X"), OrgRef("B", lei="X"))
    assert not same_entity(OrgRef("Acme Inc.", lei="X"), OrgRef("Acme Inc.", lei="Y"))
    # identical legal names in the same register
    assert same_entity(OrgRef("Meta Platforms, Inc.", jurisdiction="US-DE"),
                       OrgRef("META PLATFORMS INC", jurisdiction="US-DE"))
    # ...but not when only the country is known (US has state registers)
    assert not same_entity(OrgRef("Acme Inc.", jurisdiction="US"), OrgRef("Acme Inc.", jurisdiction="US"))


def test_merge_candidates_by_identifier():
    merged = merge_candidates([cand("Meta Platforms", {"wikidata"}, lei="L1", wikidata="Q1"),
                               cand("META PLATFORMS, INC.", {"gleif"}, lei="L1")])
    assert len(merged) == 1 and merged[0].sources == {"wikidata", "gleif"}


def test_domain_with_strong_anchor_resolves():
    c = cand("Acme", {"wikidata"}, {"domain:wikidata-website"})
    chosen, status, _, _ = select([c], None, "acme.com")
    assert status == "resolved" and chosen == [c]


def test_domain_weak_anchor_alone_needs_name_or_jsonld():
    weak = cand("Acme Inc.", {"gleif"}, {"domain:website-legal-name:copyright"})
    assert select([weak], None, "acme.com")[1] == "unresolved"
    weak_jsonld = cand("Acme Inc.", {"gleif"}, {"domain:website-legal-name:jsonld-legalName"})
    assert select([weak_jsonld], None, "acme.com")[1] == "resolved"
    named = cand("Acme Inc.", {"gleif"}, {"domain:website-legal-name:copyright", "name:exact"})
    assert select([named], "Acme Inc.", "acme.com")[1] == "resolved"


def test_two_domain_candidates_tie_break_on_domain_label():
    a = cand("Instagram", {"wikidata"}, {"domain:wikidata-website"}, wikidata="Q1")
    b = cand("Some Football Club", {"wikidata"}, {"domain:wikidata-website"}, wikidata="Q2")
    chosen, status, how, _ = select([a, b], None, "instagram.com")
    assert status == "resolved" and chosen == [a] and how == "domain:name-matches-domain-label"
    c = cand("Other Club", {"wikidata"}, {"domain:wikidata-website"}, wikidata="Q3")
    assert select([b, c], None, "instagram.com")[1] == "ambiguous"


def test_name_only_requires_corroboration():
    single = cand("Acme Inc.", {"gleif"}, {"name:core"}, lei="L1")
    assert select([single], "Acme", None)[1] == "ambiguous"
    corroborated = cand("Acme Inc.", {"gleif", "wikidata"}, {"name:exact"}, lei="L1", wikidata="Q1")
    assert select([corroborated], "Acme Inc.", None)[1] == "resolved"


def test_name_only_exact_unique_gleif_match():
    exact = cand("Acme Widgets, Inc.", {"gleif"}, {"name:exact"}, lei="L1")
    other = cand("ACME WIDGETS LLC", {"gleif"}, {"name:core"}, lei="L2")
    chosen, status, how, _ = select([exact, other], "Acme Widgets, Inc.", None)
    assert status == "resolved" and how == "name:exact-unique-in-gleif"
    # without a legal form in the input the same data is ambiguous
    assert select([exact, other], "Acme Widgets", None)[1] == "ambiguous"


def test_absorb_unique_exact_named_record_into_domain_winner():
    resolver = Resolver.__new__(Resolver)
    winner = cand("Siemens", {"wikidata"}, {"domain:wikidata-website", "name:core"}, wikidata="Q1", jurisdiction="DE")
    ag = cand("Siemens Aktiengesellschaft", {"gleif"}, {"name:exact"}, lei="L-AG", jurisdiction="DE")
    plc = cand("Siemens plc", {"gleif"}, {"name:core"}, lei="L-PLC", jurisdiction="GB")
    notes = []
    out = resolver._absorb_consistent(winner, [winner, ag, plc], "Siemens Aktiengesellschaft", notes)
    assert out.org.lei == "L-AG"
    # without a legal form in the supplied name nothing is absorbed
    winner2 = cand("Siemens", {"wikidata"}, {"domain:wikidata-website"}, wikidata="Q1", jurisdiction="DE")
    ag2 = cand("Siemens Aktiengesellschaft", {"gleif"}, {"name:exact"}, lei="L-AG", jurisdiction="DE")
    assert resolver._absorb_consistent(winner2, [winner2, ag2], "Siemens", []).org.lei is None


def test_domain_with_name_prefers_exact_legal_name():
    inc = cand("Broadcom Inc.", {"gleif", "sec"}, {"domain:wikidata-website", "name:exact"}, lei="L1")
    corp = cand("Broadcom", {"wikidata"}, {"domain:wikidata-website", "name:core"}, wikidata="Q2")
    chosen, status, _, _ = select([inc, corp], "Broadcom Inc.", "broadcom.com")
    assert status == "resolved" and chosen == [inc]
