"""The company's own website as a second source for its parent."""
from types import SimpleNamespace

import pytest

from structurefinder.aggregate import aggregate
from structurefinder.collect import Collector
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import PARENT, SUBSIDIARY, TIER_B, UNSPECIFIED, Entity, Evidence, OrgRef
from structurefinder.sources.website import SiteInfo, names_owner


@pytest.mark.parametrize("text,owner,found", [
    ("Services ©2026 Widget Technologies, LLC, a Globex company. All rights reserved.", "Globex, Inc.", True),
    ("© Globex. All rights reserved. © Widget Communications, Inc.", "Globex Corporation", True),
    ("© 2026 Globex Privacy / Do Not Sell My Info", "GLOBEX CORP", True),
    ("Copyright (c) 1999-2026 by Globex Industrial Holdings, Inc.", "Globex Industrial Holdings Inc", True),
    ("Notice © Globex, 2026", "Globex", True),
    # a longer name is another company
    ("© 2026 Globex Energy. All rights reserved.", "Globex AG", False),
    ("© 2026 Widget, Inc. Site by Globex", "Globex", False),
    # said of something else, or no longer true
    ("Widget, formerly a Globex company, is independent.", "Globex", False),
    ("We are a Globex company that customers love", "Globex", False),
    ("Work with a Fortune company", "Globex", False),
])
def test_names_owner(text, owner, found):
    assert bool(names_owner(text, [owner])) is found


def collector(text, final, registrant=None, claims=(), names=("Widget",)):
    site = SiteInfo(domain="widget.example", reachable=True, final_domain=final, page_texts=[(f"https://{final}/", text)])
    ent = Entity(org=OrgRef(name=names[0], other_names=list(names[1:])), domains=["widget.example"], anchors=[], sources=[])
    svc = SimpleNamespace(ctx=Context(Config(cache_dir=None)), rdap=SimpleNamespace(registrant=lambda d: registrant))
    c = Collector(svc, ent, site)
    for relation, name in claims:
        c.add(relation, UNSPECIFIED, OrgRef(name=name), Evidence("wikidata", "wikidata:P127", TIER_B, "x"))
    c.owner_named_by_website()
    return {r.org.name: r for r in aggregate(c.claims, PARENT) if r.accepted}


def test_claimed_parent_confirmed_by_the_website():
    got = collector("© 2026 Widget LLC, a Globex company.", "widget.example", claims=[(PARENT, "Globex")])
    assert got["Globex"].confidence == "medium"
    # not named: still a single source
    assert not collector("© 2026 Widget LLC.", "widget.example", claims=[(PARENT, "Globex")])


def test_forwarded_domain_needs_registrant_and_copyright():
    page = "© 2026 Globex Corporation. All rights reserved."
    assert "Globex Corporation" in collector(page, "globex.example", registrant="Globex Corporation")
    # each fact missing in turn
    assert not collector(page, "globex.example", registrant=None)
    assert not collector(page, "globex.example", registrant="Former Parent AG")
    assert not collector(page, "widget.example", registrant="Globex Corporation")
    # the entity itself under its new or full name, and its own subsidiary, are no parents
    assert not collector(page, "globex.example", registrant="Globex Corporation", names=("Widget", "Globex Corporation"))
    assert not collector(page, "globex.example", registrant="Globex Corporation", claims=[(SUBSIDIARY, "Globex Corporation")])


def test_wikidata_refusal_is_asked_again_slowly(monkeypatch):
    from structurefinder.sources import wikidata as w
    waits, answers = [], [403, 200]
    monkeypatch.setattr(w.time, "sleep", waits.append)
    ctx = Context(Config(cache_dir=None))
    def get(*a, **k):
        s = answers.pop(0)
        return SimpleNamespace(status=s, ok=s == 200, describe=lambda: f"HTTP {s}", json=lambda: {"results": {"bindings": []}})
    monkeypatch.setattr(ctx.http, "get", get)
    assert w.Wikidata(ctx).sparql("SELECT") == []
    assert waits == [0, 5.0] and not answers
