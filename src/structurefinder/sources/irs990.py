"""IRS Form 990 Schedule R: organisations related to a US non-profit.

Schedule R lists, for the filing organisation:

* Part I   - disregarded entities (single-member entities it owns outright);
* Part II  - related tax-exempt organisations, with a "controlled organization"
             flag (section 512(b)(13));
* Part III - related organisations taxable as partnerships, with ownership share;
* Part IV  - related organisations taxable as corporations or trusts, with
             ownership share and the controlled-organization flag.

How the filing is found, without downloading gigabytes:

1. name -> EIN with ProPublica's Nonprofit Explorer search API (exact legal
   name, unique, state compatible); ProPublica is used for search only - its
   XML download page is off-limits to robots;
2. EIN -> latest Form 990 in the IRS yearly index (a CSV of ~60-90 MB,
   downloaded once and cached for a week);
3. the filing's XML member is read out of the IRS monthly batch ZIP with HTTP
   range requests (the ZIP's central directory, then just that member).

IRS data: https://www.irs.gov/charities-non-profits/form-990-series-downloads
"""

from __future__ import annotations

import csv
import logging
import struct
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

from .. import names
from ..context import Context

log = logging.getLogger(__name__)

PROPUBLICA_SEARCH = "https://projects.propublica.org/nonprofits/api/v2/search.json"
IRS_BASE = "https://apps.irs.gov/pub/epostcard/990/xml"
NS = "{http://www.irs.gov/efile}"
INDEX_MAX_AGE = 7 * 86400


@dataclass
class RelatedOrg:
    name: str
    ein: str | None
    part: str                  # disregarded | tax-exempt | partnership | corporation
    controlled: bool           # filer controls it (flag, disregarded entity, or > 50 % share)
    percent: float | None = None
    domicile: str | None = None
    direct_controller: str | None = None


@dataclass
class ScheduleR:
    filer_ein: str
    filer_name: str
    tax_period: str
    object_id: str
    url: str
    related: list[RelatedOrg] = field(default_factory=list)


def _text(el, path: str) -> str | None:
    node = el.find(path)
    if node is None:
        return None
    t = "".join(node.itertext()).strip()
    return t or None


def _name(el, tag: str) -> str | None:
    return _text(el, f"{NS}{tag}/{NS}BusinessNameLine1Txt")


def _flag(el, tag: str) -> bool:
    v = (_text(el, f"{NS}{tag}") or "").strip().lower()
    return v in ("x", "1", "true", "yes")


def _pct(el) -> float | None:
    v = _text(el, f"{NS}OwnershipPct")
    try:
        f = float(v) if v is not None else None
    except ValueError:
        return None
    if f is None:
        return None
    return f * 100 if f <= 1 else f


def _domicile(el) -> str | None:
    st = _text(el, f"{NS}LegalDomicileStateCd")
    if st:
        return f"US-{st.upper()}"
    cc = _text(el, f"{NS}LegalDomicileForeignCountryCd")
    return cc.upper() if cc else None


def parse_schedule_r(xml: bytes) -> list[RelatedOrg]:
    root = ET.fromstring(xml)
    sched = root.find(f".//{NS}IRS990ScheduleR")
    if sched is None:
        return []
    out: list[RelatedOrg] = []
    for g in sched.findall(f"{NS}IdDisregardedEntitiesGrp"):
        n = _name(g, "DisregardedEntityName")
        if n:
            out.append(RelatedOrg(n, _text(g, f"{NS}EIN"), "disregarded", True, 100.0, _domicile(g),
                                  _name(g, "DirectControllingEntityName")))
    for g in sched.findall(f"{NS}IdRelatedTaxExemptOrgGrp"):
        n = _name(g, "DisregardedEntityName") or _name(g, "RelatedOrganizationName")
        if n:
            out.append(RelatedOrg(n, _text(g, f"{NS}EIN"), "tax-exempt", _flag(g, "ControlledOrganizationInd"),
                                  None, _domicile(g), _name(g, "DirectControllingEntityName")))
    for g in sched.findall(f"{NS}IdRelatedOrgTxblPartnershipGrp"):
        n = _name(g, "RelatedOrganizationName")
        p = _pct(g)
        if n:
            out.append(RelatedOrg(n, _text(g, f"{NS}EIN"), "partnership", p is not None and p > 50, p,
                                  _domicile(g), _name(g, "DirectControllingEntityName")))
    for g in sched.findall(f"{NS}IdRelatedOrgTxblCorpTrGrp"):
        n = _name(g, "RelatedOrganizationName")
        p = _pct(g)
        if n:
            out.append(RelatedOrg(n, _text(g, f"{NS}EIN"), "corporation",
                                  _flag(g, "ControlledOrganizationInd") or (p is not None and p > 50), p,
                                  _domicile(g), _name(g, "DirectControllingEntityName")))
    return out


def find_zip_member(http, url: str, member: str) -> bytes | None:
    """Read one member of a remote ZIP using HTTP range requests."""
    tail = http.get_range(url, None, 65536 + 22)
    if not tail:
        return None
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        return None
    cd_size, cd_offset = struct.unpack("<II", tail[eocd + 12:eocd + 20])
    if cd_offset == 0xFFFFFFFF or cd_size == 0xFFFFFFFF:  # ZIP64
        loc = tail.rfind(b"PK\x06\x07")
        if loc < 0:
            return None
        z64_offset = struct.unpack("<Q", tail[loc + 8:loc + 16])[0]
        z64 = http.get_range(url, z64_offset, z64_offset + 56)
        if not z64 or z64[:4] != b"PK\x06\x06":
            return None
        cd_size, cd_offset = struct.unpack("<QQ", z64[40:56])
    cd = http.get_range(url, cd_offset, cd_offset + cd_size - 1)
    if not cd:
        return None
    i, target = 0, member.encode()
    while i + 46 <= len(cd) and cd[i:i + 4] == b"PK\x01\x02":
        method = struct.unpack("<H", cd[i + 10:i + 12])[0]
        csize, usize = struct.unpack("<II", cd[i + 20:i + 28])
        nlen, xlen, clen = struct.unpack("<HHH", cd[i + 28:i + 34])
        offset = struct.unpack("<I", cd[i + 42:i + 46])[0]
        fname = cd[i + 46:i + 46 + nlen]
        extra = cd[i + 46 + nlen:i + 46 + nlen + xlen]
        if fname == target or fname.endswith(b"/" + target):
            # ZIP64 extended information in the extra field
            j = 0
            while j + 4 <= len(extra):
                hid, hsz = struct.unpack("<HH", extra[j:j + 4])
                if hid == 1:
                    vals, k = [], j + 4
                    while k + 8 <= j + 4 + hsz:
                        vals.append(struct.unpack("<Q", extra[k:k + 8])[0])
                        k += 8
                    it = iter(vals)
                    if usize == 0xFFFFFFFF:
                        usize = next(it, usize)
                    if csize == 0xFFFFFFFF:
                        csize = next(it, csize)
                    if offset == 0xFFFFFFFF:
                        offset = next(it, offset)
                j += 4 + hsz
            head = http.get_range(url, offset, offset + 30 + 1024)
            if not head or head[:4] != b"PK\x03\x04":
                return None
            lnlen, lxlen = struct.unpack("<HH", head[26:30])
            start = offset + 30 + lnlen + lxlen
            data = http.get_range(url, start, start + csize - 1)
            if data is None:
                return None
            if method == 0:
                return data
            if method == 8:
                return zlib.decompressobj(-15).decompress(data)
            return None
        i += 46 + nlen + xlen + clen
    return None


class Irs990:
    family = "irs990"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._index_rows: dict[str, list[dict]] = {}

    # -- name -> EIN --------------------------------------------------------------
    def find_ein(self, entity_names: list[str], jurisdiction: str | None) -> tuple[str, str] | None:
        """(EIN, name) of the unique non-profit with exactly one of these legal names.

        ProPublica's ``state`` is the mailing address, not the state of incorporation,
        so it is not used to choose between same-named organisations."""
        found: dict[str, str] = {}
        for n in entity_names:
            resp = self.ctx.http.get(PROPUBLICA_SEARCH, params={"q": n}, retries=2)
            if resp.status == 404:  # ProPublica answers 404 when nothing matches
                self.ctx.mark(self.family, "ok")
                continue
            if not resp.ok:
                self.ctx.error(self.family, f"ProPublica search: {resp.describe()}")
                continue
            try:
                orgs = resp.json().get("organizations") or []
            except ValueError:
                continue
            self.ctx.mark(self.family, "ok")
            for o in orgs:
                if not names.names_match(o.get("name"), n, allow_missing_suffix=True):
                    continue
                found[str(o["ein"]).zfill(9)] = o.get("name") or n
        if len(found) == 1:
            return next(iter(found.items()))
        return None

    # -- EIN -> latest Form 990 ---------------------------------------------------------
    def _index(self, year: int) -> list[dict]:
        key = str(year)
        if key in self._index_rows:
            return self._index_rows[key]
        cache_dir = self.ctx.config.cache_dir
        rows: list[dict] = []
        if cache_dir:
            path = self.ctx.http.download(f"{IRS_BASE}/{year}/index_{year}.csv",
                                          Path(cache_dir) / "irs990" / f"index_{year}.csv", INDEX_MAX_AGE)
            if path and path.exists():
                with open(path, encoding="utf-8", errors="replace", newline="") as fh:
                    rows = [r for r in csv.DictReader(fh) if r.get("RETURN_TYPE") == "990"]
        self._index_rows[key] = rows
        return rows

    def latest_filing(self, ein: str) -> dict | None:
        ein = ein.zfill(9)
        this_year = time.gmtime().tm_year
        best = None
        for year in (this_year, this_year - 1, this_year - 2):
            for r in self._index(year):
                if r.get("EIN", "").zfill(9) == ein and (best is None or r.get("TAX_PERIOD", "") > best.get("TAX_PERIOD", "")):
                    best = dict(r, _year=year)
            if best:
                break
        return best

    def schedule_r(self, ein: str) -> ScheduleR | None:
        if not self.ctx.config.cache_dir:
            self.ctx.mark(self.family, "skipped: needs the disk cache (IRS index files are large)")
            return None
        filing = self.latest_filing(ein)
        if not filing:
            return None
        url = f"{IRS_BASE}/{filing['_year']}/{filing['XML_BATCH_ID']}.zip"
        member = f"{filing['OBJECT_ID']}_public.xml"
        xml = find_zip_member(self.ctx.http, url, member)
        if not xml:
            self.ctx.error(self.family, f"could not read {member} from {url}")
            return None
        try:
            related = parse_schedule_r(xml)
        except ET.ParseError as exc:
            self.ctx.error(self.family, f"invalid XML {member}: {exc}")
            return None
        self.ctx.mark(self.family, "ok")
        return ScheduleR(filer_ein=ein, filer_name=filing.get("TAXPAYER_NAME", ""), tax_period=filing.get("TAX_PERIOD", ""),
                         object_id=filing["OBJECT_ID"], url=url, related=related)
