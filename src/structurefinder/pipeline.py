"""End-to-end run: resolve -> collect -> aggregate -> find domains."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from . import __version__
from . import domains as dom
from .affiliation import PossibleOwner, possible_owners
from .aggregate import aggregate, drop_contradictions, needs_domain_research, parent_status
from .attribution import ENTITY, UNDETERMINED, Attribution, RelatedAnalyzer
from .brands import BrandDomainFinder
from .clientdomains import split_client_domains
from .collect import Collector
from .config import Config
from .contacts import build_profile
from .context import Context
from .domainfind import DomainFinder
from .group import Group, GroupBuilder
from .history import History
from .matching import IdentifierAssigner
from .models import PARENT, SUBSIDIARY, BrandDomain, Relationship
from .related import RelatedInput, is_operator_name, load_inputs
from .resolve import Resolution, Resolver
from .separate import SeparateCompany, separate_companies
from .services import Services
from .verify import DomainVerifier

log = logging.getLogger(__name__)


@dataclass
class Result:
    input: dict
    resolution: Resolution
    parents: list[Relationship] = field(default_factory=list)
    subsidiaries: list[Relationship] = field(default_factory=list)
    brand_domains: list[BrandDomain] = field(default_factory=list)
    brand_domains_unconfirmed: list[BrandDomain] = field(default_factory=list)
    client_domains: list[BrandDomain] = field(default_factory=list)   # operated by the entity for its clients
    related: RelatedInput | None = None
    domainfinder_min_score: int | None = None
    attributions: list[Attribution] = field(default_factory=list)
    group: Group | None = None
    parent_status: dict = field(default_factory=dict)
    separate_companies: list[SeparateCompany] = field(default_factory=list)   # listed on their own; not the entity's
    possible_owners: list[PossibleOwner] = field(default_factory=list)   # leads, only when the entity was not identified
    warnings: list[str] = field(default_factory=list)
    sources: dict = field(default_factory=dict)
    generated_at: str = ""
    version: str = __version__

    @property
    def accepted_parents(self) -> list[Relationship]:
        return [p for p in self.parents if p.accepted]

    @property
    def accepted_subsidiaries(self) -> list[Relationship]:
        return [s for s in self.subsidiaries if s.accepted]

    @property
    def research_needed(self) -> list[Relationship]:
        """Accepted subsidiaries with very strong ownership evidence but no domain."""
        return [s for s in self.subsidiaries if needs_domain_research(s)]


def run(name: str | None, domain: str | None, config: Config | None = None,
        ctx: Context | None = None) -> Result:
    config = config or Config.from_env()
    ctx = ctx or Context(config)
    code = 1
    try:
        result = _run(name, domain, config, ctx)
        code = 0
        return result
    finally:
        ctx.progress.end(code)


def _run(name: str | None, domain: str | None, config: Config, ctx: Context) -> Result:
    svc = Services(ctx)
    progress = ctx.progress
    progress.set(subject=domain or name)

    norm_domain = dom.normalize_input_domain(domain) if domain else None
    if domain and not norm_domain:
        ctx.warn(f"'{domain}' is not a valid domain name; ignoring it.")
    name = (name or "").strip() or None

    result = Result(input={"name": name, "domain": norm_domain},
                    resolution=Resolution(status="unresolved"),
                    generated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat())
    related = RelatedInput()
    if config.domainfinder_files or config.related_lists or config.related_inline:
        try:
            related = load_inputs(config.domainfinder_files, config.related_lists, config.related_inline,
                                  config.domainfinder_min_score)
        except (OSError, ValueError) as exc:
            ctx.warn(f"Could not read related domains: {exc}")
        result.related = related
        result.domainfinder_min_score = config.domainfinder_min_score
        log.info("loaded %d related domains", len(related.domains))
    history = History()
    if config.ownership_history:
        try:
            history = History.load(config.ownership_history)
        except (OSError, ValueError) as exc:
            ctx.warn(f"Could not read the ownership history: {exc}")
    if not name and not norm_domain:
        ctx.warn("Nothing to look up: provide a company name and/or a domain.")
    else:
        progress.stage(1, "Identifying the company")
        hint_leis = [r.gleif["entity"]["lei"] for r in related.runs
                     if r.gleif and isinstance(r.gleif.get("entity"), dict) and r.gleif["entity"].get("lei")
                     and r.seed and r.seed == norm_domain]
        seed_orgs = [n for r in related.runs if r.seed and r.seed == norm_domain for n in r.seed_orgs]
        earlier = None if any(is_operator_name(n) for n in seed_orgs) else history.holder(norm_domain)
        if earlier and earlier.current:
            seed_orgs = seed_orgs + [earlier.organisation]
        result.resolution = Resolver(svc).resolve(name, norm_domain, hint_leis=hint_leis, seed_orgs=seed_orgs)
        entity = result.resolution.entity
        if not entity:
            result.possible_owners = possible_owners(name, norm_domain, result.resolution.site, seed_orgs, earlier)
        if entity:
            log.info("resolved to %s %s", entity.org.name, entity.org.identifiers())
            progress.set(company=entity.org.name)
            collector = Collector(svc, entity, result.resolution.site)
            claims, parent_info = collector.run()
            analyzer = None
            if related:
                predecessors = [(h.name, h.origin.detail) for h in collector.brand_hints if h.name]
                if entity.org.wikidata:
                    predecessors += [(item.label, f"Wikidata: {item.label} ({item.qid})")
                                     for item, _props in svc.wikidata.predecessors(entity.org.wikidata) if item.label]
                analyzer = RelatedAnalyzer(svc, entity, related, predecessors)
                analyzer.network = svc.wikidata.is_network(entity.org.wikidata)
            profile = build_profile(svc, entity.org, entity.domains)
            if analyzer:
                analyzer.contact_profile = profile
                for w in analyzer.warnings():
                    ctx.warn(w)
                analyzer.enrich_from_rdap()
                n = history.fill(related)
                if n:
                    log.info("operator of %d related domains known from earlier scans only", n)
                claims += analyzer.listed_parent()
                claims += analyzer.claims(claims)
            n = IdentifierAssigner(svc, config.max_identifier_lookups).assign(claims)
            if n:
                log.info("assigned LEIs to %d name-only organisations", n)
            result.parents = aggregate(claims, PARENT, svc.permid)
            result.subsidiaries = aggregate(claims, SUBSIDIARY, svc.permid)
            if drop_contradictions(result.parents, result.subsidiaries):
                log.info("rejected subsidiary claims that are also accepted parents")
            result.parent_status = parent_status(result.parents, parent_info)
            progress.count("Parents", len(result.accepted_parents))
            progress.count("Subsidiaries", len(result.accepted_subsidiaries))
            progress.count("Not confirmed", len([r for r in result.parents + result.subsidiaries if not r.accepted]))
            for r in result.accepted_parents:
                progress.found(r.org.name, "parent", ", ".join(sorted({e.source for e in r.evidence})))
            progress.stage(3, "Looking at the group around it")
            try:
                result.separate_companies = separate_companies(svc, entity, result.accepted_parents,
                                                               result.accepted_subsidiaries)
            except Exception as exc:  # extra information; never sink the run
                log.exception("separate companies failed")
                ctx.warn(f"Separately listed companies could not be looked up: {exc}")
            if config.group:
                try:
                    result.group = GroupBuilder(svc, entity).build(result.parents, result.subsidiaries)
                except Exception as exc:  # the group context is extra; never sink the run
                    log.exception("group context failed")
                    ctx.warn(f"Group context could not be built: {exc}")
            group_members = [m for m in result.group.members if m.accepted] if result.group else []
            if result.group:
                log.info("group: top %s, %d further group members", result.group.top.org.name, len(group_members))
            progress.stage(4, "Finding the companies' domains",
                           len(result.accepted_parents) + len(result.accepted_subsidiaries))
            verifier = DomainVerifier(svc, entity)
            verifier.contact_profile = replace(profile, entity_names=list(profile.entity_names),
                                               domains=set(profile.domains), phones=dict(profile.phones),
                                               addresses=list(profile.addresses))
            if result.group:
                verifier.add_group_names(result.group.top.org.all_names())
                verifier.add_group_domains(result.group.top.domains)
                build_profile(svc, result.group.top.org, result.group.top.domains, verifier.contact_profile)
            if analyzer:
                verifier.add_group_domains(analyzer.entity_domains(), own=False,
                                           max_tenants=config.max_tenant_references)
            accepted = result.accepted_parents + result.accepted_subsidiaries
            finder = DomainFinder(svc, entity, verifier)
            finder.run(accepted)
            progress.count("Domains of these companies", sum(len(r.domains) for r in accepted))
            if group_members:
                progress.stage(5, "Finding the group members' domains", len(group_members))
                finder.run(group_members, max_lookups=config.max_group_domain_lookups, skip_branches=True)
            if analyzer:
                result.attributions = analyzer.attribute(result.parents, result.subsidiaries, group_members)
            if config.brand_domains:
                progress.stage(6, "Looking for brand domains")
                # supplied domains that attribution placed are settled; the ones it could not
                # place stay open to brand-domain verification (Entra tenant, RDAP, redirect)
                placed = {a.domain for a in result.attributions if a.attributed_to != UNDETERMINED}
                exclude = ({f.domain for r in accepted + group_members for f in r.domains} | placed
                           | set(result.group.top.domains if result.group else []))
                rejected = [r for r in result.subsidiaries if not r.accepted]
                result.brand_domains, result.brand_domains_unconfirmed = BrandDomainFinder(
                    svc, entity, verifier, exclude).run(rejected, collector.brand_hints)
            if analyzer:
                confirmed = _confirm_undetermined(result.attributions, result.brand_domains, entity.org.name)
                result.brand_domains = sorted([b for b in RelatedAnalyzer.brand_domains(result.attributions)
                                               if b.domain not in confirmed] + result.brand_domains,
                                              key=lambda b: (b.confidence != "high", b.domain))
            if result.brand_domains:
                own = accepted + group_members
                result.brand_domains, result.client_domains = split_client_domains(
                    result.brand_domains,
                    entity.org.all_names() + [n for r in own for n in r.org.all_names()]
                    + (result.group.top.org.all_names() if result.group else []),
                    list(entity.domains) + [f.domain for r in own for f in r.domains]
                    + (list(result.group.top.domains) if result.group else []),
                    result.attributions,
                    entity.org.all_names() + (result.group.top.org.all_names() if result.group else []))

    progress.count("Brand domains", len(result.brand_domains))
    progress.stage(7, "Writing the results")
    result.warnings = list(ctx.warnings)
    result.sources = dict(sorted(ctx.source_status.items()))
    return result


def _confirm_undetermined(attributions: list[Attribution], brand_domains: list[BrandDomain],
                          entity_name: str) -> set[str]:
    """Supplied domains whose operator attribution could not identify, but which
    brand-domain verification confirmed as the entity's own: attribute them to the
    entity, giving the verification signals.  Returns the domains concerned."""
    by_domain = {b.domain: b for b in brand_domains}
    done = set()
    for a in attributions:
        b = by_domain.get(a.domain)
        if a.attributed_to != UNDETERMINED or b is None:
            continue
        a.attributed_to, a.organisation = ENTITY, entity_name
        a.basis = "confirmed as the entity's own domain: " + "; ".join(b.signals)
        b.signals = b.signals + [f"supplied as a group domain ({'; '.join(a.related.sources)})"]
        done.add(a.domain)
    return done
