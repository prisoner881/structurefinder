"""Company-name normalisation and conservative matching.

Two forms are derived from a name:

* **canonical** - lower-case ASCII, punctuation removed, legal-form words
  normalised ("Incorporated" -> "inc", "L.L.C." -> "llc") but kept.
* **core** - the canonical form with trailing legal-form tokens removed.

Matching is deliberately strict.  There is no fuzzy scoring: two names match
only if their canonical forms are identical, or their cores are identical and
their legal forms are compatible.
"""

from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

# single-word normalisations applied token by token
_WORD_MAP = {
    "incorporated": "inc",
    "incorporation": "inc",
    "corporation": "corp",
    "company": "co",
    "companies": "cos",
    "limited": "ltd",
    "limitada": "ltda",
    "ltée": "ltee",
    "plc": "plc",
    "gesellschaft": "gesellschaft",
}

# multi-word legal forms, applied (in order) to the token string after _WORD_MAP
_PHRASE_MAP = [
    ("public ltd co", "plc"),
    ("ltd liability co", "llc"),
    ("ltd liability partnership", "llp"),
    ("ltd liability limited partnership", "lllp"),
    ("ltd partnership", "lp"),
    ("unltd co", "uc"),
    ("unlimited co", "uc"),
    ("designated activity co", "dac"),
    ("gesellschaft mit beschrankter haftung", "gmbh"),
    ("mit beschrankter haftung", "mbh"),
    ("aktiengesellschaft", "ag"),
    ("kommanditgesellschaft", "kg"),
    ("sociedad anonima", "sa"),
    ("societe anonyme", "sa"),
    ("sociedade anonima", "sa"),
    ("societa per azioni", "spa"),
    ("societa a responsabilita limitata", "srl"),
    ("societe par actions simplifiee", "sas"),
    ("societe a responsabilite limitee", "sarl"),
    ("sociedad de responsabilidad limitada", "srl"),
    ("besloten vennootschap", "bv"),
    ("naamloze vennootschap", "nv"),
    ("national association", "na"),          # US national banks: "N.A."
    ("federal savings bank", "fsb"),
    ("private ltd", "pvt ltd"),
    ("proprietary ltd", "pty ltd"),
    ("kabushiki kaisha", "kk"),
    ("aktiebolag", "ab"),
    ("aksjeselskap", "as"),
    ("aktieselskab", "as"),
    ("anpartsselskab", "aps"),
]

# tokens that are legal forms (stripped from the end of a name to get the core)
LEGAL_SUFFIXES = frozenset("""
inc corp co cos ltd llc lp llp lllp plc pllc pc gmbh mbh ag kg kgaa se sa sas sasu sarl
bv nv srl spa sl slu ab publ as asa aps oy oyj kk gk pte pty pvt ltda ltee uc ulc dac
ug cv sapi de rl bhd sdn tbk jsc ojsc pjsc ooo zao ao spzoo sp zoo kft zrt nyrt doo dd
ead sro lda sc scs sca scrl cvba bvba sprl ehf hf sal wll fze fzco fzllc lc unltd
na nyrt sapa sae saa sab saic sacv bhd mbh co kgaa limited
""".split())

# tokens that describe an organisation but are not distinctive on their own
GENERIC_WORDS = frozenset("""
the and of group holding holdings international intl global worldwide services service
solutions systems technologies technology company co corp inc ltd llc enterprises
industries partners management capital ventures trust bank investments
""".split())

# single leading words too common to show two companies are one business
COMMON_LEAD = frozenset("""
american national united first general international global new north south east west pacific atlantic
southern northern central royal standard citizens community peoples people farmers union capital energy
health us usa great golden premier advanced allied
""".split())


def head_word(name: str | None) -> str | None:
    """The distinctive first word of a name (\"quest\" for \"Quest Diagnostics Inc.\"): at least
    four characters and not a word too common to identify a company, else None."""
    tokens = core(name).split()
    if not tokens:
        return None
    w = tokens[0]
    if len(w) < 4 or w in COMMON_LEAD or w in GENERIC_WORDS:
        return None
    return w


# words that mark a name as an organisation even without a legal form
# ("SunTrust Bank", "Truist Foundation"), unlike a private individual's name
ORGANISATION_WORDS = frozenset("""
bank banks bancorp trust group holding holdings company companies technologies technology systems services
service solutions software networks network communications labs laboratories foundation university college
association institute partners capital financial finance insurance international industries enterprises
media energy health healthcare pharmaceuticals ventures management securities investments realty properties
consulting corporation incorporated limited store stores markets motors airlines bancshares credit union
""".split())


# trailing words that can be dropped to get the brand behind a company name
# ("SunTrust Bank" -> "suntrust", "Aerohive Networks" -> "aerohive")
GENERIC_TAIL = frozenset("""
bank banks bancorp bancorporation bancshares bankshares financial holdings holding group fsb ssb na
networks network systems software technologies technology solutions communications labs services international
""".split())


def brand_core(name: str | None) -> str:
    """Core name without trailing generic words (keeps at least one word)."""
    tokens = core(name).split()
    if tokens[-2:] == ["national", "association"]:
        tokens = tokens[:-2]
    while len(tokens) > 1 and tokens[-1] in GENERIC_TAIL:
        tokens = tokens[:-1]
    return " ".join(tokens)


# trailing words that mark a holding or group company ("Leidos Holdings", "KKR & Co.")
HOLDING_TAIL = frozenset({"holdings", "holding", "group", "and", "co"})
# ... and words that often follow a group's short name in its full name ("MGM Resorts
# International" on mgmresorts.com); used only as a last resort
BROAD_TAIL = HOLDING_TAIL | {"international", "worldwide"}


def label_forms(name: str | None, *, holding: bool = False, broad: bool = False) -> set[str]:
    """Spellings of a name as a domain label: the core name without spaces or
    punctuation, with "&" read as "and" or dropped ("AT&T" -> "atandt", "att").
    ``holding`` also drops trailing holding/group words ("Leidos Holdings" -> "leidos");
    ``broad`` also drops "International"/"Worldwide"."""
    out: set[str] = set()
    for variant in (name or "", re.sub(r"\s*[&+]\s*", " ", name or "")):
        tokens = core(variant).split()
        while len(tokens) > 1 and tokens[-1] == "and":
            tokens.pop()
        out.add("".join(tokens))
        if holding or broad:
            tail = BROAD_TAIL if broad else HOLDING_TAIL
            while len(tokens) > 1 and tokens[-1] in tail:
                tokens.pop()
            out.add("".join(tokens))
    return out - {""}


def looks_like_organisation(name: str | None) -> bool:
    """True if ``name`` carries a legal form or an organisation word (vs. a
    private individual's name such as "Jose Viera Zarate")."""
    if not name:
        return False
    if has_legal_suffix(name):
        return True
    return any(t in ORGANISATION_WORDS for t in canonical(name).split())


_SINGLE_LETTER_RUN = re.compile(r"\b(?:[a-z0-9] )+[a-z0-9]\b")


def _ascii(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch))


@lru_cache(maxsize=65536)
def canonical(name: str | None) -> str:
    """Return the canonical form of a company name ("" for empty input)."""
    if not name:
        return ""
    s = _ascii(name).lower()
    s = s.replace("&", " and ").replace("+", " and ")
    s = re.sub(r"['’`´]", "", s)          # McDonald's -> mcdonalds
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    # collapse runs of single characters: "l l c" -> "llc", "s a" -> "sa"
    s = _SINGLE_LETTER_RUN.sub(lambda m: m.group(0).replace(" ", ""), s)
    tokens = [_WORD_MAP.get(t, t) for t in s.split()]
    s = " ".join(tokens)
    for phrase, repl in _PHRASE_MAP:
        s = re.sub(rf"\b{phrase}\b", repl, s)
    tokens = s.split()
    if len(tokens) > 1 and tokens[0] == "the":
        tokens = tokens[1:]
    return " ".join(tokens)


def split_suffix(name: str | None) -> tuple[str, tuple[str, ...]]:
    """Split a name into (core, legal-form tokens)."""
    tokens = canonical(name).split()
    suffix: list[str] = []
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        suffix.insert(0, tokens.pop())
    return " ".join(tokens), tuple(suffix)


def core(name: str | None) -> str:
    return split_suffix(name)[0]


def has_legal_suffix(name: str | None) -> bool:
    return bool(split_suffix(name)[1])


def is_distinctive(core_name: str) -> bool:
    """True if a core name is specific enough to be matched on its own."""
    tokens = [t for t in core_name.split() if t not in GENERIC_WORDS]
    if not tokens:
        return False
    return len("".join(tokens)) >= 3


def names_match(a: str | None, b: str | None, *, allow_missing_suffix: bool = True) -> bool:
    """Conservative equality test for two organisation names.

    * identical canonical forms always match;
    * otherwise the cores must be identical and distinctive, and the legal
      forms must be identical - or, if ``allow_missing_suffix``, one side may
      have no legal form at all (e.g. a Wikidata label "WhatsApp" versus the
      legal name "WhatsApp LLC").
    """
    ca, cb = canonical(a), canonical(b)
    if not ca or not cb:
        return False
    if ca == cb:
        return True
    core_a, suf_a = split_suffix(a)
    core_b, suf_b = split_suffix(b)
    if core_a != core_b or not is_distinctive(core_a):
        return False
    if not suf_a or not suf_b:
        return allow_missing_suffix
    return suf_a == suf_b


def any_names_match(names_a, names_b, **kw) -> bool:
    return any(names_match(x, y, **kw) for x in names_a if x for y in names_b if y)


def normalize_text(text: str) -> str:
    """Normalise free text so that :func:`text_contains_name` can search it."""
    return " " + canonical(text) + " "


def text_contains_name(normalized_text: str, name: str, *, require_suffix: bool = True) -> bool:
    """True if ``name`` occurs as a whole phrase in text from :func:`normalize_text`.

    With ``require_suffix`` the name must carry a legal form (e.g. "Acme Brick
    Company"), which makes accidental matches on ordinary words unlikely.
    """
    core_name, suffix = split_suffix(name)
    if require_suffix and not suffix:
        return False
    if not is_distinctive(core_name):
        return False
    needle = canonical(name)
    return bool(needle) and f" {needle} " in normalized_text


_MARKS = re.compile(r"[\u00a9\u00ae\u2122\u2120]|\((?:c|r|tm)\)", re.I)
_DBA_OF = re.compile(r"^(?P<trade>.+?),?\s+(?:is\s+)?(?:an?\s+)?(?:registered\s+)?(?:d\.?/?b\.?/?a\.?|trade\s?name|trading\s+name)"
                     r"\s+(?:of|for)\s+(?P<legal>.+)$", re.I)
_DBA = re.compile(r"^(?P<legal>.+?),?\s+(?:d\.?/?b\.?/?a\.?|doing\s+business\s+as|trading\s+as|t/a)\s+(?P<trade>.+)$", re.I)


_OWNER_TAIL = re.compile(r"(?P<n>.+?)[\s,.;:|\u2013-]+an?\s+[^,]{2,60}?\s+company\.?$", re.I)


def clean_stated(name: str) -> str:
    """A name as a website or a registrant writes it, without copyright and trademark signs."""
    text = re.sub(r"\s+", " ", _MARKS.sub(" ", name)).strip(" ,;:-|\u2013\u2014")
    # "Acme, LLC. A Globex company": the rest says whose company it is
    m = _OWNER_TAIL.match(text)
    return m["n"] if m and has_legal_suffix(m["n"]) else text


def legal_and_trade(name: str) -> tuple[str, str | None]:
    """("Widget Holdings LLC", "Acme") for "Widget Holdings LLC dba Acme" and for "Acme is a
    registered DBA of Widget Holdings LLC"; (name, None) for any other name."""
    name = clean_stated(name)
    m = _DBA_OF.match(name) or _DBA.match(name)
    if not m:
        return name, None
    return clean_stated(m["legal"]), clean_stated(m["trade"])


# legal forms as they are written in running text
_FORM = (r"(?:Incorporated|Inc|Corporation|Corp|Company|Co|L\.\s?L\.\s?C|LLC|Limited|Ltd|L\.L\.P|LLP|L\.P|LP|PLC|plc|GmbH|AG|SE|"
         r"S\.A\.S|SAS|S\.A|SA|B\.V|BV|N\.V|NV|Pty\.?\s(?:Ltd|Limited)|Pte\.?\s(?:Ltd|Limited)|Pvt\.?\s(?:Ltd|Limited)|s\.\s?r\.\s?o|"
         r"a\.\s?s|AB|ApS|A/S|AS|Oy|S\.?r\.?l|S\.p\.A|P\.C|PC)")
# words that make a short name the full one without naming a part of the company ("Acme Investment Advisors LLC" is an arm of Acme)
_GENERIC = re.compile(r"(?:\W|\b(?:technolog(?:y|ies)|software|systems?|solutions?|group|holdings?|international|global|worldwide|networks?|"
                      r"labs?|laboratories|manufacturing|industries|enterprises?|services?|usa?|of|and)\b)*", re.I)


def legal_names_in(text: str, starts: list[str | None]) -> list[str]:
    """Every place where one of ``starts`` (a name or a domain label) is followed in running
    text by a legal form, with at most three generic words between them: "Acme, Inc.",
    "Acme Technologies LLC".  The same name is returned once per mention."""
    patterns = []
    for start in starts:
        words = re.findall(r"[\w&'\u2019]+", clean_stated(start or ""))
        while len(words) > 1 and words[-1].lower().strip(".") in LEGAL_SUFFIXES | {"incorporated", "corporation", "company"}:
            words.pop()
        if len("".join(words)) >= 4:
            one = len(words) == 1 and words[0].isascii()
            # a label runs the words of the name together ("nextepsystems")
            patterns.append(r"[\s\-]?".join(map(re.escape, words[0])) if one else r"[\s,.\-]*".join(map(re.escape, words)))
    out, seen = [], set()
    for p in dict.fromkeys(patterns):
        rx = re.compile(r"(?<![\w.@/\-])(?P<b>(?i:" + p + r"))(?P<m>(?:,?\s+(?:[A-Z][\w&'\u2019\-]*|&|and|of)){0,3}?),?\s+"
                        + _FORM + r"\b\.?(?![\w\u2019'&])")
        for m in rx.finditer(text):
            if m.start() in seen or not re.match(r"[A-Z0-9]", m["b"]) or not _GENERIC.fullmatch(m["m"]):
                continue
            # "Company" is also a menu entry ("Acme Academy  Company  Careers"): there the next word has a capital
            if re.search(r"\b(?:Company|Co)$", m.group(0)) and not re.match(r"\s*(?:[,;:()\"\u201d]|[a-z]|$)", text[m.end():]):
                continue
            seen.add(m.start())
            out.append(clean_stated(m.group(0)))
    return out


def display_name(*candidates: str | None) -> str:
    """Pick a human-friendly name: prefer Latin script (a Japanese legal name is shown
    only if no other spelling exists), and mixed case over ALL CAPS."""
    names = [c for c in candidates if c]
    if not names:
        return ""
    latin = [n for n in names if re.search(r"[A-Za-z]", _ascii(n))] or names
    for n in latin:
        if not n.isupper():
            return n
    return latin[0]
