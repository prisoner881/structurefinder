import json
import zipfile

from structurefinder.collect import Collector
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.models import PARENT, SUBSIDIARY, Entity, OrgRef
from structurefinder.sources.cvr import Cvr, parse_company
from structurefinder.sources.norway import Norway, scan_shareholders

SHAREHOLDERS = """Orgnr;Selskap;Aksjeklasse;Navn aksjonær;Fødselsår/orgnr;Postnr/sted;Landkode;Antall aksjer;Antall aksjer selskap
111111111;EKSEMPEL HOLDING AS;Ordinære aksjer;EKSEMPEL GROUP AB;;;SWE;600;1000
111111111;EKSEMPEL HOLDING AS;Ordinære aksjer;OLA NORDMANN;1970;0150 OSLO;NOR;400;1000
222222222;EKSEMPEL DRIFT AS;A-aksjer;EKSEMPEL HOLDING AS;111111111;0150 OSLO;NOR;300;500
222222222;EKSEMPEL DRIFT AS;B-aksjer;EKSEMPEL HOLDING AS;111111111;0150 OSLO;NOR;300;500
222222222;EKSEMPEL DRIFT AS;A-aksjer;ANNEN EIER AS;333333333;0150 OSLO;NOR;200;500
444444444;MINORITET AS;Ordinære aksjer;EKSEMPEL HOLDING AS;111111111;0150 OSLO;NOR;30;100
555555555;UVEDKOMMENDE AS;Ordinære aksjer;NOEN ANDRE AS;666666666;0150 OSLO;NOR;100;100
"""


def test_scan_shareholders_sums_classes(tmp_path):
    p = tmp_path / "aksjonaerer.csv"
    p.write_text(SHAREHOLDERS, encoding="utf-8")
    owners, holdings = scan_shareholders(p, "111111111")
    assert {(o.holder, round(o.percent)) for o in owners} == {("EKSEMPEL GROUP AB", 60), ("OLA NORDMANN", 40)}
    # 600 of 1000 shares across the A and B classes
    assert {(h.company, round(h.percent)) for h in holdings} == {("EKSEMPEL DRIFT AS", 60), ("MINORITET AS", 30)}
    z = tmp_path / "aksjonaerer.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("aksjonaerer.csv", SHAREHOLDERS)
    assert len(scan_shareholders(z, "111111111")[1]) == 2


class BrregHttp:
    def get(self, url, params=None, headers=None, **kw):
        class R:
            status = 200
            ok = True

            def json(self):
                if params:  # name search
                    return {"_embedded": {"enheter": [
                        {"organisasjonsnummer": "111111111", "navn": "EKSEMPEL HOLDING AS"},
                        {"organisasjonsnummer": "999999999", "navn": "EKSEMPEL HOLDING II AS"}]}}
                return {"organisasjonsnummer": url.rsplit("/", 1)[1], "navn": "EKSEMPEL DRIFT AS",
                        "hjemmeside": "www.eksempeldrift.no",
                        "historiskeNavn": [{"navn": "GAMMEL DRIFT AS"}]}
        return R()


class Svc:
    def __init__(self, ctx):
        self.ctx = ctx
        self.norway = Norway(ctx)
        self.cvr = Cvr(ctx)


def entity(name, jur):
    return Entity(org=OrgRef(name=name, jurisdiction=jur), domains=[], anchors=[], sources=[])


def test_norway_collector(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text(SHAREHOLDERS, encoding="utf-8")
    ctx = Context(Config(cache_dir=None, no_shareholders=p))
    ctx.http = BrregHttp()
    ent = entity("Eksempel Holding AS", "NO")
    col = Collector(Svc(ctx), ent, None)
    col.norway_relations()
    assert ent.org.no_orgnr == "111111111"
    got = {(c.relation, c.org.name, c.evidence.tier) for c in col.claims}
    assert got == {(PARENT, "EKSEMPEL GROUP AB", "A"), (SUBSIDIARY, "EKSEMPEL DRIFT AS", "A")}
    sub = next(c for c in col.claims if c.relation == SUBSIDIARY)
    assert sub.org.no_orgnr == "222222222" and sub.org.websites == ["https://www.eksempeldrift.no"]
    assert "GAMMEL DRIFT AS" in sub.org.other_names
    parent = next(c for c in col.claims if c.relation == PARENT)
    assert parent.org.jurisdiction == "SE" and parent.org.no_orgnr is None


def test_norway_skipped_outside_norway(tmp_path):
    ctx = Context(Config(cache_dir=None))
    ctx.http = BrregHttp()
    col = Collector(Svc(ctx), entity("Eksempel Holding AS", "SE"), None)
    col.norway_relations()
    assert col.claims == []


def cvr_doc(cvr, name, owners, site=None):
    rels = []
    for oname, ocvr, kind, pct, ended in owners:
        rels.append({"deltager": {"enhedstype": kind, "forretningsnoegle": ocvr,
                                  "navne": [{"navn": oname, "periode": {"gyldigTil": None}}]},
                     "organisationer": [{"hovedtype": "REGISTER",
                                         "organisationsNavn": [{"navn": "EJERREGISTER"}],
                                         "medlemsData": [{"attributter": [{"type": "EJERANDEL_PROCENT", "vaerdier": [
                                             {"vaerdi": pct, "periode": {"gyldigTil": "2020-01-01" if ended else None}}]}]}]}]})
    v = {"cvrNummer": cvr, "virksomhedMetadata": {"nyesteNavn": {"navn": name}}, "deltagerRelation": rels}
    if site:
        v["hjemmeside"] = [{"kontaktoplysning": site, "periode": {"gyldigTil": None}}]
    return {"_source": {"Vrvirksomhed": v}}


def test_parse_cvr_owners():
    c = parse_company(cvr_doc(10000001, "Eksempel A/S", [("Eksempel Holding ApS", 20000002, "VIRKSOMHED", "1.0", False),
                                                       ("Jens Hansen", None, "PERSON", "0.1", False),
                                                       ("Old Owner A/S", 30000003, "VIRKSOMHED", "0.9", True)])["_source"])
    by = {o.name: o for o in c.owners}
    assert by["Eksempel Holding ApS"].share == 1.0 and by["Eksempel Holding ApS"].cvr == "20000002"
    assert by["Jens Hansen"].kind == "PERSON"
    assert "Old Owner A/S" not in by  # ended stake


class CvrHttp:
    def __init__(self):
        self.bodies = []

    def post(self, url, data, headers=None, **kw):
        q = json.loads(data)["query"]
        self.bodies.append((q, headers))
        if "match_phrase" in q:
            hits = [cvr_doc(10000001, "Eksempel A/S", [("Eksempel Holding ApS", 20000002, "VIRKSOMHED", "0.6667", False)])]
        else:
            hits = [cvr_doc(40000004, "Datter A/S", [("Eksempel A/S", 10000001, "VIRKSOMHED", "1.0", False)],
                            "www.datter.dk"),
                    cvr_doc(50000005, "Halv ApS", [("Eksempel A/S", 10000001, "VIRKSOMHED", "0.5", False)]),
                    cvr_doc(60000006, "Lille ApS", [("Eksempel A/S", 10000001, "VIRKSOMHED", "0.25", False)])]

        class R:
            status = 200
            ok = True

            def json(self):
                return {"hits": {"hits": hits}}
        return R()


def test_denmark_collector():
    ctx = Context(Config(cache_dir=None, cvr_user="u", cvr_password="p"))
    ctx.http = CvrHttp()
    ent = entity("Eksempel A/S", "DK")
    col = Collector(Svc(ctx), ent, None)
    col.denmark_relations()
    assert ent.org.dk_cvr == "10000001"
    got = {(c.relation, c.org.name, c.evidence.tier) for c in col.claims}
    assert got == {(PARENT, "Eksempel Holding ApS", "A"), (SUBSIDIARY, "Datter A/S", "A"),
                   (SUBSIDIARY, "Halv ApS", "B")}
    assert ctx.http.bodies[0][1]["Authorization"].startswith("Basic ")


def test_denmark_dormant_without_credentials():
    ctx = Context(Config(cache_dir=None))
    ctx.http = CvrHttp()
    col = Collector(Svc(ctx), entity("Eksempel A/S", "DK"), None)
    col.denmark_relations()
    assert col.claims == [] and ctx.http.bodies == []
    assert ctx.source_status["dk_cvr"].startswith("skipped")


def test_sec_zero_ein_ignored():
    from structurefinder.sources.sec import valid_ein
    assert valid_ein("000000000") is None and valid_ein("") is None and valid_ein("12345") is None
    assert valid_ein("251120678") == "251120678"
