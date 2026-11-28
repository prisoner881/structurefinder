import io
import zipfile

from structurefinder.collect import Collector
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import SUBSIDIARY, Entity, OrgRef
from structurefinder.sources import irs990
from structurefinder.sources.irs990 import Irs990, ScheduleR, find_zip_member, parse_schedule_r

XML = b"""<?xml version="1.0" encoding="utf-8"?>
<Return xmlns="http://www.irs.gov/efile" returnVersion="2023v4.0">
 <ReturnData>
  <IRS990ScheduleR>
   <IdDisregardedEntitiesGrp>
    <DisregardedEntityName><BusinessNameLine1Txt>RMU Holdings LLC</BusinessNameLine1Txt></DisregardedEntityName>
    <EIN>111111111</EIN>
    <LegalDomicileStateCd>PA</LegalDomicileStateCd>
    <DirectControllingEntityName><BusinessNameLine1Txt>Example University</BusinessNameLine1Txt></DirectControllingEntityName>
   </IdDisregardedEntitiesGrp>
   <IdRelatedTaxExemptOrgGrp>
    <DisregardedEntityName><BusinessNameLine1Txt>Example University Foundation</BusinessNameLine1Txt></DisregardedEntityName>
    <EIN>222222222</EIN>
    <LegalDomicileStateCd>PA</LegalDomicileStateCd>
    <ControlledOrganizationInd>X</ControlledOrganizationInd>
   </IdRelatedTaxExemptOrgGrp>
   <IdRelatedTaxExemptOrgGrp>
    <DisregardedEntityName><BusinessNameLine1Txt>Unrelated Hospital Alliance</BusinessNameLine1Txt></DisregardedEntityName>
    <EIN>333333333</EIN>
   </IdRelatedTaxExemptOrgGrp>
   <IdRelatedOrgTxblPartnershipGrp>
    <RelatedOrganizationName><BusinessNameLine1Txt>Campus Housing LP</BusinessNameLine1Txt></RelatedOrganizationName>
    <EIN>444444444</EIN>
    <OwnershipPct>0.75</OwnershipPct>
   </IdRelatedOrgTxblPartnershipGrp>
   <IdRelatedOrgTxblPartnershipGrp>
    <RelatedOrganizationName><BusinessNameLine1Txt>Minority Venture LP</BusinessNameLine1Txt></RelatedOrganizationName>
    <OwnershipPct>0.2</OwnershipPct>
   </IdRelatedOrgTxblPartnershipGrp>
   <IdRelatedOrgTxblCorpTrGrp>
    <RelatedOrganizationName><BusinessNameLine1Txt>Bookstore Services Inc</BusinessNameLine1Txt></RelatedOrganizationName>
    <EIN>555555555</EIN>
    <ControlledOrganizationInd>X</ControlledOrganizationInd>
    <DirectControllingEntityName><BusinessNameLine1Txt>RMU Holdings LLC</BusinessNameLine1Txt></DirectControllingEntityName>
   </IdRelatedOrgTxblCorpTrGrp>
  </IRS990ScheduleR>
 </ReturnData>
</Return>"""


def test_parse_schedule_r():
    rel = {r.name: r for r in parse_schedule_r(XML)}
    assert rel["RMU Holdings LLC"].controlled and rel["RMU Holdings LLC"].part == "disregarded"
    assert rel["RMU Holdings LLC"].domicile == "US-PA"
    assert rel["Example University Foundation"].controlled
    assert not rel["Unrelated Hospital Alliance"].controlled
    assert rel["Campus Housing LP"].controlled and rel["Campus Housing LP"].percent == 75
    assert not rel["Minority Venture LP"].controlled
    assert rel["Bookstore Services Inc"].controlled
    assert rel["Bookstore Services Inc"].direct_controller == "RMU Holdings LLC"


def test_no_schedule_r():
    assert parse_schedule_r(b'<Return xmlns="http://www.irs.gov/efile"><ReturnData/></Return>') == []


class RangeHttp:
    """Serves byte ranges of an in-memory file, like an HTTP server with Range support."""
    def __init__(self, data: bytes):
        self.data = data
        self.calls = 0

    def get_range(self, url, start, end):
        self.calls += 1
        if start is None:
            return self.data[-end:]
        return self.data[start:end + 1]


def test_zip_member_range_read():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("2024_TEOS_XML_01A/000_public.xml", b"<x/>" * 1000)
        z.writestr("2024_TEOS_XML_01A/123_public.xml", XML)
        z.writestr("2024_TEOS_XML_01A/999_public.xml", b"stored", compress_type=zipfile.ZIP_STORED)
    http = RangeHttp(buf.getvalue())
    assert find_zip_member(http, "u", "123_public.xml") == XML
    assert find_zip_member(http, "u", "999_public.xml") == b"stored"
    assert find_zip_member(http, "u", "missing_public.xml") is None


class FakeIrs:
    def __init__(self):
        self.asked = None

    def find_ein(self, names_, jurisdiction):
        self.asked = names_
        return ("999999999", "EXAMPLE UNIVERSITY")

    def schedule_r(self, ein):
        return ScheduleR(filer_ein=ein, filer_name="EXAMPLE UNIVERSITY", tax_period="202306",
                         object_id="123", url="u", related=parse_schedule_r(XML))


class FakeSvc:
    def __init__(self, ctx):
        self.ctx = ctx
        self.irs990 = FakeIrs()


def test_collector_irs990_controlled_only():
    ctx = Context(Config(cache_dir=None))
    entity = Entity(org=OrgRef(name="Example University", jurisdiction="US-PA"), domains=[], anchors=[], sources=[])
    col = Collector(FakeSvc(ctx), entity, None)
    col.irs990_relations()
    got = {c.org.name: c for c in col.claims}
    assert set(got) == {"RMU Holdings LLC", "Example University Foundation", "Campus Housing LP",
                        "Bookstore Services Inc"}
    assert all(c.relation == SUBSIDIARY and c.evidence.tier == "A" for c in col.claims)
    assert got["Bookstore Services Inc"].level == "indirect"
    assert got["RMU Holdings LLC"].level == "direct"
    assert got["Example University Foundation"].org.ein == "222222222"
    assert entity.org.ein == "999999999"


def test_collector_irs990_disabled_or_foreign():
    for cfg, jur in ((Config(cache_dir=None, irs990=False), "US-PA"), (Config(cache_dir=None), "GB")):
        ctx = Context(cfg)
        entity = Entity(org=OrgRef(name="Example University", jurisdiction=jur), domains=[], anchors=[], sources=[])
        col = Collector(FakeSvc(ctx), entity, None)
        col.irs990_relations()
        assert col.claims == []


class FakeHttp:
    def __init__(self, payload):
        self.payload = payload

    def get(self, url, params=None, **kw):
        class R:
            ok = True
            status = 200

            def json(s):
                return self.payload
        return R()


def test_find_ein_requires_unique_exact_match():
    ctx = Context(Config(cache_dir=None))
    ctx.http = FakeHttp({"organizations": [
        {"ein": 251120678, "name": "Robert Morris University", "state": "PA"},
        {"ein": 123, "name": "Robert Morris University Alumni Association", "state": "PA"}]})
    assert Irs990(ctx).find_ein(["Robert Morris University"], "US-PA") == ("251120678", "Robert Morris University")
    ctx.http = FakeHttp({"organizations": [
        {"ein": 1, "name": "Example Foundation", "state": "PA"},
        {"ein": 2, "name": "Example Foundation", "state": "OH"}]})
    assert Irs990(ctx).find_ein(["Example Foundation"], None) is None
    # ProPublica's state is the mailing address, not the domicile: it never breaks a tie
    assert Irs990(ctx).find_ein(["Example Foundation"], "US-OH") is None


def test_find_ein_no_results_is_not_an_error():
    ctx = Context(Config(cache_dir=None))

    class NotFound:
        def get(self, url, params=None, **kw):
            class R:
                status = 404
                ok = False
            return R()
    ctx.http = NotFound()
    assert Irs990(ctx).find_ein(["King & Spalding LLP"], "US-GA") is None
    assert ctx.source_status["irs990"] == "ok"


def test_schedule_r_needs_cache():
    ctx = Context(Config(cache_dir=None))
    assert Irs990(ctx).schedule_r("1") is None
    assert "skipped" in ctx.source_status["irs990"]
    assert irs990.NS == "{http://www.irs.gov/efile}"
