"""Runtime configuration."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__


# an e-mail or web address: what the data services ask for as a contact
_ADDRESS = re.compile(r"[\w.+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+|https?://\w|\bwww\.\w", re.I)


def default_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(base) / "structurefinder"


@dataclass
class Config:
    # Contact string (normally an e-mail address) sent in the User-Agent to
    # services whose access policies require one (SEC EDGAR, Wikidata).
    contact: str | None = None
    companies_house_key: str | None = None
    permid_key: str | None = None
    cvr_user: str | None = None      # Danish CVR system-to-system credentials
    cvr_password: str | None = None
    no_shareholders: Path | None = None  # Norwegian shareholder register file (.csv/.zip)
    sam_key: str | None = None  # SAM.gov public API key (10 requests/day without a role)
    max_identifier_lookups: int = 60  # GLEIF exact-name lookups for name-only records
    cache_dir: Path | None = None  # None disables the cache
    cache_ttl_hours: float = 24.0
    timeout: float = 30.0
    website_timeout: float = 15.0
    domain_guessing: bool = True
    max_domain_lookups: int = 250
    brand_domains: bool = True
    irs990: bool = True  # IRS Form 990 Schedule R for US non-profits
    group: bool = True   # climb to the top of the entity's group (same business only)
    max_group_depth: int = 3
    max_group_domain_lookups: int = 100  # domain guesses for group members
    fcc: bool = True     # FCC ULS ownership disclosures (weekly bulk file)
    brokercheck: bool = True  # FINRA BrokerCheck owners of broker-dealers
    ferc1_db: Path | None = None  # PUDL ferc1_xbrl.sqlite (FERC Form 1)
    nic_dir: Path | None = None  # directory with Federal Reserve NIC bulk CSV files
    # related domains supplied by the user (domainfinder JSON files, plain lists, inline lists)
    domainfinder_files: list = field(default_factory=list)
    related_lists: list = field(default_factory=list)
    ownership_history: str | None = None   # JSON file: who held domains in earlier scans (see history.py)
    related_inline: list = field(default_factory=list)
    domainfinder_min_score: int = 70  # only domainfinder 'owned' domains scoring at least this
    max_related_lookups: int = 300   # RDAP registrant lookups for plain-list domains
    max_related_orgs: int = 40       # GLEIF checks for organisations named on related domains
    # related domains whose Microsoft Entra tenant becomes a reference point for domain
    # verification (one cached lookup each); a low cap makes results depend on list order
    max_tenant_references: int = 150
    max_brand_lookups: int = 100
    reverse_sec_search: bool = True
    max_children_per_source: int = 2000
    workers: int = 12
    # a shared cache for lookups at public sources (sourcecache); company websites never go there
    source_proxy: str | None = None  # e.g. http://127.0.0.1:3128
    source_ca: str | None = None     # its CA certificate
    web_proxy: str | None = None     # its web port, for company websites, e.g. http://127.0.0.1:3129
    fresh_after: float | None = None  # --fresh: the source cache refetches anything it stored before this

    @classmethod
    def from_env(cls, **overrides) -> "Config":
        cfg = cls(
            contact=os.environ.get("STRUCTUREFINDER_CONTACT") or None,
            companies_house_key=os.environ.get("COMPANIES_HOUSE_API_KEY") or None,
            permid_key=os.environ.get("STRUCTUREFINDER_PERMID_KEY") or None,
            sam_key=os.environ.get("STRUCTUREFINDER_SAM_KEY") or None,
            cvr_user=os.environ.get("STRUCTUREFINDER_CVR_USER") or None,
            cvr_password=os.environ.get("STRUCTUREFINDER_CVR_PASSWORD") or None,
            ferc1_db=Path(os.environ["STRUCTUREFINDER_FERC1_DB"]) if os.environ.get("STRUCTUREFINDER_FERC1_DB") else None,
            no_shareholders=(Path(os.environ["STRUCTUREFINDER_NO_SHAREHOLDERS"])
                             if os.environ.get("STRUCTUREFINDER_NO_SHAREHOLDERS") else None),
            nic_dir=Path(os.environ["STRUCTUREFINDER_NIC_DIR"]) if os.environ.get("STRUCTUREFINDER_NIC_DIR") else None,
            cache_dir=default_cache_dir(),
            source_proxy=os.environ.get("STRUCTUREFINDER_SOURCE_PROXY") or None,
            source_ca=os.environ.get("STRUCTUREFINDER_SOURCE_CA") or None,
            web_proxy=os.environ.get("STRUCTUREFINDER_WEB_PROXY") or None,
        )
        for key, value in overrides.items():
            if value is not None:
                setattr(cfg, key, value)
        if "cache_dir" not in overrides:
            cfg.cache_dir = cfg.default_cache()
        return cfg

    def default_cache(self) -> Path | None:
        """The HTTP cache directory to use when none was chosen: none when the shared cache
        (sourcecache) handles both public sources and websites, since it keeps everything
        structurefinder would; STRUCTUREFINDER_CACHE=1 keeps the own cache anyway."""
        if self.source_proxy and self.web_proxy and os.environ.get("STRUCTUREFINDER_CACHE") != "1":
            return None
        return default_cache_dir()

    @property
    def api_user_agent(self) -> str:
        """User-Agent for data APIs (identifies the tool and, if set, a contact)."""
        if self.contact and _ADDRESS.search(self.contact):  # shell text sent by mistake is no contact
            return f"structurefinder/{__version__} ({self.contact})"
        return f"structurefinder/{__version__}"

    @property
    def web_user_agent(self) -> str:
        """User-Agent for fetching ordinary company websites."""
        return f"Mozilla/5.0 (compatible; structurefinder/{__version__})"
