import zipfile

from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.sources.fdic import Fdic, domain_url, expand, fdic_names_match
from structurefinder.sources.nic import Nic, is_current

ATTRIBUTES = """#ID_RSSD,NM_LGL,NM_SHORT,ID_LEI,URL,STATE_ABBR_NM,CNTRY_NM
1074156,TRUIST FINANCIAL CORPORATION,TRUIST FINL CORP,549300DRQQI75D2JP341,www.truist.com,NC,UNITED STATES
852320,TRUIST BANK,TRUIST BK,,www.truist.com,NC,UNITED STATES
111,TRUIST SECURITIES INC,,,www.truistsecurities.com,TN,UNITED STATES
222,TRUIST INSURANCE HOLDINGS LLC,,,,DE,UNITED STATES
333,SOLD-OFF SUBSIDIARY INC,,,,DE,UNITED STATES
444,MINORITY STAKE LLC,,,,DE,UNITED STATES
"""
RELATIONSHIPS = """#ID_RSSD_PARENT,ID_RSSD_OFFSPRING,CTRL_IND,PCT_EQUITY,D_DT_START,D_DT_END
1074156,852320,1,100,19970101,99991231
852320,111,1,100,20000101,99991231
1074156,333,1,100,20000101,20240531
1074156,444,0,20,20100101,99991231
852320,222,1,100,20000101,12/31/9999 12:00:00 AM
"""


def make_nic(tmp_path, zipped=False):
    if zipped:
        with zipfile.ZipFile(tmp_path / "CSV_ATTRIBUTES_ACTIVE.ZIP", "w") as z:
            z.writestr("CSV_ATTRIBUTES_ACTIVE.CSV", ATTRIBUTES)
        with zipfile.ZipFile(tmp_path / "CSV_RELATIONSHIPS.ZIP", "w") as z:
            z.writestr("CSV_RELATIONSHIPS.CSV", RELATIONSHIPS)
    else:
        (tmp_path / "CSV_ATTRIBUTES_ACTIVE.CSV").write_text(ATTRIBUTES)
        (tmp_path / "CSV_RELATIONSHIPS.CSV").write_text(RELATIONSHIPS)
    return Nic(Context(Config(cache_dir=None, nic_dir=tmp_path)))


def test_nic_import_csv_and_zip(tmp_path):
    for zipped in (False, True):
        d = tmp_path / ("zip" if zipped else "csv")
        d.mkdir()
        nic = make_nic(d, zipped)
        rssd = nic.rssd_for(lei="549300drqqi75d2jp341")
        assert rssd == "1074156"
        got = {o.name: depth for o, depth in nic.controlled(rssd, 100)}
        # ended (333) and non-control (444) relationships are excluded
        assert got == {"TRUIST BANK": 1, "TRUIST SECURITIES INC": 2, "TRUIST INSURANCE HOLDINGS LLC": 2}
        assert [p.name for p in nic.controllers("852320")] == ["TRUIST FINANCIAL CORPORATION"]
        assert nic.org("111").jurisdiction == "US-TN" and nic.org("111").url == "www.truistsecurities.com"


def test_nic_disabled_or_missing_files(tmp_path):
    ctx = Context(Config(cache_dir=None))
    nic = Nic(ctx)
    assert not nic.enabled and nic.rssd_for(lei="X") is None
    assert ctx.source_status["fed_nic"].startswith("skipped")
    ctx2 = Context(Config(cache_dir=None, nic_dir=tmp_path))
    assert Nic(ctx2).rssd_for(lei="X") is None
    assert ctx2.source_status["fed_nic"].startswith("error")


def test_is_current():
    assert is_current("99991231") and is_current("12/31/9999 12:00:00 AM") and is_current("")
    assert not is_current("20240531")


def test_fdic_name_helpers():
    assert expand("BERKSHIRE BCORP INC") == "BERKSHIRE BANCORP INC"
    assert fdic_names_match("TRUIST FINANCIAL CORP", "Truist Financial Corporation")
    assert fdic_names_match("JPMORGAN CHASE&CO", "JPMorgan Chase & Co.")
    assert not fdic_names_match("BERKSHIRE BCORP INC", "Berkshire Hathaway Inc.")
    assert not fdic_names_match("TRUIST FINANCIAL CORP", "Truist Financial")  # legal form required
    assert domain_url("www.Truist.com") == "https://www.Truist.com"
    assert domain_url("") is None


def test_fdic_predecessors_parsing():
    fdic = Fdic(Context(Config(cache_dir=None)))
    rows = [
        {"CERT": 867, "OUT_CERT": 867, "OUT_INSTNAME": "SunTrust Bank", "ACQ_INSTNAME": "Branch Banking and Trust Company",
         "CHANGECODE_DESC": "Merger -Without Assistance", "EFFDATE": "2019-12-07T00:00:00"},
        {"CERT": 9846, "OUT_CERT": 867, "OUT_INSTNAME": "SunTrust Bank",  # acquirer's side of the same event
         "CHANGECODE_DESC": "Participated in Absorbtion/Consolidation/Merger", "EFFDATE": "2019-12-07T00:00:00"},
        {"CERT": 5, "OUT_CERT": 5, "OUT_INSTNAME": "Branch Office", "CHANGECODE_DESC": "Branch Purchase",
         "EFFDATE": "2018-01-01T00:00:00"},
    ]
    fdic._get = lambda endpoint, params: rows
    preds = fdic.predecessors("9846")
    assert [(p.name, p.date) for p in preds] == [("SunTrust Bank", "2019-12-07")]


def test_fdic_holding_company_requires_unique_exact_match():
    fdic = Fdic(Context(Config(cache_dir=None)))
    fdic._institutions = lambda filters, limit=1000, fields=None: [
        {"NAMEHCR": "TRUIST FINANCIAL CORP", "RSSDHCR": "1074156"},
        {"NAMEHCR": "TRUIST FINANCIAL CORP", "RSSDHCR": "1074156"},
        {"NAMEHCR": "TRUISTY HOLDINGS INC", "RSSDHCR": "999"}]
    assert fdic.holding_company_rssd(["Truist Financial Corporation"]) == ("1074156", "TRUIST FINANCIAL CORP")
    fdic._institutions = lambda filters, limit=1000, fields=None: [
        {"NAMEHCR": "ACME FINANCIAL CORP", "RSSDHCR": "1"}, {"NAMEHCR": "ACME FINANCIAL CORP", "RSSDHCR": "2"}]
    assert fdic.holding_company_rssd(["Acme Financial Corporation"]) is None  # ambiguous
