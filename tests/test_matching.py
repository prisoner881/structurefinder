from structurefinder.aggregate import aggregate, cluster_claims, merge_fuzzy
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.matching import IdentifierAssigner, corroboration, similarity
from structurefinder.models import SUBSIDIARY, TIER_A, TIER_B, UNSPECIFIED, Claim, Evidence, OrgRef


def claim(name, source, tier, **kw):
    websites = kw.pop("websites", [])
    return Claim(SUBSIDIARY, UNSPECIFIED, OrgRef(name=name, websites=websites, **kw),
                 Evidence(source=source, method=source, tier=tier, statement="t"))


def test_similarity():
    assert similarity("Whole Foods Market, Inc.", "WHOLE FOODS MARKET INC") == 100
    assert similarity("J.P. Morgan Securities LLC", "JP Morgan Securities L.L.C.") == 100
    assert similarity("Truist Bank", "Trust Bank") == 0          # first distinctive word differs
    assert similarity("Oracle America Inc", "Oracle America Cloud Services LLC") < 90


def test_corroboration():
    a = OrgRef("Acme Widgets Co", jurisdiction="US-DE")
    assert corroboration(a, OrgRef("ACME WIDGETS COMPANY", jurisdiction="US-DE")) .startswith("same company register")
    assert corroboration(a, OrgRef("Acme Widgets", jurisdiction="US")) is None
    w = OrgRef("Acme Widgets", websites=["https://www.acme.com/"])
    assert corroboration(w, OrgRef("Acme Widget Co", websites=["https://acme.com"])).startswith("shared website")
    assert corroboration(OrgRef("A", lei="1"), OrgRef("A", lei="2", jurisdiction="US-DE")) is None


def test_fuzzy_merge_needs_corroboration_and_respects_guards():
    claims = [
        claim("Zappos Development Services, LLC", "sec", TIER_A, jurisdiction="US-DE"),
        claim("Zappos Develpment Services LLC", "gleif", TIER_B, jurisdiction="US-DE"),  # typo; same register
        claim("Amazon Pay Services", "wikidata", TIER_B),                        # look-alike, uncorroborated
        claim("Amazon Pay Service Ltd", "domain_ownership", TIER_B),
        claim("Aerohive Networks, Inc.", "sec", TIER_A, jurisdiction="US-DE"),   # distinct entities on one list
        claim("Aerohive Networks, LLC", "sec", TIER_A, jurisdiction="US-DE"),
    ]
    merged = merge_fuzzy(cluster_claims(claims))
    names_ = sorted(org.name for org, _m, _n in merged)
    assert "Aerohive Networks, Inc." in names_ and "Aerohive Networks, LLC" in names_
    zap = [x for x in merged if x[0].name.startswith("Zappos")]
    assert len(zap) == 1 and zap[0][2] and "same company register" in zap[0][2][0]
    rels = {r.org.name: r for r in aggregate(claims, SUBSIDIARY)}
    # two tier-B sources about look-alike names do NOT become an accepted relationship
    assert not any(r.accepted and r.org.name.startswith("Amazon Pay") for r in rels.values())


def test_possible_match_reported_for_rejected():
    claims = [claim("Clover Network, LLC", "sec", TIER_A, jurisdiction="US-DE"),
              claim("Clover Network Inc", "wikidata", TIER_B, jurisdiction="US")]
    rels = {r.org.name: r for r in aggregate(claims, SUBSIDIARY)}
    rejected = [r for r in rels.values() if not r.accepted]
    assert rejected and "Clover Network, LLC" in rejected[0].possible_match


class _FakeGleif:
    def __init__(self, recs):
        self.recs = recs
        self.calls = 0

    def search_by_name(self, name, limit=30, quick=False):
        self.calls += 1
        return [r for r in self.recs if r["attributes"]["entity"]["legalName"]["name"].upper() == name.upper()]


class _Svc:
    def __init__(self, recs):
        self.ctx = Context(Config(cache_dir=None))
        self.gleif = _FakeGleif(recs)


def rec(lei, name, juris):
    return {"id": lei, "attributes": {"lei": lei, "entity": {"legalName": {"name": name}, "otherNames": [],
            "transliteratedOtherNames": [], "jurisdiction": juris, "status": "ACTIVE"},
            "registration": {"status": "ISSUED"}}}


def test_identifier_assigner():
    svc = _Svc([rec("L1", "ACME WIDGETS, INC.", "US-DE"), rec("L2", "ACME WIDGETS, INC.", "US-NV"),
                rec("L3", "BETA LTD", "GB")])
    claims = [claim("Acme Widgets, Inc.", "sec", TIER_A, jurisdiction="US-DE"),
              claim("Beta Ltd", "sec", TIER_A, jurisdiction="GB"),
              claim("Gamma Inc.", "sec", TIER_A, jurisdiction="US-DE"),
              claim("No Jurisdiction LLC", "sec", TIER_A)]
    n = IdentifierAssigner(svc, 10).assign(claims)
    assert n == 2
    assert claims[0].org.lei == "L1" and claims[1].org.lei == "L3"
    assert claims[0].evidence.details["lei_assigned"]
    assert claims[2].org.lei is None and claims[3].org.lei is None
    assert svc.gleif.calls == 3        # no lookup without a jurisdiction
