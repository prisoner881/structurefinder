"""FDIC BankFind Suite API: US insured banks, their holding companies and merger history.

API: https://api.fdic.gov/banks (no key).  Used for:

* **institutions** - active insured banks whose regulatory high holder
  (top-tier holding company, ``RSSDHCR``) is the analysed entity become its
  subsidiaries; if the entity *is* a bank, its holding company becomes its
  parent.  Each bank's stated website (``WEBADDR``) is its domain.
* **history** - banks merged into the entity's banks (e.g. SunTrust Bank into
  Truist Bank in 2019) and the holding company's former names (e.g. "BB&T
  CORP") supply brand-domain candidates, which must still be verified.

FDIC data is regulatory data, so relationships from it are tier A.  The link
between the entity and FDIC is made on an exact legal-name match (with FDIC's
abbreviations expanded) and must be unique; non-banks simply match nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .. import names
from ..context import Context

BASE = "https://api.fdic.gov/banks"

# FDIC abbreviates holding-company names ("BERKSHIRE BCORP INC", "JPMORGAN CHASE&CO")
_ABBREVIATIONS = {
    "FINL": "FINANCIAL", "FNCL": "FINANCIAL", "BCORP": "BANCORP", "BNCP": "BANCORP",
    "BCSHS": "BANCSHARES", "BANCSHS": "BANCSHARES", "BKSHS": "BANKSHARES", "BANKSHS": "BANKSHARES",
    "HLDG": "HOLDING", "HLDGS": "HOLDINGS", "HOLDG": "HOLDING", "GRP": "GROUP", "NATL": "NATIONAL",
    "INTL": "INTERNATIONAL", "SVC": "SERVICE", "SVCS": "SERVICES", "SVGS": "SAVINGS", "MGMT": "MANAGEMENT",
    "BANCORPORATION": "BANCORPORATION", "CMNTY": "COMMUNITY", "CMTY": "COMMUNITY", "AMER": "AMERICA",
}
_STOP_TOKENS = {"the", "first", "bank", "banks", "national", "american", "financial", "bancorp", "group"}


def expand(name: str) -> str:
    """Expand FDIC's abbreviations so names can be compared with other sources."""
    name = name.replace("&", " & ")
    return " ".join(_ABBREVIATIONS.get(t.upper().strip(".,"), t) for t in name.split())


def fdic_names_match(fdic_name: str, other: str) -> bool:
    return names.names_match(expand(fdic_name), other, allow_missing_suffix=False)


def domain_url(webaddr: str | None) -> str | None:
    webaddr = (webaddr or "").strip()
    if not webaddr or " " in webaddr:
        return None
    return webaddr if "://" in webaddr else f"https://{webaddr}"


@dataclass
class Bank:
    name: str
    cert: str
    rssd: str | None
    state: str | None
    website: str | None
    hc_name: str | None
    hc_rssd: str | None
    hc_state: str | None


@dataclass
class Predecessor:
    name: str
    cert: str
    date: str
    acquirer: str


def _bank(row: dict) -> Bank:
    return Bank(
        name=row.get("NAME") or "", cert=str(row.get("CERT") or ""), rssd=(row.get("FED_RSSD") or None),
        state=row.get("STALP") or None, website=domain_url(row.get("WEBADDR")),
        hc_name=row.get("NAMEHCR") or None, hc_rssd=(row.get("RSSDHCR") or None) if row.get("RSSDHCR") != "0" else None,
        hc_state=row.get("STALPHCR") or None)


# an employee stock ownership plan or a trust for one owns shares; it is not the group's company
_SHARE_PLAN = re.compile(r"\b(?:employees?'?s? (?:sto?c?k|savings|share) .*(?:plan|trust)|esop)\b", re.I)


def is_share_plan(name: str | None) -> bool:
    return bool(_SHARE_PLAN.search(name or ""))


INSTITUTION_FIELDS = "NAME,CERT,FED_RSSD,STALP,WEBADDR,NAMEHCR,RSSDHCR,STALPHCR,ACTIVE"


class Fdic:
    family = "fdic"

    def __init__(self, ctx: Context):
        self.ctx = ctx

    def _get(self, endpoint: str, params: dict) -> list[dict]:
        resp = self.ctx.http.get(f"{BASE}/{endpoint}", params=params, retries=2)
        if not resp.ok:
            self.ctx.error(self.family, f"{endpoint}: {resp.describe()}")
            return []
        try:
            data = resp.json()
        except ValueError:
            self.ctx.error(self.family, f"{endpoint}: invalid JSON")
            return []
        self.ctx.mark(self.family, "ok")
        return [d.get("data", {}) for d in data.get("data", [])]

    def _institutions(self, filters: str, limit: int = 1000, fields: str = INSTITUTION_FIELDS) -> list[dict]:
        return self._get("institutions", {"filters": filters, "fields": fields, "limit": limit})

    @staticmethod
    def _search_token(name: str) -> str | None:
        """A distinctive word of ``name`` usable in an FDIC filter (letters/digits only)."""
        for token in names.core(name).split():
            if token not in _STOP_TOKENS and token not in names.GENERIC_WORDS and len(token) >= 3 and token.isalnum():
                return token.upper()
        return None

    # -- lookups ----------------------------------------------------------------
    def holding_company_rssd(self, entity_names: list[str]) -> tuple[str, str] | None:
        """(RSSD ID, FDIC name) of the top-tier holding company whose name exactly
        matches one of ``entity_names``; None if no unique match."""
        found: dict[str, str] = {}
        for token in dict.fromkeys(t for t in (self._search_token(n) for n in entity_names) if t):
            for row in self._institutions(f"NAMEHCR:{token} AND ACTIVE:1", fields="NAMEHCR,RSSDHCR"):
                hc, rssd = row.get("NAMEHCR") or "", row.get("RSSDHCR") or ""
                if rssd and rssd != "0" and any(fdic_names_match(hc, n) for n in entity_names):
                    found[rssd] = hc
        return next(iter(found.items())) if len(found) == 1 else None

    def find_bank(self, entity_names: list[str], state: str | None) -> Bank | None:
        """The active insured bank whose name exactly matches the entity (unique)."""
        found: dict[str, Bank] = {}
        for name in entity_names:
            token = self._search_token(name)
            if not token:
                continue
            # NAME is an exact, case-sensitive field: use a prefix wildcard on the
            # word as written in the name plus common capitalisations
            original = next((w for w in re.findall(r"[A-Za-z0-9]+", name) if w.upper() == token), token)
            variants = sorted({original, original.capitalize(), original.upper(), original.lower()})
            query = "NAME:(" + " OR ".join(f"{v}*" for v in variants) + ") AND ACTIVE:1"
            for row in self._institutions(query):
                bank = _bank(row)
                if not any(fdic_names_match(bank.name, n) for n in entity_names):
                    continue
                if state and state.startswith("US-") and bank.state and state[3:] != bank.state:
                    continue
                found[bank.cert] = bank
        return next(iter(found.values())) if len(found) == 1 else None

    def banks_of_holding_company(self, rssd: str) -> list[Bank]:
        return [_bank(r) for r in self._institutions(f"RSSDHCR:{rssd} AND ACTIVE:1")]

    def former_holding_company_names(self, rssd: str) -> list[str]:
        """Every name the holding company has had (from all banks it ever held)."""
        out: list[str] = []
        for row in self._institutions(f"RSSDHCR:{rssd}", fields="NAMEHCR"):
            n = row.get("NAMEHCR")
            if n and n not in out:
                out.append(n)
        return out

    def predecessors(self, cert: str, limit: int = 30) -> list[Predecessor]:
        """Banks merged into bank ``cert``, most recent first."""
        rows = self._get("history", {"filters": f"ACQ_CERT:{cert}", "limit": 1000,
                                     "sort_by": "EFFDATE", "sort_order": "DESC"})
        out: list[Predecessor] = []
        seen = set()
        for r in rows:
            out_cert = str(r.get("OUT_CERT") or "")
            if not out_cert or str(r.get("CERT")) != out_cert or out_cert == str(cert) or out_cert in seen:
                continue  # keep the outgoing institution's side of each event
            desc = (r.get("CHANGECODE_DESC") or "").lower()
            if not re.search(r"merger|absor|consolidat", desc):
                continue
            seen.add(out_cert)
            out.append(Predecessor(name=r.get("OUT_INSTNAME") or "", cert=out_cert,
                                   date=(r.get("EFFDATE") or "")[:10], acquirer=r.get("ACQ_INSTNAME") or ""))
            if len(out) >= limit:
                break
        return out
