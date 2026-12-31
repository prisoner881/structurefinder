"""Parser for SEC "list of subsidiaries" exhibits (10-K Exhibit 21, 20-F Exhibit 8).

The exhibits have no fixed format.  Common shapes handled here:

* HTML tables: ``Name | Jurisdiction [| Percent owned]``
* lines: ``Name (Jurisdiction)``
* lines: ``Name ........ Jurisdiction`` / ``Name<tab>Jurisdiction``
* lines: ``Name, a Delaware corporation``
* lines: ``Name [Delaware]``, and any of these followed by ``, doing business as ...``
* bare lines ending in a legal form (``Acme Widgets, LLC``)
* running text ``Name, Inc. Delaware Other Name, LLC Texas ...`` (the hidden text of
  an exhibit filed as page images)

An entry is kept only if it carries a legal form or a recognised jurisdiction,
and is dropped if a stated ownership percentage is 50% or less.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup

from .. import names
from ..jurisdictions import JURISDICTION_NAMES, is_bare_jurisdiction, normalize_jurisdiction


@dataclass
class Ex21Entry:
    name: str
    jurisdiction: str | None = None   # code, e.g. "US-DE"
    jurisdiction_text: str | None = None
    percent: float | None = None


_INLINE = re.compile(r"display\s*:\s*inline", re.I)
_ABSOLUTE = re.compile(r"position\s*:\s*absolute", re.I)
_TOP = re.compile(r"(?:^|;)\s*top\s*:\s*(-?[\d.]+)px", re.I)
_LEFT = re.compile(r"(?:^|;)\s*left\s*:\s*(-?[\d.]+)px", re.I)
_PCT = re.compile(r"^(\d{1,3}(?:\.\d+)?)\s*%?$")
_HEADER = re.compile(
    r"^(?:(?:company|legal|entity|subsidiary|corporate)\s+)?names?\b|^subsidiar(?:y|ies)\b|"
    r"\b(?:country|place|state|jurisdiction) of (?:incorporation|organi[sz]ation)\b|"
    r"^jurisdiction|^(?:state|country|place|domicile)\b|^exhibit\b|^list of\b|^significant\b|"
    r"^percent|^%|^ownership|^registrant|^the following|^as of\b|^omitted|^pursuant|^incorporated in\b|"
    r"^organized under|^\(?continued\)?$|^page\b|^\*|^note",
    re.I)
_LEADING_JUNK = re.compile(r"^\s*(?:[-•·*▪●]+|\(?\d{1,3}[.)]|\(?[a-z][.)])\s+")
_TRAILING_JUNK = re.compile(r"(?:\s*(?:\(\d{1,2}\)|\*+|†|‡|\[\d{1,2}\]|\(\w\)))+\s*$")
_PAREN = re.compile(r"^(?P<name>.+?)\s*\((?P<jur>[^()]{2,60})\)\s*$")
_BRACKET = re.compile(r"^(?P<name>.+?)\s*\[(?P<jur>[^\[\]]{2,60})\]$")
_SEPARATED = re.compile(r"^(?P<name>.+?)(?:\t+|\s{3,}|\s*[.·…_]{3,}\s*|\s+[-–—]\s+)(?P<jur>[^\t]{2,60})$")
_COMMA_JUR = re.compile(r"^(?P<name>.+?),\s+(?P<jur>[A-Z][A-Za-z .'()-]{1,40})$")
_A_STATE_CORP = re.compile(
    r"^(?P<name>.+?),?\s+an?\s+(?P<jur>[A-Z][A-Za-z .]+?)\s+(?:corporation|limited liability company|"
    r"limited partnership|general partnership|company|partnership|corp\.?|business trust|statutory trust)\.?$")
# ", doing business as Acme Grill": trade names after the legal name
_DBA = re.compile(r"[,;]?\s+(?:also\s+)?(?:doing business as|d/b/a)\s.*$", re.I)
_DBA_HEADING = re.compile(r"^(?:also\s+)?(?:doing business (?:as|under)|d/b/a)\b[^\[\]]*:?$", re.I)
_PCT_IN_NAME = re.compile(r"\s*[\(\[]?(\d{1,3}(?:\.\d+)?)\s*%\s*(?:owned|ownership|interest)?[\)\]]?\s*$", re.I)

# the legal description alone, on its own line under the name
_DESCRIPTION_ONLY = re.compile(
    r"^an?\s+(?:[A-Z][\w.]+\s+){0,2}(?:limited liability company|limited partnership|corporation|company|partnership)$", re.I)

# "(ii) Acme Pty Ltd": the entry's number in a nested list
_LIST_NUMBER = re.compile(r"^\((?:[ivx]{1,5}|[a-z]|\d{1,3})\)\s+(?=\S)")

MAX_NAME_WORDS = 16
# words that occur in sentences/footnotes but practically never in company names
_SENTENCE_WORDS = re.compile(r"\b(?:is|are|was|were|not|that|which|would|has|have|been|our|we|its|than|such|these|those)\b", re.I)


def _clean(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = _LEADING_JUNK.sub("", text)
    text = _LIST_NUMBER.sub("", text)
    text = _TRAILING_JUNK.sub("", text)
    return text.strip(" :;,")


def _plausible_name(name: str, excluded: list[str]) -> bool:
    if not name or not re.search(r"[A-Za-z]{2}", name):
        return False
    if _HEADER.search(name):
        return False
    if len(name.split()) > MAX_NAME_WORDS or len(name) > 200:
        return False
    if _SENTENCE_WORDS.search(name):
        return False
    if _DESCRIPTION_ONLY.match(name):
        return False
    if is_bare_jurisdiction(name):  # a bare jurisdiction, not a company
        return False
    if names.any_names_match([name], excluded, allow_missing_suffix=False):
        return False
    return True


def _entry(name: str, jur_text: str | None, pct: float | None, excluded: list[str]) -> Ex21Entry | None:
    name = _clean(name)
    m = _PCT_IN_NAME.search(name)
    if m and pct is None:
        pct = float(m.group(1))
        name = name[: m.start()].strip(" ,;-")
    jur = normalize_jurisdiction(jur_text) if jur_text else None
    if not _plausible_name(name, excluded):
        return None
    if not jur and not names.has_legal_suffix(name):
        return None
    if pct is not None and pct <= 50:
        return None
    return Ex21Entry(name=name, jurisdiction=jur, jurisdiction_text=jur_text if jur else None, percent=pct)


def parse_line(line: str, excluded: list[str]) -> Ex21Entry | None:
    # Keep internal runs of whitespace/tabs: they separate name and jurisdiction.
    raw = _LEADING_JUNK.sub("", line.replace("\xa0", " ").strip())
    if not raw:
        return None
    raw = _DBA.sub("", raw)
    collapsed = _clean(raw)
    for pattern in (_A_STATE_CORP, _PAREN, _BRACKET, _SEPARATED, _COMMA_JUR):
        for candidate in ((raw, collapsed) if pattern is _SEPARATED else (collapsed,)):
            m = pattern.match(candidate)
            if m and normalize_jurisdiction(m.group("jur")):
                return _entry(m.group("name"), m.group("jur").strip(), None, excluded)
    return _entry(collapsed, None, None, excluded)


# Running text: names and jurisdictions one after the other, without any separator.
_FORM = (r"(?:Incorporated|Inc|INC|LTD|CORP|SNC|AG|SA|L\.L\.C|LLC|Limited Partnership|Limited|Ltd|Corporation|Corp|Company|Co|L\.L\.P|LLP|"
         r"L\.P|LP|PLC|GmbH|B\.V|N\.V|S\.?A\.?\s+de\s+C\.?V|S\.?\s?de\s+R\.?L\.?(?:\s+de\s+C\.?V)?|S\.A\.S|SAS|S\.A)\b\.?")
_FORMS = re.compile(rf"(?<![\w.]){_FORM}(?:,?\s+{_FORM})*")
_JUR = "|".join(re.escape(j) for j in sorted(JURISDICTION_NAMES, key=len, reverse=True))
_RUNNING = re.compile(rf"(?P<name>\S.*?(?<![\w.]){_FORM}(?:,?\s+{_FORM})*)\s+(?P<jur>(?i:{_JUR}))"
                      rf"(?:\s*\((?P<state>(?i:{_JUR}))\))?(?:\s+(?P<pct>\d{{1,3}}(?:\.\d+)?)\s*%)?(?=\s|$)")
_COLUMN_TITLES = re.compile(
    r"^.{0,120}?\b(?:jurisdiction|state|country|place)\b.{0,40}?\bof\s+(?:incorporation|organi[sz]ation|formation)\s+", re.I)
_TWO_JURISDICTIONS = re.compile(rf"\b(?i:{_JUR})\s+(?i:{_JUR})\b")
_MIN_RUNNING_FORMS = 5


def parse_running_text(line: str, excluded: list[str]) -> list[Ex21Entry]:
    """Entries of a long text in which each name is followed by its jurisdiction
    and then by the next name. Exhibits filed as page images carry their list only
    like this. The end of a name is known only from its legal form directly before
    a jurisdiction, so the text is used only if nearly all legal forms in it are
    followed by one (not when the columns were read one after the other), and a
    stretch that may hold two names is left out."""
    text = _COLUMN_TITLES.sub("", " ".join(line.replace("\xa0", " ").split()))
    forms = len(_FORMS.findall(text))
    if forms < _MIN_RUNNING_FORMS:
        return []
    found = list(_RUNNING.finditer(text))
    if len(found) < 0.8 * forms:
        return []
    out = []
    for m in found:
        name = m.group("name")
        if len(_FORMS.findall(name)) != 1 or _TWO_JURISDICTIONS.search(name) or "%" in name:
            continue
        if re.search(rf"\b(?i:{_JUR})\s+{re.escape(name.split()[0])}\s", name):
            continue  # "Acme Fund Ohio Acme Tools Inc.": the first name had no legal form
        # "Acme Inc. United States (Nevada) 100%": the state is the jurisdiction
        e = _entry(name, m.group("state") or m.group("jur"), float(m.group("pct")) if m.group("pct") else None, excluded)
        if e:
            out.append(e)
    return out


_ROW_NUMBER = re.compile(r"^(?:\(?\d{1,4}[.)]?|[IVX]{1,5})$")  # also the level in the group (I, II, III)
# Section headings of entities that are not subsidiaries ("Joint ventures and
# associates", "Equity method investees", "Other unconsolidated investments"): the
# heading starts with the keyword, optionally after a qualifier, and uses its plural or
# heading form, so entries such as "Columbia Midtown Joint Venture" or "P&L Associates"
# are not headings.
_NOT_SUBSIDIARY_HEADING = re.compile(
    r"^(?:(?:list of|other|investments? in|interests? in|significant|principal|material|"
    r"unconsolidated|non-?consolidated)\s+)*"
    r"(?:joint(?:ly controlled)?\s+(?:ventures|operations|arrangements|entities)|associates\b|"
    r"associated (?:companies|undertakings|entities)|equity[- ]accounted|equity[- ]method|"
    r"unconsolidated|non-?consolidated)", re.I)
_SUBSIDIARY_HEADING = re.compile(r"\bsubsidiar(y|ies)\b", re.I)


def section_heading(text: str) -> str | None:
    """"skip" for a heading introducing entities that are not subsidiaries, "keep" for
    a heading introducing subsidiaries, None for anything else (entries included)."""
    text = _clean(text)
    if not text or len(text.split()) > 12 or names.has_legal_suffix(text):
        return None
    entry = parse_line(text, [])
    if entry and names.has_legal_suffix(entry.name):
        return None  # an entry ("Smith Associates, Inc. (Delaware)"), not a heading
    if _SUBSIDIARY_HEADING.search(text):
        return "keep"  # also "Subsidiaries, Joint Ventures and Affiliates": all listed together
    if len(text.split()) >= 2 and _NOT_SUBSIDIARY_HEADING.match(text):
        return "skip"
    return None


def _parse_row(cells: list[str], excluded: list[str]) -> Ex21Entry | None:
    cells = [c for c in (_clean(c) for c in cells) if c and c not in {"%", "$"}]
    if not cells:
        return None
    if len(cells) == 1:
        return parse_line(cells[0], excluded)
    name = jur_text = None
    pct = None
    for cell in cells:
        m = _PCT.match(cell)
        if m and name is not None:
            if pct is None:
                pct = float(m.group(1))
            continue
        if name is None:
            if is_bare_jurisdiction(cell):
                continue  # leading jurisdiction column / section heading
            if _ROW_NUMBER.match(cell):
                continue  # leading row-number column ("1.", "(12)")
            name = cell
        elif jur_text is None and normalize_jurisdiction(cell):
            jur_text = cell
    if name is None:
        return None
    if jur_text is None:
        return parse_line(name, excluded) if pct is None else _entry(name, None, pct, excluded)
    return _entry(name, jur_text, pct, excluded)


def _cell_lines(td) -> list[str]:
    """Text lines of a table cell, split at block elements (div, p, br)."""
    blocks = td.find_all(["div", "p"], recursive=True)
    if len(blocks) < 2 and not td.find("br"):
        text = td.get_text(" ", strip=True)
        return [text] if text else []
    parts: list[str] = []
    for node in td.find_all(["div", "p", "br"]):
        if node.name == "br":
            node.replace_with("\n")
        else:
            node.insert_after("\n")
    for line in td.get_text("").split("\n"):
        line = " ".join(line.split())
        if line:
            parts.append(line)
    return parts


def _row_variants(tr) -> list[list[str]]:
    """Cells of a table row; rows whose cells stack several entries line by line
    (name cell and jurisdiction cell each holding N lines) become N rows."""
    tds = tr.find_all(["td", "th"])
    plain = [td.get_text(" ", strip=True) for td in tds]
    lines = [_cell_lines(td) for td in tds]
    n = max((len(x) for x in lines), default=0)
    if n < 2:
        return [plain]
    multi = [x for x in lines if len(x) > 1]
    if not all(len(x) == n for x in multi) or len(multi) < 2:
        return [plain]
    rows = []
    for i in range(n):
        rows.append([x[i] if len(x) == n else (x[0] if x else "") for x in lines])
    return rows


_FOOTNOTE_MARK = re.compile(r"^(?P<name>.*\S)\s+\d{1,2}$")


def _drop_footnote_marks(entries: list[Ex21Entry]) -> None:
    """A raised footnote number becomes part of the text: "Acme Tools, Inc. 2".  A number
    after the legal form is dropped, unless the list has several companies that differ only
    by it ("Acme Funding LLC 1", "Acme Funding LLC 2")."""
    bare = {}
    for e in entries:
        m = _FOOTNOTE_MARK.match(e.name)
        if m and names.has_legal_suffix(m.group("name")):
            bare.setdefault(names.canonical(m.group("name")), {}).setdefault(e.name, []).append(e)
    for same in bare.values():
        if len(same) == 1:
            for e in next(iter(same.values())):
                e.name = _FOOTNOTE_MARK.match(e.name).group("name")


def parse_exhibit(content: str, filer_names: list[str] | None = None) -> list[Ex21Entry]:
    """Parse an Exhibit 21 document (HTML or plain text) into subsidiary entries.

    ``filer_names`` are excluded (exhibits often repeat the registrant's name
    as a heading).
    """
    excluded = list(filer_names or [])
    if "<" not in content[:2000] and "<" not in content[-2000:]:
        content = "<pre>" + content.replace("&", "&amp;").replace("<", "&lt;") + "</pre>"
    soup = BeautifulSoup(content, "lxml")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()

    # Inline elements styled as blocks of text runs (spacers between the words of
    # PDF-converted pages) belong to the surrounding text: keep them as spaces.
    # Only leaf elements: filings often wrap the whole subsidiary table in an
    # inline-block container, which must stay intact.
    for d in soup.find_all(style=_INLINE):
        if d.find(True) is None and len(d.get_text()) <= 200:
            d.replace_with(" " + d.get_text() + " ")

    entries: list[Ex21Entry] = []
    # PDF-converted pages place every cell as an absolutely positioned block;
    # blocks on the same line (same page and 'top') form one row.
    positioned = [d for d in soup.find_all(["div", "span", "p"]) if _TOP.search(d.get("style") or "")
                  and _ABSOLUTE.search(d.get("style") or "") and not d.find(["div", "span", "p"])]
    if len(positioned) >= 6:
        rows: dict[tuple, list] = {}
        for d in positioned:
            style = d.get("style") or ""
            top = round(float(_TOP.search(style).group(1)))
            left_m = _LEFT.search(style)
            left = float(left_m.group(1)) if left_m else 0.0
            rows.setdefault((id(d.parent), top), []).append((left, d.get_text(" ", strip=True)))
        for cells in rows.values():
            e = _parse_row([t for _, t in sorted(cells)], excluded)
            if e:
                entries.append(e)
        for d in positioned:
            d.decompose()
    skipping = False  # inside a "Joint ventures" / "Associates" section
    for tr in soup.find_all("tr"):
        filled = [c for c in (td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])) if c]
        heading = section_heading(filled[0]) if len(filled) == 1 else None
        if heading:
            skipping = heading == "skip"
            continue
        if skipping:
            continue
        for cells in _row_variants(tr):
            e = _parse_row(cells, excluded)
            if e:
                entries.append(e)
    for table in soup.find_all("table"):
        table.decompose()

    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "pre"]):
        tag.insert_after("\n")
    skipping = trade_names = False
    for line in soup.get_text().splitlines():
        heading = section_heading(line)
        if heading:
            skipping = heading == "skip"
            continue
        if _DBA_HEADING.match(_clean(line)):
            trade_names = True  # "Also doing business as:", then one trade name per line
            continue
        if skipping:
            continue
        running = parse_running_text(line, excluded) if len(line) > 300 else []
        if running:
            entries.extend(running)
            continue
        e = parse_line(line, excluded)
        if e and trade_names and not e.jurisdiction:
            continue
        if e:
            trade_names = False
            entries.append(e)

    _drop_footnote_marks(entries)
    seen, out = set(), []
    for e in entries:
        key = names.canonical(e.name)
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out
