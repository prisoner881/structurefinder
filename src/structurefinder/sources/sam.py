"""SAM.gov Entity Management API: owners reported by US federal contractors.

Entities registering in SAM.gov (the System for Award Management) state
their immediate and highest-level owner (FAR 52.204-17 / 52.212-3), with the
owner's legal name and CAGE code.  The data is self-reported, so it counts
as one tier-B source family (``sam``).  Only parents can be read with a
public key: there is no "owned by" search.

Dormant unless ``STRUCTUREFINDER_SAM_KEY`` / ``--sam-key`` is set.  A
non-federal personal key without a SAM.gov role allows **10 requests per
day**, so a run makes at most one or two requests and answers are kept in
a local cache for 30 days (the key itself is never written to disk).
API: https://open.gsa.gov/api/entity-api/
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .. import jurisdictions, names
from ..context import Context

URL = "https://api.sam.gov/entity-information/v4/entities"
SECTIONS = "entityRegistration,coreData,integrityInformation"
FALLBACK_SECTIONS = "entityRegistration,coreData"
CACHE_DAYS = 30


@dataclass
class SamOwner:
    name: str
    level: str                 # "immediate" | "highest"
    cage: str | None = None
    uei: str | None = None
    country: str | None = None


@dataclass
class SamEntity:
    name: str
    uei: str | None
    cage: str | None
    status: str | None
    country: str | None
    state: str | None
    url: str | None
    owners: list[SamOwner]

    @property
    def jurisdiction(self) -> str | None:
        if self.country in ("USA", "US") and self.state:
            return f"US-{self.state}"
        return jurisdictions.normalize_jurisdiction(self.country) if self.country else None


def _owner(d, level: str) -> SamOwner | None:
    if not isinstance(d, dict):
        return None
    n = (d.get("legalBusinessName") or "").strip()
    if not n or n.upper() in ("N/A", "NONE", "NOT APPLICABLE"):
        return None
    addr = d.get("physicalAddress") or {}
    return SamOwner(name=n, level=level, cage=d.get("cageCode") or None, uei=d.get("ueiSAM") or None,
                    country=addr.get("countryCode") if isinstance(addr, dict) else None)


def parse_entities(payload: dict) -> list[SamEntity]:
    out = []
    for e in payload.get("entityData") or []:
        reg = e.get("entityRegistration") or {}
        core = e.get("coreData") or {}
        addr = core.get("physicalAddress") or {}
        info = core.get("entityInformation") or {}
        owners: list[SamOwner] = []
        rel = (e.get("integrityInformation") or {}).get("corporateRelationships") or {}
        hier = core.get("entityHierarchyInformation") or {}
        for d, level in ((rel.get("immediateOwner"), "immediate"), (rel.get("highestOwner"), "highest"),
                         (hier.get("immediateParentEntity"), "immediate"),
                         (hier.get("ultimateParentEntity"), "highest")):
            o = _owner(d, level)
            if o and not any(names.canonical(x.name) == names.canonical(o.name) and x.level == o.level for x in owners):
                owners.append(o)
        out.append(SamEntity(name=reg.get("legalBusinessName") or "", uei=reg.get("ueiSAM"), cage=reg.get("cageCode"),
                             status=reg.get("registrationStatus"), country=addr.get("countryCode"),
                             state=addr.get("stateOrProvinceCode"), url=info.get("entityURL"), owners=owners))
    return out


class Sam:
    family = "sam"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.key = ctx.config.sam_key
        self.enabled = bool(self.key)
        self._lock = threading.Lock()
        self._path = Path(ctx.config.cache_dir) / "sam_entities.json" if ctx.config.cache_dir else None
        self._cache: dict = {}
        if self._path and self._path.exists():
            try:
                self._cache = json.loads(self._path.read_text("utf-8"))
            except (OSError, ValueError):
                self._cache = {}
        if not self.enabled:
            ctx.mark(self.family, "skipped: no API key (set STRUCTUREFINDER_SAM_KEY)")

    def _save(self) -> None:
        if self._path:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps(self._cache), "utf-8")
            except OSError:
                pass

    def _fetch(self, name: str) -> dict | None:
        ck = names.canonical(name)
        hit = self._cache.get(ck)
        if hit and time.time() - hit.get("t", 0) < CACHE_DAYS * 86400:
            return hit["data"]
        data = None
        for sections in (SECTIONS, FALLBACK_SECTIONS):
            resp = self.ctx.http.get(URL, params={"api_key": self.key, "legalBusinessName": name,
                                                  "includeSections": sections, "registrationStatus": "A"},
                                     headers={"Accept": "application/json"}, use_cache=False, retries=1)
            if resp.ok:
                try:
                    data = resp.json()
                except ValueError:
                    data = None
                break
            if resp.status == 429:
                self.ctx.error(self.family, "daily request limit reached (non-federal keys allow 10 requests/day)")
                return None
            if resp.status not in (400, 403):
                self.ctx.error(self.family, f"HTTP {resp.status}" if resp.status else "request failed")
                return None
        if data is None:
            self.ctx.error(self.family, "request rejected")
            return None
        self.ctx.mark(self.family, "ok")
        with self._lock:
            self._cache[ck] = {"t": time.time(), "data": data}
            self._save()
        return data

    def registrations(self, legal_name: str, jurisdiction: str | None) -> list[SamEntity]:
        """Active registrations whose legal business name is exactly the entity's."""
        if not self.enabled or not legal_name:
            return []
        data = self._fetch(legal_name)
        if not data:
            return []
        return [e for e in parse_entities(data)
                if names.names_match(e.name, legal_name, allow_missing_suffix=False)
                and jurisdictions.compatible(e.jurisdiction, jurisdiction)]
