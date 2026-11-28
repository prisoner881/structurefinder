"""FINRA BrokerCheck: owners of US broker-dealers (Form BD Schedules A and B).

BrokerCheck's firm report lists a broker-dealer's direct owners (Schedule A)
and, where reported, its indirect owners (Schedule B), with their position
("SHAREHOLDER", "MEMBER", "GENERAL PARTNER"...) but without the percentage.
Organisation owners are therefore tier-B parent evidence; individuals
(officers and directors appear in the same list) are ignored.

Terms of use: FINRA permits BrokerCheck to be used for investor protection,
academic, compliance and regulatory purposes only.  The project owner uses
structurefinder for compliance and regulatory purposes; anyone else must
confirm their own use qualifies, or disable the source with
``--no-brokercheck``.  The JSON endpoints are those used by the BrokerCheck
website (api.brokercheck.finra.org); requests are kept to one per second.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .. import jurisdictions, names
from ..context import Context

SEARCH = "https://api.brokercheck.finra.org/search/firm"
OWNER_POSITIONS = re.compile(r"\b(shareholder|stockholder|member|owner|general partner|limited partner|parent|"
                             r"sole member|managing member|partner)\b", re.I)


@dataclass
class Firm:
    crd: str
    name: str
    other_names: list[str]
    active: bool


@dataclass
class FirmOwner:
    name: str
    position: str
    direct: bool
    crd: str | None


def _is_person(name: str) -> bool:
    """BrokerCheck writes individuals as "LAST, FIRST [MIDDLE]"."""
    if names.has_legal_suffix(name) or names.looks_like_organisation(name):
        return False
    return bool(re.fullmatch(r"[A-Z'\-. ]+,\s*[A-Z'\-. ]+", name.strip().upper()))


def parse_owners(content: dict) -> list[FirmOwner]:
    out = []
    for key, direct in (("directOwners", True), ("indirectOwners", False)):
        for o in content.get(key) or []:
            name = (o.get("legalName") or "").strip()
            pos = (o.get("position") or "").strip()
            if not name or _is_person(name) or not OWNER_POSITIONS.search(pos):
                continue
            if not (names.has_legal_suffix(name) or names.looks_like_organisation(name)):
                continue
            out.append(FirmOwner(name, pos, direct, o.get("crdNumber") or None))
    return out


class BrokerCheck:
    family = "brokercheck"

    def __init__(self, ctx: Context):
        self.ctx = ctx

    def find(self, entity_names: list[str]) -> Firm | None:
        """The unique active firm whose current or former name is exactly one of these."""
        found: dict[str, Firm] = {}
        for n in entity_names[:3]:
            resp = self.ctx.http.get(SEARCH, params={"query": n, "hl": "true", "nrows": 12, "start": 0, "r": 25,
                                                     "wt": "json"}, retries=2)
            if not resp.ok:
                self.ctx.error(self.family, resp.describe())
                continue
            try:
                hits = resp.json().get("hits", {}).get("hits", [])
            except ValueError:
                continue
            self.ctx.mark(self.family, "ok")
            for h in hits:
                s = h.get("_source") or {}
                firm = Firm(str(s.get("firm_source_id") or ""), s.get("firm_name") or "",
                            list(s.get("firm_other_names") or []), (s.get("firm_scope") or "").upper() == "ACTIVE")
                if firm.crd and firm.active and names.names_match(firm.name, n, allow_missing_suffix=False):
                    found[firm.crd] = firm
        return next(iter(found.values())) if len(found) == 1 else None

    def report(self, crd: str) -> tuple[list[FirmOwner], str | None]:
        """(organisation owners, jurisdiction of formation) of a firm."""
        resp = self.ctx.http.get(f"{SEARCH}/{crd}", params={"hl": "true", "nrows": 12, "query": "", "r": 25,
                                                           "wt": "json"}, retries=2)
        if not resp.ok:
            self.ctx.error(self.family, resp.describe())
            return [], None
        try:
            hits = resp.json().get("hits", {}).get("hits", [])
            content = json.loads(hits[0]["_source"]["content"]) if hits else {}
        except (ValueError, KeyError, TypeError):
            return [], None
        formed = (content.get("basicInformation") or {}).get("formedState")
        return parse_owners(content), jurisdictions.normalize_jurisdiction(formed) if formed else None
