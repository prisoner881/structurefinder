import io
import sqlite3
import zipfile
from datetime import datetime

from structurefinder.collect import Collector
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import PARENT, SUBSIDIARY, Entity, Evidence, OrgRef
from structurefinder.sources.brokercheck import parse_owners
from structurefinder.sources.fcc import OwnershipIndex, read_records
from structurefinder.sources.ferc import Ferc1


def d_row(fid, entity, frn, pct, status="C"):
    r = ["D", fid, entity, "1", "", "", "", "", frn] + [""] * 30 + [pct] + [""] * 15 + ["602", status, "1", "9"]
    assert len(r) == 59
    return "|".join(r)


def o_row(frn, fid, name, date, status="C"):
    return "|".join(["O", frn, fid, "", "", "", "", name, date, date] + [""] * 18 + ["602", status, "1", "9"])


def fcc_zip():
    O = "\n".join([o_row("0000000001", "F1", "Example Wireless LLC", "05/01/2025"),
                   o_row("0000000001", "F0", "Example Wireless LLC", "05/01/2023"),   # superseded
                   o_row("0000000009", "F9", "Old Licensee Inc.", "05/01/2010")])     # too old
    D = "\n".join([d_row("F1", "Example Holdings, Inc.", "0000000002", "100.00"),
                   d_row("F1", "Minority Investor LLC", "0000000003", "20.00"),
                   d_row("F0", "Former Owner Inc.", "0000000004", "100.00"),
                   d_row("F9", "Example Holdings, Inc.", "0000000002", "100.00")])
    # a record broken across two lines must be re-joined
    F = "F|F1|Example Towers LLC|Tower\nsites|0000000005|100.00|602|C|1|9\nF|F1|Small Stake LP|x|0000000006|10.00|602|C|1|9"
    H = "H|F1|Example Fiber Inc.|Fiber|0000000007|0000000002|100.00|602|C|1|9"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for t, body in (("O", O), ("D", D), ("F", F), ("H", H)):
            z.writestr(f"_{t}.dat", body + "\n")
    return buf.getvalue()


def test_fcc_index():
    idx = OwnershipIndex(read_records(fcc_zip()), now=datetime(2026, 11, 1))
    assert set(idx.filings) == {"F1"}
    assert idx.frn_for(["Example Wireless LLC"]) == "0000000001"
    assert idx.frn_for(["Example Holdings, Inc."]) == "0000000002"
    assert {(o.holder, o.percent) for o in idx.owners("0000000001")} == {
        ("Example Holdings, Inc.", 100.0), ("Minority Investor LLC", 20.0)}
    assert {(h.held, h.percent) for h in idx.holdings("0000000001")} == {
        ("Example Towers LLC", 100.0), ("Small Stake LP", 10.0)}
    assert {(h.held, h.record) for h in idx.holdings("0000000002")} == {
        ("Example Wireless LLC", "D"), ("Example Fiber Inc.", "H")}


class FakeFcc:
    def __init__(self):
        self.idx = OwnershipIndex(read_records(fcc_zip()), now=datetime(2026, 11, 1))

    def index(self):
        return self.idx


class Svc:
    def __init__(self, ctx, **kw):
        self.ctx = ctx
        self.__dict__.update(kw)


def entity(name, jur=None, lei=None):
    return Entity(org=OrgRef(name=name, jurisdiction=jur, lei=lei), domains=[], anchors=[], sources=[])


def test_fcc_collector_tier_b():
    ctx = Context(Config(cache_dir=None))
    col = Collector(Svc(ctx, fcc=FakeFcc()), entity("Example Wireless LLC", "US-DE"), None)
    col.fcc_relations()
    got = {(c.relation, c.org.name) for c in col.claims}
    assert got == {(PARENT, "Example Holdings, Inc."), (SUBSIDIARY, "Example Towers LLC")}
    assert all(c.evidence.tier == "B" and c.evidence.source == "fcc" for c in col.claims)
    ctx2 = Context(Config(cache_dir=None, fcc=False))
    col2 = Collector(Svc(ctx2, fcc=FakeFcc()), entity("Example Wireless LLC"), None)
    col2.fcc_relations()
    assert col2.claims == []


def make_ferc(tmp_path):
    p = tmp_path / "ferc1.sqlite"
    con = sqlite3.connect(p)
    con.execute("CREATE TABLE identification_001_duration (entity_id, respondent_legal_name, legal_entity_identifier, "
                "report_year, filing_name, report_period, publication_time)")
    con.execute("CREATE TABLE corporations_controlled_by_respondent_103_duration (filing_name, "
                "corporations_controlled_by_respondent_axis, name_of_company_controlled_by_respondent, "
                "company_controlled_by_respondent_kind_of_business_description)")
    con.execute("CREATE TABLE corporations_controlled_by_respondent_103_instant (filing_name, "
                "corporations_controlled_by_respondent_axis, voting_stock_owned_by_respondent_percentage)")
    con.execute("CREATE TABLE control_over_respondent_102_duration (filing_name, control_over_respondent_text_block)")
    year = datetime.now().year - 1
    con.executemany("INSERT INTO identification_001_duration VALUES (?,?,?,?,?,?,?)", [
        ("C1", "Example Power Company", "", year, "f1", "Q4", "x"),
        ("C1", "Example Power Company", "", year - 1, "f0", "Q4", "x"),
        ("C2", "Example Gas & Electric Company", "5493001234567890ABCD", year, "f2", "Q4", "x"),
        ("C3", "Shared Transmission LLC", "", year, "f3", "Q4", "x"),
        ("C4", "Other Utility Company", "", year, "f4", "Q4", "x")])
    con.executemany("INSERT INTO corporations_controlled_by_respondent_103_duration VALUES (?,?,?,?)", [
        ("f1", "0-1", "Example Fuels Inc.", "Fuel"), ("f1", "0-2", "Example Realty LLC\n(A subsidiary)", "Land"),
        ("f1", "0-3", "Half Venture LLC", "x"), ("f1", "0-4", "No Pct Corp.", "x"), ("f1", "total", None, None)])
    con.executemany("INSERT INTO corporations_controlled_by_respondent_103_instant VALUES (?,?,?)", [
        ("f1", "0-1", 1.0), ("f1", "0-2", 1.0), ("f1", "0-3", 0.5)])
    con.executemany("INSERT INTO control_over_respondent_102_duration VALUES (?,?)", [
        ("f1", "<p>Respondent is a wholly-owned subsidiary of Example Energy Holdings, Inc.</p>"),
        ("f2", "<div>Respondent is a wholly owned subsidiary of Example Power Company.</div>"),
        ("f3", "<p>Shared Transmission LLC is owned 50% by Example Power Company and 50% by Other Utility Company.</p>"),
        ("f4", "<p>Respondent is a wholly-owned subsidiary of Example Power Company Holdco, LLC.</p>")])
    con.commit()
    con.close()
    return p


def test_ferc_collector(tmp_path):
    ctx = Context(Config(cache_dir=None, ferc1_db=make_ferc(tmp_path)))
    col = Collector(Svc(ctx, ferc=Ferc1(ctx)), entity("Example Power Company", "US-OH"), None)
    # a parent found by another source is corroborated by the respondent's control statement
    col.claims.append(__import__("structurefinder.models", fromlist=["Claim"]).Claim(
        PARENT, "direct", OrgRef(name="Example Energy Holdings, Inc."),
        Evidence(source="wikidata", method="x", tier="B", statement="x")))
    col.ferc_relations()
    subs = {c.org.name: c for c in col.claims if c.relation == SUBSIDIARY}
    assert set(subs) == {"Example Fuels Inc.", "Example Realty LLC", "No Pct Corp.", "Example Gas & Electric Company"}
    assert subs["Example Fuels Inc."].evidence.tier == "A" and subs["No Pct Corp."].evidence.tier == "B"
    assert subs["Example Gas & Electric Company"].evidence.tier == "B"
    assert subs["Example Gas & Electric Company"].org.lei == "5493001234567890ABCD"
    parents = [c for c in col.claims if c.relation == PARENT and c.evidence.source == "ferc"]
    assert [p.org.name for p in parents] == ["Example Energy Holdings, Inc."]


def test_brokercheck_owner_parsing():
    owners = parse_owners({"directOwners": [
        {"legalName": "EXAMPLE HOLDINGS, INC.", "position": "100% OWNER"},
        {"legalName": "SMITH, JOHN ALAN", "position": "CHIEF EXECUTIVE OFFICER"},
        {"legalName": "DOE, JANE", "position": "SHAREHOLDER"},
        {"legalName": "EXAMPLE GLOBAL GROUP LLC", "position": "DIRECTOR"}],
        "indirectOwners": [{"legalName": "EXAMPLE PARENT CORP", "position": "SHAREHOLDER"}]})
    assert [(o.name, o.direct) for o in owners] == [("EXAMPLE HOLDINGS, INC.", True), ("EXAMPLE PARENT CORP", False)]


class FakeBc:
    def find(self, names_):
        from structurefinder.sources.brokercheck import Firm
        return Firm("123", "EXAMPLE SECURITIES LLC", [], True)

    def report(self, crd):
        from structurefinder.sources.brokercheck import FirmOwner
        return [FirmOwner("EXAMPLE HOLDINGS, INC.", "MEMBER", True, None)], "US-DE"


def test_brokercheck_collector():
    ctx = Context(Config(cache_dir=None))
    col = Collector(Svc(ctx, brokercheck=FakeBc()), entity("Example Securities LLC", "US-DE"), None)
    col.brokercheck_parents()
    assert [(c.relation, c.org.name, c.evidence.tier) for c in col.claims] == [(PARENT, "EXAMPLE HOLDINGS, INC.", "B")]
    for cfg, jur in ((Config(cache_dir=None, brokercheck=False), "US-DE"), (Config(cache_dir=None), "US-NY")):
        col = Collector(Svc(Context(cfg), brokercheck=FakeBc()), entity("Example Securities LLC", jur), None)
        col.brokercheck_parents()
        assert col.claims == []


def test_ferc_sentences_keep_abbreviations():
    from structurefinder.sources.ferc import sentences
    text = ("On January 1, 1998 Consolidated Edison, Inc. (CEI) was established as the holding company for "
            "Consolidated Edison Company of New York, Inc. (CECONY). CECONY is a wholly-owned subsidiary of CEI.")
    got = sentences(text)
    assert len(got) == 2 and got[0].endswith("(CECONY).")
    assert Ferc1.mentions_control(text, "Consolidated Edison, Inc.",
                                  "Consolidated Edison Company of New York, Inc.") == got[0]


class OwnFilingSec:
    """The entity co-files a combined 10-K with its subsidiary (same accession number)."""
    enabled = True
    own = ["0001047862-25-000011"]
    def submissions(self, cik):
        return {"filings": {"recent": {"accessionNumber": self.own}}}

    def filers_listing(self, name, max_filers=5):
        return ["23632"]

    def subsidiary_list(self, cik):
        from structurefinder.sources.sec import SubsidiaryList
        from structurefinder.sources.exhibit21 import Ex21Entry
        return SubsidiaryList(cik="23632", filer_name="CONSOLIDATED EDISON CO OF NEW YORK INC", form="10-K",
                              accession="0001047862-25-000011", filing_date="2025-02-20", report_date=None,
                              exhibit_type="EX-21.1", url="u",
                              entries=[Ex21Entry("Consolidated Edison, Inc.", "US-NY", "New York")])

    def orgref(self, cik):
        return None


def test_sec_reverse_skips_combined_filing():
    ctx = Context(Config(cache_dir=None, contact="a@example.com"))
    ent = Entity(org=OrgRef(name="Consolidated Edison, Inc.", cik="0001047862", jurisdiction="US-NY"),
                 domains=[], anchors=[], sources=[])
    col = Collector(Svc(ctx, sec=OwnFilingSec()), ent, None)
    col.sec_reverse_parents()
    assert col.claims == []
    # the same exhibit filed by another registrant alone would be read
    other = OwnFilingSec()
    other.own = []
    col = Collector(Svc(ctx, sec=other), ent, None)
    col.sec_reverse_parents()
    assert [c.org.name for c in col.claims] == ["CONSOLIDATED EDISON CO OF NEW YORK INC"]
