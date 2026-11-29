"""Checks that a web domain is operated by the analysed entity (or its group).

Shared by subsidiary/parent domain discovery (:mod:`domainfind`) and brand
domain discovery (:mod:`brands`).  Signals, strongest first:

strong
  * the domain is in the same Microsoft Entra tenant as one of the entity's domains;
  * the domain's RDAP registrant organisation is the entity;
  * the site redirects to one of the entity's domains;
  * a registrant/administrative contact e-mail address is at one of the entity's
    domains (see :mod:`contacts`).
medium
  * the domain's RDAP registrant is the subsidiary itself, by full legal name
    (another company with the same name could hold it);
  * the site states it is part of / a subsidiary of the entity;
  * the site's operator (schema.org legalName or copyright line) is the entity;
  * for a subsidiary: the site shows its full legal name *and* names the entity;
  * a registration contact's phone number or postal address is the entity's
    business phone (SEC) or head-office address (SEC, GLEIF).

A mere mention of the entity in a site's text is deliberately *not* a signal:
independent bodies, customers and partners mention companies too.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import contacts, names
from .models import Entity, OrgRef
from .services import Services
from .sources.website import fetch_site

STRONG = "strong"
MEDIUM = "medium"


@dataclass
class Verification:
    signals: list[tuple[str, str]] = field(default_factory=list)  # (strength, description)
    reachable: bool = False
    final_domain: str | None = None  # where the site ended up after redirects (if fetched)

    def add(self, strength: str, text: str) -> None:
        self.signals.append((strength, text))

    def has(self, *strengths: str) -> bool:
        return any(s in strengths for s, _ in self.signals)

    def texts(self, *strengths: str) -> list[str]:
        return [t for s, t in self.signals if not strengths or s in strengths]


class DomainVerifier:
    def __init__(self, svc: Services, entity: Entity):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity
        self.entity_domains = set(entity.domains)  # reference points (redirect targets, Entra tenants)
        # the entity's (and its group top's) own domains: never another organisation's domain.
        # Related domains (domainfinder) are reference points only: a group often registers its
        # subsidiaries' domains centrally, so such a domain may still be a subsidiary's.
        self.own_domains = set(entity.domains)
        self.entity_tenants = {t for t in (svc.entra.tenant_id(d) for d in entity.domains[:5]) if t}
        self.entity_names = entity.org.all_names()
        self.contact_profile: contacts.ContactProfile | None = None   # set by the pipeline
        # loose mentions of the entity: distinctive multi-word or long cores
        self.entity_cores = set()
        for n in self.entity_names:
            c = names.core(n)
            if names.is_distinctive(c) and (len(c.split()) >= 2 or len(c) >= 6):
                self.entity_cores.add(c)

    def add_group_names(self, org_names: list[str]) -> None:
        """Treat these names (the top of the entity's group) as the entity's own."""
        for n in org_names:
            if n and n not in self.entity_names:
                self.entity_names.append(n)
                c = names.core(n)
                if names.is_distinctive(c) and (len(c.split()) >= 2 or len(c) >= 6):
                    self.entity_cores.add(c)

    def add_group_domains(self, domains: list[str], max_tenants: int = 25, *, own: bool = True) -> None:
        """Use further domains known to be the entity's group's (the group top's domains;
        related domains from domainfinder with ``own=False``) as reference points for
        redirects and Entra tenants."""
        new = [d for d in domains if d not in self.entity_domains]
        self.entity_domains.update(new)
        if own:
            self.own_domains.update(domains)
        for d in new[:max_tenants]:
            t = self.svc.entra.tenant_id(d)
            if t:
                self.entity_tenants.add(t)

    # -- individual checks ---------------------------------------------------
    def is_entity_name(self, name: str) -> bool:
        return names.any_names_match([name], self.entity_names)

    def mentions_entity(self, text: str) -> bool:
        if any(names.text_contains_name(text, n) for n in self.entity_names):
            return True
        return any(f" {c} " in text for c in self.entity_cores)

    def tenant_signal(self, domain: str) -> str | None:
        if not self.entity_tenants:
            return None
        t = self.svc.entra.tenant_id(domain)
        if t and t in self.entity_tenants:
            return "same Microsoft Entra tenant as the analysed entity's domain"
        return None

    def registrant_signal(self, domain: str, org: OrgRef | None = None) -> tuple[str, str] | None:
        """(strength, description) if the RDAP registrant is the entity (strong) or
        the subsidiary ``org`` itself by full legal name (medium: another
        company of the same name could hold the domain)."""
        reg = self.svc.rdap.registrant(domain)
        if not reg:
            return None
        if self.is_entity_name(reg):
            return STRONG, f"domain registered to {reg} (RDAP)"
        if org is not None:
            legal = [n for n in org.all_names() if names.has_legal_suffix(n)]
            if names.has_legal_suffix(reg) and names.any_names_match([reg], legal, allow_missing_suffix=False):
                return MEDIUM, f"domain registered to {reg} (RDAP)"
        return None

    def contact_signals(self, domain: str, org: OrgRef | None = None) -> list[tuple[str, str]]:
        """Signals from the domain's registration contacts.  None when the registrant
        is a named organisation other than the entity (or ``org``): the registrant
        name takes precedence."""
        rdap = self.svc.rdap
        if not self.contact_profile or not hasattr(rdap, "contacts"):
            return []
        reg = rdap.registrant(domain)
        if reg and not self.is_entity_name(reg) and not (org and names.any_names_match([reg], org.all_names())):
            return []
        return contacts.signals(rdap.contacts(domain), self.contact_profile, self.entity_domains)

    # -- combined ------------------------------------------------------------------
    def verify(self, domain: str, org: OrgRef | None = None, *, fetch: bool = True,
               stop_at_strong: bool = True) -> Verification:
        """Collect signals that ``domain`` belongs to the entity (``org``: the
        subsidiary the domain is meant to belong to, if any)."""
        v = Verification()
        t = self.tenant_signal(domain)
        if t:
            v.add(STRONG, t)
        r = self.registrant_signal(domain, org)
        if r:
            v.add(*r)
        if not (stop_at_strong and v.has(STRONG)):
            for sig in self.contact_signals(domain, org):
                v.add(*sig)
        if (stop_at_strong and v.has(STRONG)) or not fetch:
            return v
        site = fetch_site(self.ctx, domain, max_extra_pages=2, quick=True)
        v.reachable = site.reachable
        v.final_domain = site.final_domain
        if not site.reachable:
            return v
        if site.redirected_offsite:
            if site.final_domain in self.entity_domains:
                v.add(STRONG, f"redirects to the analysed entity's domain {site.final_domain}")
            return v  # content describes some other site
        if any(self.is_entity_name(p) or names.core(p) in self.entity_cores for p, _m, _s, _u in site.parent_statements):
            v.add(MEDIUM, "website states it is part of the analysed entity")
        operators = {n for n, how, _u in site.legal_names if how in ("jsonld-legalName", "copyright")}
        if any(self.is_entity_name(n) and names.has_legal_suffix(n) for n in operators):
            v.add(MEDIUM, "website names the analysed entity as its operator (schema.org legalName / copyright)")
        text = site.normalized_text
        if org is not None:
            legal = [n for n in org.all_names() if names.has_legal_suffix(n)]
            if any(names.text_contains_name(text, n) for n in legal) and self.mentions_entity(text):
                v.add(MEDIUM, "website shows the organisation's legal name and names the analysed entity")
        return v
