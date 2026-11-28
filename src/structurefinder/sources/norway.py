"""Norway: the Central Coordinating Register for Legal Entities (Brønnøysund)
and the shareholder register (Aksjonærregisteret).

* **Enhetsregisteret API** (data.brreg.no, no key): organisation number,
  legal name, former names and stated website of every Norwegian legal entity.
  It records no ownership, so it is used to identify Norwegian entities
  exactly (by organisation number) and to find the stated website of their
  Norwegian subsidiaries.
* **Aksjonærregisteret** (Norwegian Tax Administration): every shareholder
  of every Norwegian limited company (AS/ASA) at year end, with share counts.
  It is not offered through an open API, so it is read from a **local file**
  given with ``--norway-shareholders`` / ``STRUCTUREFINDER_NO_SHAREHOLDERS``
  (.csv or .zip; columns are recognised by their Norwegian headers:
  ``Orgnr; Selskap; Aksjeklasse; Navn aksjonær; Fødselsår/orgnr; Postnr/sted;
  Landkode; Antall aksjer; Antall aksjer selskap``).  Holdings above 50% of all
  shares are register filings, so they are tier A.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .. import jurisdictions, names
from ..context import Context

log = logging.getLogger(__name__)

BRREG = "https://data.brreg.no/enhetsregisteret/api/enheter"
# ISO 3166 alpha-3 country codes as used in the shareholder file's "Landkode"
ISO3 = {"NOR": "NO", "SWE": "SE", "DNK": "DK", "FIN": "FI", "ISL": "IS", "GBR": "GB", "USA": "US", "DEU": "DE",
        "NLD": "NL", "FRA": "FR", "CHE": "CH", "LUX": "LU", "BEL": "BE", "IRL": "IE", "ESP": "ES", "ITA": "IT",
        "AUT": "AT", "POL": "PL", "CAN": "CA", "JPN": "JP", "CHN": "CN", "SGP": "SG", "CYP": "CY", "MLT": "MT",
        "JEY": "JE", "GGY": "GG", "IMN": "IM", "BMU": "BM", "CYM": "KY", "VGB": "VG", "AUS": "AU", "HKG": "HK"}


@dataclass
class BrregUnit:
    orgnr: str
    name: str
    form: str | None
    website: str | None
    former_names: list[str]
    active: bool


def _unit(e: dict) -> BrregUnit:
    return BrregUnit(
        orgnr=str(e.get("organisasjonsnummer") or ""), name=e.get("navn") or "",
        form=(e.get("organisasjonsform") or {}).get("kode"), website=e.get("hjemmeside") or None,
        former_names=[h.get("navn") for h in (e.get("historiskeNavn") or []) if isinstance(h, dict) and h.get("navn")]
        if isinstance(e.get("historiskeNavn"), list) else [],
        active=not (e.get("konkurs") or e.get("underAvvikling") or e.get("underTvangsavviklingEllerTvangsopplosning")
                    or e.get("slettedato")))


@dataclass
class Holding:
    company_orgnr: str
    company: str
    holder: str
    holder_id: str            # 9-digit organisation number, or a birth year for persons, or ""
    country: str | None
    percent: float

    @property
    def holder_is_org(self) -> bool:
        return bool(re.fullmatch(r"\d{9}", self.holder_id))

    @property
    def holder_jurisdiction(self) -> str | None:
        if self.holder_is_org:
            return "NO"
        if not self.country:
            return None
        c = self.country.strip().upper()
        return ISO3.get(c) or (c if len(c) == 2 and c.isalpha() else jurisdictions.normalize_jurisdiction(self.country))


_COLS = {
    "company_orgnr": ("orgnr",), "company": ("selskap",), "share_class": ("aksjeklasse",),
    "holder": ("navn aksjonær", "navn aksjonaer", "navn aksjonar"),
    "holder_id": ("fødselsår/orgnr", "fodselsar/orgnr", "fødselsår / orgnr", "fodselsaar/orgnr"),
    "country": ("landkode",), "shares": ("antall aksjer",), "company_shares": ("antall aksjer selskap",),
}


def _header_map(header: list[str]) -> dict[str, int] | None:
    norm = [h.strip().lstrip("﻿").lower() for h in header]
    out = {}
    for key, options in _COLS.items():
        for i, h in enumerate(norm):
            if h in options:
                out[key] = i
                break
    need = {"company_orgnr", "holder", "holder_id", "shares", "company_shares"}
    return out if need <= out.keys() else None


def _int(v: str) -> int:
    v = re.sub(r"[\s ]", "", v or "")
    return int(v) if v.isdigit() else 0


def _open_text(path: Path):
    if path.suffix.lower() == ".zip":
        z = zipfile.ZipFile(path)
        member = next((n for n in z.namelist() if n.lower().endswith((".csv", ".txt"))), None)
        if not member:
            return None
        return io.TextIOWrapper(z.open(member), encoding="utf-8-sig", errors="replace", newline="")
    return open(path, encoding="utf-8-sig", errors="replace", newline="")


def scan_shareholders(path: Path, orgnr: str) -> tuple[list[Holding], list[Holding]]:
    """(owners of ``orgnr``, companies ``orgnr`` holds shares in), with percentages
    of all shares (share classes added together)."""
    fh = _open_text(path)
    if fh is None:
        return [], []
    with fh:
        first = fh.readline()
        delim = ";" if first.count(";") >= first.count(",") else ","
        cols = _header_map(next(csv.reader([first], delimiter=delim)))
        if not cols:
            log.warning("shareholder file %s: unrecognised header", path)
            return [], []
        held = defaultdict(int)          # (company, holder key) -> shares
        meta = {}                        # (company, holder key) -> row values
        class_totals = defaultdict(dict) # company -> {share class: total}
        for row in csv.reader(fh, delimiter=delim):
            if len(row) <= max(cols.values()):
                continue
            company = re.sub(r"\D", "", row[cols["company_orgnr"]])
            hid = re.sub(r"\s", "", row[cols["holder_id"]])
            if company != orgnr and hid != orgnr:
                continue
            cls = row[cols["share_class"]].strip() if "share_class" in cols else ""
            class_totals[company][cls] = _int(row[cols["company_shares"]])
            key = (company, hid if re.fullmatch(r"\d{9}", hid) else names.canonical(row[cols["holder"]]) + "|" + hid)
            held[key] += _int(row[cols["shares"]])
            meta[key] = (row[cols["company"]].strip() if "company" in cols else "", row[cols["holder"]].strip(), hid,
                         row[cols["country"]].strip() if "country" in cols else "")
    owners, holdings = [], []
    for key, shares in held.items():
        company = key[0]
        total = sum(class_totals[company].values())
        if not total:
            continue
        cname, holder, hid, country = meta[key]
        h = Holding(company, cname, holder, hid, country or None, 100.0 * shares / total)
        if company == orgnr:
            owners.append(h)
        if hid == orgnr:
            holdings.append(h)
    return owners, holdings


class Norway:
    family = "no_register"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        p = ctx.config.no_shareholders
        self.shareholders = Path(p) if p else None
        if self.shareholders and not self.shareholders.exists():
            ctx.error(self.family, f"shareholder file not found: {self.shareholders}")
            self.shareholders = None
        self._scanned: dict[str, tuple[list[Holding], list[Holding]]] = {}

    def unit(self, orgnr: str) -> BrregUnit | None:
        resp = self.ctx.http.get(f"{BRREG}/{orgnr}", headers={"Accept": "application/json"}, retries=2)
        if not resp.ok:
            if resp.status not in (404, 410):
                self.ctx.error(self.family, f"Brreg: {resp.describe()}")
            return None
        try:
            return _unit(resp.json())
        except ValueError:
            return None

    def find(self, entity_names: list[str]) -> BrregUnit | None:
        """The unique active Norwegian entity with exactly one of these legal names."""
        found: dict[str, BrregUnit] = {}
        for n in entity_names[:4]:
            resp = self.ctx.http.get(BRREG, params={"navn": n, "size": 50}, headers={"Accept": "application/json"},
                                     retries=2)
            if not resp.ok:
                self.ctx.error(self.family, f"Brreg: {resp.describe()}")
                continue
            try:
                units = [_unit(e) for e in resp.json().get("_embedded", {}).get("enheter", [])]
            except ValueError:
                continue
            self.ctx.mark(self.family, "ok")
            for u in units:
                if u.active and names.names_match(u.name, n, allow_missing_suffix=False):
                    found[u.orgnr] = u
        return next(iter(found.values())) if len(found) == 1 else None

    def scan(self, orgnr: str) -> tuple[list[Holding], list[Holding]]:
        if not self.shareholders:
            return [], []
        if orgnr not in self._scanned:
            self._scanned[orgnr] = scan_shareholders(self.shareholders, orgnr)
            self.ctx.mark(self.family, "ok")
        return self._scanned[orgnr]
