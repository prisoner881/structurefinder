from structurefinder.collect import Collector
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import PARENT, Entity, OrgRef
from structurefinder.sources.sam import Sam, parse_entities


def reg(name, uei, immediate=None, highest=None, hierarchy=False, state="TX"):
    e = {"entityRegistration": {"legalBusinessName": name, "ueiSAM": uei, "cageCode": "1ABC2",
                                "registrationStatus": "Active"},
         "coreData": {"physicalAddress": {"countryCode": "USA", "stateOrProvinceCode": state},
                      "entityInformation": {"entityURL": "www.example.com"}}}
    if hierarchy:
        e["coreData"]["entityHierarchyInformation"] = {
            "immediateParentEntity": {"legalBusinessName": immediate, "ueiSAM": "P1"} if immediate else {},
            "ultimateParentEntity": {"legalBusinessName": highest, "ueiSAM": "P2"} if highest else {}}
    else:
        e["integrityInformation"] = {"corporateRelationships": {
            "immediateOwner": {"legalBusinessName": immediate, "cageCode": "9XYZ1"} if immediate else {},
            "highestOwner": {"legalBusinessName": highest or "N/A", "cageCode": None}}}
    return e


def test_parse_both_shapes():
    a, b = parse_entities({"entityData": [reg("Example Federal Inc.", "U1", "Example Holdings LLC", "Example Corp"),
                                          reg("Example Federal Inc.", "U2", "Example Holdings LLC", None, hierarchy=True)]})
    assert [(o.name, o.level, o.cage) for o in a.owners] == [("Example Holdings LLC", "immediate", "9XYZ1"),
                                                             ("Example Corp", "highest", None)]
    assert a.jurisdiction == "US-TX" and a.url == "www.example.com"
    assert [(o.name, o.level) for o in b.owners] == [("Example Holdings LLC", "immediate")]
    # "N/A" owners are dropped
    (c,) = parse_entities({"entityData": [reg("X Inc.", "U3", None, None)]})
    assert c.owners == []


class FakeHttp:
    def __init__(self, payload, status=200):
        self.payload, self.status, self.calls = payload, status, []

    def get(self, url, params=None, **kw):
        self.calls.append(params)
        outer = self

        class R:
            status = outer.status
            ok = 200 <= outer.status < 300

            def json(self):
                return outer.payload
        return R()


class Svc:
    def __init__(self, ctx, sam):
        self.ctx, self.sam = ctx, sam


def run(payload, tmp_path, key="K"):
    ctx = Context(Config(cache_dir=tmp_path, sam_key=key))
    ctx.http = FakeHttp(payload)
    entity = Entity(org=OrgRef(name="Example Federal Inc.", jurisdiction="US-TX"), domains=[], anchors=[], sources=[])
    col = Collector(Svc(ctx, Sam(ctx)), entity, None)
    col.sam_parents()
    return ctx, col


def test_sam_parents_tier_b(tmp_path):
    ctx, col = run({"entityData": [reg("Example Federal Inc.", "U1", "Example Holdings LLC", "Example Corp"),
                                   reg("Other Name Inc.", "U9", "Unrelated Parent Inc.", None)]}, tmp_path)
    got = {(c.org.name, c.level, c.evidence.tier) for c in col.claims}
    assert got == {("Example Holdings LLC", "direct", "B"), ("Example Corp", "ultimate", "B")}
    assert all(c.relation == PARENT and c.evidence.source == "sam" for c in col.claims)
    # answers are cached without the key, and a second run makes no request
    cached = (tmp_path / "sam_entities.json").read_text()
    assert '"api_key"' not in cached
    ctx2, col2 = run({}, tmp_path)
    assert ctx2.http.calls == [] and len(col2.claims) == 2


def test_sam_disagreeing_registrations_ignored(tmp_path):
    ctx, col = run({"entityData": [reg("Example Federal Inc.", "U1", "Parent One LLC", None),
                                   reg("Example Federal Inc.", "U2", "Parent Two LLC", None)]}, tmp_path)
    assert col.claims == []
    assert any("different immediate owners" in w for w in ctx.warnings)


def test_sam_dormant_without_key(tmp_path):
    ctx, col = run({"entityData": [reg("Example Federal Inc.", "U1", "Example Holdings LLC")]}, tmp_path, key=None)
    assert col.claims == [] and ctx.http.calls == []
    assert ctx.source_status["sam"].startswith("skipped")
