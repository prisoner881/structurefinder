"""Resolution rules added after the third evaluation loop (unseen companies)."""

from structurefinder.models import OrgRef
from structurefinder.resolve import Candidate, Resolver, records_consistent
from structurefinder.sources.sec import Sec
from structurefinder.sources.wikidata import Wikidata

E = "http://www.wikidata.org/entity/"
WD = {"domain:wikidata-website"}


def _gleif_record(lei, name, juris, live=True):
    return {"id": lei, "attributes": {"lei": lei, "entity": {
        "legalName": {"name": name}, "otherNames": [], "transliteratedOtherNames": [],
        "jurisdiction": juris, "status": "ACTIVE" if live else "INACTIVE"},
        "registration": {"status": "ISSUED" if live else "RETIRED"}}}


class _Gleif:
    def __init__(self, records=None, parents=None):
        self.records = records or {}
        self.parents = parents or {}

    def record(self, lei):
        return self.records.get(lei)

    def parent(self, lei, level):
        p = self.parents.get(lei)
        return (self.records.get(p) or {"id": p}, {}, None) if p else (None, None, None)

    def search_by_name(self, name, limit=30, quick=False):
        return []


class _Wd:
    def __init__(self, parents=None, tickers=None):
        self.parents = parents or {}
        self.tickers = tickers or {}

    def _related(self, qid, direction):
        return [(q, "P749") for q in self.parents.get(qid, [])]

    def _majority_owned(self, qid, direction):
        return []

    def us_tickers(self, qid):
        return self.tickers.get(qid, [])

    def organisation_aliases(self, qid):
        return []


def _sec(tickers, orgrefs):
    s = Sec.__new__(Sec)
    s.states_website = lambda cik, domain: False
    s.enabled = True
    s._tickers = tickers
    s.orgref = lambda cik: orgrefs.get(str(cik).zfill(10))
    s.subsidiary_list = lambda cik: None
    return s


def _resolver(gleif=None, wd=None, sec=None):
    r = Resolver.__new__(Resolver)
    r.svc = type("Svc", (), {})()
    r.svc.gleif = gleif or _Gleif()
    r.svc.wikidata = wd or _Wd()
    r.svc.sec = sec or _sec([], {})
    return r


# -- contradictory Wikidata statements -------------------------------------------
def test_mutual_wikidata_parent_links_are_ignored_on_request():
    # a duplicate item "ManpowerGroup" lists the company as its subsidiary, and the
    # company's item lists the duplicate as its parent *and* its subsidiary
    r = _resolver(wd=_Wd(parents={"Q2": ["Q1"], "Q1": ["Q2"]}))
    a = Candidate(OrgRef("ManpowerGroup Inc.", wikidata="Q1", lei="L1", cik="0000871763"), {"wikidata", "sec"}, set(WD))
    b = Candidate(OrgRef("ManpowerGroup", wikidata="Q2"), {"wikidata"}, set(WD))
    assert r._linked([a, b])  # by default (top-of-group) a cycle is kept, and blocks
    links = r._parent_links([a, b], drop_mutual_wikidata=True)
    assert not links[id(a)] and not links[id(b)]
    # a one-way statement is kept
    r = _resolver(wd=_Wd(parents={"Q2": ["Q1"]}))
    links = r._parent_links([a, b], drop_mutual_wikidata=True)
    assert links[id(b)] == {id(a): "Wikidata P749"}


def test_same_named_duplicate_item_is_merged_when_links_contradict():
    r = _resolver(wd=_Wd(parents={"Q2": ["Q1"], "Q1": ["Q2"]}))
    a = Candidate(OrgRef("ManpowerGroup Inc.", wikidata="Q1", lei="L1", cik="0000871763",
                         other_names=["ManpowerGroup"]), {"wikidata", "sec", "gleif"},
                  WD | {"domain:website-jsonld-sameas"})
    b = Candidate(OrgRef("ManpowerGroup", wikidata="Q2"), {"wikidata"}, set(WD))
    chosen, status, _ = r._select([a, b], None, "manpowergroup.com", [])
    assert status == "resolved" and chosen[0].org.lei == "L1"


# -- retired LEI records among the candidates ------------------------------------
def test_group_top_sets_aside_candidates_with_retired_lei():
    recs = {"LTOP": _gleif_record("LTOP", "ARCHER-DANIELS-MIDLAND COMPANY", "US-DE"),
            "LHAM": _gleif_record("LHAM", "ADM Hamburg AG", "DE"),
            "LEUR": _gleif_record("LEUR", "Archer Daniels Midland Europoort B.V.", "NL"),
            "LMNZ": _gleif_record("LMNZ", "ADM MAINZ GMBH", "DE", live=False)}
    gleif = _Gleif(recs, parents={"LHAM": "LTOP", "LEUR": "LTOP"})
    r = _resolver(gleif=gleif)
    top = Candidate(OrgRef("Archer Daniels Midland", lei="LTOP", cik="0000007084"), {"gleif", "sec"}, set(WD))
    ham = Candidate(OrgRef("ADM Hamburg AG", lei="LHAM"), {"gleif"}, set(WD))
    eur = Candidate(OrgRef("Archer Daniels Midland Europoort", lei="LEUR"), {"gleif"}, set(WD))
    mainz = Candidate(OrgRef("ADM Mainz", lei="LMNZ", wikidata="Q9"), {"wikidata"}, set(WD))
    notes = []
    assert r._group_top([top, ham, eur, mainz], notes) is top
    assert "retired" in notes[-1]
    # with the record live, ADM Mainz (no recorded parent, other name) still blocks
    recs["LMNZ"] = _gleif_record("LMNZ", "ADM MAINZ GMBH", "DE")
    assert r._group_top([top, ham, eur, mainz], []) is None
    # a retired record alone never makes the remaining candidate the top
    recs["LMNZ"] = _gleif_record("LMNZ", "ADM MAINZ GMBH", "DE", live=False)
    assert r._group_top([top, mainz], []) is None


# -- domain label with a corporate tail -------------------------------------------
def test_domain_label_without_corporate_tail():
    r = _resolver()
    exelon = Candidate(OrgRef("Exelon", cik="0001109357", wikidata="Q1"), {"sec", "wikidata"}, set(WD))
    gen = Candidate(OrgRef("Exelon Generation Company, LLC", lei="L2", wikidata="Q2"), {"gleif", "wikidata"}, set(WD))
    chosen, status, how = r._select([exelon, gen], None, "exeloncorp.com", [])
    assert status == "resolved" and chosen[0] is exelon and how == "domain:name-matches-domain-label"
    # a tail is only stripped when a real name remains ("costco" is not "cost" + "co")
    assert "cost" not in Resolver._label_variants("costco")
    assert Resolver._label_variants("exeloncorp") == {"exeloncorp", "exelon"}


# -- copyright holder named like the domain ---------------------------------------
def test_copyright_holder_named_like_domain_and_listed():
    r = _resolver()
    pulte = Candidate(OrgRef("PulteGroup, Inc.", cik="0000822416"), {"sec"}, {"domain:website-legal-name:copyright"})
    chosen, status, _ = r._select([pulte], None, "pultegroup.com", [])
    assert status == "resolved" and chosen[0] is pulte
    # not for a name that differs from the domain
    other = Candidate(OrgRef("PulteGroup, Inc.", cik="0000822416"), {"sec"}, {"domain:website-legal-name:copyright"})
    assert r._select([other], None, "homes.com", [])[1] == "unresolved"
    # not for a record found only in GLEIF (any registered namesake could match)
    gl = Candidate(OrgRef("PulteGroup, Inc.", lei="L1"), {"gleif"}, {"domain:website-legal-name:copyright"})
    assert r._select([gl], None, "pultegroup.com", [])[1] == "unresolved"


# -- SEC CIK by stock ticker -------------------------------------------------------
def test_link_sec_by_ticker():
    sec = _sec([{"cik_str": 1725964, "ticker": "NTR", "title": "Nutrien Ltd."},
                {"cik_str": 1109357, "ticker": "EXC", "title": "EXELON CORP"}],
               {"0001725964": OrgRef("Nutrien Ltd.", cik="0001725964"),
                "0001109357": OrgRef("EXELON CORP", cik="0001109357", jurisdiction="US-PA")})
    r = _resolver(wd=_Wd(tickers={"Q1": ["NTR"], "Q2": ["EXC"]}), sec=sec)
    c = Candidate(OrgRef("Nutrien", wikidata="Q1"), {"wikidata"}, set(WD))
    notes = []
    r._link_sec_by_ticker(c, notes)
    assert c.org.cik == "0001725964" and "sec" in c.sources and notes
    # the listed company's name must be the item's name (or extend it)
    c = Candidate(OrgRef("Exelon Generation", wikidata="Q2"), {"wikidata"}, set(WD))
    r._link_sec_by_ticker(c, [])
    assert c.org.cik is None
    # no tickers file: nothing happens
    r = _resolver(wd=_Wd(tickers={"Q1": ["NTR"]}), sec=_sec([], {}))
    c = Candidate(OrgRef("Nutrien", wikidata="Q1"), {"wikidata"}, set(WD))
    r._link_sec_by_ticker(c, [])
    assert c.org.cik is None


def test_ticker_replaces_stale_cik_and_inconsistent_lei():
    sec = _sec([{"cik_str": 1628369, "ticker": "CWK", "title": "Cushman & Wakefield Ltd."}],
               {"0001628369": OrgRef("Cushman & Wakefield Ltd.", cik="0001628369")})
    gleif = _Gleif({"LOLD": _gleif_record("LOLD", "CUSHMAN & WAKEFIELD, INC.", "US-NY")})
    r = _resolver(gleif=gleif, wd=_Wd(tickers={"Q1": ["CWK"]}), sec=sec)
    c = Candidate(OrgRef("Cushman & Wakefield", wikidata="Q1", cik="0001214554", lei="LOLD", jurisdiction="US-NY",
                         other_names=["CUSHMAN & WAKEFIELD, INC."]), {"wikidata", "sec", "gleif"}, set(WD))
    c.names_by_source["sec"] = "CUSHMAN & WAKEFIELD INC"
    notes = []
    r._link_sec_by_ticker(c, notes)
    assert c.org.cik == "0001628369" and c.org.lei is None
    assert c.names_by_source["sec"] == "Cushman & Wakefield Ltd."
    assert any("0001214554" in n for n in notes)
    # a CIK that is itself exchange-listed is never replaced
    sec = _sec([{"cik_str": 1628369, "ticker": "CWK", "title": "Cushman & Wakefield Ltd."},
                {"cik_str": 1214554, "ticker": "CWX", "title": "Cushman & Wakefield Inc"}],
               {"0001628369": OrgRef("Cushman & Wakefield Ltd.", cik="0001628369")})
    r = _resolver(wd=_Wd(tickers={"Q1": ["CWK"]}), sec=sec)
    c = Candidate(OrgRef("Cushman & Wakefield", wikidata="Q1", cik="0001214554"), {"wikidata", "sec"}, set(WD))
    r._link_sec_by_ticker(c, [])
    assert c.org.cik == "0001214554"


def test_wikidata_us_tickers():
    from conftest import wd_entity, wd_statement as S
    wd = Wikidata.__new__(Wikidata)
    wd._entities = {"Q1": wd_entity("Q1", "X", S("P414", "Q13677", P249="ntr"), S("P414", "Q82059", P249="NTR"),
                                    S("P414", "Q846626", P249=" MAN "), S("P414", "Q171240", P249="LON"),
                                    S("P414", "Q13677", P249="OLD", P582="2020"),
                                    S("P414", "Q13677", P249="BAD", rank="deprecated"))}
    assert wd.us_tickers("Q1") == ["NTR", "MAN"]


# -- Dutch royal designation ------------------------------------------------------
def test_koninklijke_prefix_is_optional_in_legal_names():
    assert records_consistent(OrgRef("Ahold Delhaize", other_names=["Ahold Delhaize N.V."]),
                              OrgRef("Koninklijke Ahold Delhaize N.V.", jurisdiction="NL"))
    # still not without a legal form and a known jurisdiction
    assert not records_consistent(OrgRef("Philips"), OrgRef("Koninklijke Philips N.V.", jurisdiction="NL"))


def test_broad_label_match_is_a_last_resort():
    # "ADM International Sarl" is named like adm.com once "International" is dropped, but
    # the top-of-group rule comes first and picks Archer-Daniels-Midland
    recs = {"LTOP": _gleif_record("LTOP", "ARCHER-DANIELS-MIDLAND COMPANY", "US-DE"),
            "LINT": _gleif_record("LINT", "ADM INTERNATIONAL SARL", "CH")}
    r = _resolver(gleif=_Gleif(recs, parents={"LINT": "LTOP"}))
    top = Candidate(OrgRef("Archer Daniels Midland", lei="LTOP", cik="0000007084"), {"gleif", "sec"}, set(WD))
    intl = Candidate(OrgRef("ADM International Sarl", lei="LINT"), {"gleif"}, set(WD))
    chosen, status, how = r._select([top, intl], None, "adm.com", [])
    assert status == "resolved" and chosen[0] is top and how == "domain:top-of-group"
    # a candidate with a parent among the candidates is never chosen by the broad match
    # (an unrelated candidate blocks the top-of-group rule)
    other = Candidate(OrgRef("Bunge Limited", lei="LB"), {"gleif"}, set(WD))
    assert r._select([top, intl, other], None, "adm.com", [])[1] == "ambiguous"
    # unlinked candidates: the broad match decides
    mgm = Candidate(OrgRef("MGM Resorts International", cik="0000789570"), {"sec"}, set(WD))
    tra = Candidate(OrgRef("Tracinda Corporation", wikidata="Q7"), {"wikidata"}, set(WD))
    chosen, status, _ = _resolver()._select([mgm, tra], None, "mgmresorts.com", [])
    assert status == "resolved" and chosen[0] is mgm


def test_redirect_target_operator_joins_ambiguous_candidates():
    from structurefinder.sources.website import SiteInfo
    r = _resolver()
    subs = [Candidate(OrgRef("Koch (Switzerland)", wikidata="Q1"), {"wikidata"}, set(WD)),
            Candidate(OrgRef("Koch Industries (United Kingdom)", wikidata="Q2"), {"wikidata"}, set(WD)),
            Candidate(OrgRef("Koch Government Affairs, LLC", wikidata="Q3"), {"wikidata"}, set(WD))]
    koch = Candidate(OrgRef("Koch, Inc.", wikidata="Q9", lei="L9"), {"wikidata"},
                     {"domain:wikidata-website-of-redirect-target"})
    r._wikidata_by_domain = lambda d, anchor, names_=None: [koch] if d == "kochinc.com" else []
    r._vet_wikidata_ids = lambda cands, notes, domain=None: None
    r._enrich = lambda cands, notes: cands
    site = SiteInfo(domain="kochind.com", reachable=True, final_domain="kochinc.com")
    assert site.redirected_offsite
    notes = ["More than one organisation is linked to the domain."]
    top = r._top_with_redirect_target(subs, site, "kochind.com", notes)
    assert top is koch and "kochind.com" in koch.domains
    assert "More than one organisation is linked to the domain." not in notes
    # no redirect: nothing changes
    site.final_domain = "kochind.com"
    assert r._top_with_redirect_target(subs, site, "kochind.com", []) is None
    # the redirect target's operator must become the top (here an unrelated company)
    site.final_domain = "kochinc.com"
    other = Candidate(OrgRef("Globex Corporation", wikidata="Q8", lei="L8"), {"wikidata"},
                      {"domain:wikidata-website-of-redirect-target"})
    r._wikidata_by_domain = lambda d, anchor, names_=None: [other]
    assert r._top_with_redirect_target(subs, site, "kochind.com", []) is None
