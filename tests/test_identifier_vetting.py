"""Regression tests for identifiers borrowed from conflated Wikidata items."""

from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import OrgRef
from structurefinder.resolve import Candidate, Resolver, records_consistent
from structurefinder.sources.wikidata import Wikidata

E = "http://www.wikidata.org/entity/"


def test_records_consistent():
    # same legal name
    assert records_consistent(OrgRef("Meta Platforms", other_names=["Meta Platforms, Inc."], jurisdiction="US"),
                              OrgRef("META PLATFORMS, INC.", jurisdiction="US-DE"))
    # German group item vs its UK subsidiary's LEI record
    assert not records_consistent(OrgRef("Siemens", jurisdiction="DE"),
                                  OrgRef("SIEMENS PUBLIC LIMITED COMPANY", jurisdiction="GB"))
    # core-only match is not enough when a jurisdiction is unknown
    assert not records_consistent(OrgRef("Siemens"), OrgRef("SIEMENS PUBLIC LIMITED COMPANY", jurisdiction="GB"))
    assert records_consistent(OrgRef("Tesco", jurisdiction="GB"), OrgRef("TESCO PLC", jurisdiction="GB"))
    # identical apart from spacing, legal form included
    assert records_consistent(OrgRef("ExxonMobil Corporation", jurisdiction="US"),
                              OrgRef("EXXON MOBIL CORPORATION", jurisdiction="US-NJ"))
    # ... but not without a legal form on both sides
    assert not records_consistent(OrgRef("ExxonMobil"), OrgRef("EXXON MOBIL CORPORATION", jurisdiction="US-NJ"))


def test_multi_valued_wikidata_identifiers_are_dropped():
    wd = Wikidata(Context(Config(cache_dir=None)))
    wd.sparql = lambda q: [
        {"item": E + "Q1", "itemLabel": "Group", "lei": "LEI-A", "iso": "DE", "isOrg": "true"},
        {"item": E + "Q1", "itemLabel": "Group", "lei": "LEI-B", "iso": "DE", "isOrg": "true"},
        {"item": E + "Q2", "itemLabel": "Single", "lei": "LEI-C", "iso": "US", "isOrg": "true"},
        {"item": E + "Q2", "itemLabel": "Single", "lei": "LEI-C", "iso": "GB", "isOrg": "true"},
    ]
    d = wd.details(["Q1", "Q2"])
    assert d["Q1"].lei is None and d["Q1"].country == "DE"
    assert d["Q2"].lei == "LEI-C" and d["Q2"].country is None  # two countries -> unknown


class _FakeGleif:
    def __init__(self, records):
        self.records = records

    def record(self, lei):
        return self.records.get(lei)


class _FakeSec:
    enabled = False


class _FakeSvc:
    def __init__(self, records):
        self.gleif = _FakeGleif(records)
        self.sec = _FakeSec()


def _gleif_record(lei, name, juris):
    return {"id": lei, "attributes": {"lei": lei, "entity": {
        "legalName": {"name": name}, "otherNames": [], "transliteratedOtherNames": [],
        "jurisdiction": juris, "status": "ACTIVE", "registeredAt": {"id": "RA000585"}, "registeredAs": "727817"},
        "registration": {"status": "ISSUED"}}}


def test_vetting_drops_foreign_lei_and_uk_number():
    resolver = Resolver.__new__(Resolver)
    resolver.svc = _FakeSvc({"LEI-PLC": _gleif_record("LEI-PLC", "SIEMENS PUBLIC LIMITED COMPANY", "GB")})
    c = Candidate(OrgRef("Siemens", wikidata="Q81230", lei="LEI-PLC", ch_number="00727817", jurisdiction="DE"),
                  {"wikidata"}, {"domain:wikidata-website"})
    notes = []
    resolver._vet_wikidata_ids([c], notes)
    assert c.org.lei is None and c.org.ch_number is None
    assert len(notes) == 2


class _FakeWd:
    def __init__(self, aliases):
        self.aliases = aliases

    def organisation_aliases(self, qid):
        return self.aliases.get(qid, [])


def _resolver(records, aliases=None):
    resolver = Resolver.__new__(Resolver)
    resolver.svc = _FakeSvc(records)
    resolver.svc.wikidata = _FakeWd(aliases or {})
    return resolver


def test_vetting_accepts_items_own_legal_name_alias():
    # the item "3M" carries 3M COMPANY's LEI; its alias "3M Company" is that legal name
    r = _resolver({"L3M": _gleif_record("L3M", "3M COMPANY", "US-DE")}, {"Q159433": ["3M Company", "3M corporation"]})
    c = Candidate(OrgRef("3M", wikidata="Q159433", lei="L3M", jurisdiction="US"), {"wikidata"}, {"domain:wikidata-website"})
    r._vet_wikidata_ids([c], [], "3m.com")
    assert c.org.lei == "L3M"
    # an alias of another company (different first word) does not count
    r = _resolver({"LX": _gleif_record("LX", "GLOBEX CORPORATION", "US-DE")}, {"Q1": ["Globex Corporation"]})
    c = Candidate(OrgRef("Acme", wikidata="Q1", lei="LX", jurisdiction="US"), {"wikidata"}, {"domain:wikidata-website"})
    r._vet_wikidata_ids([c], [], "acme.com")
    assert c.org.lei is None


def test_vetting_accepts_record_named_like_the_domain():
    r = _resolver({"LCM": _gleif_record("LCM", "CAL-MAINE FOODS, INC.", "US-DE")})
    c = Candidate(OrgRef("Cal-Maine", wikidata="Q5018092", lei="LCM", jurisdiction="US"), {"wikidata"},
                  {"domain:wikidata-website"})
    r._vet_wikidata_ids([c], [], "calmainefoods.com")
    assert c.org.lei == "LCM"
    # same data, other domain: not accepted
    c = Candidate(OrgRef("Cal-Maine", wikidata="Q5018092", lei="LCM", jurisdiction="US"), {"wikidata"},
                  {"domain:wikidata-website"})
    r._vet_wikidata_ids([c], [], "eggs.com")
    assert c.org.lei is None
    # still never across incompatible jurisdictions (the Siemens case)
    r = _resolver({"LP": _gleif_record("LP", "SIEMENS PLC", "GB")})
    c = Candidate(OrgRef("Siemens", wikidata="Q81230", lei="LP", jurisdiction="DE"), {"wikidata"}, {"domain:wikidata-website"})
    r._vet_wikidata_ids([c], [], "siemens.com")
    assert c.org.lei is None


def test_wikidata_ein_single_value_only():
    wd = Wikidata(Context(Config(cache_dir=None)))
    wd.sparql = lambda q: [
        {"item": E + "Q1", "itemLabel": "Harvard University", "ein": "04-2103580", "iso": "US", "isOrg": "true"},
        {"item": E + "Q2", "itemLabel": "Conflated", "ein": "11-1111111", "isOrg": "true"},
        {"item": E + "Q2", "itemLabel": "Conflated", "ein": "22-2222222", "isOrg": "true"},
    ]
    d = wd.details(["Q1", "Q2"])
    assert d["Q1"].ein == "042103580" and d["Q1"].orgref().ein == "042103580"
    assert d["Q2"].ein is None


def test_records_consistent_word_order_and_label_forms():
    # SEC lists some filers surname-first
    assert records_consistent(OrgRef("D.R. Horton, Inc.", jurisdiction="US"),
                              OrgRef("HORTON D R INC", jurisdiction="US-DE"))
    assert not records_consistent(OrgRef("D.R. Horton"), OrgRef("HORTON D R INC", jurisdiction="US-DE"))
    from structurefinder.names import label_forms
    assert "att" in label_forms("AT&T Inc.")
    assert "leidos" in label_forms("Leidos Holdings, Inc.", holding=True)
    assert "leidos" not in label_forms("Leidos Holdings, Inc.")
    assert "kkr" in label_forms("KKR & Co. Inc.")


def test_vetting_accepts_holding_company_named_like_the_domain():
    r = _resolver({})
    r.svc.sec = type("S", (), {"enabled": True, "orgref": staticmethod(
        lambda cik: OrgRef("Leidos Holdings, Inc.", cik="0001336920", jurisdiction="US-DE"))})()
    c = Candidate(OrgRef("Leidos", wikidata="Q502132", cik="0001336920", jurisdiction="US"), {"wikidata"},
                  {"domain:wikidata-website"})
    r._vet_wikidata_ids([c], [], "leidos.com")
    assert c.org.cik == "0001336920"
    # a subsidiary-style name ("Leidos Financial Services") is not a holding name
    r.svc.sec = type("S", (), {"enabled": True, "orgref": staticmethod(
        lambda cik: OrgRef("Leidos Financial Services Inc.", cik="1", jurisdiction="US-DE"))})()
    c = Candidate(OrgRef("Leidos", wikidata="Q502132", cik="1", jurisdiction="US"), {"wikidata"},
                  {"domain:wikidata-website"})
    r._vet_wikidata_ids([c], [], "leidos.com")
    assert c.org.cik is None


class _GleifSearch:
    def __init__(self, records):
        self.records = records

    def search_by_name(self, name, limit=30, quick=False):
        from structurefinder.names import canonical
        return [r for r in self.records if canonical(r["attributes"]["entity"]["legalName"]["name"]) == canonical(name)]


def test_link_gleif_by_exact_legal_name():
    r = Resolver.__new__(Resolver)
    r.svc = type("Svc", (), {})()
    r.svc.gleif = _GleifSearch([_gleif_record("L-SIE", "Siemens Aktiengesellschaft", "DE"),
                                _gleif_record("L-PLC", "Siemens plc", "GB")])
    c = Candidate(OrgRef("Siemens", wikidata="Q81230", jurisdiction="DE",
                         other_names=["Siemens AG", "Siemens Aktiengesellschaft"]), {"wikidata"})
    r._link_gleif(c, [])
    assert c.org.lei == "L-SIE" and "gleif" in c.sources
    # an incompatible jurisdiction is not linked
    c = Candidate(OrgRef("Siemens", wikidata="Q81230", jurisdiction="US", other_names=["Siemens plc"]), {"wikidata"})
    r._link_gleif(c, [])
    assert c.org.lei is None
    # two matching records: not linked
    r.svc.gleif = _GleifSearch([_gleif_record("L1", "Acme AG", "DE"), _gleif_record("L2", "Acme AG", "DE-BY")])
    c = Candidate(OrgRef("Acme", jurisdiction="DE", other_names=["Acme AG"]), {"wikidata"})
    r._link_gleif(c, [])
    assert c.org.lei is None
    # with an SEC CIK only the SEC legal name is used (not the alias of a subsidiary)
    r.svc.gleif = _GleifSearch([_gleif_record("L-INC", "Leidos, Inc.", "US-DE")])
    c = Candidate(OrgRef("Leidos", cik="0001336920", jurisdiction="US", other_names=["Leidos, Inc."]), {"wikidata"})
    r._link_gleif(c, ["Leidos Holdings, Inc."])
    assert c.org.lei is None


def test_identical_legal_name_is_consistent_across_countries():
    # Wikidata's country is the head office (Switzerland); the LEI record is Bermudan
    assert records_consistent(OrgRef("Bunge Limited", jurisdiction="CH"), OrgRef("BUNGE LIMITED", jurisdiction="BM"))
    # a bare name still needs compatible jurisdictions
    assert not records_consistent(OrgRef("Bunge", jurisdiction="CH"), OrgRef("BUNGE LIMITED", jurisdiction="BM"))



def test_sec_foreign_incorporation_stays_unknown():
    # Wikidata's country for SLB is the US (head office); SEC's "Netherlands Antilles" would
    # make the item and its own SEC record look inconsistent
    from structurefinder.sources.sec import Sec
    s = Sec.__new__(Sec)
    s.submissions = lambda cik: {"name": "SLB LIMITED/NV", "stateOfIncorporation": "P8",
                                 "stateOfIncorporationDescription": "Netherlands Antilles"}
    assert s.orgref(87347).jurisdiction is None
    s.submissions = lambda cik: {"name": "Acme Inc", "stateOfIncorporation": "DE",
                                 "stateOfIncorporationDescription": "DE"}
    assert s.orgref(1).jurisdiction == "US-DE"
