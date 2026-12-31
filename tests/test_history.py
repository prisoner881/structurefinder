import json
from datetime import date

import pytest

from structurefinder.affiliation import possible_owners
from structurefinder.history import History
from structurefinder.related import RelatedDomain, RelatedInput
from structurefinder.sources.website import SiteInfo

TODAY = date(2027, 1, 1)


def reg(org, seen="2026-12-01"):
    return {"kind": "registrant", "organisation": org, "seen": seen}


def cert(org, until="2027-06-01", seen="2026-12-01"):
    return {"kind": "certificate", "organisation": org, "seen": seen, "valid_until": until}


def holder(*facts):
    return History({"acme.com": list(facts)}, TODAY).holder("acme.com")


def test_registrant_comes_before_a_certificate_and_the_newest_counts():
    h = holder(cert("Hooli Hosting Corp."), reg("Initech Inc.", "2025-12-01"), reg("Globex Inc."))
    assert (h.organisation, h.kind, h.current) == ("Globex Inc.", "registrant", True)


def test_certificates_must_agree():
    assert holder(cert("Globex Inc."), cert("Globex")).organisation.startswith("Globex")
    assert holder(cert("Globex Inc."), cert("Initech Inc.")) is None
    # an expired one of a former owner does not count against a valid one
    assert holder(cert("Globex Inc."), cert("Initech Inc.", "2026-02-01")).organisation == "Globex Inc."


def test_old_facts_are_leads_and_very_old_ones_are_nothing():
    assert holder(reg("Globex Inc.", "2025-06-01")).current is False
    assert holder(cert("Globex Inc.", "2026-06-01")).current is False
    assert holder(reg("Globex Inc.", "2024-06-01")) is None
    assert holder(cert("Globex Inc.", "2024-06-01")) is None


@pytest.mark.parametrize("name", ["Domains By Proxy, LLC", "Cloudflare, Inc.", "MarkMonitor Inc.", "HugeDomains.com",
                                  "CSC Digital Brand Services SAS", "TurnCommerce, Inc. DBA NameBright.com", "", None])
def test_privacy_services_and_providers_are_no_holders(name):
    assert holder(reg(name)) is None


def test_bad_dates_and_unknown_domains_are_ignored():
    assert holder({"kind": "registrant", "organisation": "Globex Inc.", "seen": "?"}) is None
    assert holder({"kind": "certificate", "organisation": "Globex Inc.", "seen": "2026-12-01"}) is None
    assert History({}, TODAY).holder("acme.com") is None and History({}, TODAY).holder(None) is None


def test_load(tmp_path):
    p = tmp_path / "h.json"
    p.write_text(json.dumps({"format": 1, "domains": {"acme.com": [reg("Globex Inc.")], "www.acme.org": [reg("X Inc.")]}}))
    h = History.load(str(p))
    assert list(h.facts) == ["acme.com"]        # facts about host names say nothing about the domain
    p.write_text("[]")
    with pytest.raises(ValueError):
        History.load(str(p))


def test_fill_leaves_todays_names_alone_and_uses_current_facts_only():
    ri = RelatedInput()
    for d, r in (("a.com", None), ("b.com", "Initech Inc."), ("c.com", None), ("d.com", "Domains By Proxy, LLC")):
        ri.add(RelatedDomain(domain=d, registrant_org=r))
    h = History({"a.com": [reg("Globex Inc.")], "b.com": [reg("Globex Inc.")], "c.com": [reg("Globex Inc.", "2025-06-01")],
                 "d.com": [cert("Globex Inc.")]}, TODAY)
    assert h.fill(ri) == 2
    assert ri.domains["a.com"].operator() == ("Globex Inc.", "registrant")
    assert "earlier scan (last seen 2026-12-01)" in ri.domains["a.com"].sources[-1]
    assert ri.domains["b.com"].operator() == ("Initech Inc.", "registrant")
    assert ri.domains["c.com"].operator() is None
    assert ri.domains["d.com"].operator() == ("Globex Inc.", "certificate")


def test_an_earlier_holder_is_a_possible_owner_with_its_date():
    site = SiteInfo(domain="acme.com")
    old = holder(reg("Globex Holdings Inc."))
    (o,) = possible_owners("Acme", "acme.com", site, [old.organisation], old)
    assert o.organisation == "Globex Holdings Inc." and o.confidence == "low"
    assert "an earlier scan (last seen 2026-12-01) found acme.com registered to" in o.evidence[0][1]
    # the company's own earlier registration names no owner
    own = holder(reg("Acme Widgets Inc."))
    assert possible_owners("Acme", "acme.com", site, [own.organisation], own) == []
    # today's sources name the company itself: an earlier other holder is a former owner
    assert possible_owners("Acme", "acme.com", site, ["Acme Widgets Inc."], old) == []
