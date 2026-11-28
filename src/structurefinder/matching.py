"""Identifier-first matching helpers.

Names are a poor key: abbreviations ("FINL"), changes of legal form, word
order, aliases and translations defeat deterministic rules, while fuzzy
similarity alone merges different companies ("ADP, Inc." vs "ADP Private
Limited").  So:

1. **Identifiers first** - :class:`IdentifierAssigner` gives name-only records
   (Exhibit 21 entries, domain registrants) an LEI when GLEIF has exactly one
   live record with that exact legal name in a compatible jurisdiction.  Records
   then cluster on identifiers.
2. **Fuzzy matching proposes, corroboration decides** - :func:`similarity`
   scores two names; a pair above :data:`FUZZY_THRESHOLD` is treated as the same
   organisation only if something independent agrees (:func:`corroboration`):
   the same company register, a shared website domain, or the same Open PermID.
   Uncorroborated pairs are only reported as "possible matches".
"""

from __future__ import annotations

import logging

from rapidfuzz import fuzz

from . import domains as dom
from . import jurisdictions, names
from .models import Claim, OrgRef
from .sources import gleif as gleif_mod

log = logging.getLogger(__name__)

FUZZY_THRESHOLD = 90.0    # same organisation if corroborated
POSSIBLE_THRESHOLD = 85.0  # reported as a possible match


def similarity(a: str, b: str) -> float:
    """0-100 similarity of two organisation names, ignoring legal forms,
    punctuation and word order.  The first distinctive word must agree, so
    "Truist Bank" vs "Trust Bank" or "ADP Inc" vs "AMP Inc" stay apart."""
    ca, cb = names.core(a), names.core(b)
    if not ca or not cb:
        return 0.0
    first_a = next((t for t in ca.split() if t not in names.GENERIC_WORDS), ca.split()[0])
    first_b = next((t for t in cb.split() if t not in names.GENERIC_WORDS), cb.split()[0])
    if first_a != first_b:
        return 0.0
    return float(fuzz.token_sort_ratio(ca, cb))


def best_similarity(names_a: list[str], names_b: list[str]) -> float:
    return max((similarity(x, y) for x in names_a if x for y in names_b if y), default=0.0)


def _domains(org: OrgRef) -> set[str]:
    return {d for d in (dom.website_domain(u) for u in org.websites) if d}


def corroboration(a: OrgRef, b: OrgRef, permid=None) -> str | None:
    """Independent evidence that two similarly named records are one organisation."""
    if a.conflicts_with(b):
        return None
    if jurisdictions.same_registry(a.jurisdiction, b.jurisdiction):
        return f"same company register ({a.jurisdiction})"
    shared = _domains(a) & _domains(b)
    if shared:
        return f"shared website ({sorted(shared)[0]})"
    if permid is not None and permid.enabled:
        pa, pb = permid.match(a), permid.match(b)
        if pa and pb and pa == pb:
            return f"same Open PermID ({pa})"
    return None


class IdentifierAssigner:
    """Give name-only claims an LEI from an exact legal-name + jurisdiction match."""

    def __init__(self, svc, max_lookups: int):
        self.svc = svc
        self.max_lookups = max_lookups

    def assign(self, claims: list[Claim]) -> int:
        known = {names.canonical(n) for c in claims if c.org.lei for n in c.org.all_names()}
        todo: dict[tuple[str, str], list[Claim]] = {}
        for c in claims:
            o = c.org
            if o.lei or o.cik or o.rssd or o.ch_number or o.wikidata or not o.jurisdiction:
                continue
            if not names.has_legal_suffix(o.name) or names.canonical(o.name) in known:
                continue
            todo.setdefault((names.canonical(o.name), o.jurisdiction), []).append(c)
        if len(todo) > self.max_lookups:
            self.svc.ctx.warn(f"GLEIF identifier lookups for name-only records were limited to {self.max_lookups} "
                              f"of {len(todo)} (see --max-identifier-lookups).")
        assigned = 0
        for (key, juris), group in list(todo.items())[: self.max_lookups]:
            recs = []
            for r in self.svc.gleif.search_by_name(group[0].org.name, quick=True):
                ref = gleif_mod.orgref_from_record(r)
                if not any(names.canonical(n) == key for n in ref.all_names()):
                    continue
                if not (jurisdictions.same_registry(ref.jurisdiction, juris)
                        or (ref.jurisdiction and ref.jurisdiction == juris)
                        or (len(juris) == 2 and juris not in jurisdictions.SUBNATIONAL_REGISTRIES
                            and jurisdictions.country_of(ref.jurisdiction) == juris)):
                    continue
                recs.append(ref)
            if len({r.lei for r in recs}) != 1:
                continue
            ref = recs[0]
            for c in group:
                c.org.lei = ref.lei
                if ref.jurisdiction and len(ref.jurisdiction) > len(c.org.jurisdiction or ""):
                    c.org.jurisdiction = ref.jurisdiction
                c.evidence.details["lei_assigned"] = "exact legal name and jurisdiction match in GLEIF"
            assigned += 1
        return assigned
