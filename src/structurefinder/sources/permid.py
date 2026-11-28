"""LSEG Open PermID record matching (optional; needs a free API token).

Open PermID has no parent/subsidiary data, so it is used only as an
*identifier bridge*: when two differently written names resolve to the same
PermID with an "Excellent" match, that corroborates a fuzzy name match.

Dormant unless ``STRUCTUREFINDER_PERMID_KEY`` / ``--permid-key`` is set.  The
free tier allows about 5,000 matched records per token, so results are cached
on disk and only fuzzy-candidate names are ever sent.
API: https://developers.lseg.com/en/api-catalog/open-perm-id
"""

from __future__ import annotations

import csv
import io
import json
import threading
from pathlib import Path

from .. import jurisdictions, names
from ..context import Context
from ..models import OrgRef

MATCH_URL = "https://api-eit.refinitiv.com/permid/match"
MIN_SCORE = 0.9  # "Excellent"


class PermId:
    family = "permid"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.key = ctx.config.permid_key
        self.enabled = bool(self.key)
        self._lock = threading.Lock()
        self._cache_path = Path(ctx.config.cache_dir) / "permid_matches.json" if ctx.config.cache_dir else None
        self._cache: dict[str, str | None] = {}
        if self._cache_path and self._cache_path.exists():
            try:
                self._cache = json.loads(self._cache_path.read_text("utf-8"))
            except (OSError, ValueError):
                self._cache = {}
        if not self.enabled:
            ctx.mark(self.family, "skipped: no API token (set STRUCTUREFINDER_PERMID_KEY)")

    def _save(self) -> None:
        if self._cache_path:
            try:
                self._cache_path.parent.mkdir(parents=True, exist_ok=True)
                self._cache_path.write_text(json.dumps(self._cache), "utf-8")
            except OSError:
                pass

    @staticmethod
    def _key(org: OrgRef) -> str:
        return f"{names.canonical(org.name)}|{jurisdictions.country_of(org.jurisdiction) or ''}"

    def match(self, org: OrgRef) -> str | None:
        """PermID of ``org`` if Open PermID matches it with an Excellent score."""
        if not self.enabled or not org.name:
            return None
        key = self._key(org)
        with self._lock:
            if key in self._cache:
                return self._cache[key]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["LocalID", "Standard Identifier", "Name", "Country", "Street", "City", "PostalCode", "State",
                    "Website"])
        w.writerow(["1", f"LEI:{org.lei}" if org.lei else "", org.name,
                    jurisdictions.country_of(org.jurisdiction) or "", "", "", "", "", ""])
        resp = self.ctx.http.post(MATCH_URL, buf.getvalue(), headers={
            "Content-Type": "text/plain", "X-AG-Access-Token": self.key,
            "x-openmatch-numberOfMatchesPerRecord": "1", "x-openmatch-dataType": "Organization"})
        result = None
        if resp.ok:
            self.ctx.mark(self.family, "ok")
            try:
                rows = resp.json().get("outputContentResponse") or []
            except ValueError:
                rows = []
            for row in rows:
                score = str(row.get("Match Score") or "0").rstrip("%")
                try:
                    value = float(score)
                    value = value / 100 if value > 1 else value
                except ValueError:
                    value = 0.0
                if value >= MIN_SCORE and row.get("Match OpenPermID"):
                    result = str(row["Match OpenPermID"]).rsplit("/", 1)[-1]
        else:
            self.ctx.error(self.family, resp.describe())
            return None  # do not cache failures
        with self._lock:
            self._cache[key] = result
            self._save()
        return result
