from structurefinder import group as group_mod
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.group import GroupBuilder, financial_owner, pick_parent, shared_name
from structurefinder.models import (DIRECT, PARENT, SUBSIDIARY, ULTIMATE, Claim, Entity, Evidence, OrgRef,
                                    Relationship)


def rel(name, relation=PARENT, tier="A", source="sec", levels=(DIRECT,), accepted=True, conf="high", **ids):
    return Relationship(relation=relation, org=OrgRef(name=name, **ids), levels=list(levels), confidence=conf,
                        evidence=[Evidence(source=source, method="x", tier=tier, statement="s")], accepted=accepted)


def ent(name, domains=(), **ids):
    return Entity(org=OrgRef(name=name, **ids), domains=list(domains), anchors=[], sources=[])


def test_shared_name():
    assert shared_name(["Dell Inc."], ["Dell Technologies Inc."]) == "dell"
    assert shared_name(["Consolidated Edison Company of New York, Inc."], ["Consolidated Edison, Inc."])
    assert shared_name(["Jamf"], ["Jamf Holding Corp."]) == "jamf"
    assert shared_name(["American Airlines, Inc."], ["American Airlines Group Inc."]) == "american airlines"
    # different businesses
    assert shared_name(["Google LLC"], ["Alphabet Inc."]) is None
    assert shared_name(["GEICO Corporation"], ["Berkshire Hathaway Inc."]) is None
    # one common leading word is not enough
    assert shared_name(["American Express Company"], ["American Airlines Group Inc."]) is None
    assert shared_name(["First Data Corporation"], ["First Horizon Corporation"]) is None


def test_financial_owners():
    for n in ("Francisco Partners Fund VII, L.P.", "Government of Norway", "Public Investment Fund", "State of Qatar"):
        assert financial_owner(OrgRef(name=n))
    assert not financial_owner(OrgRef(name="Dell Technologies Inc."))


def test_pick_parent_rules():
    e = ent("Dell Inc.", ["dell.com"])
    # tier-A direct parent with the same name
    assert pick_parent(e, [rel("Dell Technologies Inc.")])[0].org.name == "Dell Technologies Inc."
    # accepted on two tier-B sources only: not climbed ...
    assert pick_parent(e, [rel("Dell Technologies Inc.", tier="B", source="wikidata", conf="medium")]) is None
    # ... unless GLEIF reports it as ultimate parent
    assert pick_parent(e, [rel("Dell Technologies Inc.", tier="B", source="gleif", conf="medium",
                               levels=(ULTIMATE,))])
    # different name, no shared website: not climbed
    assert pick_parent(ent("GEICO Corporation", ["geico.com"]), [rel("Berkshire Hathaway Inc.")]) is None
    # shared website is enough
    p = rel("Alphabet Inc.")
    p.org.websites.append("https://www.google.com")
    assert pick_parent(ent("Google LLC", ["google.com"]), [p])
    # never to a fund, even with the same name
    assert pick_parent(ent("Jamf"), [rel("Jamf Capital Partners Fund, L.P.")]) is None
    # unaccepted relationships are never climbed
    assert pick_parent(e, [rel("Dell Technologies Inc.", accepted=False)]) is None
    # ultimate preferred over direct
    got = pick_parent(e, [rel("Dell Holdings LLC"), rel("Dell Technologies Inc.", levels=(ULTIMATE,))])
    assert got[0].org.name == "Dell Technologies Inc."


class FakeCollector:
    """Dell Technologies lists Dell Inc., a Dell Inc. subsidiary, a sibling and an unrelated minority stake."""
    def __init__(self, svc, entity, site):
        self.entity = entity

    def run(self):
        ev = Evidence(source="sec", method="sec:exhibit21", tier="A", statement="s")
        evb = Evidence(source="wikidata", method="x", tier="B", statement="s")
        if self.entity.org.name == "Dell Technologies Inc.":
            return [Claim(SUBSIDIARY, DIRECT, OrgRef(name="Dell Inc."), ev),
                    Claim(SUBSIDIARY, DIRECT, OrgRef(name="Dell Marketing L.P."), ev),
                    Claim(SUBSIDIARY, DIRECT, OrgRef(name="VMware Holdco LLC"), ev),
                    Claim(SUBSIDIARY, DIRECT, OrgRef(name="Rumour Corp."), evb),
                    Claim(PARENT, DIRECT, OrgRef(name="Silver Lake Partners Fund IV, L.P."), ev)], {}
        return [], {}


class Svc:
    def __init__(self, ctx):
        self.ctx = ctx
        self.permid = None


def test_group_builder(monkeypatch):
    monkeypatch.setattr(group_mod, "Collector", FakeCollector)
    monkeypatch.setattr(group_mod.IdentifierAssigner, "assign", lambda self, claims: 0)
    monkeypatch.setattr(GroupBuilder, "_entity_for", lambda self, org: ent(org.name, ["delltechnologies.com"]))
    ctx = Context(Config(cache_dir=None))
    e = ent("Dell Inc.", ["dell.com"])
    subs = [rel("Dell Marketing L.P.", relation=SUBSIDIARY), rel("VMware Holdco LLC", relation=SUBSIDIARY,
                                                                tier="B", accepted=False, conf=None)]
    g = GroupBuilder(Svc(ctx), e).build([rel("Dell Technologies Inc.", levels=(ULTIMATE,))], subs)
    assert g.top.org.name == "Dell Technologies Inc."
    assert "ultimate parent of Dell Inc." in g.path[0].basis
    # the entity itself and its own subsidiaries are not repeated; tier-B-only claims are not members;
    # the fund owning the top is not climbed to
    assert [m.org.name for m in g.members] == ["VMware Holdco LLC"]
    assert len(g.path) == 1
    # an unconfirmed subsidiary of the entity that is a confirmed group member is annotated
    assert "confirmed as a member of the Dell Technologies Inc. group" in subs[1].possible_match


def test_no_group_without_climbable_parent(monkeypatch):
    monkeypatch.setattr(group_mod, "Collector", FakeCollector)
    ctx = Context(Config(cache_dir=None))
    assert GroupBuilder(Svc(ctx), ent("GEICO Corporation")).build([rel("Berkshire Hathaway Inc.")], []) is None
