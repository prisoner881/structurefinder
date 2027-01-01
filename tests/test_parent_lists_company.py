"""A parent one source names is confirmed by the parent's own website."""
import pytest

from structurefinder.collect import Collector
from structurefinder.models import PARENT, TIER_A, TIER_B, UNSPECIFIED, Claim, Entity, Evidence, OrgRef
from structurefinder.sources import ownerlist


class Resp:
    def __init__(self, url, text):
        self.ok, self.url, self.text, self.headers = text is not None, url, text or "", {"content-type": "text/html"}


def ctx(pages):
    get = lambda url, **kw: Resp(url, pages.get(url))
    conf = type("C", (), {"web_user_agent": "t", "website_timeout": 5})()
    return type("X", (), {"http": type("H", (), {"get": staticmethod(get)})(), "config": conf})()


def a(href, text="x"):
    return f'<a href="{href}">{text}</a>'


@pytest.mark.parametrize("path,text,own", [
    ("/our-companies/", "", True), ("/about/brands", "", True), ("/x", "Our family of brands", True),
    ("/group-companies.html", "", True), ("/portfolio/companies", "", False), ("/customers", "Brands", False),
    ("/solutions/for-brands", "", False), ("/about", "About us", False),
])
def test_is_own_list(path, text, own):
    assert ownerlist.is_own_list(path, text) is own


HOME = "https://globex.com/"


@pytest.mark.parametrize("pages,found", [
    ({HOME: a("https://www.acme.com/")}, True),
    ({HOME: a("https://www.acme.com/", "Partners")}, False),
    ({HOME: a("/our-companies"), HOME + "our-companies": a("https://acme.com/shop")}, True),
    ({HOME: a("/our-companies"), HOME + "our-companies": "<p>Acme Widgets makes widgets.</p>"}, True),
    ({HOME: a("/customers"), HOME + "customers": a("https://acme.com/")}, False),
    ({HOME: a("/our-companies"), HOME + "our-companies": a("https://other.com/")}, False),
    ({}, False),
])
def test_listed_by(pages, found):
    assert bool(ownerlist.listed_by(ctx(pages), "globex.com", ["acme.com"], ["Acme Widgets"])) is found


def test_a_common_word_is_not_enough():
    pages = {HOME: a("/our-companies"), HOME + "our-companies": "<p>the best ratio of price</p>"}
    assert ownerlist.listed_by(ctx(pages), "globex.com", ["ratio.com"], ["Ratio"]) is None


def claim(name, source="wikidata", tier=TIER_B, site="https://globex.com/"):
    return Claim(PARENT, UNSPECIFIED, OrgRef(name=name, websites=[site]), Evidence(source, source, tier, "s"))


@pytest.mark.parametrize("claims,added", [
    ([claim("Globex")], 1),
    ([claim("Globex"), claim("Initech", site="https://initech.com/")], 0),    # a joint venture
    ([claim("Globex"), claim("Initech", "website", site="https://initech.com/")], 1),
    ([claim("Globex", tier=TIER_A)], 0),                                      # needs no confirmation
    ([claim("Globex"), claim("Globex", "sec")], 0),                           # has two sources already
])
def test_only_a_parent_with_one_source_is_checked(claims, added):
    c = Collector.__new__(Collector)
    c.ctx, c.svc = ctx({HOME: a("https://acme.com/")}), None
    c.entity, c.claims = Entity(org=OrgRef(name="Acme Widgets"), domains=["acme.com"], anchors=[], sources=[]), list(claims)
    c.listed_by_parent()
    new = c.claims[len(claims):]
    assert len(new) == added and all(x.evidence.source == "parent_website" and x.org.name == "Globex" for x in new)
