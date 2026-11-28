"""Federal Reserve National Information Center (NIC): the official register of
US banking organisations and who controls them.

The NIC website (www.ffiec.gov/npw) blocks automated clients with a bot
challenge, so structurefinder does not fetch it.  Instead it can read the
public **bulk data files**, downloaded once in a browser from the NIC "Data
Download" page and placed in a directory given with ``--nic-dir`` (or
``STRUCTUREFINDER_NIC_DIR``):

* ``CSV_ATTRIBUTES_ACTIVE`` (.csv or .zip) - required: one row per organisation
  (``ID_RSSD``, ``NM_LGL`` legal name, ``ID_LEI``, ``URL``, state/country ...);
* ``CSV_RELATIONSHIPS`` (.csv or .zip) - required: parent/offspring links
  (``ID_RSSD_PARENT``, ``ID_RSSD_OFFSPRING``, ``CTRL_IND``, ``D_DT_END`` ...);
* ``CSV_ATTRIBUTES_CLOSED`` - optional (names of closed organisations).

Only *controlling*, *current* relationships are used (``CTRL_IND`` = 1 and an
end date of 9999-12-31).  They are regulatory data, so they are tier A.  The
entity is linked to NIC by LEI (``ID_LEI``) or by the RSSD ID found via FDIC.

Column names are matched case-insensitively and a leading "#" is ignored, so
minor format variations are tolerated.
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

from .. import jurisdictions
from ..context import Context

log = logging.getLogger(__name__)


@dataclass
class NicOrg:
    rssd: str
    name: str
    lei: str | None = None
    url: str | None = None
    state: str | None = None
    country: str | None = None

    @property
    def jurisdiction(self) -> str | None:
        if self.state and (not self.country or self.country.upper().startswith("UNITED STATES")):
            j = jurisdictions.normalize_jurisdiction(self.state)
            if j:
                return j
            if len(self.state) == 2 and self.state.isalpha():
                return f"US-{self.state.upper()}"
        return jurisdictions.normalize_jurisdiction(self.country) if self.country else None


def _find(directory: Path, stem: str) -> Path | None:
    for p in directory.iterdir():
        if p.is_file() and p.name.upper().startswith(stem) and p.suffix.lower() in (".csv", ".zip", ".txt"):
            return p
    return None


def _rows(path: Path):
    """Yield dict rows with upper-case keys (leading '#' and spaces stripped)."""
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path) as z:
            member = next((n for n in z.namelist() if n.lower().endswith((".csv", ".txt"))), None)
            if not member:
                return
            with z.open(member) as fh:
                yield from _parse(io.TextIOWrapper(fh, encoding="utf-8-sig", errors="replace"))
    else:
        with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
            yield from _parse(fh)


def _parse(fh):
    reader = csv.reader(fh)
    header = None
    for row in reader:
        if header is None:
            header = [h.strip().lstrip("#").strip().upper() for h in row]
            continue
        if row:
            yield dict(zip(header, (c.strip() for c in row)))


def _get(row: dict, *keys: str) -> str:
    for k in keys:
        v = row.get(k)
        if v:
            return v
    return ""


def is_current(end_date: str) -> bool:
    """True if a NIC end date denotes a still-current record (9999-12-31 or blank)."""
    if not end_date:
        return True
    return bool(re.search(r"9999", end_date))


class Nic:
    family = "fed_nic"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.directory = Path(ctx.config.nic_dir) if ctx.config.nic_dir else None
        self._loaded = False
        self.orgs: dict[str, NicOrg] = {}
        self.by_lei: dict[str, str] = {}
        self.children: dict[str, list[str]] = defaultdict(list)
        self.parents: dict[str, list[str]] = defaultdict(list)
        if not self.directory:
            ctx.mark(self.family, "skipped: no local NIC bulk data (see --nic-dir)")
        self.enabled = bool(self.directory)

    def _load(self) -> bool:
        if self._loaded:
            return bool(self.orgs)
        self._loaded = True
        d = self.directory
        if not d or not d.is_dir():
            self.ctx.error(self.family, f"NIC data directory not found: {d}")
            return False
        active = _find(d, "CSV_ATTRIBUTES_ACTIVE")
        rels = _find(d, "CSV_RELATIONSHIPS")
        if not active or not rels:
            self.ctx.error(self.family, f"{d} must contain CSV_ATTRIBUTES_ACTIVE and CSV_RELATIONSHIPS (.csv or .zip)")
            return False
        try:
            for path in filter(None, [active, _find(d, "CSV_ATTRIBUTES_CLOSED")]):
                for row in _rows(path):
                    rssd = _get(row, "ID_RSSD")
                    name = _get(row, "NM_LGL", "NM_SHORT")
                    if not rssd or not name:
                        continue
                    org = NicOrg(rssd=rssd, name=name, lei=_get(row, "ID_LEI").upper() or None,
                                 url=_get(row, "URL") or None,
                                 state=_get(row, "STATE_ABBR_NM", "STATE_INC_ABBR_NM", "STATE_CD") or None,
                                 country=_get(row, "CNTRY_NM", "CNTRY_INC_NM") or None)
                    self.orgs.setdefault(rssd, org)
                    if org.lei and org.lei not in ("0", "NONE"):
                        self.by_lei.setdefault(org.lei, rssd)
            for row in _rows(rels):
                parent, child = _get(row, "ID_RSSD_PARENT"), _get(row, "ID_RSSD_OFFSPRING")
                if not parent or not child:
                    continue
                if _get(row, "CTRL_IND") != "1" or not is_current(_get(row, "D_DT_END", "DT_END")):
                    continue
                self.children[parent].append(child)
                self.parents[child].append(parent)
        except (OSError, zipfile.BadZipFile, csv.Error) as exc:
            self.ctx.error(self.family, f"could not read NIC data: {exc}")
            return False
        self.ctx.mark(self.family, "ok")
        log.info("loaded NIC data: %d organisations, %d control links", len(self.orgs),
                 sum(len(v) for v in self.children.values()))
        return bool(self.orgs)

    # -- queries ---------------------------------------------------------------
    def rssd_for(self, lei: str | None = None, rssd: str | None = None) -> str | None:
        if not self.enabled or not self._load():
            return None
        if rssd and rssd in self.orgs:
            return rssd
        if lei:
            return self.by_lei.get(lei.upper())
        return None

    def org(self, rssd: str) -> NicOrg | None:
        return self.orgs.get(rssd)

    def controllers(self, rssd: str) -> list[NicOrg]:
        return [self.orgs[p] for p in self.parents.get(rssd, []) if p in self.orgs]

    def controlled(self, rssd: str, max_items: int) -> list[tuple[NicOrg, int]]:
        """All organisations controlled by ``rssd`` directly or indirectly: (org, depth)."""
        out: list[tuple[NicOrg, int]] = []
        seen = {rssd}
        frontier = [(rssd, 0)]
        while frontier and len(out) < max_items:
            node, depth = frontier.pop(0)
            for child in self.children.get(node, []):
                if child in seen:
                    continue
                seen.add(child)
                if child in self.orgs:
                    out.append((self.orgs[child], depth + 1))
                frontier.append((child, depth + 1))
        return out[:max_items]
