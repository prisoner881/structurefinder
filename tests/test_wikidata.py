from types import SimpleNamespace

from conftest import wd_entity, wd_statement as S
from structurefinder.config import Config
from structurefinder.context import Context
from structurefinder.sources.wikidata import API, Wikidata

E = "http://www.wikidata.org/entity/"


def make(rows):
    wd = Wikidata(Context(Config(cache_dir=None)))
    wd.sparql = lambda query: rows
    return wd


def test_parent_owned_by_requires_sole_or_majority_owner():
    assert make([{"other": E + "Q1"}])._majority_owned("Q9", "parents") == [("Q1", "P127")]
    # two owners, no proportions: neither controls
    assert make([{"other": E + "Q1"}, {"other": E + "Q2"}])._majority_owned("Q9", "parents") == []
    # explicit majority proportion
    rows = [{"other": E + "Q1", "prop": "0.6"}, {"other": E + "Q2", "prop": "0.4"}]
    assert make(rows)._majority_owned("Q9", "parents") == [("Q1", "P127")]


def test_children_owned_by_entity():
    rows = [
        {"other": E + "Q10"},                                # sole owner -> child
        {"other": E + "Q11", "coOwner": E + "Q99"},          # co-owned, no proportion -> not a child
        {"other": E + "Q12", "prop": "0.75", "coOwner": E + "Q99"},  # majority -> child
        {"other": E + "Q13", "prop": "0.2"},                 # minority -> not a child
    ]
    got = sorted(q for q, _ in make(rows)._majority_owned("Q9", "children"))
    assert got == ["Q10", "Q12"]


def test_listed_companies_need_explicit_majority():
    rows = [{"other": E + "Q20", "listed": "true"},                    # bare P127 on a listed company
            {"other": E + "Q21", "listed": "true", "prop": "0.9"}]     # explicit majority
    got = sorted(q for q, _ in make(rows)._majority_owned("Q9", "children"))
    assert got == ["Q21"]
    assert make([{"other": E + "Q1", "listed": "true"}])._majority_owned("Q9", "parents") == []


class _Http:
    """Answers the Action API and the query service, and keeps what was asked."""
    def __init__(self, items=(), search=(), rows=(), body=None):
        self.items, self.search, self.rows, self.body, self.asked = {e["id"]: e for e in items}, search, rows, body, []

    def get(self, url, params=None, **kw):
        self.asked.append((url, dict(params)))
        assert kw["max_bytes"] >= 50_000_000   # 50 large companies in one answer; cut off, it is no JSON
        if self.body is not None:
            data = self.body
        elif params.get("action") == "wbsearchentities":
            data = {"search": [{"id": q} for q in self.search]}
        elif params.get("action") == "wbgetentities":
            ids = params["ids"].split("|")
            assert len(ids) <= 50
            data = {"entities": {q: self.items.get(q, {"id": q, "missing": True}) for q in ids}}
        else:
            data = {"results": {"bindings": [{k: {"value": v} for k, v in r.items()} for r in self.rows]}}
        return SimpleNamespace(status=200, ok=True, json=lambda: data, describe=lambda: "HTTP 200")


def over(http):
    wd = Wikidata(Context(Config(cache_dir=None)))
    wd.ctx.http = http
    return wd


def test_names_and_items_are_asked_at_the_action_api():
    http = _Http([wd_entity("Q1", "Acme", S("P31", "Q4830453"))], search=["Q1"])
    wd = over(http)
    assert wd.qids_by_name("Acme") == ["Q1"]
    assert wd.details(["Q1"])["Q1"].is_org
    assert {u for u, _ in http.asked} == {API}
    assert http.asked[0][1]["search"] == "Acme" and http.asked[1][1]["languages"] == "en|mul"


def test_an_item_is_asked_for_once_and_fifty_at_a_time():
    http = _Http([wd_entity(f"Q{i}", f"Co {i}", S("P31", "Q4830453"), aliases=[f"Co {i} Inc."]) for i in range(1, 121)])
    wd = over(http)
    assert len(wd.details([f"Q{i}" for i in range(1, 121)])) == 120 and len(http.asked) == 3
    # aliases, tickers, networks and operators come from the same answer
    assert wd.organisation_aliases("Q5") == ["Co 5 Inc."]
    assert wd.us_tickers("Q5") == [] and not wd.is_network("Q5") and wd.operators("Q5") == []
    assert len(http.asked) == 3


def test_details_read_ranks_qualifiers_and_unknown_values():
    wd = over(_Http([wd_entity(
        "Q1", "Acme", S("P1278", "OLD", rank="deprecated"), S("P1278", "lei-1"),
        S("P5531", "320193"), S("P2622", "123456"),
        S("P17", "Q30"), S("P17", "Q183", rank="preferred"),
        S("P856", "https://acme.example/"), S("P856", "https://former.example/", P582="2019"),
        S("P856", "https://wrong.example/", rank="deprecated"),
        S("P1448", "Acme Inc.", lang="en"), S("P1448", "Acme GmbH", lang="de"),
        S("P576", "", snaktype="novalue"), S("P159", "", snaktype="somevalue")),
        wd_entity("Q2", "Gone", S("P576", "", snaktype="somevalue"), S("P2669", "2020"))],
        rows=[{"item": E + "Q183", "v": "DE"}, {"item": E + "Q30", "v": "US"}]))
    d = wd.details(["Q1", "Q2", "Q404"])
    a = d["Q1"]
    assert (a.label, a.lei, a.cik, a.ch_number, a.country) == ("Acme", "LEI-1", "0000320193", "00123456", "DE")
    assert a.websites == ["https://acme.example/"] and a.official_names == ["Acme Inc."]
    assert a.is_org and not a.dissolved and not a.discontinued
    assert d["Q2"].dissolved and d["Q2"].discontinued and not d["Q2"].is_org
    assert d["Q404"].label == "" and not d["Q404"].is_org


def test_a_second_country_without_a_code_does_not_hide_the_first():
    wd = over(_Http([wd_entity("Q1", "Acme", S("P17", "Q30"), S("P17", "Q999"))], rows=[{"item": E + "Q30", "v": "US"}]))
    assert wd.details(["Q1"])["Q1"].country == "US"


def test_networks_and_operators():
    wd = over(_Http([wd_entity("Q1", "Net", S("P31", "Q7248095")), wd_entity("Q2", "Co", S("P31", "Q4830453")),
                     wd_entity("Q3", "Service", S("P137", "Q9"), S("P127", "Q9")),
                     wd_entity("Q4", "Shared", S("P127", "Q9"), S("P178", "Q8"))]))
    assert wd.networks(["Q1", "Q2"]) == {"Q1"}
    assert wd.operators("Q3") == ["Q9"] and wd.operators("Q4") == []


def test_a_merged_item_keeps_the_id_that_was_asked_for():
    item = {**wd_entity("Q7", "Acme", S("P31", "Q4830453")), "redirects": {"from": "Q1", "to": "Q7"}}
    for key in ("Q1", "Q7"):
        wd = over(_Http(body={"entities": {key: item}}))
        assert wd.details(["Q1"])["Q1"].label == "Acme"


def test_a_busy_server_is_asked_again_after_a_pause(monkeypatch):
    from structurefinder.sources import wikidata as w
    slept = []
    monkeypatch.setattr(w.time, "sleep", slept.append)
    http = _Http(body={"error": {"code": "cirrussearch-too-busy-error"}})
    wd = over(http)
    assert wd.qids_by_name("Acme") == [] and slept == [10, 30] and len(http.asked) == 3
    assert "too-busy" in str(wd.ctx.source_status)
    # each repeat has its own address, so a cache cannot answer it with the stored error
    assert len({p.get("requestid") for _, p in http.asked}) == 3
    answers = [{"error": {"code": "maxlag"}}, {"search": [{"id": "Q1"}]}]
    http = _Http()
    http.get = lambda *a, **k: SimpleNamespace(status=200, ok=True, json=lambda d=answers.pop(0): d)
    wd = over(http)
    assert wd.qids_by_name("Acme") == ["Q1"] and wd.ctx.source_status["wikidata"] == "ok"


def test_an_error_in_a_200_answer_is_a_failure():
    wd = over(_Http(body={"error": {"code": "no-such-entity", "info": "x"}}))
    assert wd.qids_by_name("Acme") == [] and wd.entities(["Q1"]) == {}
    assert "Q1" not in wd._entities   # asked again when it is needed again
    assert "no-such-entity" in str(wd.ctx.source_status)
