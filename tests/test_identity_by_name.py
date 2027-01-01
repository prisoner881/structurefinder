"""Identities that rest on a name, a trade name or a product's Wikidata item."""
import pytest

from structurefinder import names
from structurefinder.models import OrgRef
from structurefinder.resolve import Candidate, Resolver
from structurefinder.sources.wikidata import WDItem

from test_stated_company import stated


@pytest.mark.parametrize("text,legal,trade", [
    ("Acme, Inc \u00a9", "Acme, Inc", None),
    ("Acme\u00ae Widgets\u2122 LLC", "Acme Widgets LLC", None),
    ("Acme is a registered DBA of Globex, LLC", "Globex, LLC", "Acme"),
    ("Globex Holdings LLC  dba Acme", "Globex Holdings LLC", "Acme"),
    ("Globex, Inc. d/b/a Acme Tools", "Globex, Inc.", "Acme Tools"),
    ("Globex Ltd trading as Acme", "Globex Ltd", "Acme"),
    ("Adba Tools Inc", "Adba Tools Inc", None),
])
def test_legal_and_trade_name(text, legal, trade):
    assert names.legal_and_trade(text) == (legal, trade)


@pytest.mark.parametrize("site,registered,expected", [
    (["Acme, Inc \u00a9"], [], "Acme, Inc"),
    (["Acme is a registered DBA of Globex, LLC"], [], "Globex, LLC"),
    ([], ["Globex Holdings LLC dba Acme"], "Globex Holdings LLC"),
    (["Globex Holdings LLC dba Widget"], [], None),        # another trade name
    (["Globex Holdings LLC dba Acme Northwest"], [], None),  # only begins like it: a licensee
])
def test_stated_trade_name(site, registered, expected):
    assert stated("acme.example", "Acme", site, registered)[0] == expected


def by_name(websites, domain):
    c = Candidate(OrgRef(name="Acme", lei="1" * 20, wikidata="Q1", websites=websites), {"gleif", "wikidata"}, {"name:exact"}, {}, [])
    return Resolver.__new__(Resolver)._select([c], "Acme", domain, [])[1]


@pytest.mark.parametrize("websites,domain,status", [
    ([], "example.com", "ambiguous"),                            # the same name in another country
    (["https://example-fabrics.net/"], "example.com", "ambiguous"),
    (["https://www.example.net/"], "example.com", "resolved"),   # its site under another ending
    ([], None, "resolved"),                                      # only a name was given
])
def test_a_shared_name_needs_the_domain(websites, domain, status):
    assert by_name(websites, domain) == status


class WD:
    def __init__(self, items, makers):
        self.items, self.makers = items, makers

    def qids_by_website(self, d):
        return ["Q2"]

    def qids_by_name(self, n):
        return []

    def operators(self, q):
        return self.makers

    def details(self, qs):
        return {q: self.items[q] for q in qs}


@pytest.mark.parametrize("item,makers,expected", [
    (WDItem("Q2", "Acme Search", is_org=True), ["Q1"], "Acme"),
    (WDItem("Q2", "Acme Search", is_org=True), [], "Acme Search"),           # no maker recorded
    (WDItem("Q2", "Acme", is_org=True), ["Q3"], "Acme"),                     # named like the domain itself
    (WDItem("Q2", "Acme Credit Corp.", is_org=True), ["Q1"], "Acme Credit Corp."),   # a company of its own
    (WDItem("Q2", "Widget Search", is_org=True), ["Q3"], "Widget Search"),   # the owner is not named like the domain
])
def test_a_product_listing_its_makers_website(item, makers, expected):
    r = Resolver.__new__(Resolver)
    r.svc = type("S", (), {"wikidata": WD({"Q1": WDItem("Q1", "Acme", is_org=True), "Q2": item,
                                           "Q3": WDItem("Q3", "Globex", is_org=True)}, makers)})()
    assert [c.org.name for c in r._wikidata_by_domain("acme.example", "domain:wikidata-website")] == [expected]


TERMS = 'These terms are an agreement with Acme Widgets, Inc. ("we"). Acme Widgets, Inc. may change them.'


@pytest.mark.parametrize("text,expected", [
    (TERMS, "Acme Widgets, Inc."),
    ("Contact Acme Widgets, Inc. today.", None),                                   # one mention
    (TERMS + " Acme Widgets Payment Services LLC" * 3, "Acme Widgets, Inc."),      # the plain name first
    ("Acme Widgets Technologies LLC. " * 3, "Acme Widgets Technologies LLC"),
    ("Acme Widgets Investment Advisors LLC. " * 4, None),
    ("Acme Widgets Software ApS. Acme Widgets Services S.A. " * 3, None),              # two of the same kind
    ("Acme Widgets Acquires Globex Limited. " * 4, None),                          # a headline
    ("We sell acme widgets to any company. " * 4, None),
    ("Acme Widgets Licensing, Inc. " * 4, None),
    ("Acme Widgets Academy Company Careers " * 4, None),                           # a menu
    ("Acme Widgets Company is a maker of widgets. " * 2, "Acme Widgets Company"),
    ("AcmeWidgets LLC is here. AcmeWidgets LLC is there.", "AcmeWidgets LLC"),
])
def test_legal_name_in_the_text_of_its_own_pages(text, expected):
    from structurefinder.sources.website import SiteInfo
    site = SiteInfo(domain="acmewidgets.example", reachable=True, final_domain="acmewidgets.example")
    site.page_texts.append(("https://acmewidgets.example/terms", text))
    c = Resolver.__new__(Resolver)._stated_company([], site, "acmewidgets.example", "Acme Widgets", [], [])
    assert (c.org.name.rstrip(".") if c else None) == (expected.rstrip(".") if expected else None)


@pytest.mark.parametrize("stated,name", [
    ("Acme Widgets, LLC. A Globex company", "Acme Widgets, LLC"),
    ("Acme Widgets, Inc., a Globex Group company", "Acme Widgets, Inc."),
    ("Acme Widgets Company", "Acme Widgets Company"),
    ("Build A Bear Company", "Build A Bear Company"),
])
def test_whose_company_it_is_does_not_belong_to_the_name(stated, name):
    from structurefinder import names
    assert names.clean_stated(stated).rstrip(".") == name.rstrip(".")
