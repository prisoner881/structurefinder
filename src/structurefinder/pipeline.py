"""End-to-end run: resolve -> collect -> aggregate -> find domains."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import __version__
from . import domains as dom
from .aggregate import aggregate, parent_status
from .brands import BrandDomainFinder
from .collect import Collector
from .config import Config
from .context import Context
from .domainfind import DomainFinder
from .models import PARENT, SUBSIDIARY, BrandDomain, Relationship
from .resolve import Resolution, Resolver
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
    parent_status: dict = field(default_factory=dict)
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


def run(name: str | None, domain: str | None, config: Config | None = None,
        ctx: Context | None = None) -> Result:
    config = config or Config.from_env()
    ctx = ctx or Context(config)
    svc = Services(ctx)

    norm_domain = dom.normalize_input_domain(domain) if domain else None
    if domain and not norm_domain:
        ctx.warn(f"'{domain}' is not a valid domain name; ignoring it.")
    name = (name or "").strip() or None

    result = Result(input={"name": name, "domain": norm_domain},
                    resolution=Resolution(status="unresolved"),
                    generated_at=datetime.now(timezone.utc).replace(microsecond=0).isoformat())
    if not name and not norm_domain:
        ctx.warn("Nothing to look up: provide a company name and/or a domain.")
    else:
        log.info("resolving entity")
        result.resolution = Resolver(svc).resolve(name, norm_domain)
        entity = result.resolution.entity
        if entity:
            log.info("resolved to %s %s", entity.org.name, entity.org.identifiers())
            collector = Collector(svc, entity, result.resolution.site)
            claims, parent_info = collector.run()
            result.parents = aggregate(claims, PARENT)
            result.subsidiaries = aggregate(claims, SUBSIDIARY)
            result.parent_status = parent_status(result.parents, parent_info)
            log.info("finding domains for %d accepted relationships",
                     len(result.accepted_parents) + len(result.accepted_subsidiaries))
            verifier = DomainVerifier(svc, entity)
            accepted = result.accepted_parents + result.accepted_subsidiaries
            DomainFinder(svc, entity, verifier).run(accepted)
            if config.brand_domains:
                log.info("looking for brand/product domains")
                exclude = {f.domain for r in accepted for f in r.domains}
                rejected = [r for r in result.subsidiaries if not r.accepted]
                result.brand_domains, result.brand_domains_unconfirmed = BrandDomainFinder(
                    svc, entity, verifier, exclude).run(rejected, collector.brand_hints)

    result.warnings = list(ctx.warnings)
    result.sources = dict(sorted(ctx.source_status.items()))
    return result
