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
