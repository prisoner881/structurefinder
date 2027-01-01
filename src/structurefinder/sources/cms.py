"""CMS (US Centers for Medicare & Medicaid Services) "All Owners" datasets.

data.cms.gov publishes, for every Medicare-enrolled hospital, skilled nursing
facility, home health agency, hospice, FQHC and rural health clinic, each
organisation or person holding a 5%-or-greater direct or indirect ownership
interest, with the percentage.  These are attested enrolment filings, so a
stated stake above 50% is tier-A evidence of control; an ownership role
without a percentage is tier B.  The same files list lenders (security and
mortgage interests), managers, directors and trustees, also with percentages:
those are not owners and are left out.

API: https://data.cms.gov/data-api/v1/dataset/{uuid}/data (no key).  The
"latest" dataset UUIDs below are stable across monthly/quarterly releases.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .. import names
from ..context import Context

BASE = "https://data.cms.gov/data-api/v1/dataset"
DATASETS = {
    "hospital": "029c119f-f79c-49be-9100-344d31d10344",
    "skilled nursing facility": "afe44b85-cc6d-40d7-b5df-00ae8910d1d2",
    "home health agency": "fc009b2d-7846-44b1-b4a1-692f0c143879",
    "hospice": "e983965e-1603-4cb8-82b5-c40090e380d1",
    "federally qualified health center": "ed289c89-0bb8-4221-a20a-85776066381b",
    "rural health clinic": "ab03c9bc-0c22-4ca4-b032-21dd3408210d",
}
PAGE = 1000
MAX_PAGES = 5


@dataclass
class OwnershipRow:
    dataset: str
    provider: str
    provider_id: str          # PECOS associate ID of the provider
    owner: str
    owner_dba: str
    owner_id: str             # PECOS associate ID of the owner
    owner_state: str
    role: str
    percent: float | None

    @property
    def direct(self) -> bool:
        return "INDIRECT" not in self.role.upper()

    @property
    def ownership(self) -> bool:
        """The role is a share in the provider, not a loan to it or a post in it."""
        return bool(_OWNERSHIP.search(self.role))

    @property
    def controlling(self) -> bool:
        """A stated stake above 50%.  Limited partners do not run a partnership, whatever their share."""
        return self.percent is not None and self.percent > 50 and "LIMITED PARTNERSHIP" not in self.role.upper()


# The public holder of a licence: "... Hospital District", "... County Hospital Authority", "County of ...".
# Companies run nursing homes under such licences and are listed as owners of the home, not of the district.
# A company may have the same words in its name, but then with a legal form at the end ("... County HMA LLC").
_PUBLIC_BODY = re.compile(
    r"\b(?:(?:hospital|health|health ?care|medical|healthcare service) (?:service )?(?:district|authority)(?: no\.? ?\d+| #? ?\d+)?"
    r"|county|parish)$|^(?:county|city|town|village|state|parish|commonwealth) of\b", re.I)


def public_body(name: str) -> bool:
    return not names.has_legal_suffix(name) and bool(_PUBLIC_BODY.search(name.strip().rstrip(".,")))


_OWNERSHIP = re.compile(r"\b(?:OWNERSHIP|PARTNERSHIP) INTEREST\b", re.I)


def strongest(rows: list[OwnershipRow], key) -> list[OwnershipRow]:
    """One ownership row per key: a controlling stake first, then the larger one, then a direct one."""
    best: dict = {}
    for row in rows:
        k = key(row)
        rank = (row.controlling, row.percent or 0, row.direct)
        if row.ownership and (k not in best or rank > best[k][0]):
            best[k] = (rank, row)
    return [row for _, row in best.values()]


def _percent(value: str | None) -> float | None:
    try:
        v = float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return None
    return v if 0 < v <= 100 else None


def _row(dataset: str, r: dict) -> OwnershipRow:
    return OwnershipRow(
        dataset=dataset, provider=r.get("ORGANIZATION NAME") or "", provider_id=r.get("ASSOCIATE ID") or "",
        owner=r.get("ORGANIZATION NAME - OWNER") or "", owner_dba=r.get("DOING BUSINESS AS NAME - OWNER") or "",
        owner_id=r.get("ASSOCIATE ID - OWNER") or "", owner_state=r.get("STATE - OWNER") or "",
        role=r.get("ROLE TEXT - OWNER") or "", percent=_percent(r.get("PERCENTAGE OWNERSHIP")))


class Cms:
    family = "cms"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._refused = False

    @staticmethod
    def _token(name: str) -> str | None:
        stop = names.GENERIC_WORDS | {"health", "healthcare", "medical", "hospital", "care", "services", "system"}
        for t in names.core(name).split():
            if t not in stop and len(t) >= 3 and t.isalnum():
                return t.upper()
        return None

    def _search(self, dataset: str, column: str, token: str) -> list[OwnershipRow]:
        out: list[OwnershipRow] = []
        for page in range(MAX_PAGES):
            resp = self.ctx.http.get(f"{BASE}/{DATASETS[dataset]}/data", params={
                "filter[c][condition][path]": column, "filter[c][condition][operator]": "CONTAINS",
                "filter[c][condition][value]": token, "size": PAGE, "offset": page * PAGE},
                retries=0 if self._refused else 2, timeout=60)
            if resp.status in (403, 429):   # later questions are asked once: a shared cache may hold their answers
                self._refused = True
            if not resp.ok:
                self.ctx.error(self.family, f"{dataset}: {resp.describe()}")
                break
            try:
                rows = resp.json()
            except ValueError:
                self.ctx.error(self.family, f"{dataset}: invalid JSON")
                break
            self.ctx.mark(self.family, "ok")
            out.extend(_row(dataset, r) for r in rows if isinstance(r, dict))
            if len(rows) < PAGE:
                break
        return out

    def owned_by(self, entity_names: list[str]) -> list[OwnershipRow]:
        """Ownership rows whose owner organisation is the entity."""
        tokens = {t for t in (self._token(n) for n in entity_names) if t}
        out = []
        for token in tokens:
            for ds in DATASETS:
                for row in self._search(ds, "ORGANIZATION NAME - OWNER", token):
                    if names.any_names_match([row.owner, row.owner_dba], entity_names, allow_missing_suffix=False):
                        out.append(row)
        return out

    def owners_of(self, entity_names: list[str]) -> list[OwnershipRow]:
        """Organisation owners of providers whose legal name is the entity."""
        tokens = {t for t in (self._token(n) for n in entity_names) if t}
        out = []
        for token in tokens:
            for ds in DATASETS:
                for row in self._search(ds, "ORGANIZATION NAME", token):
                    if row.owner and names.any_names_match([row.provider], entity_names, allow_missing_suffix=False):
                        out.append(row)
        return out


def clean_provider_name(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip()
