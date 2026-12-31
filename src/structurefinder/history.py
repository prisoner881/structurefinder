"""Who held a domain according to earlier scans (``--ownership-history FILE``).

Registrars hide registrants that they once named, and websites stop showing a certificate
with an organisation in it.  Whoever scans the same companies repeatedly can hand over what
earlier scans saw::

    {"format": 1, "domains": {"acme.com": [
        {"kind": "registrant",  "organisation": "Globex Inc.", "seen": "2026-05-01"},
        {"kind": "certificate", "organisation": "Globex Inc.", "seen": "2026-05-01",
         "valid_until": "2027-01-31"}]}}

These facts can be out of date (the company was sold) or somebody else's (a certificate
shared by several customers of one host), so:

* they are used only for a domain about which today's sources name no organisation;
* the newest registrant counts; certificates count only when all of them name the same one;
* a registrant not seen for ``REGISTRANT_DAYS``, or a certificate that has expired, is only a
  lead to a possible owner (up to ``LEAD_DAYS`` old), never evidence.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import domains as dom
from . import names
from .related import RelatedInput, is_operator_name, trim_org_name

REGISTRANT_DAYS = 400
LEAD_DAYS = 730


@dataclass(frozen=True)
class Holder:
    organisation: str
    kind: str           # "registrant" or "certificate"
    seen: date
    valid_until: date | None
    current: bool

    def describe(self, domain: str) -> str:
        if self.kind == "registrant":
            return f"an earlier scan (last seen {self.seen}) found {domain} registered to {self.organisation}"
        return (f"an earlier scan (last seen {self.seen}) found a certificate for {domain} issued to "
                f"{self.organisation}, valid until {self.valid_until}")


def _date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


class History:
    def __init__(self, facts: dict[str, list[dict]] | None = None, today: date | None = None):
        self.facts = facts or {}
        self.today = today or date.today()

    @classmethod
    def load(cls, path: str) -> "History":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        found = data.get("domains") if isinstance(data, dict) else None
        if not isinstance(found, dict):
            raise ValueError(f"{path} is not an ownership history (no 'domains' section)")
        facts: dict[str, list[dict]] = {}
        for name, entries in found.items():
            d = dom.registrable_domain(name)
            if d and d == str(name).lower().strip(".") and isinstance(entries, list):
                facts[d] = [e for e in entries if isinstance(e, dict)]
        return cls(facts)

    def holder(self, domain: str | None) -> Holder | None:
        """The organisation that held ``domain``, or None when unknown, too old or contradictory."""
        registrants, certificates = [], []
        for e in self.facts.get(domain or "", []):
            org, seen, until = e.get("organisation"), _date(e.get("seen")), _date(e.get("valid_until"))
            if not isinstance(org, str) or not seen:
                continue
            org = trim_org_name(org)
            if e.get("kind") == "registrant":
                age = (self.today - seen).days
                if age <= LEAD_DAYS:
                    registrants.append(Holder(org, "registrant", seen, None, age <= REGISTRANT_DAYS))
            elif e.get("kind") == "certificate" and until and (self.today - until).days <= LEAD_DAYS:
                certificates.append(Holder(org, "certificate", seen, until, until >= self.today))
        if registrants:
            newest = max(registrants, key=lambda h: h.seen)
            if is_operator_name(newest.organisation):
                return newest
        # a valid certificate says more than expired ones
        pool = [h for h in certificates if h.current] or certificates
        if not pool or not all(is_operator_name(h.organisation) for h in pool):
            return None
        best = max(pool, key=lambda h: (h.valid_until, h.seen))
        return best if all(names.names_match(h.organisation, best.organisation) for h in pool) else None

    def fill(self, related: RelatedInput) -> int:
        """Give supplied domains that name no organisation the one an earlier scan saw."""
        n = 0
        for rd in related.domains.values():
            if rd.operator():
                continue
            h = self.holder(rd.domain)
            if not h or not h.current:
                continue
            if h.kind == "registrant":
                rd.registrant_org = h.organisation
            else:
                rd.cert_org = h.organisation
            rd.sources.append(h.describe(rd.domain))
            n += 1
        return n
