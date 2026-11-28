from datetime import datetime, timezone

from structurefinder.models import TIER_A, TIER_B
from structurefinder.sources.gleif import orgref_from_record, record_is_live, relationship_tier

NOW = datetime(2026, 11, 27, tzinfo=timezone.utc)


def rel(level="FULLY_CORROBORATED", status="ACTIVE", reg_status="PUBLISHED", updated="2026-01-01T00:00:00Z",
        end=None):
    period = {"type": "RELATIONSHIP_PERIOD", "startDate": "2020-01-01T00:00:00Z"}
    if end:
        period["endDate"] = end
    return {"attributes": {
        "relationship": {"status": status, "periods": [period]},
        "registration": {"status": reg_status, "corroborationLevel": level, "lastUpdateDate": updated}}}


def test_relationship_tiers():
    assert relationship_tier(rel(), NOW)[0] == TIER_A
    assert relationship_tier(rel("PARTIALLY_CORROBORATED"), NOW)[0] == TIER_A
    assert relationship_tier(rel("ENTITY_SUPPLIED_ONLY"), NOW)[0] == TIER_B
    assert relationship_tier(rel(status="INACTIVE"), NOW)[0] is None
    assert relationship_tier(rel(reg_status="RETIRED"), NOW)[0] is None
    assert relationship_tier(rel(end="2025-01-01T00:00:00Z"), NOW)[0] is None


def test_lapsed_and_stale_relationships_are_downgraded():
    assert relationship_tier(rel(reg_status="LAPSED", updated="2026-04-01T00:00:00Z"), NOW)[0] == TIER_A
    assert relationship_tier(rel(reg_status="LAPSED", updated="2022-01-01T00:00:00Z"), NOW)[0] == TIER_B
    assert relationship_tier(rel("ENTITY_SUPPLIED_ONLY", reg_status="LAPSED", updated="2022-01-01T00:00:00Z"),
                             NOW)[0] is None


def test_orgref_from_record_maps_companies_house_number():
    rec = {"id": "LEI1", "attributes": {"lei": "LEI1", "entity": {
        "legalName": {"name": "ACME UK LIMITED"}, "otherNames": [{"name": "Acme"}],
        "transliteratedOtherNames": [], "jurisdiction": "GB", "status": "ACTIVE",
        "registeredAt": {"id": "RA000585"}, "registeredAs": "1234567"},
        "registration": {"status": "ISSUED"}}}
    org = orgref_from_record(rec)
    assert org.lei == "LEI1" and org.ch_number == "01234567" and org.jurisdiction == "GB"
    assert org.other_names == ["Acme"]
    assert record_is_live(rec)
    rec["attributes"]["registration"]["status"] = "MERGED"
    assert not record_is_live(rec)


def test_clean_sec_name():
    from structurefinder.sources.sec import clean_sec_name
    assert clean_sec_name("WELLS FARGO & COMPANY/MN") == "WELLS FARGO & COMPANY"
    assert clean_sec_name("BROADCOM CORP /CA/") == "BROADCOM CORP"
    assert clean_sec_name("XYZ HOLDINGS INC /NEW/") == "XYZ HOLDINGS INC"
    assert clean_sec_name("Meta Platforms, Inc.") == "Meta Platforms, Inc."
    assert clean_sec_name("AT&T INC.") == "AT&T INC."


def test_current_self_reported():
    from structurefinder.sources.gleif import is_current_self_reported
    assert is_current_self_reported(rel("ENTITY_SUPPLIED_ONLY", updated="2026-06-01T00:00:00Z"), NOW)
    assert not is_current_self_reported(rel("ENTITY_SUPPLIED_ONLY", updated="2024-06-01T00:00:00Z"), NOW)  # stale
    assert not is_current_self_reported(rel("ENTITY_SUPPLIED_ONLY", reg_status="LAPSED"), NOW)
    assert not is_current_self_reported(rel("FULLY_CORROBORATED"), NOW)  # already tier A
    assert not is_current_self_reported(rel("ENTITY_SUPPLIED_ONLY", status="INACTIVE"), NOW)
