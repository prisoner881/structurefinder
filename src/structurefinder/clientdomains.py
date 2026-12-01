"""Domains the entity operates for its clients.

Service providers register and run domains on behalf of their customers: hosted
online banking for client banks (``secure-<bank>.example``), marketing e-mail for
client brands (``<client>-email.example``), client-branded merchandise stores
(``<client>promos.example``).  Ownership signals rightly tie these domains to the
provider, but they are not its brands.  They are recognised by their names: many of
the entity's domains share one template (a fixed prefix or suffix) whose varying
part names none of the entity's own organisations, domains or brands.

Detection is conservative.  It only moves domains from the brand list to a separate
list; they stay reported as operated by the entity.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from . import names
from .models import BrandDomain
from .domains import registrable_domain

MIN_HYPHENATED = 4      # domains sharing a hyphen-separated prefix or suffix ("secure-", "-email")
MIN_JOINED = 10         # domains sharing a suffix written without a hyphen ("…ips", "…promos")
MIN_VARYING = 4         # characters in the varying part
MIN_JOINED_AFFIX = 3    # characters in a suffix written without a hyphen
MIN_NAME = 4            # shortest known label used in containment tests
MAX_FRAGMENT = 4        # a suffix written without a hyphen up to this length may be a word's tail

# words that mark an environment or a marketing form of the entity's own sites
# ("test-<product>", "staging-<product>", "get<product>"), never a client template
NOT_CLIENT_WORDS = frozenset("""
test tests testing dev devel develop development stage stg staging qa uat sit prod production preprod
demo sandbox beta alpha pilot train training int perf lab labs my get go try use join the
""".split())

# generic words: when they make up the varying parts ("extra-bonus", "extra-program",
# "extra-reward"), the domains are a programme or campaign of the entity's own, not
# sites named after clients
GENERIC_VARIANTS = frozenset("""
program programs programme programmes reward rewards bonus bonuses club clubs card cards point points
offer offers deal deals promo promos promotion promotions shop shops store stores online app apps pay plus
member members loyalty benefit benefits service services support info news partner partners portal portals
account accounts gift gifts prize prizes win winner winners contest event events
""".split())


def _label(domain: str) -> str:
    return (registrable_domain(domain) or domain).split(".")[0]


@dataclass
class ClientTemplate:
    affix: str          # "secure-", "-email", "ips"
    position: str       # "prefix" | "suffix"
    domains: list[str]

    def describe(self) -> str:
        shape = f"{self.affix}<client>" if self.position == "prefix" else f"<client>{self.affix}"
        return f"name follows the template {shape}, shared by {len(self.domains)} of the entity's domains"


def _splits_a_word(members: dict[str, str], position: str) -> bool:
    """A short suffix written without a hyphen that most members continue with the same letter
    is the tail of a longer word ("tion" in "…collection", "…recognition", "…promotion"), not
    a word of its own: more than half of the varying parts end with one letter."""
    nxt: dict[str, int] = defaultdict(int)
    for v in members.values():
        if v:
            nxt[v[-1] if position == "suffix" else v[0]] += 1
    return bool(nxt) and 2 * max(nxt.values()) > len(members)


def _own_brand_parts(parts: set[str], affix: str, position: str, labels: set[str]) -> int:
    """How many varying parts name one of the entity's other domains (``labels``: those
    outside every client template), by prefix either way ("northfield" in
    "northfieldgiftcards" beside northfieldmarket.example): such a template is the
    entity's own scheme, one domain per brand or division, not one for clients."""
    flat_affix = affix.replace("-", "")
    others = {lab.replace("-", "") for lab in labels}
    others = {o for o in others if len(o) >= MIN_NAME
              and not (o.endswith(flat_affix) if position == "suffix" else o.startswith(flat_affix))}
    return sum(any(o.startswith(p) or p.startswith(o) for o in others) for p in parts)


def _extend(members: dict[str, str], affix: str, position: str) -> tuple[str, dict[str, str]]:
    """Widen the affix while three quarters of the members share the next character: a template ends
    where the names start to differ ("con-" over "con-way…" becomes "con-way").
    Returns the widened affix and each domain's varying part."""
    while True:
        nxt: dict[str, int] = defaultdict(int)
        for v in members.values():
            if v:
                nxt[v[-1] if position == "suffix" else v[0]] += 1
        if not nxt:
            return affix, members
        ch, count = max(nxt.items(), key=lambda kv: kv[1])
        if count * 4 < len(members) * 3:
            return affix, members
        if position == "suffix":
            members = {d: v[:-1] for d, v in members.items() if v.endswith(ch)}
            affix = ch + affix
        else:
            members = {d: v[1:] for d, v in members.items() if v.startswith(ch)}
            affix = affix + ch


def find_client_templates(domains: list[str], own_names: list[str], own_domains: list[str],
                          entity_names: list[str] | None = None) -> list[ClientTemplate]:
    """Templates among ``domains`` (the entity's brand domains) whose varying parts
    name clients.  ``own_names``: the entity's and its subsidiaries' names (and
    other names); ``own_domains``: the entity's and its subsidiaries' domains;
    ``entity_names``: the entity's (and its group's) own names, whose words mark
    the entity's own naming style."""
    own: set[str] = set()
    # the words of the entity's own name ("health" in "Example Health, Inc.") and its
    # distinctive first word ("quest" in "Quest Diagnostics Inc.")
    entity_words: set[str] = set()
    for n in entity_names or []:
        entity_words |= {w for w in names.core(n).split() if len(w) >= MIN_JOINED_AFFIX}
        head = names.head_word(n)
        if head:
            own.add(head)
    for n in own_names:
        own |= {f for f in names.label_forms(n, holding=True) if f}
        own.add(names.brand_core(n).replace(" ", ""))
    own.discard("")
    own |= {_label(d).replace("-", "") for d in own_domains}
    labels = {d: _label(d) for d in domains}
    known = own | {lab.replace("-", "") for lab in labels.values()}
    own_long = {k for k in own if len(k) >= MIN_NAME}
    known_long = {k for k in known if len(k) >= MIN_NAME}

    def carries(text: str, long: set[str], short: set[str]) -> bool:
        """``text`` (a label or affix) contains a long known name, or one of its
        hyphen-separated words is a known name of any length ("axa-…")."""
        flat = text.replace("-", "")
        return any(k in flat for k in long) or any(w in short for w in text.split("-") if w)

    groups: dict[tuple[str, str, bool], dict[str, str]] = defaultdict(dict)
    for d, lab in labels.items():
        if carries(lab, own_long, own):             # carries the entity's own name
            continue
        if "-" in lab:
            head, tail = lab.split("-", 1)
            groups[(head + "-", "prefix", False)][d] = tail
            head, tail = lab.rsplit("-", 1)
            groups[("-" + tail, "suffix", False)][d] = head
        else:
            for k in range(MIN_JOINED_AFFIX, len(lab) - MIN_VARYING + 1):
                groups[(lab[-k:], "suffix", True)][d] = lab[:-k]

    best: dict[str, ClientTemplate] = {}
    seen: set[tuple[str, str]] = set()
    candidates: list[tuple[ClientTemplate, set[str]]] = []
    for (affix, position, joined), members in groups.items():
        affix, members = _extend(dict(members), affix, position)
        if (affix, position) in seen:
            continue
        seen.add((affix, position))
        if joined and len(affix) <= MAX_FRAGMENT and _splits_a_word(members, position):
            continue                                    # the fixed part ends a longer word ("…tion")
        if affix.replace("-", "") in known or carries(affix, known_long, known):
            continue                                    # the fixed part is the entity's own name or brand
        if affix.replace("-", "") in entity_words or any(w in entity_words for w in affix.split("-") if w):
            continue                                    # a word of the entity's own name ("<x>health")
        if affix.replace("-", "") in NOT_CLIENT_WORDS or any(w in NOT_CLIENT_WORDS for w in affix.split("-")):
            continue                                    # an environment or marketing form ("test-…")
        if any(w and names.has_legal_suffix(f"Example {w}") for w in affix.split("-")):
            continue                                    # "<name>-llc": companies (ventures, affiliates), not clients
        varying: dict[str, str] = {}
        for d, v in members.items():
            flat = v.replace("-", "")
            mine = labels[d].replace("-", "")
            if len(flat) < MIN_VARYING or any(k != mine and k in flat for k in known_long):
                continue                                # a brand of the entity, not a client
            varying[d] = flat
        # a varying part that the others extend ("connections" in "alabamaconnections",
        # "arizonaconnections"…) is the root of the family: that domain is the entity's
        # own brand, the others its local editions
        parts_all = set(varying.values())
        roots = {p for p in parts_all
                 if sum(q != p and (q.endswith(p) if position == "suffix" else q.startswith(p))
                        for q in parts_all) >= 2}
        varying = {d: v for d, v in varying.items() if v not in roots}
        if len(set(varying.values())) < (MIN_JOINED if joined else MIN_HYPHENATED):
            continue
        parts = set(varying.values())
        if 2 * sum(p in GENERIC_VARIANTS for p in parts) >= len(parts):
            continue                                    # generic words: the entity's own programme
        candidates.append((ClientTemplate(affix, position, sorted(varying)), parts))
    # the entity's domains outside every candidate template (a client served in several
    # templates, "secure-<bank>" and "<bank>-email", is not one of the entity's own brands)
    templated = {d for t, _parts in candidates for d in t.domains}
    untemplated = {labels[d] for d in labels if d not in templated}
    for t, parts in candidates:
        if 3 * _own_brand_parts(parts, t.affix, t.position, untemplated) >= len(parts):
            continue                                    # the entity's own brands ("<banner>giftcards")
        for d in t.domains:     # the most widely shared template, then the longest
            if d not in best or (len(t.domains), len(t.affix)) > (len(best[d].domains), len(best[d].affix)):
                best[d] = t
    out: dict[tuple[str, str], ClientTemplate] = {}
    for d, t in best.items():
        out.setdefault((t.affix, t.position), ClientTemplate(t.affix, t.position, []))
        out[(t.affix, t.position)].domains.append(d)
    return [ClientTemplate(t.affix, t.position, sorted(t.domains)) for t in out.values()]


def split_client_domains(brand_domains: list[BrandDomain], own_names: list[str], own_domains: list[str],
                         attributions: list | None = None,
                         entity_names: list[str] | None = None) -> tuple[list[BrandDomain], list[BrandDomain]]:
    """Move the brand domains that follow a client template to a separate list.
    Returns (brand domains, client domains).  The matching related-domain
    attributions (still to the entity) get the template added to their basis."""
    templates = find_client_templates([b.domain for b in brand_domains], own_names, own_domains, entity_names)
    by_domain = {d: t for t in templates for d in t.domains}
    brands, clients = [], []
    for b in brand_domains:
        t = by_domain.get(b.domain)
        if t is None:
            brands.append(b)
            continue
        shape = f"{t.affix}<client>" if t.position == "prefix" else f"<client>{t.affix}"
        b.template = shape
        b.brands = []
        b.signals = b.signals + [f"operated for a client: {t.describe()}"]
        clients.append(b)
    for a in attributions or []:
        t = by_domain.get(a.domain)
        if t is not None and a.attributed_to == "entity":
            a.basis = f"{a.basis}; operated for a client ({t.describe()})"
    return brands, clients
