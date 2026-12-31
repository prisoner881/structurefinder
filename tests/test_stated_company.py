"""A company no registry knows, identified by the legal name its website or registration states."""
import pytest

from structurefinder.resolve import Resolver
from structurefinder.sources import website
from structurefinder.sources.fdic import is_share_plan
from structurefinder.sources.website import SiteInfo

from test_resolve import cand


def stated(domain, name, site_names=(), registered=(), cands=()):
    site = SiteInfo(domain=domain, reachable=True, final_domain=domain,
                    legal_names=[(n, "copyright", "https://x.example/") for n in site_names])
    notes = []
    c = Resolver.__new__(Resolver)._stated_company(list(cands), site, domain, name, list(registered), notes)
    return (c.org.name if c else None), c, notes


@pytest.mark.parametrize("domain,name,site,registered,expected", [
    ("acme.example", "Acme", ["Acme International, Inc."], [], "Acme International, Inc."),
    ("acmeusa.example", "Acme USA", [], ["Acme USA, LLC"], "Acme USA, LLC"),
    # a group's service, licence or trust company registers its domains
    ("acme.example", "Acme", [], ["Acme Services, Inc."], None),
    ("acme.example", "Acme", [], ["Acme License Company LLC"], None),
    ("acme.example", "Acme, Inc.", [], ["Acme Agriscience MCS LLC"], None),
    ("globexmc.example", "Globex Management", ["Globex Management Company LLC"], [], "Globex Management Company LLC"),
    ("ac-me.example", None, ["Ac-Me Mfg. Co., LLC"], [], "Ac-Me Mfg. Co., LLC"),
    # a brand website that carries its owner's name: that is not the company asked for
    ("widget.example", "Widget", ["Globex Worldwide LLC"], [], None),
    ("widget.example", "Widget", [], ["Globex Corporation"], None),
    # it only holds the trademarks
    ("acme.example", "Acme", ["Acme IP Holdings, LLC"], ["Acme IP Holdings, LLC"], None),
    ("acme.example", "Acme", ["Acme Licensing, Inc."], [], None),
    # no legal form: could be a brand
    ("widget.example", "Widget", ["Widget"], [], None),
    # two different companies stated
    ("acme.example", "Acme", ["Acme Tools, Inc."], ["Acme Foods, Inc."], None),
    # the label is only part of the first word
    ("acme.example", None, ["Acmeistic Verlag GmbH"], [], None),
])
def test_stated_name(domain, name, site, registered, expected):
    assert stated(domain, name, site, registered)[0] == expected


@pytest.mark.parametrize("name,site,registered,offsite,expected", [
    ("Acme Community College", ["Acme Community College"], [], None, True),
    ("Acme Community College", [], ["Acme Community College"], None, True),
    ("Acme Community College", ["Globex University"], [], None, False),    # another name
    ("Acme", ["Acme Community College"], [], None, False),                 # not the whole name
    ("City of Acme", [], ["City of Acme"], None, True),
    ("Acme Tools", ["Acme Tools"], ["Acme Tools"], None, False),           # could be a brand
    ("Acme Academy", ["Acme Academy"], ["Globex Corporation"], None, False),   # an owner is known: a lead, not an identity
    ("Acme Academy", ["Acme Academy"], [], "globex.example", False),       # the name stands on somebody else's website
    ("The University", ["The University"], [], None, False),               # says nothing
])
def test_supplied_name_without_a_legal_form(name, site, registered, offsite, expected):
    s = SiteInfo(domain="ac.example", reachable=True, final_domain=offsite or "ac.example", site_names=site)
    notes = []
    c = Resolver.__new__(Resolver)._stated_company([], s, "ac.example", name, registered, notes)
    assert (c is not None and c.org.name == name) == expected


def test_registry_record_of_that_name_is_used():
    rec = cand("Acme Holdings LLC", ["gleif"], ["domain:website-legal-name:copyright"], lei="X")
    _, c, notes = stated("acme.example", "Acme", ["Acme Holdings LLC"], cands=[rec])
    assert c is rec and "no registry record" not in notes[0]
    # found by name only: another company may have the same name
    rec = cand("Acme Holdings LLC", ["gleif"], ["name:core"], lei="X")
    _, c, notes = stated("acme.example", "Acme", ["Acme Holdings LLC"], cands=[rec])
    assert c.org.lei is None and "no registry record" in notes[0]


@pytest.mark.parametrize("line", ["© Copyright 2025 Acme Tools, Inc. All rights reserved", "Copyright © 2025 Acme Tools, Inc.",
                                  "(c) Copyright 2019-2025, Acme Tools, Inc.", "© 2025 Acme Tools, Inc."])
def test_copyright_sign_and_word_together(line):
    m = website._COPYRIGHT.search(line)
    assert website._clean_name(m.group("n")).rstrip(".") == "Acme Tools, Inc"


@pytest.mark.parametrize("name,plan", [
    ("ACME BANCSHARES EMPLOYEE STK OWNERSHIP PLAN", True), ("Acme Employees' Stock Ownership Trust", True),
    ("ACME BANCORP ESOP", True), ("ACME BANCSHARES, INC.", False), ("ACME FINANCIAL TRUST CORP", False)])
def test_share_plan_is_no_parent_company(name, plan):
    assert is_share_plan(name) is plan


def test_group_name_is_not_the_national_company():
    assert stated("acme.example", "Acme Brasil", [], ["Acme SE"])[0] is None
    assert stated("acme.example", "Acme", [], ["Acme SE"])[0] == "Acme SE"


def test_footnote_numbers_after_the_legal_form():
    from structurefinder.sources.exhibit21 import parse_exhibit
    rows = [("Acme Tools, Inc.<font style='font-size:6pt'>2</font>", "California"), ("Acme Pumps Company <sup>4</sup>", "Indiana"),
            ("Acme Funding LLC 1", "Delaware"), ("Acme Funding LLC 2", "Delaware"), ("Sauna360", "Finland"), ("Hotel 21", "Ohio")]
    got = [e.name for e in parse_exhibit("<table>" + "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in rows) + "</table>")]
    assert got == ["Acme Tools, Inc.", "Acme Pumps Company", "Acme Funding LLC 1", "Acme Funding LLC 2", "Sauna360", "Hotel 21"]


class FakeSec:
    enabled = True

    def __init__(self, website, entry="Widget Inc.", jurisdiction="US-MN"):
        from types import SimpleNamespace as N
        self.website = website
        self.list = N(entries=[N(name=entry, jurisdiction=jurisdiction)], filer_name="GLOBEX PLC", accession="a")

    def filers_listing(self, name):
        return ["1"]

    def subsidiary_list(self, cik):
        return self.list

    def states_website(self, cik, domain):
        return domain == self.website


@pytest.mark.parametrize("sec,found", [
    (FakeSec("globex.example"), True), (FakeSec("other.example"), False),
    (FakeSec("globex.example", entry="Widget Holdings Inc."), False), (FakeSec("globex.example", jurisdiction="FR"), False)])
def test_bought_company_listed_by_the_site_it_forwards_to(sec, found):
    from types import SimpleNamespace as N
    r = Resolver.__new__(Resolver)
    r.svc = N(sec=sec)
    site = SiteInfo(domain="widget.example", reachable=True, final_domain="globex.example")
    assert r._listed_by_owner_of(site, cand("Widget Inc.", ["gleif"], ["name:core"], jurisdiction="US-MN")) is found


@pytest.mark.parametrize("page,found", [("© 2026 GLOBEX. All rights reserved.", True), ("© 2026 Initech, Inc.", False)])
def test_the_forwarded_website_names_the_filer(page, found):
    from structurefinder.resolve import runs_website
    site = SiteInfo(domain="widget.example", reachable=True, final_domain="globex.example", page_texts=[("u", page)])
    assert runs_website(FakeSec("investors.example"), "1", "GLOBEX PLC", site) is found


@pytest.mark.parametrize("name,entries,website,expected", [
    ("Widget", ["Widget Corporation", "Gadget LLC"], "globex.example", "Widget Corporation"),
    ("Widget Medical", ["Widget Medical LLC", "Widget Medical (UK) Limited"], "globex.example", "Widget Medical LLC"),
    ("Widget", ["Widget Corporation", "Widget B.V."], "globex.example", None),       # two of them
    ("Widget", ["Widget Holdings Corporation"], "globex.example", None),             # another name
    ("Widget", ["Widget Corporation"], "other.example", None),                       # not that filer's website
    ("Globex", ["Globex LLC"], "globex.example", None),                              # the owner itself
])
def test_bought_company_from_its_owners_list(name, entries, website, expected):
    from types import SimpleNamespace as N
    sec = FakeSec("globex.example")
    sec.list.entries = [N(name=e, jurisdiction="US-MN") for e in entries]
    r = Resolver.__new__(Resolver)
    r.svc = N(sec=sec)
    site = SiteInfo(domain="widget.example", reachable=True, final_domain=website)
    c = r._entry_of_owner([], site, "widget.example", name, [])
    assert (c.org.name if c else None) == expected
