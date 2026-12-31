"""Command-line interface."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .httpclient import source_cache_problem
from .config import Config, default_cache_dir
from .pipeline import run
from .report import RENDERERS

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_UNRESOLVED = 3


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="structurefinder",
        description="Best-effort, conservative discovery of a company's parent and subsidiaries "
                    "(with subsidiary domains) and of the brand/product domains it operates, "
                    "from free public sources.")
    p.add_argument("--name", "-n", help="company name (ideally the full legal name, e.g. 'Acme Widgets, Inc.')")
    p.add_argument("--domain", "-d", help="company root domain, e.g. acme.com")
    p.add_argument("--format", "-f", choices=sorted(RENDERERS), default="json", help="output format (default: json)")
    p.add_argument("--output", "-o", help="write output to this file instead of stdout")
    p.add_argument("--contact", help="contact e-mail sent in the User-Agent to SEC EDGAR and Wikidata, as their "
                                     "access policies require (env: STRUCTUREFINDER_CONTACT). Without it, SEC "
                                     "sources are skipped.")
    p.add_argument("--companies-house-key", help="UK Companies House API key (env: COMPANIES_HOUSE_API_KEY)")
    p.add_argument("--no-domain-guessing", action="store_true",
                   help="only use stated websites for subsidiary domains; do not guess and verify domains")
    p.add_argument("--max-domain-lookups", type=int, default=None,
                   help="maximum number of organisations for which domains are guessed (default: 250)")
    p.add_argument("--no-brand-domains", action="store_true",
                   help="skip the search for brand/product domains operated by the entity itself")
    p.add_argument("--max-brand-lookups", type=int, default=None,
                   help="maximum number of candidate brand domains to verify (default: 100)")
    p.add_argument("--cvr-user", help="Danish CVR system-to-system user name (dormant without; also STRUCTUREFINDER_CVR_USER)")
    p.add_argument("--cvr-password", help="Danish CVR password (also STRUCTUREFINDER_CVR_PASSWORD)")
    p.add_argument("--norway-shareholders", metavar="FILE",
                   help="Norwegian shareholder register file (Aksjonærregisteret, .csv or .zip; also "
                        "STRUCTUREFINDER_NO_SHAREHOLDERS)")
    p.add_argument("--sam-key", help="SAM.gov public API key: owners reported by US federal contractors "
                   "(dormant without a key; also STRUCTUREFINDER_SAM_KEY)")
    p.add_argument("--permid-key", help="LSEG Open PermID API token, used only to corroborate name matches "
                                        "(env: STRUCTUREFINDER_PERMID_KEY)")
    p.add_argument("--max-identifier-lookups", type=int, default=None,
                   help="maximum GLEIF lookups giving name-only organisations an LEI (default: 60)")
    p.add_argument("--no-irs990", action="store_true",
                   help="skip IRS Form 990 Schedule R (US non-profits; downloads the yearly IRS index, ~90 MB, cached a week)")
    p.add_argument("--no-group", action="store_true",
                   help="do not climb to the top of the entity's group to collect group members")
    p.add_argument("--max-group-depth", type=int, default=None,
                   help="at most this many parent levels are climbed (default 3)")
    p.add_argument("--no-fcc", action="store_true", help="skip FCC ULS ownership disclosures")
    p.add_argument("--no-brokercheck", action="store_true",
                   help="skip FINRA BrokerCheck (its terms allow investor-protection, academic, compliance and "
                        "regulatory use only)")
    p.add_argument("--ferc1-db", metavar="FILE", help="PUDL ferc1_xbrl.sqlite (FERC Form 1) for US electric utilities "
                   "(also STRUCTUREFINDER_FERC1_DB)")
    p.add_argument("--nic-dir", help="directory holding Federal Reserve NIC bulk CSV files "
                                     "(CSV_ATTRIBUTES_ACTIVE, CSV_RELATIONSHIPS; env: STRUCTUREFINDER_NIC_DIR)")
    p.add_argument("--domainfinder", action="append", default=[], metavar="FILE",
                   help="domainfinder JSON output (-o results.json); its 'owned' domains are attributed to legal "
                        "entities and used as subsidiary leads (repeatable; 'needs review' is ignored)")
    p.add_argument("--domainfinder-min-score", type=int, default=None, metavar="N",
                   help="only use domainfinder 'owned' domains scoring at least N (default: 70)")
    p.add_argument("--ownership-history", metavar="FILE",
                   help="JSON file with the registrants and certificate organisations that earlier scans saw for the "
                        "company's domains; used only where today's sources name none (see docs/SOURCES.md)")
    p.add_argument("--related-domains", action="append", default=[], metavar="FILE",
                   help="file of domains known to belong to the group, one per line or comma-separated "
                        "('#' comments; '-' reads stdin; repeatable)")
    p.add_argument("--related-domain", action="append", default=[], metavar="DOMAINS",
                   help="comma-separated domains known to belong to the group (repeatable)")
    p.add_argument("--max-related-lookups", type=int, default=None,
                   help="maximum registrant (RDAP) lookups for related domains from plain lists (default: 300)")
    p.add_argument("--max-tenant-references", type=int, default=None,
                   help="maximum related domains whose Microsoft Entra tenant is used as a reference "
                        "point for domain verification (default: 150)")
    p.add_argument("--max-related-orgs", type=int, default=None,
                   help="maximum GLEIF checks for organisations named on related domains (default: 40)")
    p.add_argument("--no-reverse-sec", action="store_true",
                   help="skip the SEC full-text search for registrants listing the company as a subsidiary")
    p.add_argument("--show-unconfirmed", action="store_true",
                   help="also output claims that did not meet the evidence threshold (clearly marked)")
    p.add_argument("--cache-dir", help=f"HTTP cache directory (default: {default_cache_dir()}; none when --source-proxy and --web-proxy are both set, unless STRUCTUREFINDER_CACHE=1)")
    p.add_argument("--no-cache", action="store_true", help="disable the HTTP cache")
    p.add_argument("--source-proxy", help="send lookups at public sources through this shared cache (sourcecache), "
                                          "e.g. http://127.0.0.1:3128; company websites never go there "
                                          "(env: STRUCTUREFINDER_SOURCE_PROXY)")
    p.add_argument("--source-ca", help="the source cache's CA certificate (env: STRUCTUREFINDER_SOURCE_CA)")
    p.add_argument("--web-proxy", help="fetch company websites through the source cache's web port, which keeps "
                                       "them, e.g. http://127.0.0.1:3129 (env: STRUCTUREFINDER_WEB_PROXY)")
    p.add_argument("--no-source-cache", action="store_true",
                   help="ask public sources and websites directly; by default the shared source cache (sourcecache) "
                        "is used when it is running (env: STRUCTUREFINDER_SOURCE_CACHE=off)")
    p.add_argument("--fresh", action="store_true",
                   help="the source cache fetches again every answer this run needs, even unexpired ones, keeps the "
                        "new ones and serves them: for an organization that has just been bought or sold, merged or "
                        "renamed (env: STRUCTUREFINDER_FRESH=1)")
    p.add_argument("--cache-ttl", type=float, default=None, help="cache lifetime in hours (default: 24)")
    p.add_argument("--workers", type=int, default=None, help="parallel workers for domain verification (default: 12)")
    p.add_argument("--verbose", "-v", action="count", default=0, help="log progress to stderr (-vv for debug)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.name and not args.domain:
        parser.error("provide --name and/or --domain")

    level = logging.WARNING if args.verbose == 0 else logging.INFO if args.verbose == 1 else logging.DEBUG
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    if args.verbose < 2:
        # urllib3 logs tracebacks for harmless oddities (e.g. malformed headers on
        # company websites); only show them when debugging.
        logging.getLogger("urllib3").setLevel(logging.CRITICAL)

    config = Config.from_env(
        contact=args.contact,
        companies_house_key=args.companies_house_key,
        permid_key=args.permid_key,
        sam_key=args.sam_key,
        cvr_user=args.cvr_user,
        cvr_password=args.cvr_password,
        no_shareholders=Path(args.norway_shareholders) if args.norway_shareholders else None,
        max_identifier_lookups=args.max_identifier_lookups,
        max_domain_lookups=args.max_domain_lookups,
        max_brand_lookups=args.max_brand_lookups,
        max_related_lookups=args.max_related_lookups,
        max_related_orgs=args.max_related_orgs,
        max_tenant_references=args.max_tenant_references,
        domainfinder_min_score=args.domainfinder_min_score,
        cache_ttl_hours=args.cache_ttl,
        workers=args.workers,
    )
    if args.source_proxy:
        config.source_proxy = args.source_proxy
    if args.source_ca:
        config.source_ca = args.source_ca
    if args.web_proxy:
        config.web_proxy = args.web_proxy
    from . import sharedcache

    note = sharedcache.apply_defaults(config, "structurefinder", "STRUCTUREFINDER", off=args.no_source_cache)
    if args.fresh or sharedcache.env_fresh("STRUCTUREFINDER"):
        if not config.source_proxy:
            parser.exit(2, "structurefinder: --fresh needs the source cache (sourcecache); none is in use\n")
        import time

        config.fresh_after = time.time()
        note += "; fresh data asked for"
    if note and args.verbose:
        print(note, file=sys.stderr)
    for proxy in (config.source_proxy, config.web_proxy):
        why = source_cache_problem(proxy, config.source_ca) if proxy else ""
        if why:
            parser.exit(2, f"structurefinder: {why}\n")
    config.cache_dir = config.default_cache()  # the proxies may have come from the command line
    if args.cache_dir:
        config.cache_dir = Path(args.cache_dir)
    if args.no_cache:
        config.cache_dir = None
    if args.no_domain_guessing:
        config.domain_guessing = False
    config.domainfinder_files = list(args.domainfinder)
    config.related_lists = list(args.related_domains)
    config.ownership_history = args.ownership_history
    config.related_inline = list(args.related_domain)
    if args.nic_dir:
        config.nic_dir = Path(args.nic_dir)
    if args.no_group:
        config.group = False
    if args.max_group_depth is not None:
        config.max_group_depth = args.max_group_depth
    if args.no_fcc:
        config.fcc = False
    if args.no_brokercheck:
        config.brokercheck = False
    if args.ferc1_db:
        config.ferc1_db = Path(args.ferc1_db)
    if args.no_irs990:
        config.irs990 = False
    if args.no_brand_domains:
        config.brand_domains = False
    if args.no_reverse_sec:
        config.reverse_sec_search = False

    result = run(args.name, args.domain, config)
    text = RENDERERS[args.format](result, args.show_unconfirmed)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return EXIT_OK if result.resolution.entity else EXIT_UNRESOLVED
