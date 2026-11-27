import csv
import io
import json

import pytest

from structurefinder import cli, report
from structurefinder.models import (NOTICE_NO_DOMAIN, PARENT, SUBSIDIARY, DomainFinding, Entity, Evidence,
                                    OrgRef, Relationship)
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


def test_text_report_mentions_missing_domain():
    text = report.to_text(make_result())
    assert "Acme Holdings B.V." in text and "Domain could not be obtained." in text
    assert "Rumoured Parent" not in text


def test_csv_report():
    rows = list(csv.DictReader(io.StringIO(report.to_csv(make_result()))))
    assert [r["name"] for r in rows] == ["Acme Labs LLC", "Acme Holdings B.V."]
    assert rows[1]["domain"] == "" and rows[1]["domain_notice"] == "Domain could not be obtained."


def test_cli_requires_name_or_domain():
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2
