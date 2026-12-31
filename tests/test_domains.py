from structurefinder import domains as d


def test_registrable_domain():
    assert d.registrable_domain("https://www.whatsapp.com/about/") == "whatsapp.com"
    assert d.registrable_domain("shop.example.co.uk") == "example.co.uk"
    assert d.registrable_domain("HTTPS://About.Google/") == "about.google"
    assert d.registrable_domain("localhost") is None
    assert d.registrable_domain("") is None


def test_website_domain_ignores_profiles_on_shared_platforms():
    assert d.website_domain("https://www.instagram.com/") == "instagram.com"
    assert d.website_domain("https://he-IL.facebook.com/") == "facebook.com"
    assert d.website_domain("https://www.facebook.com/acmewidgets") is None
    assert d.website_domain("https://www.linkedin.com/company/acme") is None
    assert d.website_domain("https://corporate.visa.com/") == "visa.com"


def test_url_variants():
    v = d.url_variants("acme.com")
    assert "https://www.acme.com/" in v and "http://acme.com" in v and len(v) == 8


def test_name_under_a_private_public_ending_is_its_own_domain():
    from structurefinder.domains import registrable_domain, website_domain
    assert registrable_domain("https://www.acme.eu.com/about") == "acme.eu.com"
    assert registrable_domain("shop.acme.uk.com") == "acme.uk.com"
    assert website_domain("https://acme.co.com") == "acme.co.com"
    # the ending itself is its operator's domain
    assert registrable_domain("eu.com") == "eu.com"
    # ordinary endings and shared platforms are unchanged
    assert registrable_domain("www.acme.co.uk") == "acme.co.uk"
    assert registrable_domain("acme.github.io") == "github.io"
    assert website_domain("https://acme.github.io/shop") is None


def test_suffix_list_from_a_file(tmp_path, monkeypatch):
    from structurefinder import domains
    f = tmp_path / "suffixes.dat"
    f.write_text("// ===BEGIN ICANN DOMAINS===\ncom\n// ===END ICANN DOMAINS===\n"
                 "// ===BEGIN PRIVATE DOMAINS===\nshared-example.com\n// ===END PRIVATE DOMAINS===\n")
    monkeypatch.setenv("STRUCTUREFINDER_SUFFIX_LIST", str(f))
    assert domains._extractor(private=True)("www.acme.shared-example.com").suffix == "shared-example.com"
    assert domains._extractor(private=False)("www.acme.shared-example.com").suffix == "com"
    monkeypatch.setenv("STRUCTUREFINDER_SUFFIX_LIST", str(tmp_path / "missing.dat"))
    import pytest
    with pytest.raises(SystemExit):
        domains._extractor(private=True)
