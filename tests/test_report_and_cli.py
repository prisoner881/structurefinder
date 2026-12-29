import csv
import io
import json

import pytest

from structurefinder import cli, report
from structurefinder.models import (NOTICE_NO_DOMAIN, PARENT, SUBSIDIARY, BrandDomain, BrandOrigin, DomainFinding,
                                    Entity, Evidence, OrgRef, Relationship)
from structurefinder.pipeline import Result
from structurefinder.resolve import Resolution


def make_result():
    entity = Entity(org=OrgRef("Acme Parent, Inc.", lei="L0", jurisdiction="US-DE"), domains=["acme.com"],
                    anchors=["domain:wikidata-website"], sources=["gleif", "wikidata"])
    ev = Evidence("sec", "sec:exhibit21", "A", "Listed in Exhibit 21", url="https://sec.example/ex21")
    with_domain = Relationship(SUBSIDIARY, OrgRef("Acme Labs LLC"), ["unspecified"], "high", [ev], True,
                               domain_status="found",
                               domains=[DomainFinding("acmelabs.com", "guessed-and-verified", ["same tenant"])])
    no_domain = Relationship(SUBSIDIARY, OrgRef("Acme Holdings B.V.", jurisdiction="NL"), ["direct"], "high", [ev],
                             True, domain_status="not_found", domain_notice=NOTICE_NO_DOMAIN)
    rejected = Relationship(PARENT, OrgRef("Rumoured Parent"), ["unspecified"], None, [ev], False,
                            reason="supported only by a single tier-B source (wikidata)")
    return Result(input={"name": None, "domain": "acme.com"},
                  resolution=Resolution(status="resolved", entity=entity),
                  parents=[rejected], subsidiaries=[with_domain, no_domain],
                  brand_domains=[BrandDomain("acmeapp.com", ["Acme App"], [BrandOrigin("wikidata", "owned")],
                                             ["domain registered to Acme Parent, Inc. (RDAP)"], "high")],
                  brand_domains_unconfirmed=[BrandDomain("acmeold.com", ["Acme Old"], [], [], None,
                                                         "no independent confirmation")],
                  parent_status={"status": "none_found"}, sources={"gleif": "ok"}, generated_at="2026-11-27T00:00:00Z")


def test_json_report():
    d = json.loads(report.to_json(make_result()))
    assert d["is_subsidiary"] is False and d["parents"] == []
    assert d["is_parent"] is True
    subs = {s["name"]: s for s in d["subsidiaries"]}
    assert subs["Acme Labs LLC"]["domain"] == "acmelabs.com"
    assert subs["Acme Holdings B.V."]["domain"] is None
    assert subs["Acme Holdings B.V."]["domain_notice"] == "Domain could not be obtained."
    assert "unconfirmed" not in d
    d2 = json.loads(report.to_json(make_result(), show_unconfirmed=True))
    assert d2["unconfirmed"]["parents"][0]["name"] == "Rumoured Parent"


def test_no_subsidiary_found_is_not_known_rather_than_none():
    r = make_result()
    assert json.loads(report.to_json(r))["subsidiary_status"]["status"] in ("filed_list", "partial")
    r.subsidiaries = []
    d = json.loads(report.to_json(r))
    assert d["is_parent"] is None and d["subsidiary_status"]["status"] == "not_known"
    assert "NOT KNOWN" in report.to_text(r)


def test_text_report_mentions_missing_domain():
    text = report.to_text(make_result())
    assert "Acme Holdings B.V." in text and "Domain could not be obtained." in text
    assert "Rumoured Parent" not in text


def test_csv_report():
    rows = [r for r in csv.DictReader(io.StringIO(report.to_csv(make_result()))) if r["relation"] == "subsidiary"]
    assert [r["name"] for r in rows] == ["Acme Labs LLC", "Acme Holdings B.V."]
    assert rows[1]["domain"] == "" and rows[1]["domain_notice"] == "Domain could not be obtained."


def test_cli_requires_name_or_domain():
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2


def test_brand_domains_in_reports():
    d = json.loads(report.to_json(make_result()))
    assert d["brand_domains"][0]["domain"] == "acmeapp.com" and d["summary"]["brand_domains"] == 1
    assert d["summary"]["unconfirmed_brand_domains"] == 1
    assert json.loads(report.to_json(make_result(), True))["unconfirmed"]["brand_domains"][0]["domain"] == "acmeold.com"
    text = report.to_text(make_result())
    assert "3. Brand/product domains" in text and "acmeapp.com" in text and "acmeold.com" not in text
    rows = list(csv.DictReader(io.StringIO(report.to_csv(make_result()))))
    assert rows[-1]["relation"] == "brand-domain" and rows[-1]["domain"] == "acmeapp.com"


def test_related_domains_in_reports():
    from structurefinder.attribution import Attribution
    from structurefinder.related import RelatedDomain, RelatedInput
    res = make_result()
    ri = RelatedInput()
    rd = RelatedDomain("acme-old.com", sources=["domainfinder df.json (score 90)"], registrant_org="Acme Parent, Inc.",
                       score=90)
    ri.add(rd)
    res.related = ri
    res.attributions = [Attribution("acme-old.com", "entity", "Acme Parent, Inc.",
                                    "registrant names the entity (Acme Parent, Inc.)", rd)]
    d = json.loads(report.to_json(res))
    assert d["related_domains"]["total"] == 1 and d["related_domains"]["by_attribution"] == {"entity": 1}
    assert d["related_domains"]["attribution"][0]["domainfinder_score"] == 90
    assert "4. Related domains supplied: 1" in report.to_text(res)
    rows = list(csv.DictReader(io.StringIO(report.to_csv(res))))
    assert any(r["relation"] == "related-domain:entity" and r["domain"] == "acme-old.com" for r in rows)


def test_research_list_needs_tier_a_and_two_source_families():
    from structurefinder.aggregate import needs_domain_research
    sec = Evidence("sec", "sec:exhibit21", "A", "Listed in Exhibit 21")
    gleif = Evidence("gleif", "gleif:direct-child-relationship", "A", "GLEIF parent")
    wd = Evidence("wikidata", "wikidata:P355", "B", "has subsidiary")
    hint = Evidence("website", "website:link", "C", "linked from the site")

    def sub(evidence, confidence="high", domains=(), accepted=True):
        return Relationship(SUBSIDIARY, OrgRef("Acme Example GmbH"), ["direct"], confidence, list(evidence), accepted,
                            domains=list(domains))
    assert needs_domain_research(sub([sec, gleif]))
    assert needs_domain_research(sub([gleif, wd]))
    assert not needs_domain_research(sub([sec]))                       # one source family only
    assert not needs_domain_research(sub([sec, hint]))                 # a tier-C hint does not count
    assert not needs_domain_research(sub([wd, Evidence("website", "w", "B", "s")], confidence="medium"))
    assert not needs_domain_research(sub([sec, gleif], domains=[DomainFinding("acmeexample.com", "m", [])]))
    assert not needs_domain_research(sub([sec, gleif], accepted=False))
    parent = Relationship(PARENT, OrgRef("Acme Top"), ["direct"], "high", [sec, gleif], True)
    assert not needs_domain_research(parent)


def test_research_list_in_every_output():
    result = make_result()
    gleif = Evidence("gleif", "gleif:direct-child-relationship", "A", "GLEIF parent")
    result.subsidiaries[1].evidence.append(gleif)          # Acme Holdings B.V.: SEC + GLEIF, no domain
    d = json.loads(report.to_json(result))
    assert d["summary"]["research_needed"] == 1
    listed = d["research_needed"]["subsidiaries_without_domain"]
    assert [x["name"] for x in listed] == ["Acme Holdings B.V."]
    assert listed[0]["source_families"] == ["gleif", "sec"] and "further research" in d["research_needed"]["note"]
    text = report.to_text(result)
    assert "5. Needs further research" in text and "Acme Holdings B.V. [NL]  (sources: gleif, sec)" in text
    rows = {r["name"]: r for r in csv.DictReader(io.StringIO(report.to_csv(result))) if r["relation"] == "subsidiary"}
    assert rows["Acme Holdings B.V."]["needs_research"] == "yes" and rows["Acme Labs LLC"]["needs_research"] == ""
    # one source family only: nothing listed
    d = json.loads(report.to_json(make_result()))
    assert d["summary"]["research_needed"] == 0 and d["research_needed"]["subsidiaries_without_domain"] == []
