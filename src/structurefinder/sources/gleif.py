"""GLEIF LEI data, including Level 2 ("who owns whom") relationship records.

Relationships in GLEIF are accounting-consolidation relationships (the parent
consolidates the child under IFRS / US GAAP), which is exactly the notion of
parent/subsidiary this tool reports.  API docs: https://api.gleif.org/docs
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .. import jurisdictions, names
from ..context import Context
from ..models import TIER_A, TIER_B, OrgRef

BASE = "https://api.gleif.org/api/v1"
ACCEPT = {"Accept": "application/vnd.api+json"}
COMPANIES_HOUSE_RA = "RA000585"

BAD_LEI_STATUSES = {"RETIRED", "ANNULLED", "CANCELLED", "DUPLICATE", "MERGED"}
BAD_RR_STATUSES = {"RETIRED", "ANNULLED", "DUPLICATE", "TRANSFERRED"}
STRONG_CORROBORATION = {"FULLY_CORROBORATED", "PARTIALLY_CORROBORATED"}
STALE_AFTER = timedelta(days=730)

# Reporting-exception reasons meaning "there is no corporate parent".
# (NON_CONSOLIDATING means a controlling entity exists but does not prepare
# consolidated accounts, so it is *not* in this set.)
NO_PARENT_REASONS = {"NATURAL_PERSONS", "NO_KNOWN_PERSON"}


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def record_is_live(record: dict) -> bool:
    attrs = record.get("attributes", {})
    if attrs.get("entity", {}).get("status") == "INACTIVE":
        return False
    return attrs.get("registration", {}).get("status") not in BAD_LEI_STATUSES


def orgref_from_record(record: dict) -> OrgRef:
    attrs = record["attributes"]
    ent = attrs["entity"]
    others = [o.get("name") for o in ent.get("otherNames", []) + ent.get("transliteratedOtherNames", [])]
    ch_number = None
    if (ent.get("registeredAt") or {}).get("id") == COMPANIES_HOUSE_RA and ent.get("registeredAs"):
        ch_number = ent["registeredAs"].strip().upper().zfill(8)
    return OrgRef(
        name=ent["legalName"]["name"],
        lei=attrs.get("lei") or record.get("id"),
        ch_number=ch_number,
        jurisdiction=jurisdictions.normalize_gleif_jurisdiction(ent.get("jurisdiction")),
        other_names=[o for o in others if o],
    )


def relationship_tier(rel: dict, now: datetime | None = None) -> tuple[str | None, str]:
    """Evidence tier for a GLEIF relationship record, or (None, reason) to discard it."""
    now = now or datetime.now(timezone.utc)
    attrs = rel.get("attributes", {})
    r = attrs.get("relationship", {})
    reg = attrs.get("registration", {})
    if r.get("status") != "ACTIVE":
        return None, "relationship is not active"
    if reg.get("status") in BAD_RR_STATUSES:
        return None, f"relationship record status {reg.get('status')}"
    for period in r.get("periods") or []:
        if period.get("type") == "RELATIONSHIP_PERIOD":
            end = _parse_dt(period.get("endDate"))
            if end and end < now:
                return None, "relationship period has ended"
    tier = TIER_A if reg.get("corroborationLevel") in STRONG_CORROBORATION else TIER_B
    note = f"corroboration {reg.get('corroborationLevel')}"
    if reg.get("status") == "LAPSED":
        updated = _parse_dt(reg.get("lastUpdateDate"))
        if updated and now - updated > STALE_AFTER:
            if tier == TIER_B:
                return None, "lapsed and stale entity-supplied relationship"
            tier = TIER_B
            note += "; record lapsed and not updated for over two years"
    return tier, note


CURRENT_WITHIN = timedelta(days=548)  # ~18 months


def is_current_self_reported(rel: dict, now: datetime | None = None) -> bool:
    """A self-reported (not corroborated) GLEIF relationship that is current:
    active, published (not lapsed) and updated within the last 18 months.
    Such a link is accepted on its own at medium confidence."""
    now = now or datetime.now(timezone.utc)
    attrs = rel.get("attributes", {})
    reg = attrs.get("registration", {})
    if attrs.get("relationship", {}).get("status") != "ACTIVE":
        return False
    if reg.get("corroborationLevel") in STRONG_CORROBORATION or reg.get("status") != "PUBLISHED":
        return False
    updated = _parse_dt(reg.get("lastUpdateDate"))
    return bool(updated) and now - updated <= CURRENT_WITHIN


class Gleif:
    family = "gleif"

    def __init__(self, ctx: Context):
        self.ctx = ctx

    def _get(self, path: str, params: dict | None = None) -> dict | None:
        resp = self.ctx.http.get(BASE + path, params=params, headers=ACCEPT)
        if resp.status == 404:
            self.ctx.mark(self.family, "ok")
            return None
        if not resp.ok:
            self.ctx.error(self.family, f"{path}: {resp.describe()}")
            return None
        try:
            data = resp.json()
        except ValueError:
            self.ctx.error(self.family, f"{path}: invalid JSON")
            return None
        self.ctx.mark(self.family, "ok")
        return data

    def record(self, lei: str) -> dict | None:
        data = self._get(f"/lei-records/{lei}")
        return data.get("data") if data else None

    def search_by_name(self, name: str, limit: int = 30, quick: bool = False) -> list[dict]:
        """Live LEI records whose legal or other name matches ``name``
        (``quick``: legal-name filter only, one request)."""
        found: dict[str, dict] = {}
        filters = ("filter[entity.legalName]",) if quick else (
            "filter[entity.legalName]", "filter[entity.names]", "filter[fulltext]")
        for flt in filters:
            data = self._get("/lei-records", {flt: name, "page[size]": limit})
            for rec in (data or {}).get("data", []):
                found.setdefault(rec["id"], rec)
        out = []
        for rec in found.values():
            if not record_is_live(rec):
                continue
            ref = orgref_from_record(rec)
            if names.any_names_match([name], ref.all_names()):
                out.append(rec)
        return out

    def search_by_registration(self, number: str, country: str | None = None) -> list[dict]:
        variants = {number, number.lstrip("0")} - {""}
        out = {}
        for v in variants:
            data = self._get("/lei-records", {"filter[entity.registeredAs]": v, "page[size]": 20})
            for rec in (data or {}).get("data", []):
                juris = rec["attributes"]["entity"].get("jurisdiction") or ""
                if country and jurisdictions.country_of(juris) != country:
                    continue
                if record_is_live(rec):
                    out[rec["id"]] = rec
        return list(out.values())

    # -- relationships ---------------------------------------------------
    def parent(self, lei: str, level: str) -> tuple[dict | None, dict | None, dict | None]:
        """Return (parent record, relationship record, reporting exception) for
        ``level`` in {"direct", "ultimate"}."""
        rel = self._get(f"/lei-records/{lei}/{level}-parent-relationship")
        rel = rel.get("data") if rel else None
        if rel:
            parent_lei = rel["attributes"]["relationship"]["endNode"]["id"]
            return self.record(parent_lei), rel, None
        exc = self._get(f"/lei-records/{lei}/{level}-parent-reporting-exception")
        return None, None, (exc.get("data") if exc else None)

    def _paginate(self, path: str, max_items: int) -> list[dict]:
        out: list[dict] = []
        page = 1
        while len(out) < max_items:
            data = self._get(path, {"page[size]": 200, "page[number]": page})
            if not data:
                break
            out.extend(data.get("data", []))
            pag = data.get("meta", {}).get("pagination", {})
            if page >= pag.get("lastPage", 1):
                break
            page += 1
        return out[:max_items]

    def children(self, lei: str, level: str, max_items: int) -> list[tuple[dict, dict]]:
        """(child record, relationship record) pairs for ``level`` in {"direct", "ultimate"}."""
        records = {r["id"]: r for r in self._paginate(f"/lei-records/{lei}/{level}-children", max_items)}
        rels = self._paginate(f"/lei-records/{lei}/{level}-child-relationships", max_items)
        pairs = []
        for rel in rels:
            child = rel["attributes"]["relationship"]["startNode"]["id"]
            if child in records:
                pairs.append((records[child], rel))
        return pairs


def reporting_exception_summary(exc: dict | None) -> dict | None:
    if not exc:
        return None
    a = exc.get("attributes", {})
    return {"category": a.get("category"), "reason": a.get("reason"),
            "no_parent": a.get("reason") in NO_PARENT_REASONS}
