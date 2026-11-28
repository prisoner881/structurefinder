"""FCC Universal Licensing System: ownership disclosure filings (Forms 602 and 175).

Wireless licensees and auction applicants disclose who holds an interest in
them (10% or more) and which other FCC-regulated businesses they and those
holders own.  The FCC publishes all current filings weekly as one bulk file,
``https://data.fcc.gov/download/pub/uls/complete/owner.zip`` (~7 MB,
pipe-delimited), which is downloaded into the cache directory once a week.

Record types used (layout inferred from the data: the FCC's definitions page
refuses automated clients, so it could not be checked; hence tier B only):

* ``O`` filing: [1] filer FRN, [2] filing id, [3-6] individual name,
  [7] entity name, [8]/[9] dates (MM/DD/YYYY), [-3] status (C current, P pending);
* ``D`` disclosable interest holder: [1] filing id, [2] entity name,
  [3] entity type code, [4-7] individual name, [8] holder FRN,
  [39] percentage interest in the filer;
* ``F`` FCC-regulated business of the filer: [1] filing id, [2] name,
  [3] description, [4] FRN, [5] percentage held by the filer;
* ``H`` FCC-regulated business of a holder: [1] filing id, [2] name,
  [3] description, [4] FRN, [5] holder FRN, [6] percentage held.

Only current (``C``) filings made in the last five years are used.
"""

from __future__ import annotations

import io
import logging
import time
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .. import names
from ..context import Context

log = logging.getLogger(__name__)

URL = "https://data.fcc.gov/download/pub/uls/complete/owner.zip"
MAX_AGE_YEARS = 5
DOWNLOAD_MAX_AGE = 7 * 86400


@dataclass
class Filing:
    filing_id: str
    frn: str
    name: str
    date: datetime
    form: str


@dataclass
class Interest:
    """``holder`` holds ``percent`` % of ``held``."""
    holder: str
    holder_frn: str | None
    held: str
    held_frn: str | None
    percent: float | None
    filing: Filing
    record: str               # D | F | H
    description: str = ""


def _clean(v: str) -> str:
    return v.replace("\x00", "").strip()


def _pct(v: str) -> float | None:
    try:
        return float(_clean(v))
    except ValueError:
        return None


def _date(*values: str) -> datetime | None:
    best = None
    for v in values:
        try:
            d = datetime.strptime(_clean(v), "%m/%d/%Y")
        except ValueError:
            continue
        best = max(best, d) if best else d
    return best


def read_records(data: bytes) -> dict[str, list[list[str]]]:
    """Records by type; a line not starting with "<type>|" continues the previous record."""
    out: dict[str, list[list[str]]] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for t in "ODFH":
            member = next((n for n in z.namelist() if n.upper().endswith(f"_{t}.DAT") or n.upper() == f"{t}.DAT"), None)
            rows, cur = [], None
            if member:
                for raw in io.TextIOWrapper(z.open(member), encoding="latin-1", newline=""):
                    line = raw.rstrip("\r\n")
                    if line.startswith(t + "|"):
                        if cur is not None:
                            rows.append(cur.split("|"))
                        cur = line
                    elif cur is not None:
                        cur += " " + line
                if cur is not None:
                    rows.append(cur.split("|"))
            out[t] = rows
    return out


class OwnershipIndex:
    def __init__(self, records: dict[str, list[list[str]]], now: datetime | None = None):
        now = now or datetime.now(timezone.utc).replace(tzinfo=None)
        cutoff = now.replace(year=now.year - MAX_AGE_YEARS)
        latest: dict[str, Filing] = {}
        for r in records.get("O", []):
            if len(r) < 12 or _clean(r[-3]) != "C":
                continue
            d = _date(r[8], r[9])
            if not d or d < cutoff:
                continue
            name = _clean(r[7]) or " ".join(x for x in map(_clean, r[3:7]) if x)
            f = Filing(_clean(r[2]), _clean(r[1]), name, d, _clean(r[-4]))
            if f.frn not in latest or latest[f.frn].date < d:
                latest[f.frn] = f
        self.filings = {f.filing_id: f for f in latest.values()}
        self.by_frn = latest
        self.holders: dict[str, list[Interest]] = defaultdict(list)     # filing id -> D interests
        self.by_holder_frn: dict[str, list[Interest]] = defaultdict(list)
        self.names: dict[str, set[str]] = defaultdict(set)              # canonical name -> FRNs
        for f in latest.values():
            self.names[names.canonical(f.name)].add(f.frn)
        for r in records.get("D", []):
            if len(r) < 45 or _clean(r[-3]) != "C":
                continue
            f = self.filings.get(_clean(r[1]))
            if not f:
                continue
            entity = _clean(r[2])
            holder = entity or " ".join(x for x in map(_clean, r[4:8]) if x)
            frn = _clean(r[8]) or None
            it = Interest(holder, frn, f.name, f.frn, _pct(r[39]), f, "D")
            it.description = "entity" if entity else "individual"
            self.holders[f.filing_id].append(it)
            if frn:
                self.by_holder_frn[frn].append(it)
                if entity:
                    self.names[names.canonical(entity)].add(frn)
        for r in records.get("F", []):
            if len(r) < 9 or _clean(r[-3]) != "C":
                continue
            f = self.filings.get(_clean(r[1]))
            if f:
                self.by_holder_frn[f.frn].append(Interest(f.name, f.frn, _clean(r[2]), _clean(r[4]) or None,
                                                          _pct(r[5]), f, "F", _clean(r[3])))
        for r in records.get("H", []):
            if len(r) < 10 or _clean(r[-3]) != "C":
                continue
            f = self.filings.get(_clean(r[1]))
            hfrn = _clean(r[5])
            if f and hfrn:
                holder = next((d.holder for d in self.holders.get(f.filing_id, []) if d.holder_frn == hfrn), hfrn)
                self.by_holder_frn[hfrn].append(Interest(holder, hfrn, _clean(r[2]), _clean(r[4]) or None,
                                                         _pct(r[6]), f, "H", _clean(r[3])))

    def frn_for(self, entity_names: list[str]) -> str | None:
        frns = set()
        for n in entity_names:
            frns |= self.names.get(names.canonical(n), set())
        return next(iter(frns)) if len(frns) == 1 else None

    def owners(self, frn: str) -> list[Interest]:
        f = self.by_frn.get(frn)
        return [d for d in self.holders.get(f.filing_id, []) if d.holder_frn != frn] if f else []

    def holdings(self, frn: str) -> list[Interest]:
        return [i for i in self.by_holder_frn.get(frn, []) if i.held_frn != frn]


class Fcc:
    family = "fcc"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._index: OwnershipIndex | None = None
        self._loaded = False

    def index(self) -> OwnershipIndex | None:
        if self._loaded:
            return self._index
        self._loaded = True
        if not self.ctx.config.cache_dir:
            self.ctx.mark(self.family, "skipped: needs the disk cache")
            return None
        path = self.ctx.http.download(URL, Path(self.ctx.config.cache_dir) / "fcc" / "owner.zip", DOWNLOAD_MAX_AGE)
        if not path:
            self.ctx.error(self.family, "could not download the ULS ownership file")
            return None
        t = time.monotonic()
        try:
            self._index = OwnershipIndex(read_records(path.read_bytes()))
        except (OSError, zipfile.BadZipFile) as exc:
            self.ctx.error(self.family, f"unreadable ownership file: {exc}")
            return None
        log.debug("FCC ownership index built in %.1fs", time.monotonic() - t)
        self.ctx.mark(self.family, "ok")
        return self._index
