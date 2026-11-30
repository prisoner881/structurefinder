"""Membership networks: Wikidata parent/subsidiary statements and domain registrations
between a network and its member firms are not evidence of ownership."""
from structurefinder.aggregate import aggregate
from structurefinder.attribution import RelatedAnalyzer
from structurefinder.collect import Collector
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import SUBSIDIARY, TIER_B, TIER_C, Entity, OrgRef
from structurefinder.related import RelatedDomain, RelatedInput
from structurefinder.sources.wikidata import WDItem


class _FakeWikidata:
    def __init__(self, children, parents=(), networks=()):
        self.rel = {"children": children, "parents": list(parents)}
        self.nets = set(networks)

    def related_orgs(self, qid, direction):
        return self.rel[direction]

    def networks(self, qids):
        return {q for q in qids if q in self.nets}

    def is_network(self, qid):
        return qid in self.nets


class _Svc:
    def __init__(self, wd):
        self.ctx = Context(Config(cache_dir=None))
        self.wikidata = wd
        self.rdap = None


def _member(qid, name):
    return WDItem(qid=qid, label=name, is_org=True)


def _wikidata_claims(wd, qid="Q1"):
    ent = Entity(org=OrgRef("Example Network", wikidata=qid), domains=["example.com"], anchors=[], sources=[])
    c = Collector(_Svc(wd), ent, None)
    c.wikidata_relations()
    return c.claims


def test_network_membership_statements_are_hints_only():
    member = _member("Q2", "Example Advisory LLP")
    owned = _member("Q3", "Example Holdings Ltd")
    wd = _FakeWikidata([(member, ["P355"]), (owned, ["P127"])], networks={"Q1"})
    tiers = {c.org.name: c.evidence.tier for c in _wikidata_claims(wd)}
    assert tiers == {"Example Advisory LLP": TIER_C, "Example Holdings Ltd": TIER_B}   # majority ownership still counts
    # an ordinary group keeps its statements at tier B
    wd = _FakeWikidata([(member, ["P355"])])
    assert [c.evidence.tier for c in _wikidata_claims(wd)] == [TIER_B]
    # a member firm's "parent organization" that is a network is a hint only
    wd = _FakeWikidata([], parents=[(_member("Q9", "Sample Global Network"), ["P749"])], networks={"Q9"})
    assert [c.evidence.tier for c in _wikidata_claims(wd, "Q5")] == [TIER_C]


def test_network_member_domains_do_not_corroborate_membership():
    ent = Entity(org=OrgRef("Example Network", wikidata="Q1"), domains=["example.com"], anchors=[], sources=[])
    ri = RelatedInput()
    ri.add(RelatedDomain("examplebudget.com", registrant_org="Example Advisory LLP"))
    wd = _FakeWikidata([(_member("Q2", "Example Advisory LLP"), ["P355"])], networks={"Q1"})
    svc = _Svc(wd)
    c = Collector(svc, ent, None)
    c.wikidata_relations()
    analyzer = RelatedAnalyzer(svc, ent, ri)
    analyzer.network = True
    claims = c.claims + analyzer.claims(c.claims)
    assert {cl.evidence.tier for cl in claims if cl.evidence.source == "domain_ownership"} == {TIER_C}
    rels = aggregate(claims, SUBSIDIARY)
    assert not any(r.accepted for r in rels)
