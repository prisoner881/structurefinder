from structurefinder import jurisdictions as j


def test_normalize_common_forms():
    assert j.normalize_jurisdiction("Delaware") == "US-DE"
    assert j.normalize_jurisdiction("State of New York") == "US-NY"
    assert j.normalize_jurisdiction("Delaware, U.S.A.") == "US-DE"
    assert j.normalize_jurisdiction("United Kingdom") == "GB"
    assert j.normalize_jurisdiction("England and Wales") == "GB"
    assert j.normalize_jurisdiction("The Netherlands") == "NL"
    assert j.normalize_jurisdiction("China (P.R.C.)") == "CN"
    assert j.normalize_jurisdiction("Ontario, Canada") == "CA-ON"
    assert j.normalize_jurisdiction("Georgia") == "US-GA"
    assert j.normalize_jurisdiction("Washington, D.C.") == "US-DC"
    assert j.normalize_jurisdiction("Acme Widgets LLC") is None
    assert j.normalize_jurisdiction("") is None


def test_is_bare_jurisdiction_does_not_split():
    assert j.is_bare_jurisdiction("Ireland")
    assert not j.is_bare_jurisdiction("IBM (China) Co., Ltd.")


def test_same_registry_and_compatibility():
    assert j.same_registry("US-DE", "US-DE")
    assert j.same_registry("GB", "GB")
    assert not j.same_registry("US", "US")  # US has state registers
    assert not j.same_registry("US-DE", "US-NV")
    assert not j.same_registry(None, "GB")
    assert j.compatible("US", "US-DE")
    assert j.compatible(None, "GB")
    assert not j.compatible("US-DE", "GB")
    assert not j.compatible("US-DE", "US-NV")


def test_cctld():
    assert j.cctld("GB") == "co.uk"
    assert j.cctld("DE") == "de"
    assert j.cctld("US-DE") is None
    assert j.cctld(None) is None
