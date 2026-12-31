import pytest


@pytest.fixture(autouse=True)
def _no_shared_cache_discovery(monkeypatch):
    """Tests never find the sourcecache that may be running on this machine."""
    monkeypatch.setenv("STRUCTUREFINDER_SOURCE_CACHE", "off")
    monkeypatch.delenv("STRUCTUREFINDER_FRESH", raising=False)


def wd_statement(prop, value, *, rank="normal", snaktype="value", lang=None, **qualifiers):
    """One statement as the Action API gives it (formatversion=2)."""
    def snak(p, v, kind="value"):
        s = {"snaktype": kind, "property": p}
        if kind == "value":
            s["datavalue"] = {"value": {"id": v, "entity-type": "item"} if v[:1] == "Q" and v[1:].isdigit() else v}
        return s
    main = snak(prop, value, snaktype)
    if lang is not None:
        main["datavalue"] = {"value": {"text": value, "language": lang}}
    return {"mainsnak": main, "rank": rank, "type": "statement",
            "qualifiers": {p: [snak(p, v)] for p, v in qualifiers.items()}}


def wd_entity(qid, label="", *statements, aliases=()):
    claims = {}
    for st in statements:
        claims.setdefault(st["mainsnak"]["property"], []).append(st)
    return {"id": qid, "type": "item", "labels": {"en": {"language": "en", "value": label}} if label else {},
            "aliases": {"en": [{"language": "en", "value": a} for a in aliases]} if aliases else {}, "claims": claims}
