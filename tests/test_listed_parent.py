"""A parent from an SEC subsidiary list when the entity's own legal name does not find it."""
import pytest

from structurefinder.attribution import RelatedAnalyzer
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import PARENT, TIER_B, Entity, OrgRef
from structurefinder.related import RelatedDomain, RelatedInput
from structurefinder.sources.exhibit21 import Ex21Entry
from structurefinder.sources.sec import SubsidiaryList


class FakeSec:
    enabled = True

    def __init__(self, entries, filer="GLOBEX CORP"):
        self.entries, self.filer = entries, filer

    def filers_listing(self, name, max_filers=5):
        return ["777"]

    def submissions(self, cik):
        return {"filings": {"recent": {"accessionNumber": ["own-1"]}}}

    def subsidiary_list(self, cik):
        return SubsidiaryList(cik="0000000777", filer_name=self.filer, form="10-K", accession="a-1",
                              filing_date="2026-02-10", report_date=None, exhibit_type="EX-21", url="u",
                              entries=[Ex21Entry(n, j, j) for n, j in self.entries])

    def orgref(self, cik):
        return OrgRef(name=self.filer, cik="0000000777")


def claims(entity, entries, holders, filer="GLOBEX CORP", **org):
    ctx = Context(Config(cache_dir=None, contact="a@example.com"))
    svc = type("Svc", (), {"ctx": ctx, "sec": FakeSec(entries, filer)})()
    related = RelatedInput()
    for i, holder in enumerate(holders):
        rd = RelatedDomain(f"brand{i}.example")
        rd.registrant_org = holder
        related.domains[rd.domain] = rd
    ent = Entity(org=OrgRef(name=entity, **org), domains=["widget.example"], anchors=[], sources=[])
    return RelatedAnalyzer(svc, ent, related).listed_parent()


LIST = [("Widget Faucet Corporation", "US-DE"), ("Globex Canada Limited", "CA-ON")]


@pytest.mark.parametrize("entity", ["Widget Faucet Company", "Widget Faucet (United States)", "Widget Faucet"])
def test_name_and_a_second_holder_in_the_same_list(entity):
    got = claims(entity, LIST, ["Globex Canada Limited"])
    assert [(c.relation, c.org.name, c.evidence.source, c.evidence.tier) for c in got] == [
        (PARENT, "GLOBEX CORP", "sec", TIER_B), (PARENT, "GLOBEX CORP", "domain_ownership", TIER_B)]


def test_the_registrant_itself_may_hold_the_domains():
    assert len(claims("Widget Faucet Company", LIST, ["Globex Corporation"])) == 2


@pytest.mark.parametrize("entity,holders", [
    ("Widget Faucet Company", []),                                     # a name alone: may be a stranger
    ("Widget Faucet Company", ["Widget Faucet Corporation"]),          # the same name twice is one fact
    ("Widget Faucet Company", ["Initech LLC"]),                        # a holder the list does not have
    ("Hooli Pipes Company", ["Globex Canada Limited"]),                # the entity is not in the list
    ("Summit Inc", ["Globex Canada Limited"])])                        # too common a name
def test_no_claim_without_both_facts(entity, holders):
    assert claims(entity, LIST + [("Summit LLC", "US-DE")], holders) == []


def test_not_for_the_registrant_itself_or_another_country():
    assert claims("Globex Industries Corp", LIST, ["Globex Canada Limited"], filer="GLOBEX INDUSTRIES CORP") == []
    assert claims("Widget Faucet", LIST, ["Globex Canada Limited"], jurisdiction="NO") == []


def test_not_from_a_report_the_entity_filed_with_others():
    got = claims("Widget Faucet Company", LIST, ["Globex Canada Limited"], cik="0000000777")
    assert got == []
