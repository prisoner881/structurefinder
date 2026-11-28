from structurefinder import names


def test_canonical_normalises_legal_forms_and_punctuation():
    assert names.canonical("Meta Platforms, Inc.") == "meta platforms inc"
    assert names.canonical("META PLATFORMS INCORPORATED") == "meta platforms inc"
    assert names.canonical("Acme Widgets, L.L.C.") == "acme widgets llc"
    assert names.canonical("Société Générale S.A.") == "societe generale sa"
    assert names.canonical("Microsoft Ireland Research Unlimited Company") == "microsoft ireland research uc"
    assert names.canonical("Johnson & Johnson") == "johnson and johnson"
    assert names.canonical("McDonald's Corporation") == "mcdonalds corp"
    assert names.canonical("The Coca-Cola Company") == "coca cola co"
    assert names.canonical("Foo Sp. z o.o.") == "foo sp zoo"
    assert names.canonical("JPMorgan Chase Bank, National Association") == names.canonical("JPMORGAN CHASE BANK, N.A.")
    assert names.split_suffix("Example Bank, N.A.") == ("example bank", ("na",))


def test_split_suffix():
    assert names.split_suffix("Instagram, LLC") == ("instagram", ("llc",))
    assert names.split_suffix("Acme Brick Company") == ("acme brick", ("co",))
    assert names.split_suffix("Tesco Stores Limited") == ("tesco stores", ("ltd",))
    assert names.split_suffix("Foo S.A. de C.V.") == ("foo", ("sa", "de", "cv"))
    assert names.split_suffix("Visa") == ("visa", ())


def test_names_match_is_strict():
    assert names.names_match("Meta Platforms, Inc.", "META PLATFORMS INC")
    assert names.names_match("WhatsApp", "WhatsApp LLC")  # one side has no legal form
    assert not names.names_match("WhatsApp", "WhatsApp LLC", allow_missing_suffix=False)
    assert not names.names_match("Visa Inc.", "Visa Corp.")  # different legal forms
    assert not names.names_match("Meta", "Meta Platforms, Inc.")  # different cores
    assert not names.names_match("Holdings LLC", "Holdings Inc")  # not distinctive
    assert not names.names_match("", "Acme Inc")


def test_text_contains_name_requires_legal_form_and_whole_phrase():
    text = names.normalize_text("© 2026 Acme Brick Company. All rights reserved. A Berkshire Hathaway Company")
    assert names.text_contains_name(text, "Acme Brick Company")
    assert names.text_contains_name(text, "ACME BRICK CO")
    assert not names.text_contains_name(text, "Acme Brick")  # no legal form
    assert not names.text_contains_name(text, "Acme Brick Company Holdings LLC")
    assert not names.text_contains_name(names.normalize_text("Facme Brick Company"), "Acme Brick Company")


def test_display_name_prefers_mixed_case():
    assert names.display_name("META PLATFORMS, INC.", "Meta Platforms, Inc.") == "Meta Platforms, Inc."
    assert names.display_name(None, "ACME LTD") == "ACME LTD"


def test_brand_core():
    assert names.brand_core("Aerohive Networks, Inc.") == "aerohive"
    assert names.brand_core("SunTrust Bank") == "suntrust"
    assert names.brand_core("Example Bank, National Association") == "example"
    assert names.brand_core("Networks Inc.") == "networks"  # keeps at least one word


def test_display_name_prefers_latin_script():
    from structurefinder.names import display_name
    assert display_name("TOYOTA MOTOR CORP/", None, "トヨタ自動車株式会社", "Toyota") == "Toyota"
    assert display_name("トヨタ自動車株式会社") == "トヨタ自動車株式会社"
    assert display_name("ACME INC", "Acme Inc.") == "Acme Inc."
