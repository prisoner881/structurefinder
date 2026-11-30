"""Data model: evidence, organisation references and relationships."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

TIER_A = "A"  # authoritative - sufficient on its own
TIER_B = "B"  # credible but noisy - needs a second, independent source
TIER_C = "C"  # hint only - never creates a relationship

PARENT = "parent"
SUBSIDIARY = "subsidiary"

DIRECT = "direct"
ULTIMATE = "ultimate"
INDIRECT = "indirect"
UNSPECIFIED = "unspecified"


@dataclass
class Evidence:
    source: str       # source family used for independence: gleif, sec, wikidata, companies_house, website
    method: str       # specific endpoint / technique
    tier: str
    statement: str    # human-readable description of what the source says
    url: str | None = None
    as_of: str | None = None
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        d = asdict(self)
        if not d["details"]:
            d.pop("details")
        return {k: v for k, v in d.items() if v is not None}


@dataclass
class OrgRef:
    """A reference to an organisation as described by one or more sources."""

    name: str
    lei: str | None = None
    cik: str | None = None
    wikidata: str | None = None
    ch_number: str | None = None  # UK Companies House number
    jurisdiction: str | None = None
    other_names: list[str] = field(default_factory=list)
    websites: list[str] = field(default_factory=list)  # raw URLs as stated by sources
    rssd: str | None = None       # Federal Reserve RSSD ID (US banking organisations)
    fdic_cert: str | None = None  # FDIC certificate number (US insured banks)
    ein: str | None = None        # US employer identification number (9 digits)
    no_orgnr: str | None = None   # Norwegian organisation number (Brønnøysund, 9 digits)
    dk_cvr: str | None = None     # Danish CVR number (8 digits)
    website_sources: dict[str, str] = field(default_factory=dict)  # url -> source that stated it

    def all_names(self) -> list[str]:
        seen, out = set(), []
        for n in [self.name, *self.other_names]:
            if n and n not in seen:
                seen.add(n)
                out.append(n)
        return out

    def identifiers(self) -> dict:
        ids = {"lei": self.lei, "cik": self.cik, "wikidata": self.wikidata,
               "uk_company_number": self.ch_number, "rssd": self.rssd, "fdic_cert": self.fdic_cert,
               "ein": self.ein, "no_orgnr": self.no_orgnr, "dk_cvr": self.dk_cvr}
        return {k: v for k, v in ids.items() if v}

    def id_pairs(self) -> set[tuple[str, str]]:
        return set(self.identifiers().items())

    def conflicts_with(self, other: "OrgRef") -> bool:
        """True if both carry the same kind of identifier with different values."""
        for key in ("lei", "cik", "wikidata", "ch_number", "rssd", "fdic_cert", "ein", "no_orgnr", "dk_cvr"):
            a, b = getattr(self, key), getattr(other, key)
            if a and b and a != b:
                return True
        return False

    def absorb(self, other: "OrgRef") -> None:
        """Merge another reference to the same organisation into this one."""
        for key in ("lei", "cik", "wikidata", "ch_number", "rssd", "fdic_cert", "ein", "no_orgnr", "dk_cvr", "jurisdiction"):
            if not getattr(self, key) and getattr(other, key):
                setattr(self, key, getattr(other, key))
        # prefer a sub-national jurisdiction ("US-DE") over its country ("US")
        if (self.jurisdiction and other.jurisdiction and len(self.jurisdiction) == 2
                and len(other.jurisdiction) > 2 and other.jurisdiction[:2] == self.jurisdiction):
            self.jurisdiction = other.jurisdiction
        for n in other.all_names():
            if n not in self.all_names():
                self.other_names.append(n)
        for w in other.websites:
            if w not in self.websites:
                self.websites.append(w)
        for w, src in other.website_sources.items():
            self.website_sources.setdefault(w, src)

    def to_dict(self) -> dict:
        d = {"name": self.name, "identifiers": self.identifiers()}
        if self.jurisdiction:
            d["jurisdiction"] = self.jurisdiction
        others = [n for n in self.other_names if n != self.name]
        if others:
            d["other_names"] = others
        return d


@dataclass
class Claim:
    """One source's statement that ``org`` is a parent/subsidiary of the subject."""

    relation: str  # PARENT or SUBSIDIARY
    level: str     # DIRECT, ULTIMATE, INDIRECT or UNSPECIFIED
    org: OrgRef
    evidence: Evidence


@dataclass
class DomainFinding:
    domain: str
    method: str            # wikidata-website | guessed-and-verified | ...
    signals: list[str] = field(default_factory=list)
    note: str | None = None

    def to_dict(self) -> dict:
        d = {"domain": self.domain, "method": self.method}
        if self.signals:
            d["signals"] = self.signals
        if self.note:
            d["note"] = self.note
        return d


NOTICE_NO_DOMAIN = "Domain could not be obtained."
NOTICE_NOT_ATTEMPTED = ("Domain could not be obtained: lookup not attempted because the "
                        "domain-lookup limit was reached (see --max-domain-lookups).")


@dataclass
class Relationship:
    relation: str
    org: OrgRef
    levels: list[str]
    confidence: str | None            # "high" | "medium" | None when not accepted
    evidence: list[Evidence]
    accepted: bool
    reason: str = ""
    match_notes: list[str] = field(default_factory=list)   # corroborated fuzzy name matches
    possible_match: str | None = None                       # uncorroborated look-alike (rejected only)
    domain_status: str = "not_attempted"   # found | not_found | not_attempted
    domains: list[DomainFinding] = field(default_factory=list)
    domain_notice: str | None = None

    @property
    def primary_domain(self) -> str | None:
        return self.domains[0].domain if self.domains else None

    def to_dict(self) -> dict:
        d = self.org.to_dict()
        d["relationship"] = self.levels
        if self.accepted:
            d["confidence"] = self.confidence
        else:
            d["rejected_because"] = self.reason
        d["domain"] = self.primary_domain
        d["domain_status"] = self.domain_status
        if self.domains:
            d["domains"] = [f.to_dict() for f in self.domains]
        if self.domain_notice:
            d["domain_notice"] = self.domain_notice
        if self.match_notes:
            d["name_matching"] = self.match_notes
        if self.possible_match:
            d["possible_match"] = self.possible_match
        d["evidence"] = [e.to_dict() for e in self.evidence]
        return d


@dataclass
class BrandOrigin:
    """Why a domain was considered a brand/product domain of the entity."""

    source: str          # "wikidata" | "entity-name"
    detail: str          # e.g. 'Wikidata: "Facebook" (Q355) owned by the entity (P127)'
    url: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class BrandHint:
    """A brand-domain candidate supplied by a collector: a stated website URL
    (``url``) or a name to derive domains from (``name``)."""

    origin: BrandOrigin
    brand: str
    url: str | None = None
    name: str | None = None


@dataclass
class BrandDomain:
    """A domain operated by the analysed entity itself (brand, product, service)."""

    domain: str
    brands: list[str] = field(default_factory=list)
    origins: list[BrandOrigin] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)
    confidence: str | None = None   # high | medium | None (unconfirmed)
    reason: str = ""                # why it is unconfirmed
    template: str = ""              # client domains: the name template ("secure-<client>")

    def to_dict(self) -> dict:
        d = {"domain": self.domain, "brands": self.brands}
        if self.template:
            d = {"domain": self.domain, "operated_for": "a client of the entity", "template": self.template}
        if self.confidence:
            d["confidence"] = self.confidence
        else:
            d["unconfirmed_because"] = self.reason
        d["signals"] = self.signals
        d["origins"] = [o.to_dict() for o in self.origins]
        return d


@dataclass
class Entity:
    org: OrgRef
    domains: list[str]
    anchors: list[str]
    sources: list[str]

    def to_dict(self) -> dict:
        d = self.org.to_dict()
        d["domains"] = self.domains
        d["resolution_anchors"] = self.anchors
        d["sources"] = self.sources
        return d
