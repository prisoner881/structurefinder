import json

from structurefinder.aggregate import aggregate
from structurefinder.attribution import RelatedAnalyzer
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import (PARENT, SUBSIDIARY, TIER_A, TIER_B, UNSPECIFIED, Claim, DomainFinding, Entity,
                                    Evidence, OrgRef, Relationship)
from structurefinder.related import (RelatedDomain, RelatedInput, is_operator_name, load_domainfinder, load_inputs,
                                     parse_domain_list)


def df_item(domain, score=95, registrant="", cert="", final=""):
    return {"domain": domain, "domain_ascii": domain, "score": score, "classification": "owned",
            "fingerprint": {"rdap": {"registrant_org": registrant}, "cert": {"subject_org": cert},
                            "web": {"final_url": final}}}


DF = {
    "tool": "domainfinder 1.7.0", "seed": "truist.com", "seed_ascii": "truist.com",
    "root_check": {"status": "ok"}, "parent_warning": None,
    "gleif": {"entity": {"lei": "549300DRQQI75D2JP341", "legal_name": "Truist Financial Corporation"}},
    "owned": [df_item("suntrust.com", registrant="SunTrust Bank"),
              df_item("truistsecurities.com", registrant="Truist Securities, Inc."),
              df_item("bbt.com", registrant="Truist Financial Corporation"),
              df_item("mystery.com", registrant="Domains By Proxy, LLC", cert="Cloudflare, Inc."),
              df_item("sterling.com", registrant="Sterling Capital Management LLC"),
              df_item("https://www.Truist.com/", registrant="Truist Financial Corporation")],
    "needs_review": [df_item("lookalike.com", score=45)],
}


def write_df(tmp_path, data=DF, name="df.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data))
    return str(p)


def test_load_domainfinder_uses_owned_only(tmp_path):
    ri = RelatedInput()
    run = load_domainfinder(write_df(tmp_path), ri)
    assert run.seed == "truist.com" and run.owned == 6 and run.ignored_review == 1 and run.ignored_low_score == 0
    assert "lookalike.com" not in ri.domains
    assert ri.domains["suntrust.com"].registrant_org == "SunTrust Bank"
    assert "truist.com" in ri.domains  # URLs reduced to registrable domains
    assert run.seed_orgs == []
    fp = dict(DF, seed_fingerprint={"org_names": ["Truist Financial Corporation", ""]})
    assert load_domainfinder(write_df(tmp_path, fp, "fp.json"), RelatedInput()).seed_orgs == [
        "Truist Financial Corporation"]


def test_load_inputs_merges_files_and_lists(tmp_path):
    lst = tmp_path / "list.txt"
    lst.write_text("# from hypermass\nsuntrust.com, extra-domain.com\nhttps://www.another.co.uk/x\n10.0.0.1\n")
    ri = load_inputs([write_df(tmp_path)], [str(lst)], ["inline-one.com,inline-two.com"])
    assert {"extra-domain.com", "another.co.uk", "inline-one.com", "inline-two.com"} <= set(ri.domains)
    assert len(ri.domains["suntrust.com"].sources) == 2   # merged
    assert ri.skipped_entries == ["10.0.0.1"]


def test_parse_domain_list_handles_csv_and_comments():
    found, skipped = parse_domain_list('"a-one.com","b-two.com" # trailing\nheader\n')
    assert found == ["a-one.com", "b-two.com"] and skipped == ["header"]


def test_operator_names():
    assert not is_operator_name("Domains By Proxy, LLC")
    assert not is_operator_name("MarkMonitor Inc.")
    assert not is_operator_name("Microsoft Corporation")
    assert is_operator_name("Microsoft Corporation", ["Microsoft Corporation"])  # analysing Microsoft itself
    assert is_operator_name("SunTrust Bank")
    rd = RelatedDomain("mystery.com", registrant_org="Domains By Proxy, LLC", cert_org="Example Holdings, Inc.")
    assert rd.operator() == ("Example Holdings, Inc.", "certificate")


class _FakeGleif:
    def __init__(self, records=None, parents=None):
        self.records = records or {}
        self.parents = parents or {}

    def search_by_name(self, name, limit=30, quick=False):
        return [r for r in self.records.values() if r["attributes"]["entity"]["legalName"]["name"] == name]

    def parent(self, lei, level):
        p = self.parents.get((lei, level))
        if not p:
            return None, None, None
        rel = {"attributes": {"relationship": {"status": "ACTIVE", "periods": []},
                              "registration": {"status": "PUBLISHED", "corroborationLevel": "FULLY_CORROBORATED"}}}
        return {"id": p}, rel, None


class _FakeSvc:
    def __init__(self, gleif=None):
        self.ctx = Context(Config(cache_dir=None))
        self.gleif = gleif or _FakeGleif()
        self.rdap = None


def rec(lei, name):
    return {"id": lei, "attributes": {"lei": lei, "entity": {
        "legalName": {"name": name}, "otherNames": [], "transliteratedOtherNames": [], "jurisdiction": "US-DE",
        "status": "ACTIVE"}, "registration": {"status": "ISSUED"}}}


def make_entity():
    return Entity(org=OrgRef("Truist Financial Corporation", lei="549300DRQQI75D2JP341", jurisdiction="US-NC"),
                  domains=["truist.com"], anchors=[], sources=[])


def test_claims_tier_b_for_unknown_organisations_and_parent_guard(tmp_path):
    ri = load_inputs([write_df(tmp_path)], [], [])
    ri.add(RelatedDomain("parentco.com", registrant_org="Big Parent Holdings Inc."))
    svc = _FakeSvc(_FakeGleif(
        records={"L-SEC": rec("L-SEC", "Truist Securities, Inc.")},
        parents={("L-SEC", "direct"): "549300DRQQI75D2JP341"}))
    analyzer = RelatedAnalyzer(svc, make_entity(), ri)
    existing = [Claim(PARENT, UNSPECIFIED, OrgRef("Big Parent Holdings Inc."),
                      Evidence("wikidata", "x", TIER_B, "parent"))]
    claims = analyzer.claims(existing)
    by_name = {}
    for c in claims:
        by_name.setdefault(c.org.name, []).append(c)
    # the entity itself and the known parent never become subsidiary claims
    assert "Truist Financial Corporation" not in by_name and "Big Parent Holdings Inc." not in by_name
    # privacy proxy / CDN names are not operators
    assert not any("Proxy" in n or "Cloudflare" in n for n in by_name)
    assert all(c.evidence.tier == TIER_B and c.evidence.source == "domain_ownership"
               for c in by_name["SunTrust Bank"])
    # GLEIF upward check: Truist Securities' direct parent is the entity -> tier A
    sec = [c for c in claims if c.evidence.source == "gleif"]
    assert len(sec) == 1 and sec[0].evidence.tier == TIER_A and sec[0].org.lei == "L-SEC"


def test_single_domain_ownership_claim_is_not_enough_but_two_sources_are(tmp_path):
    ri = load_inputs([write_df(tmp_path)], [], [])
    analyzer = RelatedAnalyzer(_FakeSvc(), make_entity(), ri)
    claims = analyzer.claims([])
    wikidata = Claim(SUBSIDIARY, UNSPECIFIED, OrgRef("Sterling Capital Management LLC"),
                     Evidence("wikidata", "wikidata:P355", TIER_B, "has subsidiary"))
    rels = {r.org.name: r for r in aggregate(claims + [wikidata], SUBSIDIARY)}
    assert not rels["SunTrust Bank"].accepted                     # domain ownership alone
    assert rels["Sterling Capital Management LLC"].accepted      # + Wikidata -> medium
    assert rels["Sterling Capital Management LLC"].confidence == "medium"


def test_attribution(tmp_path):
    ri = load_inputs([write_df(tmp_path)], [], ["truistleasing.com"])
    analyzer = RelatedAnalyzer(_FakeSvc(), make_entity(), ri)
    ev = Evidence("sec", "sec:exhibit21", TIER_A, "x")
    securities = Relationship(SUBSIDIARY, OrgRef("Truist Securities, Inc."), ["unspecified"], "high", [ev], True)
    leasing = Relationship(SUBSIDIARY, OrgRef("Truist Leasing Corp."), ["unspecified"], "high", [ev], True,
                           domain_status="not_found")
    attrs = {a.domain: a for a in analyzer.attribute([], [securities, leasing])}
    assert attrs["truist.com"].attributed_to == "entity"
    assert attrs["bbt.com"].attributed_to == "entity"
    assert attrs["truistsecurities.com"].attributed_to == "subsidiary"
    assert attrs["suntrust.com"].attributed_to == "unconfirmed-organisation"
    assert attrs["mystery.com"].attributed_to == "undetermined"
    # domain name matches an accepted subsidiary -> attached to it
    assert attrs["truistleasing.com"].attributed_to == "subsidiary"
    assert leasing.domain_status == "found" and leasing.domains[0].domain == "truistleasing.com"
    brands = {b.domain: b for b in RelatedAnalyzer.brand_domains(list(attrs.values()))}
    assert set(brands) == {"bbt.com"} and brands["bbt.com"].confidence == "high"
    assert analyzer.entity_domains() == ["bbt.com"]


def test_attribution_uses_domain_found_by_domain_finder(tmp_path):
    ri = load_inputs([write_df(tmp_path)], [], [])
    analyzer = RelatedAnalyzer(_FakeSvc(), make_entity(), ri)
    ev = Evidence("domain_ownership", "x", TIER_B, "x")
    sterling = Relationship(SUBSIDIARY, OrgRef("Sterling Capital Management LLC"), ["unspecified"], "medium", [ev],
                            True, domains=[DomainFinding("sterling.com", "stated-website (related domain)")])
    attrs = {a.domain: a for a in analyzer.attribute([], [sterling])}
    assert attrs["sterling.com"].attributed_to == "subsidiary"
    assert attrs["sterling.com"].organisation == "Sterling Capital Management LLC"


def test_warnings_for_other_seed_and_parent(tmp_path):
    data = dict(DF, seed="other.com", seed_ascii="other.com", parent_warning="IT IS ITSELF A SUBSIDIARY OF X")
    ri = load_inputs([write_df(tmp_path, data)], [], [])
    w = RelatedAnalyzer(_FakeSvc(), make_entity(), ri).warnings()
    assert any("seed other.com" in x for x in w) and any("SUBSIDIARY OF X" in x for x in w)


def test_predecessors_never_become_subsidiary_claims(tmp_path):
    ri = load_inputs([write_df(tmp_path)], [], [])
    preds = [("SunTrust Bank", "FDIC: SunTrust Bank merged into Branch Banking and Trust Company on 2019-12-07")]
    analyzer = RelatedAnalyzer(_FakeSvc(), make_entity(), ri, preds)
    claims = analyzer.claims([])
    assert not any(c.org.name == "SunTrust Bank" for c in claims)
    attrs = {a.domain: a for a in analyzer.attribute([], [])}
    assert attrs["suntrust.com"].attributed_to == "entity"
    assert "predecessor" in attrs["suntrust.com"].basis and "2019-12-07" in attrs["suntrust.com"].basis
    assert "suntrust.com" in analyzer.entity_domains()


def test_one_claim_per_organisation(tmp_path):
    data = dict(DF, owned=[df_item(f"bank{i}.com", registrant="Example Bank Inc") for i in range(7)])
    ri = load_inputs([write_df(tmp_path, data)], [], [])
    claims = RelatedAnalyzer(_FakeSvc(), make_entity(), ri).claims([])
    assert len(claims) == 1
    c = claims[0]
    assert len(c.org.websites) == 7 and c.evidence.details["domains"][0] == "bank0.com"
    assert "7 domain(s)" in c.evidence.statement and "and 2 more" in c.evidence.statement


def test_domainfinder_min_score(tmp_path):
    data = dict(DF, owned=[df_item("high.com", score=95), df_item("edge.com", score=70),
                           df_item("attested-low.com", score=20), df_item("noscore.com", score=None)])
    ri = RelatedInput()
    run = load_domainfinder(write_df(tmp_path, data), ri)
    assert set(ri.domains) == {"high.com", "edge.com"}
    assert run.owned == 2 and run.ignored_low_score == 2
    ri2 = RelatedInput()
    load_domainfinder(write_df(tmp_path, data, "df2.json"), ri2, min_score=90)
    assert set(ri2.domains) == {"high.com"}


def test_broadcom_style_attribution():
    ent = Entity(org=OrgRef("Broadcom Inc.", lei="L-AVGO", other_names=["Broadcom"], jurisdiction="US-DE"),
                 domains=["broadcom.com"], anchors=[], sources=[])
    ri = RelatedInput()
    ri.add(RelatedDomain("ca-tools.com", registrant_org="CA, Inc."))
    ri.add(RelatedDomain("broadcom.net", registrant_org="Broadcom Corporation"))
    ri.add(RelatedDomain("symantec.com", final_domain="broadcom.com"))
    ri.add(RelatedDomain("personal.com", registrant_org="Jose Viera Zarate"))
    ri.add(RelatedDomain("ca.com"))
    analyzer = RelatedAnalyzer(_FakeSvc(), ent, ri)
    assert not any(c.org.name == "Jose Viera Zarate" for c in analyzer.claims([]))
    ev = Evidence("sec", "sec:exhibit21", TIER_A, "x")
    ca = Relationship(SUBSIDIARY, OrgRef("CA, Inc."), ["unspecified"], "high", [ev], True)
    corp = Relationship(SUBSIDIARY, OrgRef("Broadcom Corporation"), ["unspecified"], "high", [ev], True)
    attrs = {a.domain: a for a in analyzer.attribute([], [ca, corp])}
    assert attrs["ca-tools.com"].organisation == "CA, Inc."           # short name with legal form
    assert attrs["broadcom.net"].organisation == "Broadcom Corporation"  # exact subsidiary beats entity label
    assert attrs["symantec.com"].attributed_to == "entity" and "redirects" in attrs["symantec.com"].basis
    assert attrs["personal.com"].attributed_to == "undetermined"
    assert attrs["ca.com"].organisation == "CA, Inc."                 # two-letter domain name = subsidiary name


def test_unique_matches_legal_form_changes_and_brand_cores():
    ent = Entity(org=OrgRef("Automatic Data Processing, Inc.", lei="L-ADP"), domains=["adp.com"], anchors=[], sources=[])
    ri = RelatedInput()
    ri.add(RelatedDomain("adp.bio"))                                                # label 'adp' -> two subsidiaries
    ri.add(RelatedDomain("fiserv-tools.com", registrant_org="Fiserv Solutions Inc."))  # Inc. -> LLC
    ri.add(RelatedDomain("aerohive.com"))                                           # brand core of Aerohive Networks
    ev = Evidence("sec", "sec:exhibit21", TIER_A, "x")
    subs = [Relationship(SUBSIDIARY, OrgRef(n), ["unspecified"], "high", [ev], True)
            for n in ("ADP, Inc.", "ADP Private Limited", "Fiserv Solutions, LLC", "Aerohive Networks, Inc.")]
    analyzer = RelatedAnalyzer(_FakeSvc(), ent, ri)
    existing = [Claim(SUBSIDIARY, UNSPECIFIED, OrgRef("Fiserv Solutions, LLC"), ev)]
    assert not any(c.org.name == "Fiserv Solutions Inc." for c in analyzer.claims(existing))
    attrs = {a.domain: a for a in analyzer.attribute([], subs)}
    assert attrs["adp.bio"].attributed_to == "entity" and "several group companies" in attrs["adp.bio"].basis
    assert attrs["fiserv-tools.com"].organisation == "Fiserv Solutions, LLC"
    assert "legal form" in attrs["fiserv-tools.com"].basis
    assert attrs["aerohive.com"].organisation == "Aerohive Networks, Inc."


def test_trim_org_name():
    from structurefinder.related import trim_org_name
    assert trim_org_name("ADP Brasil LTDA - Sede ADP Labs") == "ADP Brasil LTDA"
    assert trim_org_name("Acme Widgets, Inc. (Legal Department)") == "Acme Widgets, Inc."
    assert trim_org_name("Smith - Jones Partners") == "Smith - Jones Partners"   # no legal name before the dash


def test_centrally_registered_domain_goes_to_its_subsidiary(tmp_path):
    # the group registers its subsidiaries' domains: registrant = the entity
    ri = RelatedInput()
    for d in ("truistlogistics.com", "truistpay.com", "truist-online.com", "bbt.com"):
        ri.add(RelatedDomain(d, registrant_org="Truist Financial Corporation"))
    analyzer = RelatedAnalyzer(_FakeSvc(), make_entity(), ri)
    ev = Evidence("sec", "sec:exhibit21", TIER_A, "x")
    logistics = Relationship(SUBSIDIARY, OrgRef("Truist Logistics, Inc."), ["unspecified"], "high", [ev], True,
                             domain_status="not_found")
    pay = Relationship(SUBSIDIARY, OrgRef("Paymentco LLC"), ["unspecified"], "high", [ev], True,
                       domains=[DomainFinding("truistpay.com", "guessed-and-verified")])
    attrs = {a.domain: a for a in analyzer.attribute([], [logistics, pay])}
    # named after exactly one subsidiary
    assert attrs["truistlogistics.com"].attributed_to == "subsidiary"
    assert logistics.domains[0].domain == "truistlogistics.com"
    # found for a subsidiary by domain discovery
    assert attrs["truistpay.com"].attributed_to == "subsidiary"
    assert attrs["truistpay.com"].organisation == "Paymentco LLC"
    # otherwise the registrant decides: the entity's own (brand) domain
    assert attrs["truist-online.com"].attributed_to == "entity"
    assert attrs["bbt.com"].attributed_to == "entity"


def test_domain_named_after_one_subsidiary_is_that_subsidiarys():
    # whoever in the group registered it, wherever it redirects, and with the registrant hidden
    ri = RelatedInput()
    ri.add(RelatedDomain("truistlogistics.com", registrant_org="Truist Brands Holding, Inc."))
    ri.add(RelatedDomain("truistbrandsholding.com", registrant_org="Truist Brands Holding, Inc."))
    ri.add(RelatedDomain("truist-shop.com", registrant_org="Truist Brands Holding, Inc."))
    ri.add(RelatedDomain("oakbuilders.com", final_domain="truist.com"))
    ri.add(RelatedDomain("riverinsurance.com", registrant_org="c/o whoisproxy.example"))
    ri.add(RelatedDomain("truisttitle.com", final_domain="truist.com"))
    ri.add(RelatedDomain("oak-news.com", final_domain="truist.com"))
    analyzer = RelatedAnalyzer(_FakeSvc(), make_entity(), ri)
    ev = Evidence("sec", "sec:exhibit21", TIER_A, "x")

    def sub(name):
        return Relationship(SUBSIDIARY, OrgRef(name), ["unspecified"], "high", [ev], True, domain_status="not_found")

    subs = [sub(n) for n in ("Truist Logistics, Inc.", "Truist Brands Holding, Inc.", "Oak Builders, LLC",
                             "River Insurance Corp.", "Truist Title, LLC", "Truist Title, Inc.")]
    attrs = {a.domain: a for a in analyzer.attribute([], subs)}
    assert attrs["truistlogistics.com"].organisation == "Truist Logistics, Inc."
    assert "Truist Brands Holding" in attrs["truistlogistics.com"].basis
    assert attrs["oakbuilders.com"].organisation == "Oak Builders, LLC"
    assert "redirects to truist.com" in attrs["oakbuilders.com"].basis
    assert attrs["riverinsurance.com"].organisation == "River Insurance Corp."
    assert all(s.domain_status == "found" for s in subs[:4])
    # the registrant's own domain and its other domains stay with the registrant
    assert attrs["truistbrandsholding.com"].organisation == "Truist Brands Holding, Inc."
    assert attrs["truist-shop.com"].organisation == "Truist Brands Holding, Inc."
    # named after two companies, or after none: as before
    assert attrs["truisttitle.com"].attributed_to == "entity"
    assert attrs["oak-news.com"].attributed_to == "entity"


def test_related_domains_do_not_block_subsidiary_domain_discovery():
    from structurefinder.domainfind import DomainFinder
    from structurefinder.verify import DomainVerifier

    class _Entra:
        def tenant_id(self, d):
            return None

    svc = type("Svc", (), {"ctx": Context(Config(cache_dir=None)), "entra": _Entra()})()
    v = DomainVerifier(svc, make_entity())
    v.add_group_domains(["truistlogistics.com"], own=False)   # from domainfinder
    v.add_group_domains(["truistgroup.com"])                   # the group top's domain
    assert "truistlogistics.com" in v.entity_domains and "truistlogistics.com" not in v.own_domains
    finder = DomainFinder(svc, make_entity(), v)
    finder.verify_guess = lambda cand, org: ["domain registered to Truist Financial Corporation (RDAP)"]
    import structurefinder.domainfind as df_mod
    orig = df_mod.guess_candidates
    try:
        df_mod.guess_candidates = lambda org: ["truistgroup.com", "truistlogistics.com"]
        r = Relationship(SUBSIDIARY, OrgRef("Truist Logistics, Inc."), ["unspecified"], "high", [], True)
        finder._guess_one(r)
    finally:
        df_mod.guess_candidates = orig
    assert [f.domain for f in r.domains] == ["truistlogistics.com"]


def test_brand_verification_settles_domains_attribution_could_not_place():
    from structurefinder.attribution import ENTITY, UNDETERMINED, Attribution
    from structurefinder.models import BrandDomain
    from structurefinder.pipeline import _confirm_undetermined
    hidden = Attribution("banner.example", UNDETERMINED, None, "no operating organisation could be identified",
                         RelatedDomain("banner.example", sources=["domainfinder df.json (score 100)"]))
    other = Attribution("other.example", "unconfirmed-organisation", "Someone Else Ltd", "registrant names it",
                        RelatedDomain("other.example"))
    brands = [BrandDomain(domain="banner.example", brands=["Banner"], origins=[], confidence="high",
                          signals=["same Microsoft Entra tenant as the analysed entity's domain"]),
              BrandDomain(domain="other.example", brands=["Other"], origins=[], confidence="high", signals=["x"])]
    done = _confirm_undetermined([hidden, other], brands, "Example Retail Inc.")
    assert done == {"banner.example"}
    assert hidden.attributed_to == ENTITY and hidden.organisation == "Example Retail Inc."
    assert "Entra tenant" in hidden.basis
    assert other.attributed_to == "unconfirmed-organisation"   # a named other operator is left alone
    assert any("supplied as a group domain" in s for s in brands[0].signals)


def test_local_presence_tlds_keep_foreign_namesakes_apart():
    ent = Entity(org=OrgRef("Acme Group, Inc.", lei="L-ACME", jurisdiction="US-DE"),
                 domains=["acme.example"], anchors=[], sources=[])
    ri = RelatedInput()
    ri.add(RelatedDomain("acme.ca", registrant_org="Acme Example Limited"))       # former name of the UK company
    ri.add(RelatedDomain("acme.com.br", registrant_org="Acme Seguros S.A."))       # Brazilian namesake
    ri.add(RelatedDomain("acme.co.uk", registrant_org="Acme Example Limited"))     # no presence rule
    ri.add(RelatedDomain("acmeexpress.ca", registrant_org="Acme Express Corporation"))  # trademark exception
    ri.add(RelatedDomain("acmelogistics.com.au"))                                  # name of a Dutch company
    ev = Evidence("sec", "sec:exhibit21", TIER_A, "x")
    uk = Relationship(SUBSIDIARY, OrgRef("Acme UK Limited", jurisdiction="GB", other_names=["Acme Example Limited"]),
                      ["unspecified"], "high", [ev], True)
    mx = Relationship(SUBSIDIARY, OrgRef("Acme Seguros SA de CV", jurisdiction="MX"),
                      ["unspecified"], "high", [ev], True)
    us = Relationship(SUBSIDIARY, OrgRef("Acme Express Corporation", jurisdiction="US-DE"),
                      ["unspecified"], "high", [ev], True)
    nl = Relationship(SUBSIDIARY, OrgRef("Acme Logistics B.V.", jurisdiction="NL"),
                      ["unspecified"], "high", [ev], True)
    analyzer = RelatedAnalyzer(_FakeSvc(), ent, ri)
    attrs = {a.domain: a for a in analyzer.attribute([], [uk, mx, us, nl])}
    assert attrs["acme.ca"].attributed_to == "unconfirmed-organisation"
    assert attrs["acme.com.br"].attributed_to == "unconfirmed-organisation"
    assert attrs["acme.co.uk"].organisation == "Acme UK Limited"
    assert attrs["acmeexpress.ca"].organisation == "Acme Express Corporation"
    assert attrs["acmelogistics.com.au"].attributed_to == "entity" and "AU" in attrs["acmelogistics.com.au"].basis
    # claims: the Canadian registrant becomes a Canadian organisation and does not join the UK company
    existing = [Claim(SUBSIDIARY, UNSPECIFIED, uk.org, ev), Claim(SUBSIDIARY, UNSPECIFIED, us.org, ev)]
    claims = {(c.org.name, c.org.jurisdiction) for c in analyzer.claims(existing)}
    assert ("Acme Example Limited", "CA") in claims           # not skipped as the UK company's former name
    assert not any(n == "Acme Express Corporation" for n, _ in claims)   # known subsidiary, attributed later
    gb = Claim(SUBSIDIARY, UNSPECIFIED, OrgRef("Acme Express Corporation", jurisdiction="US-DE"),
               Evidence("gleif", "gleif:x", TIER_B, "x"))
    claims = {(c.org.name, c.org.jurisdiction) for c in analyzer.claims([gb])}
    assert ("Acme Express Corporation", None) in claims       # exact name of a foreign group company


def test_local_presence_country():
    from structurefinder.jurisdictions import local_presence_country
    assert local_presence_country("acme.ca") == "CA" and local_presence_country("acme.com.au") == "AU"
    assert local_presence_country("acme.co.uk") is None and local_presence_country("acme.com") is None


def test_tenant_reference_points_do_not_depend_on_list_order():
    # a large related-domain list (alphabetical) with the subsidiaries' tenant near its end
    from structurefinder.verify import DomainVerifier

    class _Entra:
        def tenant_id(self, d):
            return {"zeta-facilities.example": "t-ops", "sub.example": "t-ops"}.get(d)

    svc = type("Svc", (), {"ctx": Context(Config(cache_dir=None)), "entra": _Entra()})()
    related = [f"acme-{i:02d}.example" for i in range(60)] + ["zeta-facilities.example"]
    assert Config().max_tenant_references >= len(related)
    v = DomainVerifier(svc, make_entity())
    v.add_group_domains(related, own=False, max_tenants=Config().max_tenant_references)
    assert v.tenant_signal("sub.example")
    capped = DomainVerifier(svc, make_entity())
    capped.add_group_domains(related, own=False, max_tenants=25)
    assert capped.tenant_signal("sub.example") is None
