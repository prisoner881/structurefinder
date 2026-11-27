"""UK Companies House: company profile and Persons with Significant Control.

A corporate PSC ("relevant legal entity") holding more than 50% of shares or
votes, or the right to appoint/remove a majority of the board, is reported as
a direct parent (tier A).  Requires a free API key:
https://developer.company-information.service.gov.uk/
"""

from __future__ import annotations

from .. import jurisdictions
from ..context import Context
from ..models import OrgRef

BASE = "https://api.company-information.service.gov.uk"

CORPORATE_PSC_KINDS = {
    "corporate-entity-person-with-significant-control",
    "legal-person-person-with-significant-control",
}
MAJORITY_CONTROL_PREFIXES = (
    "ownership-of-shares-50-to-75-percent",
    "ownership-of-shares-75-to-100-percent",
    "voting-rights-50-to-75-percent",
    "voting-rights-75-to-100-percent",
    "right-to-appoint-and-remove-directors",
)


def is_majority_control(natures: list[str]) -> bool:
    return any(n.startswith(MAJORITY_CONTROL_PREFIXES) for n in natures or [])


def normalize_number(number: str) -> str:
    number = number.strip().upper().replace(" ", "")
    return number.zfill(8) if number.isdigit() else number


class CompaniesHouse:
    family = "companies_house"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.key = ctx.config.companies_house_key
        self.enabled = bool(self.key)
        if not self.enabled:
            ctx.mark(self.family, "skipped: no API key (set COMPANIES_HOUSE_API_KEY)")

    def _get(self, path: str, params: dict | None = None) -> dict | None:
        if not self.enabled:
            return None
        resp = self.ctx.http.get(BASE + path, params=params, auth=(self.key, ""))
        if resp.status == 404:
            self.ctx.mark(self.family, "ok")
            return None
        if not resp.ok:
            self.ctx.error(self.family, f"{path}: {resp.describe()}")
            return None
        self.ctx.mark(self.family, "ok")
        try:
            return resp.json()
        except ValueError:
            return None

    def profile(self, number: str) -> dict | None:
        return self._get(f"/company/{normalize_number(number)}")

    def orgref(self, number: str) -> OrgRef | None:
        p = self.profile(number)
        if not p or not p.get("company_name"):
            return None
        return OrgRef(name=p["company_name"], ch_number=normalize_number(number), jurisdiction="GB",
                      other_names=[n.get("name") for n in p.get("previous_company_names", []) if n.get("name")])

    def is_active(self, number: str) -> bool:
        p = self.profile(number)
        return bool(p) and p.get("company_status") == "active"

    def corporate_controllers(self, number: str) -> list[tuple[OrgRef, list[str], str]]:
        """Active corporate PSCs with majority control: (org, natures, url)."""
        number = normalize_number(number)
        data = self._get(f"/company/{number}/persons-with-significant-control", {"items_per_page": 100})
        out = []
        for item in (data or {}).get("items", []):
            if item.get("kind") not in CORPORATE_PSC_KINDS or item.get("ceased_on") or item.get("ceased"):
                continue
            natures = item.get("natures_of_control") or []
            if not is_majority_control(natures):
                continue
            ident = item.get("identification") or {}
            country = jurisdictions.normalize_jurisdiction(ident.get("country_registered") or ident.get("place_registered"))
            reg_no = ident.get("registration_number")
            ref = OrgRef(name=item.get("name") or "", jurisdiction=country)
            if reg_no and country == "GB":
                ref.ch_number = normalize_number(reg_no)
            out.append((ref, natures, f"https://find-and-update.company-information.service.gov.uk/company/{number}/persons-with-significant-control"))
        return out
