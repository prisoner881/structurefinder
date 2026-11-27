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
