"""Separately listed companies an entity's own annual report ties to it by a separation.

After a spin-off, a split or a change of name, two listed companies often share a name, an
address or a registrant, although neither owns the other.  The entity's newest annual report
names the other company next to the separation, and the other company's own annual report states
its own website.  Both together show that it is a different company with its own domains.

The list is information for the reader (and for domainfinder: these websites are not the
entity's); it adds and removes no parent or subsidiary.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from . import names

MAX_REPORTS = 12        # other companies whose annual report is read
MAX_LOOKUPS = 6         # names not in the ticker list looked up as former names
WINDOW = (250, 350)     # characters before and after the name in which the wording must stand

SEPARATION = re.compile(
    r"spin-?\s?off|spun[ -]off|split-off|former(?:ly)? (?:our )?parent"
    r"|\bdistribut(?:ed|ion) (?:of )?(?:all |approximately |\d)[^.]{0,120}(?:shares|common stock|interest)"
    r"|separat(?:ed|ion) (?:from|of)|(?:separation(?: and distribution)?|tax matters|tax disaffiliation"
    r"|transition services|employee matters) agreement"
    r"|under common control|overlapping directors|majority beneficial owner", re.I)
_WORD = re.compile(r"[A-Za-z0-9&]+(?:['\u2019.-][A-Za-z0-9&]+)*")
_SUFFIX = {"inc", "corp", "corporation", "co", "company", "ltd", "plc", "llc", "lp", "incorporated", "limited",
           "nv", "sa", "ag", "holdings", "group"}
_BEFORE_NAME = {"the", "a", "in", "by", "of", "from", "with", "and", "to", "for", "our", "between", "both", "as",
                "former", "parent", "company", "when", "after", "since", "under", "on", "at", "or", "formerly"}
_LEGAL_NAME = re.compile(r"((?:[A-Z][\w&'\u2019-]* (?:of |& )?){0,5}[A-Z][\w&'\u2019-]*,? )(Inc\.|Corp\.|Corporation|Company|Co\.|plc|Ltd\.)")


@dataclass
class SeparateCompany:
    name: str
    cik: str
    website: str
    relation: str       # "separate": listed on its own; the report does not always say on which side it stood
    source: str         # the entity's annual report

    def to_dict(self) -> dict:
        return asdict(self)


def _words(text: str) -> list[str]:
    return [re.sub(r"['\u2019.-]", "", m.group(0)).lower() for m in _WORD.finditer(text)]


def _index(tickers: list[dict], clean) -> dict[str, list[tuple[list[str], int]]]:
    index: dict[str, list[tuple[list[str], int]]] = {}
    for cik, title in {int(t["cik_str"]): t.get("title") for t in reversed(tickers)}.items():
        w = _words(clean(title))
        w = w[1:] if w[:1] == ["the"] else w
        if len(w) >= 2 and w[-1] in _SUFFIX and any(x not in _SUFFIX for x in w):
            index.setdefault(w[0], []).append((w, cik))
    return index


def _part_of_longer_name(text: str, start: int) -> bool:
    """"Bancorp, Inc." inside "Example Bancorp, Inc." is not the company called Bancorp, Inc."""
    before = re.search(r"([\w&'\u2019.-]+) $", text[max(0, start - 40):start])
    return bool(before) and (before.group(1) == "&" or before.group(1)[0].isupper()) \
        and before.group(1).lower() not in _BEFORE_NAME and not before.group(1).endswith(".")


def _near(text: str, start: int) -> bool:
    return bool(SEPARATION.search(text, max(0, start - WINDOW[0]), start + WINDOW[1]))


def listed_near_separation(text: str, tickers: list[dict], clean=lambda s: s or "") -> tuple[list[int], list[str]]:
    """(CIKs of listed companies named with their full name next to separation wording, legal
    names standing there that no listed company has today: perhaps former names)."""
    index = _index(tickers, clean)
    found = list(_WORD.finditer(text))
    words = [re.sub(r"['\u2019.-]", "", m.group(0)).lower() for m in found]
    ciks: dict[int, int] = {}
    spans: list[tuple[int, int]] = []
    for i, w in enumerate(words):
        for full, cik in index.get(w, ()):
            if words[i:i + len(full)] == full and not _part_of_longer_name(text, found[i].start()):
                spans.append((found[i].start(), found[i + len(full) - 1].end()))
                if _near(text, found[i].start()):
                    ciks[cik] = ciks.get(cik, 0) + 1
    known = {tuple(f) for fs in index.values() for f, _c in fs}
    other: dict[str, int] = {}
    for m in _LEGAL_NAME.finditer(text):
        if len(_words(m.group(0))) < 3 or tuple(_words(m.group(0))) in known or not _near(text, m.start()):
            continue        # one word and a legal form is too short to look up as a former name
        if any(a <= m.start() < b or m.start() <= a < m.end() for a, b in spans):
            continue
        other[m.group(0)] = other.get(m.group(0), 0) + 1
    by_count = lambda d: sorted(d, key=lambda k: -d[k])
    return by_count(ciks), by_count(other)


def separate_companies(svc, entity, parents, subsidiaries) -> list[SeparateCompany]:
    sec = svc.sec
    if not entity.org.cik or not sec.enabled:
        return []
    report = sec.annual_report(entity.org.cik)
    if not report:
        return []
    own_sites = set(entity.domains) | set(report.websites)
    related = [r.org for r in list(parents) + list(subsidiaries)]
    related_ciks = {int(o.cik) for o in related if o.cik} | {int(entity.org.cik)}
    related_names = [n for o in related for n in o.all_names()]
    listed = {int(t["cik_str"]) for t in sec.tickers()}
    ciks, former = listed_near_separation(report.text, sec.tickers(), sec.clean_name)
    for name in former[:MAX_LOOKUPS]:
        cik = sec.cik_by_any_name(name)
        if cik and cik in listed and cik not in ciks:
            ciks.append(cik)
    out = []
    for cik in [c for c in ciks if c not in related_ciks][:MAX_REPORTS]:
        other = sec.annual_report(cik)
        # no report or no website of its own: nothing shows that it is separate (a listed
        # subsidiary usually states the group's website)
        if not other or not other.websites or own_sites & set(other.websites):
            continue
        if names.any_names_match([other.name], related_names):
            continue
        out.append(SeparateCompany(other.name, f"{cik:010d}", other.websites[0], "separate", report.url))
    return out
