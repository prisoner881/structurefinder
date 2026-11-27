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
