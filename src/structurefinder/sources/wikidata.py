"""Wikidata, by the access method its operators ask for in each case
(https://www.wikidata.org/wiki/Wikidata:Data_access):

* names -> items: the Action API's search (wbsearchentities);
* everything about known items: the Action API's wbgetentities, up to 50 items
  per request, each item asked for once per run;
* relationships, and items by website or identifier: the SPARQL query service.

Used for: domain -> organisation (P856 official website), identifier
cross-references (P1278 LEI, P5531 SEC CIK, P2622 Companies House number),
parent/subsidiary statements (P749 / P355) and subsidiaries' websites.

Wikidata is crowd-sourced, so relationship statements are tier B.  Statements
with an end time (P582), deprecated rank or on dissolved organisations (P576)
are ignored.
"""

from __future__ import annotations

import re
import time

from dataclasses import dataclass, field

from .. import domains as dom
from .. import names
from ..context import Context
from ..models import OrgRef

ENDPOINT = "https://query-next.wikidata.org/sparql"   # the query service, version 2
API = "https://www.wikidata.org/w/api.php"
ENTITY_PREFIX = "http://www.wikidata.org/entity/"
BATCH = 50   # the Action API's most items per request
LANGUAGES = ("en", "mul")
BUSY_WAITS = (10, 30)   # seconds before the same question is asked again
_BUSY = re.compile(r"too-busy|maxlag|ratelimited|readonly|internal_api_error", re.I)
MAX_ANSWER = 64_000_000   # 50 large companies are about 10 MB

# "Is this an organisation?": an item counts as one if it has a property that only
# organisations carry (legal form, headquarters, LEI, SEC CIK, Companies House
# number, industry, employees, revenue, parent organisation) or is an instance of
# a common organisation class.
_ORG_PROPS = ("P1454", "P159", "P1278", "P5531", "P2622", "P452", "P1128", "P2139", "P749")
_ORG_CLASSES = frozenset(("Q43229", "Q4830453", "Q783794", "Q6881511", "Q891723", "Q658255", "Q167037",
                          "Q1589009", "Q219577", "Q22687", "Q1631111", "Q2085381", "Q18388277"))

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


def _statements(entity: dict, prop: str, *, current: bool = False) -> list[dict]:
    """Statements of ``prop`` that are not deprecated; ``current``: and have no end time (P582)."""
    return [st for st in (entity.get("claims") or {}).get(prop, [])
            if st.get("rank") != "deprecated" and not (current and _qualified(st, "P582"))]


def _best(entity: dict, prop: str) -> list[dict]:
    """The best-ranked statements of ``prop`` that say something (SPARQL's ``wdt:``)."""
    sts = _statements(entity, prop)
    sts = [st for st in sts if st.get("rank") == "preferred"] or sts
    return [st for st in sts if (st.get("mainsnak") or {}).get("snaktype") in ("value", "somevalue")]


def _qualified(st: dict, prop: str) -> bool:
    return any(q.get("snaktype") != "novalue" for q in (st.get("qualifiers") or {}).get(prop, []))


def _value(snak: dict | None) -> str | None:
    """A snak's value as text: an item's id, a string, or the text of a monolingual string."""
    if not snak or snak.get("snaktype") != "value":
        return None
    v = (snak.get("datavalue") or {}).get("value")
    if isinstance(v, dict):
        v = v.get("id") or v.get("text")
    return v if isinstance(v, str) else None


def _values(statements: list[dict]) -> list[str]:
    return list(dict.fromkeys(v for v in (_value(st.get("mainsnak")) for st in statements) if v))


def _lit(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class Wikidata:
    family = "wikidata"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._details: dict[str, WDItem] = {}
        self._entities: dict[str, dict] = {}
        self._countries: dict[str, str] | None = None
        self._refused = False

    def _get(self, url: str, params: dict, accept: str, what: str) -> dict | None:
        """One question; None when it failed. After a refusal nothing more is asked in this run."""
        if self._refused:
            return None
        resp = self.ctx.http.get(url, params=params, headers={"Accept": accept}, timeout=65, retries=2,
                                 max_bytes=MAX_ANSWER)
        if resp.status in (403, 429):  # its robot policy: whoever goes on asking stays blocked
            self._refused = True
            self.ctx.error(self.family, f"Wikidata refuses questions for now ({resp.describe()}); not asked again in "
                                        "this run. Companies without an LEI or SEC filings may stay unidentified")
            return None
        if not resp.ok:
            self.ctx.error(self.family, f"{what} failed: {resp.describe()}")
            return None
        try:
            data = resp.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            self.ctx.error(self.family, f"{what} returned invalid JSON")
            return None
        return data

    def sparql(self, query: str) -> list[dict]:
        data = self._get(ENDPOINT, {"query": query}, "application/sparql-results+json", "SPARQL query")
        if data is None:
            return []
        try:
            rows = data["results"]["bindings"]
        except (KeyError, TypeError):
            self.ctx.error(self.family, "SPARQL query returned invalid JSON")
            return []
        self.ctx.mark(self.family, "ok")
        return [{k: v.get("value") for k, v in row.items()} for row in rows]

    def api(self, **params: str) -> dict | None:
        """One question to the Action API; None when it failed (it reports errors with HTTP 200)."""
        what = f"API request {params.get('action')}"
        params = {**params, "format": "json", "formatversion": "2"}
        for wait in (*BUSY_WAITS, None):
            data = self._get(API, params, "application/json", what)
            if data is None:
                return None
            err = data.get("error") or (data.get("errors") or [None])[0]
            if not err:
                self.ctx.mark(self.family, "ok")
                return data
            code = str(err.get("code") if isinstance(err, dict) else err)
            if wait is None or not _BUSY.search(code):
                break
            time.sleep(wait)
            params["requestid"] = str(time.time_ns())   # a new address: no cache on the way repeats the error
        self.ctx.error(self.family, f"{what} failed: {code}")
        return None

    def entities(self, qids: list[str]) -> dict[str, dict]:
        """Labels, aliases and statements of items, each asked for once per run. Items that could not
        be fetched or do not exist are left out."""
        todo = [q for q in dict.fromkeys(qids) if q and q not in self._entities]
        for i in range(0, len(todo), BATCH):
            chunk = todo[i:i + BATCH]
            data = self.api(action="wbgetentities", ids="|".join(chunk), props="labels|aliases|claims",
                            languages="|".join(LANGUAGES))
            if data is None:
                continue
            found = data.get("entities") or {}
            merged = {(e.get("redirects") or {}).get("from"): e for e in found.values() if e.get("redirects")}
            for q in chunk:
                e = found.get(q) or merged.get(q) or {}
                self._entities[q] = {} if "missing" in e else e
        return {q: self._entities[q] for q in qids if self._entities.get(q)}

    def _country_code(self, qid: str) -> str | None:
        """ISO 3166 code (P297) of a country item: one question for the whole table, the same in every run."""
        if self._countries is None:
            codes: dict[str, set[str]] = {}
            for r in self.sparql("SELECT ?item ?v WHERE { ?item wdt:P297 ?v }"):
                codes.setdefault(_qid(r["item"]), set()).add(r["v"])
            self._countries = {q: next(iter(v)) for q, v in codes.items() if len(v) == 1}
        return self._countries.get(qid)

    def networks(self, qids: list[str]) -> set[str]:
        """The items among ``qids`` that are membership networks (NETWORK_CLASSES)."""
        return {q for q, e in self.entities(qids).items() if set(_values(_best(e, "P31"))) & set(NETWORK_CLASSES)}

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
        e = self.entities([qid]).get(qid, {})
        owners = list(dict.fromkeys(v for p in ("P137", "P127", "P178") for v in _values(_best(e, p))))
        return owners if len(owners) == 1 else []

    def qids_by_name(self, name: str, limit: int = 10) -> list[str]:
        data = self.api(action="wbsearchentities", search=name, language="en", uselang="en", type="item",
                        limit=str(limit))
        return [r["id"] for r in (data or {}).get("search", []) if r.get("id")]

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
        for q, e in self.entities(todo).items():
            self._details[q] = self._item(q, e)
        for q in todo:
            self._details.setdefault(q, WDItem(qid=q))
        return {q: self._details[q] for q in qids if q in self._details}

    def _item(self, qid: str, e: dict) -> WDItem:
        # An item carrying several values for an identifier usually conflates several legal entities
        # (e.g. a group and its national subsidiaries); such identifiers cannot be trusted, so none is used.
        def one(prop: str, clean) -> str | None:
            found = {v for v in (clean(x) for x in _values(_best(e, prop))) if v}
            return next(iter(found)) if len(found) == 1 else None

        def ein(value: str) -> str | None:
            digits = re.sub(r"\D", "", value)
            return digits if len(digits) == 9 else None

        labels = e.get("labels") or {}
        label = next((labels[lang]["value"] for lang in LANGUAGES if (labels.get(lang) or {}).get("value")), "")
        names_ = [st for st in _best(e, "P1448")
                  if ((st["mainsnak"].get("datavalue") or {}).get("value") or {}).get("language") in (*LANGUAGES, "")]
        countries = {c for c in map(self._country_code, _values(_best(e, "P17"))) if c}
        return WDItem(
            qid=qid, label=label, official_names=_values(names_),
            lei=one("P1278", lambda v: v.strip().upper()), cik=one("P5531", lambda v: v.strip().zfill(10)),
            ch_number=one("P2622", lambda v: v.strip().upper().zfill(8)), ein=one("P1297", ein),
            websites=_values(_statements(e, "P856", current=True)),
            country=next(iter(countries)) if len(countries) == 1 else None,
            is_org=(any(_best(e, p) for p in _ORG_PROPS) or bool(_ORG_CLASSES & set(_values(_best(e, "P31"))))),
            dissolved=bool(_best(e, "P576")), discontinued=bool(_best(e, "P2669") or _best(e, "P730")))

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
        e = self.entities([qid]).get(qid, {})
        rows = [_value(q) for st in _statements(e, "P414", current=True)
                if _value(st.get("mainsnak")) in US_EXCHANGES for q in (st.get("qualifiers") or {}).get("P249", [])]
        out: list[str] = []
        for r in rows:
            t = (r or "").strip().upper()
            if t and t not in out:
                out.append(t)
        return out

    def organisation_aliases(self, qid: str) -> list[str]:
        """English aliases of an item that look like legal names (they carry a
        legal form), e.g. "Dell Computer Corporation" for Dell Inc.  Used as
        additional (often former) names of the analysed entity."""
        aliases = self.entities([qid]).get(qid, {}).get("aliases") or {}
        rows = [a.get("value") for lang in LANGUAGES for a in aliases.get(lang, [])]
        out = []
        for r in rows:
            a = (r or "").strip()
            if a and names.has_legal_suffix(a) and a not in out:
                out.append(a)
        return out

