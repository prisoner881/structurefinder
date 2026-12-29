from structurefinder.models import OrgRef
from structurefinder.resolve import Candidate, Resolver, merge_candidates, same_entity


def cand(name, sources, anchors=(), **kw):
    return Candidate(OrgRef(name=name, **kw), set(sources), set(anchors))


class FakeLinks:
    """Ownership links between candidates, as GLEIF / Wikidata / SEC would report them."""
    def __init__(self, gleif=None, wikidata=None, ex21=None):
        self._gleif = gleif or {}        # child LEI -> parent LEI
        self._wd = wikidata or {}        # child QID -> [parent QIDs]
        self._ex21 = ex21 or {}          # CIK -> (accession, [entry names])
        outer = self

        class G:
            def record(self, lei):
                return None

            def parent(self, lei, level):
                p = outer._gleif.get(lei)
                return ({"id": p} if p else None), None, None

        class W:
            def _related(self, qid, direction):
                return [(q, "P749") for q in outer._wd.get(qid, [])]

            def _majority_owned(self, qid, direction):
                return []

        class S:
            def states_website(self, cik, domain):
                return False

            def subsidiary_list(self, cik):
                from structurefinder.sources.exhibit21 import Ex21Entry
                from structurefinder.sources.sec import SubsidiaryList
                if cik not in outer._ex21:
                    return None
                acc, entries = outer._ex21[cik]
                return SubsidiaryList(cik=cik, filer_name=f"filer {cik}", form="10-K", accession=acc,
                                      filing_date="2026-01-01", report_date=None, exhibit_type="EX-21", url="u",
                                      entries=[Ex21Entry(n) for n in entries])
        self.gleif, self.wikidata, self.sec = G(), W(), S()


def select(cands, name, domain, links=None):
    resolver = Resolver.__new__(Resolver)
    resolver.svc = links or FakeLinks()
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


D = {"domain:wikidata-website"}


def test_top_of_group_by_links():
    # Broadcom: Broadcom Inc. -> Broadcom Corporation (Wikidata, Exhibit 21) -> national companies (Wikidata)
    inc = cand("Broadcom Inc.", {"gleif", "sec", "wikidata"}, D, lei="L-INC", cik="1730168", wikidata="Q790060")
    corp = cand("Broadcom", {"gleif", "wikidata"}, D, lei="L-CORP", wikidata="Q555925",
                other_names=["Broadcom Corporation"])
    ca = cand("Broadcom (Canada)", {"wikidata"}, D, wikidata="Q50379826")
    links = FakeLinks(wikidata={"Q555925": ["Q790060"], "Q50379826": ["Q555925"]},
                      ex21={"1730168": ("acc-1", ["Broadcom Corporation"])})
    chosen, status, how, notes = select([corp, inc, ca], None, "broadcom.com", links)
    assert status == "resolved" and chosen == [inc] and how == "domain:top-of-group"
    assert "top of the group" in notes[-1]


def test_combined_exhibit_21_is_not_a_link():
    # American Airlines Group and American Airlines, Inc. file one combined report listing each other
    aag = cand("American Airlines Group", {"sec", "wikidata"}, D, cik="6201", wikidata="Q4742937",
               other_names=["American Airlines Group Inc."])
    aa = cand("American Airlines", {"sec", "wikidata"}, D, cik="4515", wikidata="Q32396",
              other_names=["American Airlines, Inc."])
    shared = ("acc-c", ["American Airlines Group Inc.", "American Airlines, Inc."])
    assert select([aag, aa], None, "aa.com", FakeLinks(ex21={"6201": shared, "4515": shared}))[1] == "ambiguous"
    chosen, status, _how, _ = select([aag, aa], None, "aa.com",
                                     FakeLinks(wikidata={"Q32396": ["Q4742937"]}, ex21={"6201": shared, "4515": shared}))
    assert status == "resolved" and chosen == [aag]


def test_top_of_group_by_extended_name_without_identifiers():
    ala = cand("American Lung Association", {"wikidata"}, D, wikidata="Q1")
    mid = cand("American Lung Association of the Midland States", {"wikidata"}, D, wikidata="Q2")
    chosen, status, _how, _ = select([ala, mid], None, "lung.org")
    assert status == "resolved" and chosen == [ala]
    # a longer-named company with its own identifiers is not assumed to be below
    acme = cand("Acme", {"wikidata"}, D, wikidata="Q3")
    widgets = cand("Acme Widgets Inc.", {"sec", "wikidata"}, D, cik="99", wikidata="Q4")
    assert select([acme, widgets], None, "acmeworld.com")[1] == "ambiguous"
    # unrelated organisations stay ambiguous
    other = cand("Some Football Club", {"wikidata"}, D, wikidata="Q5")
    assert select([ala, other], None, "lung.org")[1] == "ambiguous"


def test_parent_of_group_companies_listing_its_website():
    # national subsidiaries list the parent's website; the parent itself is tied to the
    # domain only by domainfinder's GLEIF match and the site's copyright line
    parent = cand("ACME CORPORATION", {"gleif", "sec", "wikidata"},
                  {"domain:domainfinder-gleif", "domain:website-legal-name:copyright"},
                  lei="L-P", cik="77", wikidata="QP")
    de = cand("Acme Deutschland Holding GmbH", {"wikidata"}, D, wikidata="QD")
    india = cand("Acme (India)", {"wikidata"}, D, wikidata="QI")
    italy = cand("AC Italia Holding", {"wikidata"}, D, wikidata="QT")
    links = FakeLinks(ex21={"77": ("acc-p", ["Acme Deutschland Holding GmbH"])})
    chosen, status, how, notes = select([de, india, italy, parent], None, "ac.example", links)
    assert status == "resolved" and chosen == [parent] and how == "domain:parent-of-website-listers"
    assert "chose their parent" in notes[-1]
    # nothing recorded below the parent: names alone do not decide
    assert select([india, italy, parent], None, "ac.example", FakeLinks())[1] == "ambiguous"
    # a lister with its own identifiers that is not recorded below stays a conflict
    other = cand("Acme Industries Inc.", {"sec", "wikidata"}, D, cik="88", wikidata="QO")
    assert select([de, other, parent], None, "ac.example", links)[1] == "ambiguous"
    # an unrelated lister (not named after the parent or the domain) stays a conflict
    club = cand("Some Football Club", {"wikidata"}, D, wikidata="QF")
    assert select([de, club, parent], None, "ac.example", links)[1] == "ambiguous"
    # without its own evidence for the domain the parent is not considered
    bare = cand("ACME CORPORATION", {"gleif", "sec", "wikidata"}, {"domain:website-legal-name:copyright"},
                lei="L-P", cik="77", wikidata="QP")
    assert select([de, india, bare], None, "ac.example", links)[1] == "ambiguous"


def test_top_of_group_cycle_stays_ambiguous():
    a = cand("Alpha Holdings Inc.", {"wikidata"}, D, wikidata="QA")
    b = cand("Alpha Inc.", {"wikidata"}, D, wikidata="QB")
    links = FakeLinks(wikidata={"QA": ["QB"], "QB": ["QA"]})
    assert select([a, b], None, "alphaworld.com", links)[1] == "ambiguous"


def test_website_name_and_copyright_agree():
    w = {"domain:website-legal-name:copyright", "domain:website-legal-name:jsonld-name"}
    fishin = cand("THE FISHIN' COMPANY", {"gleif"}, w, lei="L1", jurisdiction="US-DE")
    chosen, status, _how, _ = select([fishin], None, "fishinco.com")
    assert status == "resolved" and chosen == [fishin]
    # a copyright line alone still never resolves (subsidiaries carry the parent's copyright)
    only_copyright = cand("THE FISHIN' COMPANY", {"gleif"}, {"domain:website-legal-name:copyright"}, lei="L1")
    assert select([only_copyright], None, "fishinco.com")[1] == "unresolved"
    # two registry records with that name stay ambiguous
    other = cand("THE FISHIN' COMPANY", {"sec"}, w, cik="1")
    assert select([fishin, other], None, "fishinco.com")[1] == "ambiguous"


def test_copyright_and_domain_registration_agree():
    # the copyright line and the domain's own registration/certificate both name the company
    w = {"domain:website-legal-name:copyright", "domain:registration-org"}
    acme = cand("ACME LEARNING, INC.", {"sec", "gleif"}, w, cik="1", lei="L1")
    chosen, status, _how, _ = select([acme], None, "acmelearning.example")
    assert status == "resolved" and chosen == [acme]
    # the domain label may extend the name ("acmelearningonline")
    assert select([acme], None, "acmelearningonline.example")[1] == "resolved"
    # two registry records with that exact name stay ambiguous
    namesake = cand("Acme Learning, Inc.", {"gleif"}, w, lei="L2", jurisdiction="US-NM")
    assert select([acme, namesake], None, "acmelearning.example")[1] == "ambiguous"
    # a brand's or subsidiary's domain registered to the parent and carrying its copyright
    # does not resolve to the parent
    assert select([acme], None, "brightquiz.example")[1] == "unresolved"


def test_registration_org_anchor_only_corroborates_the_copyright_line():
    from structurefinder.resolve import Resolver
    stated = cand("Acme Learning, Inc.", {"sec"}, {"domain:website-legal-name:copyright"}, cik="1")
    unstated = cand("Acme Learning, Inc.", {"gleif"}, set(), lei="L9")
    other = cand("Example Tutoring LLC", {"sec"}, {"domain:website-legal-name:copyright"}, cik="2")
    Resolver._mark_registration_org([stated, unstated, other], ["Acme Learning, Inc", "Privacy Service"])
    assert "domain:registration-org" in stated.anchors
    assert not unstated.anchors and "domain:registration-org" not in other.anchors
    # names without a legal form (privacy services, brands) never anchor
    plain = cand("Acme Learning", {"sec"}, {"domain:website-legal-name:copyright"}, cik="3")
    Resolver._mark_registration_org([plain], ["Acme Learning"])
    assert "domain:registration-org" not in plain.anchors


def test_same_named_label_candidates_are_merged():
    brand = cand("Instagram", {"wikidata"}, D, wikidata="Q209330")
    legal = cand("Instagram, Inc.", {"wikidata", "gleif"}, D, wikidata="Q2", lei="L-IG")
    club = cand("JKL Dolphins Kampala", {"wikidata"}, D, wikidata="Q3")
    chosen, status, how, _ = select([brand, club, legal], None, "instagram.com")
    assert status == "resolved" and how == "domain:name-matches-domain-label"
    assert chosen[0].org.lei == "L-IG" and chosen[0].org.wikidata in ("Q2", "Q209330")
    # different identifiers of the same kind: not merged, stays ambiguous
    other = cand("Instagram LLC", {"gleif"}, D, lei="L-OTHER")
    assert select([legal, other, club], None, "instagram.com")[1] == "ambiguous"


def test_parent_and_subsidiary_with_same_name_are_not_merged():
    group = cand("Maersk", {"wikidata"}, D, wikidata="Q18224")
    sub = cand("Maersk A/S", {"wikidata", "gleif"}, D, wikidata="Q2", lei="L-SUB")
    links = FakeLinks(wikidata={"Q2": ["Q18224"]})
    chosen, status, how, _ = select([group, sub], None, "maersk.com", links)
    assert status == "resolved" and chosen == [group] and how == "domain:top-of-group"


def test_ampersand_name_matches_domain_label():
    att = cand("AT&T", {"wikidata", "sec"}, D, wikidata="Q35476", cik="732717")
    bell = cand("Illinois Bell", {"wikidata"}, D, wikidata="Q5999344")
    chosen, status, how, _ = select([bell, att], None, "att.com")
    assert status == "resolved" and chosen == [att] and how == "domain:name-matches-domain-label"


def test_top_of_group_with_same_named_records_lacking_parent_links():
    # Cargill: most national companies report Cargill, Incorporated as their GLEIF
    # parent; a few (Cargill SLU) report none but carry the group's name
    top = cand("Cargill", {"gleif", "wikidata"}, D, lei="L-US", wikidata="Q1", other_names=["Cargill, Incorporated"])
    de = cand("Cargill", {"gleif", "wikidata"}, D, lei="L-DE", wikidata="Q2")
    nl = cand("Cargill", {"gleif", "wikidata"}, D, lei="L-NL", wikidata="Q3")
    es = cand("Cargill SLU", {"gleif", "wikidata"}, D, lei="L-ES", wikidata="Q4")
    links = FakeLinks(gleif={"L-DE": "L-US", "L-NL": "L-US"})
    chosen, status, how, notes = select([es, de, top, nl], None, "cargill.com", links)
    assert status == "resolved" and chosen == [top] and how == "domain:top-of-group"
    assert "no parent recorded" in notes[-1]
    # without any recorded link the name alone is not enough
    assert select([es, top], None, "cargill.com", FakeLinks())[1] == "ambiguous"
    # nor when the name-only records outnumber the linked ones
    fr = cand("Cargill France SAS", {"gleif"}, D, lei="L-FR")
    links = FakeLinks(gleif={"L-DE": "L-US"})
    assert select([es, de, top, fr], None, "cargill.com", links)[1] == "ambiguous"
    # a record with another name still blocks
    other = cand("Globex Corporation", {"gleif"}, D, lei="L-X")
    links = FakeLinks(gleif={"L-DE": "L-US", "L-NL": "L-US"})
    assert select([de, top, nl, other], None, "cargill.com", links)[1] == "ambiguous"


def _absorb(winner, others, registered, links=None):
    from structurefinder import names
    resolver = Resolver.__new__(Resolver)
    resolver.svc = links or FakeLinks()
    resolver._registered = {names.canonical(n) for n in registered}
    notes = []
    return resolver._absorb_consistent(winner, [winner] + others, None, notes), notes


def test_group_item_gets_the_registered_legal_company():
    # the domain is listed by a Wikidata item for the group (no registry identifier);
    # domainfinder's GLEIF match and the domain's registration name the legal company
    def parties():
        group = cand("Acme Group", {"wikidata"}, D, wikidata="QG")
        legal = cand("Deutsche Acme Aktiengesellschaft", {"gleif"}, {"domain:domainfinder-gleif"},
                     lei="L-ACME", jurisdiction="DE")
        return group, legal
    group, legal = parties()
    won, notes = _absorb(group, [legal], ["Deutsche Acme Aktiengesellschaft"])
    assert won.org.lei == "L-ACME" and "registered to it" in notes[-1]
    # the registration names someone else: not folded in
    group, legal = parties()
    assert _absorb(group, [legal], ["Example Holdings Ltd"])[0].org.lei is None
    # the winner has its own registry identifier: not folded in
    group, legal = parties()
    group.org.cik = "123"
    assert _absorb(group, [legal], ["Deutsche Acme Aktiengesellschaft"])[0].org.lei is None
    # the winner's name is not part of the legal company's name
    other = cand("Example Group", {"wikidata"}, D, wikidata="QE")
    _group, legal = parties()
    assert _absorb(other, [legal], ["Deutsche Acme Aktiengesellschaft"])[0].org.lei is None
    # the winner is itself a legal company ("Acme SpA"), not a group item
    spa = cand("Acme SpA", {"wikidata"}, D, wikidata="QS")
    _group, legal = parties()
    assert _absorb(spa, [legal], ["Deutsche Acme Aktiengesellschaft"])[0].org.lei is None


class ParentNamed(FakeLinks):
    def __init__(self, parent_name):
        super().__init__()
        rec = {"id": "L-TOP", "attributes": {"entity": {"legalName": {"name": parent_name}}}}

        class G:
            def record(self, lei):
                return None

            def parent(self, lei, level):
                return rec, None, None
        self.gleif = G()


def test_registered_operating_company_of_a_named_group_is_not_the_group():
    # the domain is registered to an operating company whose GLEIF parent also carries the
    # name: that parent is the group's top, so the group item does not take the company in
    group = cand("Acme", {"wikidata"}, D, wikidata="QG")
    pharma = cand("Acme Pharma GmbH & Co. KG", {"gleif"}, {"domain:domainfinder-gleif"}, lei="L-OP")
    won, _ = _absorb(group, [pharma], ["Acme Pharma GmbH & Co. KG"], ParentNamed("Acme Sohn AG & Co. KG"))
    assert won.org.lei is None
    # ...also when the parent carries only the distinctive first word of a two-word name
    group = cand("Acme Rivertown", {"wikidata"}, D, wikidata="QG")
    pharma = cand("Acme Rivertown Pharma GmbH & Co. KG", {"gleif"}, {"domain:domainfinder-gleif"}, lei="L-OP")
    won, _ = _absorb(group, [pharma], ["Acme Rivertown Pharma GmbH & Co. KG"], ParentNamed("C.H. Acme Sohn AG"))
    assert won.org.lei is None
    # a parent with another name (a family holding) does not stop it
    group = cand("Acme", {"wikidata"}, D, wikidata="QG")
    holding = cand("Acme Holding A/S", {"gleif"}, {"domain:domainfinder-gleif"}, lei="L-H")
    won, _ = _absorb(group, [holding], ["Acme Holding A/S"], ParentNamed("Example Family Invest A/S"))
    assert won.org.lei == "L-H"


class SaysWebsite(FakeLinks):
    """SEC source whose filers' annual reports state these websites (CIK -> domains)."""
    def __init__(self, sites):
        super().__init__()
        self.asked = []
        self.sec.states_website = lambda cik, domain: self.asked.append(cik) or domain in sites.get(cik, ())


def test_exact_listed_name_needs_the_annual_report_to_name_the_domain():
    acme = cand("Acme Widgets, Inc.", {"sec"}, {"name:exact"}, cik="0000000001")
    chosen, status, how, _ = select([acme], "Acme Widgets, Inc.", "acme.com", SaysWebsite({"0000000001": ["acme.com"]}))
    assert status == "resolved" and chosen == [acme] and how == "domain:sec-annual-report-website"
    # an unrelated company of the same legal name: its domain is not in the listed company's report
    assert select([acme], "Acme Widgets, Inc.", "acme-widgets.example", SaysWebsite({"0000000001": ["acme.com"]}))[1] == "ambiguous"
    # without a domain there is nothing to confirm the name with
    links = SaysWebsite({"0000000001": ["acme.com"]})
    assert select([acme], "Acme Widgets, Inc.", None, links)[1] == "ambiguous" and not links.asked


def test_exact_listed_name_two_filers_or_no_legal_form():
    a = cand("Acme Inc.", {"sec"}, {"name:exact"}, cik="0000000001")
    b = cand("Acme Inc.", {"sec"}, {"name:exact"}, cik="0000000002")
    links = SaysWebsite({"0000000001": ["acme.com"], "0000000002": ["acme.com"]})
    assert select([a, b], "Acme Inc.", "acme.com", links)[1] == "ambiguous"
    core = cand("Acme Inc.", {"sec"}, {"name:core"}, cik="0000000001")
    assert select([core], "Acme", "acme.com", links)[1] == "ambiguous" and not links.asked


def test_annual_report_decides_between_namesakes_in_different_registers():
    listed = cand("Acme Corporation", {"sec"}, {"name:exact"}, cik="0000000001", jurisdiction="US-WI")
    private = cand("ACME CORPORATION", {"gleif"}, {"name:exact"}, lei="L1", jurisdiction="US-MN")
    links = SaysWebsite({"0000000001": ["acme.com"]})
    assert select([listed, private], "Acme Corporation", "acme.com", links)[0] == [listed]
    assert select([listed, private], "Acme Corporation", "acme-mn.example", links)[1] == "ambiguous"


def test_stated_websites():
    from structurefinder.sources.sec import stated_websites as sites
    assert sites("<p>Our website address is <b>www.example.com</b>.</p>") == ["example.com"]
    assert sites("The Company\u2019s Internet address is http://www.example.com/investors.") == ["example.com"]
    assert sites("We maintain a website at www.example.co.uk, where") == ["example.co.uk"]
    assert sites("Acme's corporate website (ir.example.com)", "ACME CORP") == ["example.com"]
    # other organisations' sites, e-mail addresses, and the XBRL namespace are no statement
    assert sites("filings are on the SEC's website at www.sec.gov") == []
    assert sites("on our website or on the SEC's site at www.sec.gov") == []
    assert sites("Nasdaq's website at www.example.org", "ACME CORP") == []
    assert sites("write to ir@example.com") == []
    assert sites('<html xmlns:acme="http://www.example.net/20251231">') == []


def test_renamed_company_and_the_new_one_with_its_old_name():
    tied = {"domain:website-legal-name:jsonld-name", "name:exact"}
    old = cand("Globe Holdings Co.", {"gleif"}, tied)
    new = cand("Acme Entertainment Corp.", {"sec"}, tied, cik="0000000002")
    chosen, status, how, _ = select([old, new], "Acme Entertainment Corp.", "acme-live.com", SaysWebsite({"0000000002": ["acme-live.com"]}))
    assert status == "resolved" and chosen == [new] and how == "domain:sec-annual-report-website"
    # nobody's report, or both reports, give the domain: still undecided
    assert select([old, new], "Acme Entertainment Corp.", "acme-live.com", SaysWebsite({}))[1] == "ambiguous"
    old2 = cand("Globe Holdings Co.", {"sec"}, tied, cik="0000000001")
    both = SaysWebsite({"0000000001": ["acme-live.com"], "0000000002": ["acme-live.com"]})
    assert select([old2, new], "Acme Entertainment Corp.", "acme-live.com", both)[1] == "ambiguous"


def test_states_website_uses_the_newest_full_annual_report():
    from datetime import date, timedelta
    from types import SimpleNamespace
    from structurefinder.sources.sec import Sec
    day = lambda n: (date.today() - timedelta(days=n)).isoformat()
    src = Sec.__new__(Sec)
    src._reports = {}
    recent = {"form": ["8-K", "10-K/A", "10-K", "10-K"], "accessionNumber": ["1-1", "2-2", "3-3", "4-4"],
              "primaryDocument": ["a.htm", "b.htm", "c.htm", "d.htm"], "filingDate": [day(1), day(5), day(30), day(400)]}
    src.submissions = lambda cik: {"name": "ACME CORP", "filings": {"recent": recent}}
    got = []
    src._get = lambda url, params=None: got.append(url) or SimpleNamespace(text="Our website is www.example.com.")
    assert src.states_website("1", "www.example.com") and got == ["https://www.sec.gov/Archives/edgar/data/1/33/c.htm"]
    assert not src.states_website("1", "example.org")
    recent["filingDate"] = [day(1), day(5), day(4000), day(4400)]
    src._reports.clear()
    assert not src.states_website("1", "example.com")          # too old to rely on


def test_listed_company_behind_a_domain_is_chosen_by_its_annual_report():
    from types import SimpleNamespace
    from structurefinder.sources.sec import Sec
    r = Resolver.__new__(Resolver)
    sec = Sec.__new__(Sec)
    sec._tickers = None
    rows = [{"cik_str": 1, "title": "GLOBE HOLDINGS CO."}, {"cik_str": 2, "title": "ACME ENTERTAINMENT CORP."},
            {"cik_str": 3, "title": "OTHER INC."}]
    sites = {1: "globe.example", 2: "acme-live.com"}
    asked = []
    sec.tickers = lambda: rows
    sec.states_website = lambda cik, domain: asked.append(int(cik)) or sites.get(int(cik)) == domain
    r.svc = SimpleNamespace(sec=sec)
    r._from_sec = lambda cik, anchor=None: cand(f"filer {cik}", {"sec"}, set(), cik=str(cik).zfill(10))
    site = SimpleNamespace(site_names=["Acme Entertainment"], legal_names=[])
    renamed = cand("Globe Holdings Co.", {"gleif"}, {"domain:wikidata-website"})
    got = r._listed_by_report([renamed], site, "acme-live.com")
    assert got.org.cik == "0000000002" and sorted(asked) == [1, 2]       # only namesakes' reports are read
    # nobody states the domain, or two registrants do: no answer
    assert r._listed_by_report([renamed], site, "acme.example") is None
    sites[1] = "acme-live.com"
    assert r._listed_by_report([renamed], site, "acme-live.com") is None
