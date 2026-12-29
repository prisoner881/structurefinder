from structurefinder.names import canonical
from structurefinder.sources.website import SiteInfo, extract

PAGE = """
<html><head>
<script type="application/ld+json">
{"@context": "https://schema.org", "@type": "Organization", "name": "Acme",
 "legalName": "Acme Widgets, Inc.",
 "parentOrganization": {"@type": "Organization", "name": "Globex Corporation"},
 "subOrganization": [{"@type": "Organization", "name": "Acme Labs LLC"}],
 "sameAs": ["https://www.wikidata.org/wiki/Q12345", "https://twitter.com/acme"]}
</script></head>
<body>
<p>Acme Widgets, Inc. is a wholly-owned subsidiary of Globex Corporation.</p>
<p>Formerly a subsidiary of Initech LLC.</p>
<p>A Berkshire Hathaway Company</p>
<p>Acme UK Limited. Registered in England and Wales. Company No. 01234567.</p>
<a href="/legal/imprint">Imprint</a> <a href="https://other.example/terms">Terms</a>
<footer>&copy; 2026 Acme Widgets, Inc. All rights reserved.</footer>
</body></html>
"""


def test_extract_facts():
    info = SiteInfo(domain="acme.com", final_domain="acme.com", pages=["https://acme.com/"])
    text, links = extract(PAGE, "https://acme.com/", info)
    parents = {(n, m) for n, m, _s, _u in info.parent_statements}
    assert ("Globex Corporation", "jsonld-parentOrganization") in parents
    assert ("Globex Corporation", "subsidiary-of") in parents
    assert ("Berkshire Hathaway", "a-x-company") in parents
    assert not any(n.startswith("Initech") for n, _m in parents)  # negated ("Formerly")
    assert [n for n, _ in info.sub_organizations] == ["Acme Labs LLC"]
    assert [q for q, _ in info.wikidata_qids] == ["Q12345"]
    assert [n for n, _ in info.uk_company_numbers] == ["01234567"]
    legal = {(canonical(n), how) for n, how, _ in info.legal_names}
    assert ("acme widgets inc", "jsonld-legalName") in legal
    assert ("acme widgets inc", "copyright") in legal
    assert links == ["https://acme.com/legal/imprint"]  # off-site links ignored


TRUIST_LIKE = """
<html><head>
<script type="application/ld+json">
{"@context": "https://schema.org", "@type": ["BankOrCreditUnion", "Corporation"], "name": "Truist",
 "subOrganization": [
   {"@type": ["BankOrCreditUnion", "Corporation"], "name": "Truist Bank Headquarters",
    "@id": "https://www.truist.com/branch/nc/charlotte/28202/214-n-tryon-st-ste-3/#Branch",
    "address": {"@type": "PostalAddress", "streetAddress": "214 N Tryon St"},
    "geo": {"@type": "GeoCoordinates", "latitude": 35.2, "longitude": -80.8}},
   {"@type": "Organization", "name": "Downtown Office", "url": "https://www.truist.com/about"},
   {"@type": "Corporation", "name": "Truist Securities, Inc.", "legalName": "Truist Securities, Inc."}
 ]}
</script></head>
<body>
<p>Zelle and the Zelle related marks are wholly owned by Early Warning Services, LLC and are used herein under license.</p>
<p>Truist Leasing Corp. is a wholly-owned subsidiary of Truist Financial Corporation.</p>
</body></html>
"""


def test_trademark_notices_and_places_are_ignored():
    info = SiteInfo(domain="truist.com", final_domain="truist.com", pages=["https://www.truist.com/"])
    extract(TRUIST_LIKE, "https://www.truist.com/", info)
    parents = {n for n, _m, _s, _u in info.parent_statements}
    assert not any(n.startswith("Early Warning") for n in parents)   # trademark notice
    assert "Truist Financial Corporation" in parents                  # a real statement still counts
    subs = [n for n, _ in info.sub_organizations]
    assert subs == ["Truist Securities, Inc."]                        # branch and office dropped


def test_jsonld_names_are_unescaped():
    page = ('<html><head><script type="application/ld+json">{"@type": "Organization", '
            '"name": "The Fishin&#039; Co."}</script></head><body>'
            '<footer>&copy; 2026 The Fishin\' Company. All rights reserved.</footer></body></html>')
    info = SiteInfo(domain="fishinco.com", pages=["https://fishincompany.com/"])
    extract(page, "https://fishincompany.com/", info)
    got = {(n, how) for n, how, _ in info.legal_names}
    assert ("The Fishin' Co.", "jsonld-name") in got
    assert canonical("The Fishin' Co.") == canonical("The Fishin' Company")


def test_malformed_link_is_skipped_and_the_page_kept():
    info = SiteInfo(domain="acme.com")
    page = '<a href="http://[link]">x</a><a href="/legal/terms">Terms of Use</a><p>&copy; 2026 Acme Corporation</p>'
    text, links = extract(page, "https://acme.com/", info)
    assert "Acme Corporation" in text and links == ["https://acme.com/legal/terms"]
