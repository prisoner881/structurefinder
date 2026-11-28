"""Denmark: the Central Business Register (CVR), legal-owner register.

The Danish Business Authority (Erhvervsstyrelsen) records, for every Danish
company, its legal owners holding at least 5% of capital or votes, with the
stake given as the lower bound of a band (5, 10, 15, 20, 25, 33.33, 50,
66.67, 90, 100%).  Bulk/system access is free but needs credentials issued on
request by the Authority ("CVR system-til-system adgang"):
``--cvr-user`` / ``--cvr-password`` or ``STRUCTUREFINDER_CVR_USER`` /
``STRUCTUREFINDER_CVR_PASSWORD``.  **Dormant without them.**

Endpoint: ``POST http://distribution.virk.dk/cvr-permanent/virksomhed/_search``
(Elasticsearch, HTTP basic authentication).

Rules: a current stake whose band starts above 50% (66.67% or more), or
voting rights in such a band, is control and tier A.  The 50-66.67% band can
mean exactly 50%, so it is tier B.
"""

from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass

from .. import names
from ..context import Context

log = logging.getLogger(__name__)

URL = "http://distribution.virk.dk/cvr-permanent/virksomhed/_search"
OWNER_REGISTER = "EJERREGISTER"
PCT_ATTRS = ("EJERANDEL_PROCENT", "EJERANDEL_STEMMERET_PROCENT")


@dataclass
class CvrOwner:
    name: str
    cvr: str | None           # CVR number if the owner is a Danish company
    kind: str                 # VIRKSOMHED (company) | PERSON | ANDEN_DELTAGER (e.g. a foreign company)
    share: float              # lower bound of the band, 0..1 (max of capital and votes)


@dataclass
class CvrCompany:
    cvr: str
    name: str
    website: str | None
    owners: list[CvrOwner]


def _current(items: list | None) -> dict | None:
    """The entry of a CVR time series whose period is still open."""
    for it in items or []:
        if isinstance(it, dict) and not ((it.get("periode") or {}).get("gyldigTil")):
            return it
    return None


def _float(v) -> float | None:
    try:
        f = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return f / 100 if f > 1 else f


def _owners(v: dict) -> list[CvrOwner]:
    out = []
    for rel in v.get("deltagerRelation") or []:
        d = rel.get("deltager") or {}
        share = None
        for org in rel.get("organisationer") or []:
            onames = [n.get("navn") for n in org.get("organisationsNavn") or [] if isinstance(n, dict)]
            if OWNER_REGISTER not in onames:
                continue
            for member in org.get("medlemsData") or []:
                for attr in member.get("attributter") or []:
                    if attr.get("type") in PCT_ATTRS:
                        cur = _current(attr.get("vaerdier"))
                        f = _float(cur.get("vaerdi")) if cur else None
                        if f is not None:
                            share = max(share or 0.0, f)
        if share is None:
            continue
        cur_name = _current(d.get("navne")) or (d.get("navne") or [{}])[-1]
        name = (cur_name or {}).get("navn") or ""
        kind = d.get("enhedstype") or ""
        key = d.get("forretningsnoegle")
        out.append(CvrOwner(name=name, cvr=str(key) if kind == "VIRKSOMHED" and key else None, kind=kind, share=share))
    return out


def parse_company(source: dict) -> CvrCompany | None:
    v = source.get("Vrvirksomhed") or {}
    if not v.get("cvrNummer"):
        return None
    meta = v.get("virksomhedMetadata") or {}
    name = (meta.get("nyesteNavn") or {}).get("navn") or ((_current(v.get("navne")) or {}).get("navn")) or ""
    site = _current(v.get("hjemmeside"))
    return CvrCompany(cvr=str(v["cvrNummer"]), name=name, website=(site or {}).get("kontaktoplysning"),
                      owners=_owners(v))


class Cvr:
    family = "dk_cvr"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        user, pw = ctx.config.cvr_user, ctx.config.cvr_password
        self.enabled = bool(user and pw)
        self._auth = "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode() if self.enabled else ""
        if not self.enabled:
            ctx.mark(self.family, "skipped: no CVR credentials (set STRUCTUREFINDER_CVR_USER/_PASSWORD)")

    def _search(self, query: dict, size: int = 50) -> list[CvrCompany]:
        body = json.dumps({"query": query, "size": size})
        resp = self.ctx.http.post(URL, body, headers={"Authorization": self._auth,
                                                      "Content-Type": "application/json"}, timeout=60)
        if not resp.ok:
            self.ctx.error(self.family, resp.describe())
            return []
        try:
            hits = resp.json().get("hits", {}).get("hits", [])
        except ValueError:
            self.ctx.error(self.family, "invalid JSON")
            return []
        self.ctx.mark(self.family, "ok")
        return [c for c in (parse_company(h.get("_source") or {}) for h in hits) if c]

    def by_cvr(self, cvr: str) -> CvrCompany | None:
        res = self._search({"term": {"Vrvirksomhed.cvrNummer": cvr}}, 1)
        return res[0] if res else None

    def find(self, entity_names: list[str]) -> CvrCompany | None:
        """The unique company whose current name is exactly one of these."""
        if not self.enabled:
            return None
        found = {}
        for n in entity_names[:3]:
            for c in self._search({"match_phrase": {"Vrvirksomhed.virksomhedMetadata.nyesteNavn.navn": n}}):
                if names.names_match(c.name, n, allow_missing_suffix=False):
                    found[c.cvr] = c
        return next(iter(found.values())) if len(found) == 1 else None

    def owned_by(self, cvr: str, limit: int = 500) -> list[tuple[CvrCompany, CvrOwner]]:
        """Companies in which ``cvr`` is a registered legal owner, with its stake."""
        out = []
        for c in self._search({"term": {"Vrvirksomhed.deltagerRelation.deltager.forretningsnoegle": cvr}}, limit):
            for o in c.owners:
                if o.cvr == cvr:
                    out.append((c, o))
        return out
