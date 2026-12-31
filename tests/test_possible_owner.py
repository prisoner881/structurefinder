"""Leads to the owner of a company that could not be identified."""
import pytest

from structurefinder.affiliation import abbreviates, is_inner_page, offers_domain, possible_owners, same_company
from structurefinder.sources.website import SiteInfo


def own_site(text="", statements=(), domain="widget.example"):
    url = f"https://{domain}/"
    return SiteInfo(domain=domain, reachable=True, final_url=url, final_domain=domain,
                    parent_statements=[(n, "a-x-company", f"A {n} Company", url) for n in statements],
                    page_texts=[(url, text)])


def forwarded(url, final, holders=(), domain="widget.example", text=""):
    return SiteInfo(domain=domain, reachable=True, final_url=url, final_domain=final,
                    legal_names=[(n, "copyright", url) for n in holders], page_texts=[(url, text)])


@pytest.mark.parametrize("url,inner", [
    ("https://globex.com/", False), ("https://globex.com", False), ("https://globex.com/en-us", False),
    ("https://globex.com/us/en/", False), ("https://globex.com/index.html", False), ("https://globex.com/en/home", False),
    ("https://globex.com/locations/widget-paris/", True), ("https://globex.com/en/widget", True),
])
def test_inner_page(url, inner):
    assert is_inner_page(url) is inner


def test_forwards_to_a_page_of_the_owner():
    [p] = possible_owners("Widget", "widget.example", forwarded("https://globex.com/brands/widget", "globex.com",
                                                                 ["Globex Group, LLC"]), [])
    assert (p.organisation, p.domain, p.relationship, p.confidence) == ("Globex Group, LLC", "globex.com", "part_of", "medium")


def test_front_page_may_be_a_new_name():
    [p] = possible_owners("Widget", "widget.example", forwarded("https://globex.com/en-us", "globex.com"), [])
    assert (p.organisation, p.domain, p.relationship, p.confidence) == (None, "globex.com", "renamed_or_part_of", "low")


def test_registration_and_forwarding_agree():
    [p] = possible_owners("Widget", "widget.example", forwarded("https://globex.com/widget", "globex.com",
                                                                 ["Globex Corporation"]), ["Globex Corporation"])
    assert p.confidence == "high" and [k for k, _ in p.evidence] == ["forwards", "registered"]


@pytest.mark.parametrize("site", [
    forwarded("https://names.example/domain_profile.cfm?d=widget.example", "names.example", ["Names Inc."]),  # for sale
    forwarded("https://widget.com/", "widget.com"),                                                            # its other address
    SiteInfo(domain="widget.example"),                                                                         # no answer
])
def test_no_owner_from_these(site):
    assert possible_owners("Widget", "widget.example", site, []) == []


def test_statement_on_its_own_website():
    [p] = possible_owners("Widget", "widget.example", own_site(statements=["Globex"]), [])
    assert (p.organisation, p.relationship, p.confidence) == ("Globex", "part_of", "low")   # a slogan can mislead


def test_registered_to_another_company():
    [p] = possible_owners("Widget", "widget.example", own_site(), ["Globex Corporation"])
    assert (p.organisation, p.confidence) == ("Globex Corporation", "low")
    [p] = possible_owners("Widget", "widget.example", own_site("© 2026 Globex Corporation. All rights reserved."),
                          ["Globex Corporation"])
    assert p.confidence == "medium" and "Globex Corporation" in p.evidence[0][1]


def test_registrants_that_are_no_owner():
    assert possible_owners("Widget", "widget.example", own_site(), ["NamesForSale.com"]) == []
    assert possible_owners("Widget", "widget.example", own_site(), ["Globex IP Holdings, LLC"]) == []
    # its own legal name is known too: the other one needs the website's word
    assert possible_owners("Widget", "widget.example", own_site(), ["Widget, Inc.", "Globex Inc."]) == []


@pytest.mark.parametrize("org,own,same", [
    ("Widget Manufacturing Company", ["Widget Mfg", "widgetmfgco"], True),
    ("W & J Instruments, Inc", ["WJ Instruments", "wjinst"], True),
    ("Springfield Community College District", ["Springfield Colleges", "springfield"], True),
    ("Joe Enterprises, LLC DBA Widget Services", ["Widget Services", "widget"], True),
    ("Globex Corporation", ["Widget", "widget"], False),
])
def test_same_company(org, own, same):
    assert same_company(org, own) is same


def test_offers_domain():
    assert offers_domain("https://sale.example/lander/widget.example", "widget.example")
    assert not offers_domain("https://globex.com/widget", "widget.example")


def test_praise_is_no_owner():
    url = "https://widget.example/"
    site = SiteInfo(domain="widget.example", reachable=True, final_url=url, final_domain="widget.example",
                    parent_statements=[("World Class Energy", "a-x-company", "We Operate A World Class Energy Company", url)])
    assert possible_owners("Widget", "widget.example", site, []) == []


def test_notice_words_are_not_part_of_the_name():
    assert possible_owners("Widget", "widget.example", own_site(), ["Copyrights 2024 Widget Technologies, LLC"]) == []


def test_forwarding_and_registration_are_one_owner():
    [p] = possible_owners("Widget", "widget.example", forwarded("https://www.globex.com/widget", "globex.com"),
                          ["Globex Corporation"])
    assert (p.organisation, p.domain, p.confidence) == ("Globex Corporation", "globex.com", "high")


def test_name_with_an_initial():
    from structurefinder.sources.website import _clean_name
    assert _clean_name("John D. Globex ") == "John D. Globex"
    assert _clean_name("Globex Group. We make widgets") == "Globex Group"


@pytest.mark.parametrize("short,org,yes", [
    ("gfe", "Globex Food Enterprises, Inc.", True), ("globfood", "Globex Food Enterprises", True),
    ("gfm", "Globex-Foods-Midwest Company", True), ("gca", "Globes & Gears Clubs of America", True),
    ("widget", "Globex Corporation", False), ("gx", "Acme Gears Xavier", False), ("g", "Globex", False),
])
def test_abbreviates(short, org, yes):
    assert abbreviates(short, org) is yes


@pytest.mark.parametrize("snippet,found", [
    ("Widget Tools, a subsidiary of Globex Corporation, makes tools", True),
    ("Joe Doe was a director of Initech India, a subsidiary of Globex Corporation", False),
])
def test_statement_must_be_about_the_company(snippet, found):
    url = "https://widget.example/about"
    site = SiteInfo(domain="widget.example", reachable=True, final_url=url, final_domain="widget.example",
                    parent_statements=[("Globex Corporation", "subsidiary-of", snippet, url)])
    got = possible_owners("Widget Tools", "widget.example", site, [])
    assert [p.confidence for p in got] == (["medium"] if found else [])


def test_registration_counts_without_the_website():
    [p] = possible_owners("Widget", "widget.example", SiteInfo(domain="widget.example"), ["Globex Corporation"])
    assert (p.organisation, p.confidence) == ("Globex Corporation", "low")


@pytest.mark.parametrize("registrant,owner", [("John Quincy Doe", False), ("Globex Manufacturing", True), ("Bolt & Nut", True)])
def test_a_private_registrant_is_not_reported(registrant, owner):
    got = possible_owners("Widget", "widget.example", own_site(), [registrant])
    assert [p.organisation for p in got] == ([registrant] if owner else [])
