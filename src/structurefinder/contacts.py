"""Domain registration contacts (RDAP / WHOIS) as evidence of who operates a domain.

Since GDPR most registries and registrars redact the registrant's personal
details, but corporate registrations often still publish the registrant's or
administrative contact's e-mail address, phone number and postal address.  These
are compared with what is known about the analysed entity:

strong
  * a registrant or administrative contact e-mail address at one of the entity's
    own domains (``domains@acme.example`` on ``acme-brand.example``): the entity
    administers the registration.
medium
  * a technical contact's e-mail address at one of the entity's own domains;
  * a contact phone number equal to the entity's business phone (SEC);
  * a contact postal address equal to the entity's head-office address (SEC
    business address, GLEIF headquarters address): same postcode, same house
    number and a distinctive word of the street name.

Registrant and administrative contacts are used in full.  Technical contacts are
often the DNS or hosting provider, so for them only an e-mail address at the
entity's own domain counts, as medium evidence, and not at all when the entity is
itself an infrastructure provider (CDN, cloud host, registrar, ...).  Contacts that belong to a privacy or proxy
service, a registrar or a brand-protection / corporate domain-management service
are ignored, as are head-office addresses that are a registered agent's address
(GLEIF legal addresses often are, which is why only the headquarters address is
used).  When the analysed entity is itself the registrar or reseller of a domain
(registrars and hosting companies), the domain's contacts are ignored: they may
be the entity acting for a customer.

These signals only say which organisation operates a domain.  They are never
used to establish a parent/subsidiary relationship, and they never override a
registrant organisation name.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from . import domains as dom
from . import names

ROLES = ("registrant", "administrative")
TECHNICAL = "technical"

# e-mail domains of privacy/proxy services, registrars and brand-protection or corporate
# domain-management services: a contact at one of these says nothing about the operator.
_SERVICE_EMAIL_DOMAINS = re.compile(
    r"(?:^|\.)(?:markmonitor|cscglobal|cscinfo|cscdbs|corporatedomains|safenames|comlaude|nameshield|"
    r"brandsight|clarivate|domainsbyproxy|whoisguard|withheldforprivacy|contactprivacy|privacyguardian|"
    r"perfectprivacy|identity-protect|proxy|privacy|whoisprivacy|godaddy|gcd|networksolutions|"
    r"web\.com|register\.com|tucows|opensrs|enom|gandi|namecheap|ionos|1and1|ovh|hetzner|cloudflare|"
    r"cloudflareregistrar|googledomains|squarespace|wix|dynadot|porkbun|hover|"
    r"key-systems|rrpproxy|101domain|ascio|instra|nominet|eurodns|lexsynergy|ebrand|ebrandservices|"
    r"corsearch|authentic-web|fairwinds|appdetex|com-laude|domaincontrol|secureserver)\.[a-z.]+$", re.I)

_SERVICE_ORGS = re.compile(
    r"privacy|proxy|redacted|withheld|not disclosed|data protected|identity protect|registrar|"
    r"markmonitor|csc corporate domains|corporation service company|safenames|com laude|nameshield|"
    r"brandsight|clarivate|domains by proxy|whoisguard|registered agent|ct corporation|cogency|"
    r"national registered agents|incorp services|harvard business services|statutory masking", re.I)

_EMAIL = re.compile(r"^[A-Za-z0-9._%+'-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)$")

# registered-agent addresses (house number, street word, postcode) that companies give as
# their address of record without operating there
_AGENT_ADDRESSES = {
    ("1209", "orange", "19801"), ("251", "little", "19808"), ("2711", "centerville", "19808"),
    ("1013", "centre", "19805"), ("3411", "silverside", "19810"), ("8", "green", "19901"),
    ("850", "burton", "19904"), ("160", "greentree", "19904"), ("16192", "coastal", "19958"),
    ("108", "lakeland", "19958"), ("1000", "west", "19801"), ("3500", "dupont", "19901"),
}

_GENERIC_STREET_WORDS = {
    "street", "avenue", "road", "drive", "lane", "boulevard", "blvd", "place", "plaza", "parkway",
    "highway", "route", "court", "circle", "square", "terrace", "suite", "floor", "level", "building",
    "tower", "center", "centre", "north", "south", "east", "west", "unit", "room", "house", "park",
    "strasse", "str", "platz", "weg", "allee", "gasse", "rue", "avenida", "calle", "carrer", "via",
    "viale", "piazza", "corso", "laan", "straat", "plein", "gade", "vej", "gatan", "vagen", "veien",
    "gata", "the", "and", "box", "post", "office", "mail", "attn", "attention", "dept", "department",
    "legal", "corporate", "headquarters", "inc", "llc", "ltd", "corp", "corporation", "company",
}


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.replace("ß", "ss"))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def email_domain(email: str | None) -> str | None:
    m = _EMAIL.match((email or "").strip())
    return dom.registrable_domain(m.group(1).lower()) if m else None


def phone_digits(phone: str | None) -> str:
    digits = re.sub(r"\D", "", (phone or "").split(";ext=")[0].split(" ext")[0].split(" x")[0])
    return digits[2:] if digits.startswith("00") else digits


def phones_match(a: str, b: str) -> bool:
    """Same number, allowing for one side lacking the country code."""
    k = min(len(a), len(b), 10)
    return k >= 8 and a[-k:] == b[-k:]


@dataclass(frozen=True)
class Address:
    street: str      # first street line, as published
    postcode: str
    source: str      # e.g. "SEC business address"

    def key(self) -> tuple[str, list[str], list[str]] | None:
        """(house number, distinctive street words, postcode tokens), or None if the
        address is too vague to compare."""
        street = _fold(self.street)
        number = next((t for t in street.split() if t.isdigit()), None)
        words = [t for t in street.split() if len(t) >= 4 and t.isalpha() and t not in _GENERIC_STREET_WORDS]
        post = _fold(self.postcode).split()
        if post and len(post[0]) == 9 and post[0].isdigit():      # US ZIP+4 without the hyphen
            post = [post[0][:5]]
        elif len(post) >= 2 and post[0].isdigit() and len(post[0]) == 5:  # "55403 1234"
            post = post[:1]
        if not (number and words and post):
            return None
        return number, words, post

    def is_registered_agent(self) -> bool:
        k = self.key()
        return bool(k) and any((k[0], w, k[2][0]) in _AGENT_ADDRESSES for w in k[1])

    def matches(self, published: str) -> bool:
        k = self.key()
        if not k:
            return False
        number, words, post = k
        tokens = _fold(published).split()
        if number not in tokens or not any(w in tokens for w in words):
            return False
        n = len(post)
        return any(tokens[i:i + n] == post for i in range(len(tokens) - n + 1))


@dataclass
class Contact:
    role: str
    email: str | None = None
    phone: str | None = None
    address: str | None = None   # flattened street / city / postcode
    org: str | None = None


@dataclass
class DomainContacts:
    contacts: list[Contact] = field(default_factory=list)
    service_names: list[str] = field(default_factory=list)   # registrar / reseller names
    service_phones: set[str] = field(default_factory=set)     # registrar's own phone numbers


def contacts_from_domainfinder(rdap: dict | None) -> DomainContacts | None:
    """Contacts from a domainfinder fingerprint's ``rdap`` section."""
    if not isinstance(rdap, dict):
        return None
    out = DomainContacts(service_names=[n for n in (rdap.get("registrar"),) if n],
                         service_phones={phone_digits(c) for c in rdap.get("registrar_contacts") or []
                                         if isinstance(c, str) and "@" not in c and phone_digits(c)})
    for c in rdap.get("contacts") or []:
        if isinstance(c, dict) and c.get("role"):
            out.contacts.append(Contact(role=str(c["role"]).lower(), email=c.get("email") or None,
                                        phone=c.get("phone") or None, address=c.get("street") or None))
    return out if out.contacts else None


def _vcard_props(entity: dict, field_name: str) -> list[list]:
    card = entity.get("vcardArray")
    if not isinstance(card, list) or len(card) < 2 or not isinstance(card[1], list):
        return []
    return [p for p in card[1] if isinstance(p, list) and len(p) >= 4 and p[0] == field_name]


def _flatten(value) -> str:
    if isinstance(value, list):
        return " ".join(_flatten(v) for v in value if v)
    return str(value) if value else ""


def contacts_from_rdap(record: dict) -> DomainContacts:
    """Contacts, registrar and reseller names from an RDAP domain record."""
    out = DomainContacts()
    stack = list(record.get("entities") or [])
    while stack:
        ent = stack.pop(0)
        if not isinstance(ent, dict):
            continue
        stack.extend(ent.get("entities") or [])
        roles = [str(r).lower() for r in ent.get("roles") or []]
        fns = [_flatten(p[3]) for p in _vcard_props(ent, "fn")]
        tels = [_flatten(p[3]).removeprefix("tel:") for p in _vcard_props(ent, "tel")]
        if "registrar" in roles or "reseller" in roles:
            out.service_names += [n for n in fns if n.strip()]
            out.service_phones |= {phone_digits(t) for t in tels if phone_digits(t)}
            continue
        for role in roles:
            if role not in ROLES and role != TECHNICAL:
                continue
            adr = []
            for p in _vcard_props(ent, "adr"):
                label = p[1].get("label") if isinstance(p[1], dict) else None
                adr.append(_flatten(label) if label else _flatten(p[3]))
            out.contacts.append(Contact(
                role=role,
                email=next((_flatten(p[3]) for p in _vcard_props(ent, "email")), None),
                phone=next(iter(tels), None),
                address=" ".join(a for a in adr if a) or None,
                org=next((_flatten(p[3]) for p in _vcard_props(ent, "org")), None)))
    return out


def merge(a: DomainContacts | None, b: DomainContacts | None) -> DomainContacts | None:
    if not a or not b:
        return a or b
    return DomainContacts(a.contacts + b.contacts, a.service_names + b.service_names,
                          a.service_phones | b.service_phones)


@dataclass
class ContactProfile:
    """What a domain's contacts are compared with: the entity's own domains (for
    e-mail addresses), its business phone numbers and head-office addresses."""
    entity_names: list[str] = field(default_factory=list)
    domains: set[str] = field(default_factory=set)
    phones: dict[str, str] = field(default_factory=dict)   # digits -> source
    addresses: list[Address] = field(default_factory=list)

    def add_phone(self, phone: str | None, source: str) -> None:
        digits = phone_digits(phone)
        if len(digits) >= 8:
            self.phones.setdefault(digits, source)

    def add_address(self, address: Address) -> None:
        if address.key() and not address.is_registered_agent() and address not in self.addresses:
            self.addresses.append(address)

    def add_sec(self, submissions: dict | None) -> None:
        if not isinstance(submissions, dict):
            return
        self.add_phone(submissions.get("phone"), "SEC business phone")
        biz = (submissions.get("addresses") or {}).get("business") or {}
        if biz.get("street1") and biz.get("zipCode"):
            self.add_address(Address(biz["street1"], str(biz["zipCode"]), "SEC business address"))

    def add_gleif(self, record: dict | None) -> None:
        hq = (((record or {}).get("attributes") or {}).get("entity") or {}).get("headquartersAddress") or {}
        lines = hq.get("addressLines") or []
        if lines and hq.get("postalCode"):
            street = next((ln for ln in lines if re.search(r"\d", ln or "")), lines[0])
            self.add_address(Address(street, str(hq["postalCode"]), "GLEIF headquarters address"))


def build_profile(svc, org, domains: list[str], profile: ContactProfile | None = None) -> ContactProfile:
    """Profile for ``org`` (the entity, or the top of its group) from SEC and GLEIF."""
    profile = profile or ContactProfile()
    profile.entity_names += [n for n in org.all_names() if n not in profile.entity_names]
    profile.domains.update(domains)
    try:
        if org.cik and getattr(svc, "sec", None):
            profile.add_sec(svc.sec.submissions(org.cik))
        if org.lei and getattr(svc, "gleif", None):
            profile.add_gleif(svc.gleif.record(org.lei))
    except Exception:  # extra evidence only; never sink a run
        pass
    return profile


def signals(dc: DomainContacts | None, profile: ContactProfile | None,
            reference_domains: set[str] | None = None) -> list[tuple[str, str]]:
    """(strength, description) pairs for ``dc`` against ``profile``; strength is
    "strong" (e-mail at one of the entity's domains or ``reference_domains``) or
    "medium" (phone, head-office address)."""
    if not dc or not profile:
        return []
    if any(names.any_names_match([n], profile.entity_names) for n in dc.service_names):
        return []    # the entity is this domain's registrar or reseller
    own = profile.domains | (reference_domains or set())
    from .related import _NOT_OPERATORS   # (related imports this module)
    infrastructure = any(_NOT_OPERATORS.search(n) for n in profile.entity_names)
    out: list[tuple[str, str]] = []
    seen = set()

    def add(strength: str, text: str) -> None:
        if text not in seen:
            seen.add(text)
            out.append((strength, text))

    for c in dc.contacts:
        if c.org and _SERVICE_ORGS.search(c.org):
            continue
        if c.role == TECHNICAL:
            # technical contacts are often the DNS or hosting provider: only an e-mail address at
            # the entity's own domain counts, as medium evidence, and not when the entity is itself
            # an infrastructure provider (it may be the technical contact for its customers)
            edom = email_domain(c.email)
            if edom and edom in own and not infrastructure:
                add("medium", f"technical contact e-mail address at the entity's domain {edom} (RDAP)")
            continue
        if c.role not in ROLES:
            continue
        edom = email_domain(c.email)
        if edom and edom in own:
            add("strong", f"{c.role} contact e-mail address at the entity's domain {edom} (RDAP)")
        elif edom and _SERVICE_EMAIL_DOMAINS.search(edom):
            continue    # a privacy, registrar or domain-management service's contact
        digits = phone_digits(c.phone)
        if len(digits) >= 8 and digits not in dc.service_phones:
            for ref, source in profile.phones.items():
                if phones_match(digits, ref):
                    add("medium", f"{c.role} contact phone number is the entity's ({source}) (RDAP)")
        if c.address:
            for a in profile.addresses:
                if a.matches(c.address):
                    add("medium", f"{c.role} contact address is the entity's ({a.source}) (RDAP)")
    return out


def email_domains(dc: DomainContacts | None, entity_names: list[str]) -> set[str]:
    """Registrable domains of usable registrant/administrative contact e-mail
    addresses (none when the entity is the domain's registrar or reseller)."""
    if not dc or any(names.any_names_match([n], entity_names) for n in dc.service_names):
        return set()
    out = set()
    for c in dc.contacts:
        if c.role in ROLES and not (c.org and _SERVICE_ORGS.search(c.org)):
            edom = email_domain(c.email)
            if edom and not _SERVICE_EMAIL_DOMAINS.search(edom):
                out.add(edom)
    return out
