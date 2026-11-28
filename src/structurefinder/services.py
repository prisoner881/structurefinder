"""Container for the source adapters used in a run."""

from __future__ import annotations

from .context import Context
from .sources.brokercheck import BrokerCheck
from .sources.cms import Cms
from .sources.cvr import Cvr
from .sources.companies_house import CompaniesHouse
from .sources.entra import Entra
from .sources.fcc import Fcc
from .sources.fdic import Fdic
from .sources.ferc import Ferc1
from .sources.gleif import Gleif
from .sources.irs990 import Irs990
from .sources.nic import Nic
from .sources.norway import Norway
from .sources.permid import PermId
from .sources.rdap import Rdap
from .sources.sam import Sam
from .sources.sec import Sec
from .sources.wikidata import Wikidata


class Services:
    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.gleif = Gleif(ctx)
        self.sec = Sec(ctx)
        self.wikidata = Wikidata(ctx)
        self.companies_house = CompaniesHouse(ctx)
        self.entra = Entra(ctx)
        self.rdap = Rdap(ctx)
        self.fdic = Fdic(ctx)
        self.nic = Nic(ctx)
        self.permid = PermId(ctx)
        self.cms = Cms(ctx)
        self.irs990 = Irs990(ctx)
        self.sam = Sam(ctx)
        self.norway = Norway(ctx)
        self.cvr = Cvr(ctx)
        self.fcc = Fcc(ctx)
        self.ferc = Ferc1(ctx)
        self.brokercheck = BrokerCheck(ctx)
