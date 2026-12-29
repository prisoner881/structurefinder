from types import SimpleNamespace

from structurefinder.models import OrgRef
from structurefinder.separate import listed_near_separation, separate_companies

TICKERS = [{"cik_str": 1, "title": "Acme Corp."}, {"cik_str": 2, "title": "Acme Chemicals, Inc."},
           {"cik_str": 3, "title": "Example Devices Inc."}, {"cik_str": 4, "title": "Renamed Sports Corp."},
           {"cik_str": 5, "title": "Acme Texas, Inc."}]
FILL = "Nothing of interest is said here. " * 30


def _report(name, text="", sites=()):
    return SimpleNamespace(name=name, url=f"https://sec.example/{name}", text=text, websites=list(sites))


def _run(text, reports, subsidiaries=(), former=None):
    sec = SimpleNamespace(enabled=True, tickers=lambda: TICKERS, clean_name=lambda s: s,
                          annual_report=lambda c: {1: _report("Acme Corp.", text, ["acme.example"]), **reports}.get(int(c)),
                          cik_by_any_name=lambda n: (former or {}).get(n))
    entity = SimpleNamespace(org=OrgRef(name="Acme Corp.", cik="0000000001"), domains=["acme.example"])
    subs = [SimpleNamespace(org=OrgRef(name=n)) for n in subsidiaries]
    return separate_companies(SimpleNamespace(sec=sec), entity, [], subs)


CHEM = {2: _report("Acme Chemicals, Inc.", sites=["acmechemicals.com"])}


def test_a_spun_off_listed_company_is_separate():
    out = _run(f"{FILL}In 2024 we completed the spin-off of Acme Chemicals, Inc. to our stockholders.{FILL}", CHEM)
    assert [(c.name, c.website, c.cik) for c in out] == [("Acme Chemicals, Inc.", "acmechemicals.com", "0000000002")]


def test_a_listed_company_named_elsewhere_is_not_listed():
    text = f"The spin-off is complete.{FILL}Our customers include Example Devices Inc. and others.{FILL}"
    assert _run(text, {3: _report("Example Devices Inc.", sites=["exampledevices.com"])}) == []
    assert _run(f"{FILL}We have distribution agreements with Example Devices Inc.{FILL}",
                {3: _report("Example Devices Inc.", sites=["exampledevices.com"])}) == []


def test_a_listed_subsidiary_is_not_separate():
    text = f"{FILL}After the separation of the old company, Acme Texas, Inc. was formed.{FILL}"
    assert _run(text, {5: _report("Acme Texas, Inc.", sites=["acme.example"])}) == []      # the group's website
    assert _run(text, {5: _report("Acme Texas, Inc.", sites=["acmetexas.com"])}, ["Acme Texas, Inc."]) == []
    assert _run(text, {5: _report("Acme Texas, Inc.")}) == []                                # states no website


def test_a_company_renamed_since_is_found_by_its_former_name():
    text = f"{FILL}The family is the majority beneficial owner of the Company and Acme Sports Corp.{FILL}"
    out = _run(text, {4: _report("Renamed Sports Corp.", sites=["acmesports.com"])}, former={"Acme Sports Corp.": 4})
    assert [(c.name, c.website) for c in out] == [("Renamed Sports Corp.", "acmesports.com")]
    assert _run(text, {4: _report("Renamed Sports Corp.", sites=["acmesports.com"])}) == []


def test_former_names_exclude_listed_ones():
    ciks, other = listed_near_separation("the spin-off of Acme Chemicals, Inc. and Acme Old Name Corp. in 2020", TICKERS)
    assert ciks == [2] and other == ["Acme Old Name Corp."]


def test_the_end_of_a_longer_name_is_not_another_company():
    tickers = TICKERS + [{"cik_str": 9, "title": "Bancorp, Inc."}]
    assert listed_near_separation("the spin-off of Example Bancorp, Inc. in 2012", tickers)[0] == []
    assert listed_near_separation("the spin-off of The Bancorp, Inc. in 2012", tickers)[0] == [9]
