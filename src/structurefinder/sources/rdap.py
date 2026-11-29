"""RDAP (the structured successor to WHOIS): who a domain is registered to.

The registry for a TLD is found through IANA's bootstrap file
(https://data.iana.org/rdap/dns.json).  For "thin" registries such as .com
the registry record only links to the registrar's RDAP server, which holds
the registrant contact, so that link is followed.

Since GDPR most registrant details are redacted, but corporate registrants'
*organisation* names are often still published (e.g. facebook.com ->
"Meta Platforms, Inc.").  Privacy/proxy services are recognised and ignored.
Used only to verify that a domain belongs to an organisation - never to
establish a parent/subsidiary relationship.
"""

from __future__ import annotations

import re
import threading

from .. import names
from ..contacts import DomainContacts, contacts_from_rdap, merge
from ..context import Context

BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
ACCEPT = {"Accept": "application/rdap+json, application/json"}

_PRIVACY = re.compile(
    r"privacy|proxy|redacted|whoisguard|withheld|not disclosed|data protected|identity protect|"
    r"perfect privacy|contact privacy|domain protection|private registration|registration private|"
    r"statutory masking|gdpr|on behalf of|domain admin\b|hostmaster|anonymi[sz]ed", re.I)


def _vcard_values(entity: dict, field: str) -> list[str]:
    card = entity.get("vcardArray")
    if not card or len(card) < 2:
        return []
    out = []
    for prop in card[1]:
        if len(prop) >= 4 and prop[0] == field and isinstance(prop[3], str) and prop[3].strip():
            out.append(prop[3].strip())
    return out


def registrant_from_record(record: dict) -> str | None:
    """Registrant organisation from an RDAP domain record (None if absent or private)."""
    stack = list(record.get("entities") or [])
    while stack:
        ent = stack.pop(0)
        stack.extend(ent.get("entities") or [])
        if "registrant" not in (ent.get("roles") or []):
            continue
        candidates = _vcard_values(ent, "org")
        # some registrars put the organisation in "fn"; accept that only if it
        # looks like a company (carries a legal form)
        candidates += [fn for fn in _vcard_values(ent, "fn") if names.has_legal_suffix(fn)]
        for c in candidates:
            if not _PRIVACY.search(c) and names.is_distinctive(names.core(c)):
                return c
    return None


class Rdap:
    family = "rdap"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._bootstrap: dict[str, str] | None = None
        self._lock = threading.Lock()
        self._cache: dict[str, list[dict]] = {}

    def _servers(self) -> dict[str, str]:
        with self._lock:
            if self._bootstrap is None:
                self._bootstrap = {}
                resp = self.ctx.http.get(BOOTSTRAP_URL, retries=1)
                if resp.ok:
                    try:
                        for service in resp.json().get("services", []):
                            tlds, urls = service[0], service[1]
                            base = next((u for u in urls if u.startswith("https://")), urls[0] if urls else None)
                            for tld in tlds:
                                if base:
                                    self._bootstrap[tld.lower()] = base if base.endswith("/") else base + "/"
                    except (ValueError, IndexError, AttributeError):
                        self.ctx.error(self.family, "invalid IANA bootstrap file")
                else:
                    self.ctx.error(self.family, f"IANA bootstrap: {resp.describe()}")
            return self._bootstrap

    def _get(self, url: str) -> dict | None:
        resp = self.ctx.http.get(url, headers=ACCEPT, retries=1, timeout=20)
        if not resp.ok:
            return None
        try:
            data = resp.json()
        except ValueError:
            return None
        return data if isinstance(data, dict) else None

    def _records(self, domain: str) -> list[dict]:
        """The registry's RDAP record for ``domain`` and, for thin registries (or
        when the registry publishes no contacts), the registrar's."""
        with self._lock:
            if domain in self._cache:
                return self._cache[domain]
        records: list[dict] = []
        tld = domain.rsplit(".", 1)[-1].lower()
        base = self._servers().get(tld)
        if base:
            record = self._get(f"{base}domain/{domain}")
            if record:
                self.ctx.mark(self.family, "ok")
                records.append(record)
                if registrant_from_record(record) is None or not contacts_from_rdap(record).contacts:
                    # thin registry: follow the link to the registrar's RDAP record
                    for link in record.get("links") or []:
                        href = link.get("href") or ""
                        if link.get("rel") == "related" and "/domain/" in href.lower() and href != f"{base}domain/{domain}":
                            reg = self._get(href)
                            if reg:
                                records.append(reg)
                            break
        with self._lock:
            self._cache[domain] = records
        return records

    def registrant(self, domain: str) -> str | None:
        """Registrant organisation of ``domain``, or None if unknown/private."""
        for record in self._records(domain):
            result = registrant_from_record(record)
            if result:
                return result
        return None

    def contacts(self, domain: str) -> DomainContacts | None:
        """Registrant/administrative contacts and registrar of ``domain``."""
        out = None
        for record in self._records(domain):
            out = merge(out, contacts_from_rdap(record))
        return out
