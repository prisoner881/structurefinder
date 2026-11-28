"""FERC Form 1 (annual report of major electric utilities), via PUDL.

Catalyst Cooperative's PUDL project converts FERC's XBRL filings into a
SQLite database, ``ferc1_xbrl.sqlite`` (CC-BY-4.0; ~250 MB zipped, ~2 GB
unzipped).  It is too large to fetch on every run, so it is read from a local
copy given with ``--ferc1-db`` / ``STRUCTUREFINDER_FERC1_DB`` (download
``https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/stable/ferc1_xbrl.sqlite.zip``
and unzip it).

Tables used:

* ``identification_001_duration``: respondent legal name, LEI, report year;
* ``corporations_controlled_by_respondent_103_duration`` / ``_instant``:
  companies the respondent controls, with the voting stock it owns
  (schedule page 103) - above 50% is tier A, no percentage tier B;
* ``control_over_respondent_102_duration``: free text naming who controls the
  respondent - matched against names only, so tier B.
"""

from __future__ import annotations

import html
import logging
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .. import names
from ..context import Context

log = logging.getLogger(__name__)

CONTROL_WORDS = re.compile(r"\b(subsidiar(y|ies)|wholly[- ]owned|owned by|owns|owned|controlled by|controls|"
                           r"parent|holding company)\b", re.I)
RESPONDENT_WORDS = re.compile(r"\b(respondent|the company|the utility)\b", re.I)
# words that, right after a name, show it is only the start of a longer name
CONTINUATION = names.LEGAL_SUFFIXES | {"holdco", "holdings", "holding", "group", "parent", "intermediate",
                                       "services", "capital", "enterprises", "resources", "ventures", "trust"}
PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b)", re.I)
SHARED = re.compile(r"\b(joint venture|jointly owned|co-?owned|minority)\b", re.I)
MAX_AGE_YEARS = 3


def _whole_name(norm: str, needle: str) -> bool:
    """True if some occurrence of ``needle`` in ``norm`` is not followed by a continuation word."""
    start = 0
    while True:
        i = norm.find(f" {needle} ", start)
        if i < 0:
            return False
        rest = norm[i + len(needle) + 2:].split()
        if not rest or rest[0] not in CONTINUATION:
            return True
        start = i + 1


@dataclass
class Respondent:
    entity_id: str
    name: str
    lei: str | None
    year: int
    filing: str


@dataclass
class Controlled:
    name: str
    business: str | None
    voting_pct: float | None   # 0..100


def strip_html(text: str | None) -> str:
    t = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


ABBREV = re.compile(r"\b(inc|corp|co|ltd|llc|l\.l\.c|n\.a|u\.s|no|st|jr|sr|mr|ms|dr|bros|assn|natl)\.$", re.I)


def sentences(text: str) -> list[str]:
    """Split on sentence ends, but not after abbreviations such as "Inc." or "Co."."""
    out, cur = [], ""
    for part in re.split(r"(?<=[.;])\s+", text):
        cur = f"{cur} {part}" if cur else part
        if not ABBREV.search(cur):
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return [s for s in out if s]


class Ferc1:
    family = "ferc"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        p = ctx.config.ferc1_db
        self.path = Path(p) if p else None
        self.enabled = bool(self.path and self.path.exists())
        if self.path and not self.enabled:
            ctx.error(self.family, f"FERC Form 1 database not found: {self.path}")
        self._resp: dict[str, Respondent] | None = None
        self._con = None

    def _db(self):
        if self._con is None:
            self._con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        return self._con

    def respondents(self) -> dict[str, Respondent]:
        """Latest annual filing per respondent."""
        if self._resp is None:
            self._resp = {}
            if self.enabled:
                rows = self._db().execute(
                    "SELECT entity_id, respondent_legal_name, legal_entity_identifier, report_year, filing_name, "
                    "report_period, publication_time FROM identification_001_duration")
                for eid, name, lei, year, filing, period, pub in rows:
                    try:
                        y = int(year)
                    except (TypeError, ValueError):
                        continue
                    cur = self._resp.get(eid)
                    key = (y, period == "Q4", pub or "")
                    if cur is None or key > (cur.year, True, ""):
                        lei = (lei or "").strip().upper()
                        self._resp[eid] = Respondent(eid, (name or "").strip(), lei if len(lei) == 20 else None,
                                                     y, filing)
                self.ctx.mark(self.family, "ok")
        return self._resp

    def find(self, entity_names: list[str], lei: str | None) -> Respondent | None:
        resp = self.respondents()
        if lei:
            hit = [r for r in resp.values() if r.lei == lei.upper()]
            if len(hit) == 1:
                return hit[0]
        hit = [r for r in resp.values() if names.any_names_match([r.name], entity_names, allow_missing_suffix=False)]
        return hit[0] if len(hit) == 1 else None

    def controlled(self, r: Respondent) -> list[Controlled]:
        db = self._db()
        pct = {axis: v for axis, v in db.execute(
            "SELECT corporations_controlled_by_respondent_axis, voting_stock_owned_by_respondent_percentage "
            "FROM corporations_controlled_by_respondent_103_instant WHERE filing_name = ?", (r.filing,))}
        out = []
        for axis, name, business in db.execute(
                "SELECT corporations_controlled_by_respondent_axis, name_of_company_controlled_by_respondent, "
                "company_controlled_by_respondent_kind_of_business_description "
                "FROM corporations_controlled_by_respondent_103_duration WHERE filing_name = ?", (r.filing,)):
            if not name or axis == "total" or str(name).strip().lower() in ("none", "n/a", "not applicable"):
                continue
            v = pct.get(axis)
            try:
                v = float(v) * 100 if v is not None and float(v) <= 1 else (float(v) if v is not None else None)
            except ValueError:
                v = None
            out.append(Controlled(str(name).strip(), business if business not in (None, "None") else None, v))
        return out

    def control_text(self, r: Respondent) -> str:
        row = self._db().execute("SELECT control_over_respondent_text_block FROM control_over_respondent_102_duration "
                                 "WHERE filing_name = ?", (r.filing,)).fetchone()
        return strip_html(row[0]) if row else ""

    @staticmethod
    def mentions_control(text: str, name: str, respondent: str | None = None) -> str | None:
        """The sentence of ``text`` that names ``name`` (with a legal form, not as the
        start of a longer name such as "... Holdco, LLC") next to a control word and,
        if ``respondent`` is given, also refers to the respondent."""
        for s in sentences(text):
            if not CONTROL_WORDS.search(s) or SHARED.search(s) or any(
                    float(m) <= 50 for m in PERCENT.findall(s)):
                continue  # joint ventures and stakes of 50% or less are not control
            norm = names.normalize_text(s)
            if not names.text_contains_name(norm, name) or not _whole_name(norm, names.canonical(name)):
                continue
            if respondent is not None and not (RESPONDENT_WORDS.search(s) or names.text_contains_name(
                    norm, respondent, require_suffix=False)):
                continue
            return s
        return None

    def controlled_by_name(self, entity_names: list[str], exclude: str | None = None) -> list[tuple[Respondent, str]]:
        """Recent respondents whose control statement names the entity."""
        out = []
        min_year = time.gmtime().tm_year - MAX_AGE_YEARS
        for r in self.respondents().values():
            if r.entity_id == exclude or r.year < min_year:
                continue
            text = self.control_text(r)
            if not text:
                continue
            for n in entity_names:
                s = self.mentions_control(text, n, r.name)
                if s:
                    out.append((r, s))
                    break
        return out
