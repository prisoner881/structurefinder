"""Microsoft Entra ID tenant lookup for a domain.

A domain can be verified in only one Entra tenant, so two domains that resolve
to the same tenant ID are administered by the same organisation.  This is used
only to corroborate that a domain belongs to a corporate group - never to
establish a legal parent/subsidiary relationship.
"""

from __future__ import annotations

import re

from ..context import Context

URL = "https://login.microsoftonline.com/{domain}/.well-known/openid-configuration"
_TENANT = re.compile(r"/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/", re.I)


class Entra:
    family = "entra"

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self._cache: dict[str, str | None] = {}

    def tenant_id(self, domain: str) -> str | None:
        if domain in self._cache:
            return self._cache[domain]
        tenant = None
        resp = self.ctx.http.get(URL.format(domain=domain), retries=1, timeout=15)
        if resp.ok:
            try:
                issuer = resp.json().get("issuer", "")
            except ValueError:
                issuer = ""
            m = _TENANT.search(issuer + "/")
            tenant = m.group(1).lower() if m else None
            self.ctx.mark(self.family, "ok")
        elif resp.status in (400, 404):
            self.ctx.mark(self.family, "ok")  # domain not in any tenant
        else:
            self.ctx.error(self.family, resp.describe())
        self._cache[domain] = tenant
        return tenant
