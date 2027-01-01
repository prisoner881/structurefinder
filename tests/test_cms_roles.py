"""CMS "All Owners" data: lenders and managers are listed with percentages too, but own nothing."""
from types import SimpleNamespace

import pytest

from structurefinder.collect import PARENT, SUBSIDIARY, Collector
from structurefinder.models import TIER_A, TIER_B, OrgRef
from structurefinder.sources.cms import _row


def rows(*roles):
    return [_row("hospital", {"ORGANIZATION NAME": "Widget Clinic LLC", "ASSOCIATE ID": "1",
                              "ORGANIZATION NAME - OWNER": "Acme Corp", "ASSOCIATE ID - OWNER": "2",
                              "ROLE TEXT - OWNER": role, "PERCENTAGE OWNERSHIP": pct}) for role, pct in roles]


def relations(data):
    """What the collector adds as (kind, tier), once as the owner and once as the provider."""
    out = []
    me = SimpleNamespace(
        entity=SimpleNamespace(org=OrgRef(name="Acme Corp")),
        svc=SimpleNamespace(cms=SimpleNamespace(owned_by=lambda n: data, owners_of=lambda n: data)),
        add=lambda kind, rel, org, ev: out.append((kind, ev.tier)))
    Collector.cms_relations(me)
    return out


@pytest.mark.parametrize("role", [
    "5% OR GREATER SECURITY INTEREST", "5% OR GREATER MORTGAGE INTEREST", "OPERATIONAL/MANAGERIAL CONTROL",
    "MANAGING CONTROL - GOVERNING BODY", "TRUSTEE OF THE SNF", "CORPORATE DIRECTOR", "OTHER", ""])
def test_lenders_and_managers_are_not_owners(role):
    assert relations(rows((role, "100"))) == []


@pytest.mark.parametrize("role,pct,tier", [
    ("5% OR GREATER DIRECT OWNERSHIP INTEREST", "100", TIER_A),
    ("INDIRECT OWNERSHIP INTEREST", "51", TIER_A),
    ("GENERAL PARTNERSHIP INTEREST", "60", TIER_A),
    ("DIRECT OWNERSHIP INTEREST", "50", TIER_B),
    ("5% OR GREATER DIRECT OWNERSHIP INTEREST", "", TIER_B),
    ("LIMITED PARTNERSHIP INTEREST", "99", TIER_B)])
def test_ownership_roles(role, pct, tier):
    assert relations(rows((role, pct))) == [(SUBSIDIARY, tier), (PARENT, tier)]


def test_a_loan_or_a_post_does_not_hide_the_ownership_row():
    data = rows(("OPERATIONAL/MANAGERIAL CONTROL", ""), ("5% OR GREATER MORTGAGE INTEREST", "75"),
                ("5% OR GREATER DIRECT OWNERSHIP INTEREST", "100"))
    assert relations(data) == [(SUBSIDIARY, TIER_A), (PARENT, TIER_A)]


@pytest.mark.parametrize("name,public", [
    ("WIDGET MEMORIAL HOSPITAL DISTRICT", True), ("Acme County Hospital Authority", True), ("COUNTY OF ACME", True),
    ("ACME COUNTY HOSPITAL DISTRICT NO. 2", True), ("ACME COUNTY", True),
    ("ACME COUNTY HMA LLC", False), ("Rehabilitation Hospital of Acme County, LLC", False),
    ("DISTRICT HEALTH CARE INC", False), ("City of Hope Widgets LLC", False), ("WIDGET CLINIC LLC", False)])
def test_a_public_licence_holder_is_not_a_subsidiary(name, public):
    data = rows(("5% OR GREATER DIRECT OWNERSHIP INTEREST", "100"))
    data[0].provider = name
    assert [k for k, _ in relations(data)] == ([PARENT] if public else [SUBSIDIARY, PARENT])
