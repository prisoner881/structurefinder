from structurefinder.brands import BrandDomainFinder, _Candidate, name_domains
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.domains import registrable_domain
from structurefinder.models import BrandOrigin, Entity, OrgRef
from structurefinder.sources.rdap import registrant_from_record
from structurefinder.sources.wikidata import WDItem, p127_controls
from structurefinder.verify import MEDIUM, STRONG, Verification


def vcard(org=None, fn=None):
    props = [["version", {}, "text", "4.0"]]
    if fn is not None:
        props.append(["fn", {}, "text", fn])
    if org is not None:
        props.append(["org", {}, "text", org])
    return ["vcard", props]


def test_rdap_registrant_extraction():
    rec = {"entities": [{"roles": ["registrar"], "vcardArray": vcard(fn="RegistrarSafe, LLC")},
                        {"roles": ["registrant"], "vcardArray": vcard(org="Meta Platforms, Inc.", fn="Domain Admin")}]}
    assert registrant_from_record(rec) == "Meta Platforms, Inc."
    # nested entities are searched too
    assert registrant_from_record({"entities": [{"roles": ["registrar"], "entities": rec["entities"]}]}) \
        == "Meta Platforms, Inc."
    # privacy services are ignored
    assert registrant_from_record({"entities": [{"roles": ["registrant"],
                                                 "vcardArray": vcard(org="Domains By Proxy, LLC")}]}) is None
    assert registrant_from_record({"entities": [{"roles": ["registrant"],
                                                 "vcardArray": vcard(org="REDACTED FOR PRIVACY")}]}) is None
    # an organisation in "fn" is accepted only if it has a legal form
    assert registrant_from_record({"entities": [{"roles": ["registrant"],
                                                 "vcardArray": vcard(fn="Tungaloy Corporation")}]}) == "Tungaloy Corporation"
    assert registrant_from_record({"entities": [{"roles": ["registrant"],
                                                 "vcardArray": vcard(fn="John Smith")}]}) is None


def test_p127_control_rule():
    assert p127_controls("0.8", sole=False, listed=True)
    assert not p127_controls("0.3", sole=True, listed=False)
    assert not p127_controls("http://www.wikidata.org/.well-known/genid/x", sole=True, listed=False)
    assert p127_controls(None, sole=True, listed=False)
    assert not p127_controls(None, sole=False, listed=False)
    # a bare "owned by" on a listed company records a shareholding, not control
    assert not p127_controls(None, sole=True, listed=True)


def test_special_use_tlds_are_not_domains():
    assert registrable_domain("http://facebookwkhpilnemxj7asaniu7vnjjbiltxjqhye3mhbshg7kx5tfyd.onion/") is None
    assert registrable_domain("https://www.facebook.com/") == "facebook.com"


def test_name_domains():
    assert name_domains("Facebook Inc", "US-DE") == ["facebook.com"]
    assert name_domains("Siemens Aktiengesellschaft", "DE") == ["siemens.com", "siemens.de"]
    assert name_domains("Alpha Beta Gamma Delta Inc", "US-IA") == []  # > 3 words
    # bank-style names also get a shorter variant without generic trailing words
    assert name_domains("SunTrust Bank", "US-GA") == ["suntrustbank.com", "suntrust.com"]
    assert name_domains("BB&T", "US-NC") == ["bbandt.com", "bbt.com"]
    assert name_domains("Berkshire Hathaway Energy Holdings Company", "US-IA") == ["berkshirehathawayenergy.com"]
    assert name_domains("Example Bank, National Association", None) == ["examplebank.com", "example.com"]
    assert name_domains("Holdings LLC", None) == []  # not distinctive


class _FakeWikidata:
    def __init__(self, items):
        self.items = items

    def owned_items(self, qid):
        return self.items

    def predecessors(self, qid):
        return self.preds

    preds: list = []


class _FakeSvc:
    def __init__(self, items):
        self.ctx = Context(Config(cache_dir=None, workers=2))
        self.wikidata = _FakeWikidata(items)


class _FakeVerifier:
    def __init__(self, results):
        self.results = results

    def verify(self, domain, org=None, **kw):
        v = Verification()
        for strength, text in self.results.get(domain, []):
            v.add(strength, text)
        v.final_domain = {"fbshort.com": "facebook.com"}.get(domain)
        return v


def make_finder(items, results, exclude=()):
    entity = Entity(org=OrgRef("Meta Platforms, Inc.", wikidata="Q380", other_names=["Facebook Inc"],
                               jurisdiction="US-DE"), domains=["meta.com"], anchors=[], sources=[])
    return BrandDomainFinder(_FakeSvc(items), entity, _FakeVerifier(results), set(exclude))


def test_brand_candidates_and_grading():
    fb = WDItem(qid="Q355", label="Facebook", websites=["https://www.facebook.com/"])
    threads = WDItem(qid="Q1", label="Threads", websites=["https://www.threads.com/"])
    board = WDItem(qid="Q2", label="Oversight Board", websites=["https://oversightboard.com/"])
    ig = WDItem(qid="Q3", label="Instagram", websites=["https://www.instagram.com/"])
    short = WDItem(qid="Q4", label="FB short", websites=["https://fbshort.com/"])
    finder = make_finder(
        [(fb, ["P127"]), (threads, ["P127"]), (board, ["P127"]), (ig, ["P127"]), (short, ["P127"])],
        {"facebook.com": [(STRONG, "domain registered to Meta Platforms, Inc. (RDAP)")],
         "threads.com": [(MEDIUM, "website names the analysed entity as its operator")]},
        exclude={"instagram.com"})  # already a subsidiary's domain
    confirmed, unconfirmed = finder.run([])
    got = {b.domain: b for b in confirmed}
    assert got["facebook.com"].confidence == "high"
    assert "Facebook" in got["facebook.com"].brands and "Facebook Inc" in got["facebook.com"].brands
    assert got["threads.com"].confidence == "medium"
    # redirect to a domain confirmed as high
    assert got["fbshort.com"].confidence == "high"
    assert "instagram.com" not in got and "meta.com" not in got
    un = {b.domain for b in unconfirmed}
    assert "oversightboard.com" in un
    # name-derived guesses without confirmation are dropped, not listed
    assert "metaplatforms.com" not in un and "metaplatforms.com" not in got


def test_brand_lookup_limit():
    items = [(WDItem(qid=f"Q{i}", label=f"Brand {i}", websites=[f"https://brand{i}-example.com/"]), ["P1716"])
             for i in range(5)]
    finder = make_finder(items, {})
    finder.ctx.config.max_brand_lookups = 2
    confirmed, unconfirmed = finder.run([])
    assert confirmed == []
    reasons = [b.reason for b in unconfirmed]
    assert sum("limit reached" in r for r in reasons) == 3


def test_candidate_merging():
    c = _Candidate("facebook.com")
    c.add("Facebook", BrandOrigin("wikidata", "a"), True)
    c.add("Facebook", BrandOrigin("wikidata", "a"), True)
    c.add("Facebook Inc", BrandOrigin("entity-name", "b"), False)
    assert c.brands == ["Facebook", "Facebook Inc"] and len(c.origins) == 2 and c.stated


def test_hints_and_predecessors():
    from structurefinder.models import BrandHint
    bbt = WDItem(qid="Q9", label="BB&T", websites=["https://www.bbt.com/"])
    finder = make_finder([], {"bbt.com": [(STRONG, "same Microsoft Entra tenant")],
                              "suntrust.com": [(STRONG, "same Microsoft Entra tenant")],
                              "fdicbank.com": [(STRONG, "redirect")]})
    finder.svc.wikidata.preds = [(bbt, ["P1365"])]
    hints = [BrandHint(BrandOrigin("fdic", "FDIC: SunTrust Bank merged into Branch Banking and Trust Company"),
                       "SunTrust Bank", name="SunTrust Bank"),
             BrandHint(BrandOrigin("fdic", "FDIC: website of Some Bank"), "Some Bank", url="https://www.fdicbank.com")]
    cands = finder.candidates([], hints)
    order = [c.domain for c in cands]
    # stated websites (Wikidata predecessor, FDIC website) come before name-derived guesses
    assert order.index("bbt.com") < order.index("suntrust.com")
    assert order.index("fdicbank.com") < order.index("suntrust.com")
    confirmed, _ = finder.run([], hints)
    got = {b.domain: b for b in confirmed}
    assert {"bbt.com", "suntrust.com", "fdicbank.com"} <= set(got)
    assert got["suntrust.com"].brands == ["SunTrust Bank"]
