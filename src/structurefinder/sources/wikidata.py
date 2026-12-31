"""Wikidata via the SPARQL query service.

Used for: domain -> organisation (P856 official website), identifier
cross-references (P1278 LEI, P5531 SEC CIK, P2622 Companies House number),
parent/subsidiary statements (P749 / P355) and subsidiaries' websites.

Wikidata is crowd-sourced, so relationship statements are tier B.  Statements
with an end time (P582), deprecated rank or on dissolved organisations (P576)
are ignored.
"""

from __future__ import annotations

import re

from dataclasses import dataclass, field

from .. import domains as dom
from .. import names
from ..context import Context
from ..models import OrgRef

ENDPOINT = "https://query.wikidata.org/sparql"
ENTITY_PREFIX = "http://www.wikidata.org/entity/"
LABEL_SERVICE = 'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul". }'
BATCH = 40

# Fast "is this an organisation?" test.  Walking the class hierarchy
# (P31/P279*) is too slow on the public endpoint, so instead an item counts as
# an organisation if it has a property that only organisations carry (legal
# form, headquarters, LEI, SEC CIK, Companies House number, industry,
# employees, revenue, parent organisation) or is an instance of a common
# organisation class.
_ORG_PROPS = "wdt:P1454 wdt:P159 wdt:P1278 wdt:P5531 wdt:P2622 wdt:P452 wdt:P1128 wdt:P2139 wdt:P749"
_ORG_CLASSES = ("wd:Q43229 wd:Q4830453 wd:Q783794 wd:Q6881511 wd:Q891723 wd:Q658255 wd:Q167037 "
                "wd:Q1589009 wd:Q219577 wd:Q22687 wd:Q1631111 wd:Q2085381 wd:Q18388277")
ORG_TEST = ("(EXISTS { VALUES ?op { " + _ORG_PROPS + " } ?item ?op ?anyValue } || "
            "EXISTS { VALUES ?oc { " + _ORG_CLASSES + " } ?item wdt:P31 ?oc })")

# Classes of membership networks: independent firms sharing a brand ("professional
# services network").  Their Wikidata "parent organization" / "has subsidiary"
# statements record membership, not ownership.
NETWORK_CLASSES = ("Q7248095",)


@dataclass
class WDItem:
    qid: str
    label: str = ""
    official_names: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    lei: str | None = None
    cik: str | None = None
    ch_number: str | None = None
    ein: str | None = None       # US employer identification number (P1297)
    websites: list[str] = field(default_factory=list)
    country: str | None = None
    is_org: bool = False
    dissolved: bool = False      # organisation dissolved (P576)
    discontinued: bool = False   # product/service discontinued or retired (P2669 / P730)

    def orgref(self) -> OrgRef:
        name = self.official_names[0] if self.official_names else self.label
        others = [n for n in [self.label, *self.official_names, *self.aliases] if n and n != name]
        return OrgRef(name=name or self.qid, wikidata=self.qid, lei=self.lei, cik=self.cik,
                      ch_number=self.ch_number, ein=self.ein, jurisdiction=self.country,
                      other_names=others, websites=list(self.websites))

    @property
    def domains(self) -> list[str]:
        out = []
        for url in self.websites:
            d = dom.website_domain(url)
            if d and d not in out:
                out.append(d)
        return out


def _qid(uri: str) -> str:
    return uri.rsplit("/", 1)[-1]


def _proportion(value: str | None) -> float | None:
    """P1107 value as a float; None if absent or an 'unknown value' blank node."""
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def p127_controls(prop: str | None, *, sole: bool, listed: bool) -> bool:
    """Does an "owned by" (P127) statement indicate control?

    P127 also records investors and minority shareholders (Wikidata lists
    Berkshire Hathaway as an owner of Coca-Cola, for example), so:

    * with a proportion qualifier (P1107): control only if above 50%;
    * with an "unknown value" proportion: no;
    * without a proportion: only if the owner is the item's *sole* recorded
      owner *and* the item is not *currently* stock-exchange listed (a P414
      statement without an end time; acquired companies keep their old,
      ended listings) -
      listed companies are rarely wholly owned, so a bare P127 on one almost
      always records a shareholding.
    """
    if prop is not None:
        value = _proportion(prop)
        return value is not None and value > 0.5
    return sole and not listed


def _controlled_children(rows: list[dict]) -> list[str]:
    """Child QIDs from rows (?other, ?prop, ?coOwner, ?listed) that the owner controls."""
    by_child: dict[str, dict] = {}
    for r in rows:
        d = by_child.setdefault(r["other"], {"prop": None, "co": False, "listed": False})
        if r.get("prop") is not None:
            d["prop"] = r["prop"]
        d["co"] = d["co"] or bool(r.get("coOwner"))
        d["listed"] = d["listed"] or r.get("listed") == "true"
    return [_qid(o) for o, d in by_child.items()
            if p127_controls(d["prop"], sole=not d["co"], listed=d["listed"])]


# New York Stock Exchange, Nasdaq, NYSE American
US_EXCHANGES = ("Q13677", "Q82059", "Q846626")


def _lit(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class Wikidata:
    family = "wikidata"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._details: dict[str, WDItem] = {}
        self._networks: dict[str, bool] = {}
        self._refused = False

    def sparql(self, query: str) -> list[dict]:
        if self._refused:
            return []
        resp = self.ctx.http.get(ENDPOINT, params={"query": query},
                                 headers={"Accept": "application/sparql-results+json"}, timeout=65, retries=2)
        if resp.status in (403, 429):  # its robot policy: whoever goes on asking stays blocked
            self._refused = True
            self.ctx.error(self.family, f"Wikidata refuses questions for now ({resp.describe()}); not asked again in "
                                        "this run. Companies without an LEI or SEC filings may stay unidentified")
            return []
        if not resp.ok:
            self.ctx.error(self.family, f"SPARQL query failed: {resp.describe()}")
            return []
        try:
            rows = resp.json()["results"]["bindings"]
        except (ValueError, KeyError):
            self.ctx.error(self.family, "SPARQL query returned invalid JSON")
            return []
        self.ctx.mark(self.family, "ok")
        return [{k: v.get("value") for k, v in row.items()} for row in rows]

    def networks(self, qids: list[str]) -> set[str]:
        """The items among ``qids`` that are membership networks (NETWORK_CLASSES)."""
        todo = [q for q in dict.fromkeys(qids) if q and q not in self._networks]
        classes = " ".join(f"wd:{c}" for c in NETWORK_CLASSES)
        for i in range(0, len(todo), BATCH):
            chunk = todo[i:i + BATCH]
            rows = self.sparql("SELECT ?item WHERE { VALUES ?item { " + " ".join(f"wd:{q}" for q in chunk)
                               + " } VALUES ?nc { " + classes + " } ?item wdt:P31 ?nc }")
            found = {_qid(r["item"]) for r in rows if r.get("item")}
            for q in chunk:
                self._networks[q] = q in found
        return {q for q in qids if self._networks.get(q)}

    def is_network(self, qid: str | None) -> bool:
        return bool(qid) and qid in self.networks([qid])

    # -- lookups -------------------------------------------------------------
    def qids_by_website(self, domain: str) -> list[str]:
        values = " ".join(f"<{u}>" for u in dom.url_variants(domain))
        rows = self.sparql(f"""
SELECT DISTINCT ?item WHERE {{
  VALUES ?site {{ {values} }}
  ?item p:P856 ?st . ?st ps:P856 ?site ; wikibase:rank ?rank .
  FILTER(?rank != wikibase:DeprecatedRank)
}} LIMIT 50""")
        return [_qid(r["item"]) for r in rows]

    def operators(self, qid: str) -> list[str]:
        """The single operator / owner / developer of a product or service item
        (P137, P127, P178), e.g. Netflix, Inc. for the streaming service Netflix."""
        rows = self.sparql(f"""
SELECT DISTINCT ?o WHERE {{ VALUES ?p {{ wdt:P137 wdt:P127 wdt:P178 }} wd:{qid} ?p ?o . }} LIMIT 10""")
        owners = list(dict.fromkeys(_qid(r["o"]) for r in rows if r.get("o", "").startswith(ENTITY_PREFIX)))
        return owners if len(owners) == 1 else []

    def qids_by_name(self, name: str, limit: int = 10) -> list[str]:
        rows = self.sparql(f"""
SELECT ?item WHERE {{
  SERVICE wikibase:mwapi {{
    bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "EntitySearch";
                    mwapi:search {_lit(name)}; mwapi:language "en"; mwapi:limit "{limit}" .
    ?item wikibase:apiOutputItem mwapi:item .
  }}
}}""")
        return [_qid(r["item"]) for r in rows if r.get("item")]

    def qids_by_identifier(self, prop: str, values: list[str]) -> dict[str, str]:
        """Map identifier value -> QID for property ``prop`` (P1278, P5531, P2622)."""
        out: dict[str, str] = {}
        values = [v for v in dict.fromkeys(values) if v]
        for i in range(0, len(values), 100):
            chunk = values[i:i + 100]
            rows = self.sparql(f"""
SELECT ?item ?v WHERE {{ VALUES ?v {{ {" ".join(_lit(v) for v in chunk)} }} ?item wdt:{prop} ?v . }}""")
            for r in rows:
                out.setdefault(r["v"], _qid(r["item"]))
        return out

    def details(self, qids: list[str]) -> dict[str, WDItem]:
        """Fetch labels, identifiers, websites and type information for items."""
        todo = [q for q in dict.fromkeys(qids) if q and q not in self._details]
        for i in range(0, len(todo), BATCH):
            chunk = todo[i:i + BATCH]
            values = " ".join(f"wd:{q}" for q in chunk)
            items = {q: WDItem(qid=q) for q in chunk}
            rows = self.sparql(f"""
SELECT ?item ?itemLabel ?lei ?cik ?ch ?ein ?site ?offname ?iso ?dissolved ?discontinued ?isOrg WHERE {{
  VALUES ?item {{ {values} }}
  OPTIONAL {{ ?item wdt:P1278 ?lei }}
  OPTIONAL {{ ?item wdt:P5531 ?cik }}
  OPTIONAL {{ ?item wdt:P2622 ?ch }}
  OPTIONAL {{ ?item wdt:P1297 ?ein }}
  OPTIONAL {{ ?item p:P856 ?ws . ?ws ps:P856 ?site ; wikibase:rank ?wr .
             FILTER(?wr != wikibase:DeprecatedRank) FILTER NOT EXISTS {{ ?ws pq:P582 ?wend }} }}
  OPTIONAL {{ ?item wdt:P1448 ?offname . FILTER(LANG(?offname) IN ("en", "mul", "")) }}
  OPTIONAL {{ ?item wdt:P17 ?c . ?c wdt:P297 ?iso }}
  OPTIONAL {{ ?item wdt:P576 ?dissolved }}
  OPTIONAL {{ ?item wdt:P2669|wdt:P730 ?discontinued }}
  BIND({ORG_TEST} AS ?isOrg)
  {LABEL_SERVICE}
}}""")
            values: dict[str, dict[str, set]] = {q: {"lei": set(), "cik": set(), "ch": set(), "ein": set(),
                                                      "iso": set()} for q in chunk}
            for r in rows:
                q = _qid(r["item"])
                it = items.get(q)
                if it is None:
                    continue
                label = r.get("itemLabel") or ""
                if label and label != it.qid:
                    it.label = label
                if r.get("lei"):
                    values[q]["lei"].add(r["lei"].strip().upper())
                if r.get("cik"):
                    values[q]["cik"].add(r["cik"].strip().zfill(10))
                if r.get("ch"):
                    values[q]["ch"].add(r["ch"].strip().upper().zfill(8))
                if r.get("ein"):
                    digits = re.sub(r"\D", "", r["ein"])
                    if len(digits) == 9:
                        values[q]["ein"].add(digits)
                if r.get("iso"):
                    values[q]["iso"].add(r["iso"])
                if r.get("site") and r["site"] not in it.websites:
                    it.websites.append(r["site"])
                if r.get("offname") and r["offname"] not in it.official_names:
                    it.official_names.append(r["offname"])
                it.dissolved = it.dissolved or bool(r.get("dissolved"))
                it.discontinued = it.discontinued or bool(r.get("discontinued"))
                it.is_org = it.is_org or r.get("isOrg") == "true"
            # An item carrying several values for an identifier usually conflates
            # several legal entities (e.g. a group and its national subsidiaries);
            # such identifiers cannot be trusted, so none is used.
            for q, it in items.items():
                v = values[q]
                it.lei = next(iter(v["lei"])) if len(v["lei"]) == 1 else None
                it.cik = next(iter(v["cik"])) if len(v["cik"]) == 1 else None
                it.ch_number = next(iter(v["ch"])) if len(v["ch"]) == 1 else None
                it.ein = next(iter(v["ein"])) if len(v["ein"]) == 1 else None
                it.country = next(iter(v["iso"])) if len(v["iso"]) == 1 else None
            self._details.update(items)
        return {q: self._details[q] for q in qids if q in self._details}

    # -- relationships ----------------------------------------------------------
    def _related(self, qid: str, direction: str) -> list[tuple[str, str]]:
        """(related QID, property) pairs; direction 'parents' or 'children'."""
        if direction == "parents":
            a = f"wd:{qid} p:P749 ?st . ?st ps:P749 ?other ."
            b = f"?other p:P355 ?st . ?st ps:P355 wd:{qid} ."
        else:
            a = f"wd:{qid} p:P355 ?st . ?st ps:P355 ?other ."
            b = f"?other p:P749 ?st . ?st ps:P749 wd:{qid} ."
        # rank / end-time filters must sit inside each branch, or the query
        # planner scans every statement and the endpoint times out.
        live = "?st wikibase:rank ?rank . FILTER(?rank != wikibase:DeprecatedRank) FILTER NOT EXISTS { ?st pq:P582 ?end }"
        rows = self.sparql(f"""
SELECT DISTINCT ?other ?how WHERE {{
  {{ {a} {live} BIND("{'P749' if direction == 'parents' else 'P355'}" AS ?how) }}
  UNION
  {{ {b} {live} BIND("{'P355' if direction == 'parents' else 'P749'}" AS ?how) }}
}} LIMIT 2000""")
        return [(_qid(r["other"]), r["how"]) for r in rows if r.get("other", "").startswith(ENTITY_PREFIX)]

    def _majority_owned(self, qid: str, direction: str) -> list[tuple[str, str]]:
        """"Owned by" (P127) statements that indicate control (see :func:`p127_controls`)."""
        live = "?st wikibase:rank ?rank . FILTER(?rank != wikibase:DeprecatedRank) FILTER NOT EXISTS { ?st pq:P582 ?end }"
        if direction == "parents":
            rows = self.sparql(f"""
SELECT ?other ?prop ?listed WHERE {{
  wd:{qid} p:P127 ?st . ?st ps:P127 ?other . {live}
  OPTIONAL {{ ?st pq:P1107 ?prop }}
  BIND(EXISTS {{ wd:{qid} p:P414 ?ls . ?ls wikibase:rank ?lr . FILTER(?lr != wikibase:DeprecatedRank)
                FILTER NOT EXISTS {{ ?ls pq:P582 ?lend }} }} AS ?listed)
}} LIMIT 500""")
            owners = {r["other"] for r in rows}
            return [(_qid(r["other"]), "P127") for r in rows
                    if p127_controls(r.get("prop"), sole=len(owners) == 1, listed=r.get("listed") == "true")]
        rows = self.sparql(f"""
SELECT ?other ?prop ?coOwner ?listed WHERE {{
  ?other p:P127 ?st . ?st ps:P127 wd:{qid} . {live}
  OPTIONAL {{ ?st pq:P1107 ?prop }}
  OPTIONAL {{ ?other wdt:P127 ?coOwner . FILTER(?coOwner != wd:{qid}) }}
  BIND(EXISTS {{ ?other p:P414 ?ls . ?ls wikibase:rank ?lr . FILTER(?lr != wikibase:DeprecatedRank)
                FILTER NOT EXISTS {{ ?ls pq:P582 ?lend }} }} AS ?listed)
}} LIMIT 5000""")
        return [(q, "P127") for q in _controlled_children(rows)]

    def related_orgs(self, qid: str, direction: str) -> list[tuple[WDItem, list[str]]]:
        pairs = self._related(qid, direction) + [
            p for p in self._majority_owned(qid, direction) if p[0].startswith("Q")]
        props: dict[str, list[str]] = {}
        for other, how in pairs:
            props.setdefault(other, [])
            if how not in props[other]:
                props[other].append(how)
        det = self.details(list(props))
        out = []
        for q, how in props.items():
            it = det.get(q)
            if it and it.is_org and not it.dissolved and it.label:
                out.append((it, how))
        return out

    def owned_items(self, qid: str) -> list[tuple[WDItem, list[str]]]:
        """Brands, products, services and organisations the entity owns or
        operates *that have an official website*.

        Sources: "brand" (P1716) on the entity, plus "owner of" (P1830) on the
        entity and items "owned by" (P127) the entity where the statement
        indicates control (:func:`p127_controls`).  Any item type is returned, not only
        organisations; dissolved organisations and discontinued products are
        dropped.
        """
        live = "?st wikibase:rank ?rank . FILTER(?rank != wikibase:DeprecatedRank) FILTER NOT EXISTS { ?st pq:P582 ?end }"
        rows = self.sparql(f"""
SELECT DISTINCT ?other ?how ?prop ?coOwner WHERE {{
  {{ wd:{qid} p:P1830 ?st . ?st ps:P1830 ?other . {live} BIND("P1830" AS ?how) }}
  UNION
  {{ wd:{qid} p:P1716 ?st . ?st ps:P1716 ?other . {live} BIND("P1716" AS ?how) }}
  UNION
  {{ ?other p:P127 ?st . ?st ps:P127 wd:{qid} . {live} BIND("P127" AS ?how) }}
  FILTER EXISTS {{ ?other wdt:P856 ?anySite }}
  OPTIONAL {{ ?st pq:P1107 ?prop }}
  OPTIONAL {{ ?other wdt:P127 ?coOwner . FILTER(?coOwner != wd:{qid}) }}
  BIND(EXISTS {{ ?other p:P414 ?ls . ?ls wikibase:rank ?lr . FILTER(?lr != wikibase:DeprecatedRank)
                FILTER NOT EXISTS {{ ?ls pq:P582 ?lend }} }} AS ?listed)
}} LIMIT 5000""")
        rows = [r for r in rows if r.get("other", "").startswith(ENTITY_PREFIX)
                and _qid(r["other"]) != qid and _qid(r["other"]).startswith("Q")]
        # Brands (P1716) are not companies; ownership statements (P1830 "owner
        # of" and P127 "owned by") must indicate control, because both also
        # record shareholdings (Berkshire Hathaway "owner of" Coca-Cola).
        props: dict[str, list[str]] = {}
        for r in rows:
            if r["how"] == "P1716":
                props.setdefault(_qid(r["other"]), []).append("P1716")
        for how in ("P1830", "P127"):
            for q in _controlled_children([r for r in rows if r["how"] == how]):
                if how not in props.setdefault(q, []):
                    props[q].append(how)
        det = self.details(list(props))
        return [(det[q], how) for q, how in props.items()
                if q in det and not det[q].dissolved and not det[q].discontinued]

    def predecessors(self, qid: str) -> list[tuple[WDItem, list[str]]]:
        """Organisations the entity replaced or that merged into it (with or
        without an official website): the entity "replaces" (P1365) or "follows" (P155) X,
        or X is "replaced by" (P1366), "followed by" (P156) or "merged into"
        (P7888) the entity.  Dissolved predecessors are kept - being dissolved
        is what makes them predecessors - but their domains still have to be
        verified before they are reported."""
        rows = self.sparql(f"""
SELECT DISTINCT ?other ?how WHERE {{
  {{ wd:{qid} wdt:P1365 ?other . BIND("P1365" AS ?how) }}
  UNION {{ wd:{qid} wdt:P155 ?other . BIND("P155" AS ?how) }}
  UNION {{ ?other wdt:P1366 wd:{qid} . BIND("P1366" AS ?how) }}
  UNION {{ ?other wdt:P156 wd:{qid} . BIND("P156" AS ?how) }}
  UNION {{ ?other wdt:P7888 wd:{qid} . BIND("P7888" AS ?how) }}
}} LIMIT 500""")
        props: dict[str, list[str]] = {}
        for r in rows:
            if r.get("other", "").startswith(ENTITY_PREFIX):
                q = _qid(r["other"])
                if q != qid and r["how"] not in props.setdefault(q, []):
                    props[q].append(r["how"])
        det = self.details(list(props))
        return [(det[q], how) for q, how in props.items() if q in det]

    def us_tickers(self, qid: str) -> list[str]:
        """Current ticker symbols of an item on a US stock exchange (NYSE, Nasdaq, NYSE
        American): P414 statements that are not deprecated and have no end date."""
        exchanges = " ".join(f"wd:{q}" for q in US_EXCHANGES)
        rows = self.sparql(f"""
SELECT DISTINCT ?t WHERE {{
  VALUES ?ex {{ {exchanges} }}
  wd:{qid} p:P414 ?s . ?s ps:P414 ?ex ; pq:P249 ?t ; wikibase:rank ?r .
  FILTER(?r != wikibase:DeprecatedRank)
  FILTER NOT EXISTS {{ ?s pq:P582 ?end }}
}} LIMIT 20""")
        out: list[str] = []
        for r in rows:
            t = (r.get("t") or "").strip().upper()
            if t and t not in out:
                out.append(t)
        return out

    def organisation_aliases(self, qid: str) -> list[str]:
        """English aliases of an item that look like legal names (they carry a
        legal form), e.g. "Dell Computer Corporation" for Dell Inc.  Used as
        additional (often former) names of the analysed entity."""
        rows = self.sparql(f"""
SELECT ?alias WHERE {{ wd:{qid} skos:altLabel ?alias . FILTER(LANG(?alias) IN ("en", "mul")) }} LIMIT 200""")
        out = []
        for r in rows:
            a = (r.get("alias") or "").strip()
            if a and names.has_legal_suffix(a) and a not in out:
                out.append(a)
        return out

