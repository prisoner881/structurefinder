from structurefinder.sources.exhibit21 import parse_exhibit, parse_line

TABLE = """
<html><body>
<p>EXHIBIT 21</p><p>SUBSIDIARIES OF THE REGISTRANT</p>
<table>
 <tr><td>Name</td><td>Jurisdiction of Incorporation</td><td>Percent Owned</td></tr>
 <tr><td>Acme Widgets, Inc.</td><td>Delaware</td><td>100</td><td>%</td></tr>
 <tr><td>Acme (China) Co., Ltd.</td><td>China (P.R.C.)</td><td>100</td></tr>
 <tr><td>Acme Joint Venture LLC</td><td>Texas</td><td>50</td></tr>
 <tr><td>Acme Minority GmbH</td><td>Germany</td><td>25%</td></tr>
 <tr><td>Acme Europe B.V.</td><td>The Netherlands</td><td></td></tr>
 <tr><td>Company Name</td><td>Domicile or State of Incorporation</td></tr>
 <tr><td>Acme Holdings Corp</td><td></td></tr>
</table>
</body></html>
"""

LINES = """
<html><body>
<p>EXHIBIT 21.1</p>
<p>LIST OF SUBSIDIARIES</p>
<p>ACME PARENT, INC.</p>
<p>Acme Payments Inc. (Florida)</p>
<p>Acme Ireland Limited (Ireland)</p>
<p>Acme Labs LLC ........ Delaware</p>
<p>Acme Services LP, a Delaware limited partnership</p>
<p>* Excludes subsidiaries which in the aggregate would not constitute a significant subsidiary.</p>
<p>Some random paragraph that is not a company</p>
</body></html>
"""


def _by_name(entries):
    return {e.name: e for e in entries}


def test_table_format():
    entries = _by_name(parse_exhibit(TABLE, ["Acme Parent, Inc."]))
    assert entries["Acme Widgets, Inc."].jurisdiction == "US-DE"
    assert entries["Acme Widgets, Inc."].percent == 100
    assert entries["Acme (China) Co., Ltd."].jurisdiction == "CN"
    assert entries["Acme Europe B.V."].jurisdiction == "NL"
    assert "Acme Holdings Corp" in entries  # legal form, no jurisdiction
    # 50% or less is not control
    assert "Acme Joint Venture LLC" not in entries
    assert "Acme Minority GmbH" not in entries
    # headers are not companies
    assert not any(n.lower().startswith(("name", "company name")) for n in entries)


def test_line_formats_and_filer_exclusion():
    entries = _by_name(parse_exhibit(LINES, ["Acme Parent, Inc."]))
    assert entries["Acme Payments Inc."].jurisdiction == "US-FL"
    assert entries["Acme Ireland Limited"].jurisdiction == "IE"
    assert entries["Acme Labs LLC"].jurisdiction == "US-DE"
    assert entries["Acme Services LP"].jurisdiction == "US-DE"
    assert "ACME PARENT, INC." not in entries
    assert len(entries) == 4


def test_plain_text_exhibit():
    text = "SUBSIDIARIES\nAlpha Corp\tDelaware\nBeta Limited    United Kingdom\nnot a company line\n"
    entries = _by_name(parse_exhibit(text))
    assert entries["Alpha Corp"].jurisdiction == "US-DE"
    assert entries["Beta Limited"].jurisdiction == "GB"
    assert len(entries) == 2


def test_parse_line_rejects_noise():
    assert parse_line("Subsidiaries of the Registrant", []) is None
    assert parse_line("Delaware", []) is None
    assert parse_line("Acme", []) is None  # no legal form and no jurisdiction
    assert parse_line("Acme Widgets LLC (1)", []).name == "Acme Widgets LLC"


STACKED = """
<table><tr>
 <td><div><font>ADP Benefit Services KY, Inc.</font></div><div><font>ADP Brasil Ltda</font></div></td>
 <td></td>
 <td><div>Kentucky</div><div>Brazil</div></td>
</tr>
<tr><td>ADP Trust Company, N.A.</td><td>Office of the Comptroller of the Currency</td></tr>
</table>
"""


def test_stacked_rows_and_federal_charter():
    entries = _by_name(parse_exhibit(STACKED))
    assert entries["ADP Benefit Services KY, Inc."].jurisdiction == "US-KY"
    assert entries["ADP Brasil Ltda"].jurisdiction == "BR"
    assert entries["ADP Trust Company, N.A."].jurisdiction == "US"


def test_absolutely_positioned_pdf_layout():
    from structurefinder.sources.exhibit21 import parse_exhibit
    sp = '<div style="display:inline-block;width:4.8px;white-space:pre"> </div>'
    def cell(left, top, text):
        return f'<div style="position:absolute;left:{left}px;top:{top}px;">{text}</div>'
    page = "<html><body><div>" + "".join([
        cell(300, 80, f"Subsidiaries{sp}of Cal-Maine{sp}Foods, Inc."),
        cell(138, 156, "Name of Subsidiary"), cell(389, 156, "Organization"),
        cell(70, 202, f"American{sp}Egg Products,{sp}LLC"), cell(405, 202, "Georgia"), cell(626, 202, "100%"),
        cell(70, 224, f"Crepini{sp}Foods, LLC"), cell(405, 224, "Delaware"), cell(626, 224, "51%"),
        cell(70, 246, f"Echo Lake{sp}Foods, LLC"), cell(405, 246, "Delaware"), cell(626, 246, "100%"),
    ]) + "</div></body></html>"
    got = {(e.name, e.jurisdiction, e.percent) for e in parse_exhibit(page, ["CAL-MAINE FOODS INC"])}
    assert ("American Egg Products, LLC", "US-GA", 100.0) in got
    assert ("Crepini Foods, LLC", "US-DE", 51.0) in got
    assert not any(n.startswith("Foods") or n == "Products, LLC" for n, _, _ in got)


def test_inline_block_container_keeps_table():
    from structurefinder.sources.exhibit21 import parse_exhibit
    rows = "".join(f"<tr><td>Acme Sub {i}, LLC</td><td>Delaware</td></tr>" for i in range(5))
    page = f'<html><body><div style="display:inline-block;width:100%"><table>{rows}</table></div></body></html>'
    got = [e.name for e in parse_exhibit(page, ["ACME CORP"])]
    assert got == [f"Acme Sub {i}, LLC" for i in range(5)]


def test_column_heading_is_not_a_subsidiary():
    from structurefinder.sources.exhibit21 import parse_exhibit
    page = ("<table><tr><td>Company and country of incorporation</td><td>Percentage</td></tr>"
            "<tr><td>Hamersley Holdings Limited</td><td>Australia</td></tr></table>")
    assert [e.name for e in parse_exhibit(page, [])] == ["Hamersley Holdings Limited"]


def test_numbered_rows_and_non_subsidiary_sections():
    # 20-F Exhibit 8 layout: a row-number column, and sections of joint arrangements
    html = """<table>
    <tr><td>#</td><td>Company Name</td><td>Country</td></tr>
    <tr><td></td><td>Wholly owned subsidiaries</td><td></td></tr>
    <tr><td>1.</td><td>Agnew Pastoral Company Pty Ltd</td><td>Australia</td></tr>
    <tr><td>2.</td><td>BHP Billiton Finance B.V.</td><td>Netherlands</td></tr>
    <tr><td></td><td>Subsidiaries where effective interest is less than 100 per cent</td><td></td></tr>
    <tr><td>3.</td><td>Minera Escondida Ltda</td><td>Chile</td></tr>
    <tr><td></td><td>Joint operations</td><td></td></tr>
    <tr><td>4.</td><td>BM Alliance Coal Operations Pty Limited (50%)</td><td>Australia</td></tr>
    <tr><td></td><td>Joint ventures and associates</td><td></td></tr>
    <tr><td>5.</td><td>Samarco Mineração S.A. (50%)</td><td>Brazil</td></tr>
    </table>"""
    got = {e.name: e.jurisdiction for e in parse_exhibit(html)}
    assert got == {"Agnew Pastoral Company Pty Ltd": "AU", "BHP Billiton Finance B.V.": "NL",
                   "Minera Escondida Ltda": "CL"}
    # the same in plain text
    text = "Subsidiaries\nAcme Widgets Inc. (Delaware)\nEquity method investees\nOther Co LLC (Delaware)\n"
    assert [e.name for e in parse_exhibit(text)] == ["Acme Widgets Inc."]
    # an entry named "... Associates, Inc." is not a heading
    assert [e.name for e in parse_exhibit("Smith Associates, Inc. (Delaware)\n")] == ["Smith Associates, Inc."]


def test_entries_named_like_headings_are_kept():
    from structurefinder.sources.exhibit21 import section_heading
    for entry in ("Columbia Midtown Joint Venture", "Doctors Hospital Columbus GA-Joint Venture",
                  "P&L Associates", "Arlington Pathology Associates", "ASSOCIATES", "Associates"):
        assert section_heading(entry) is None, entry
    assert section_heading("Subsidiaries, Joint Ventures and Affiliates") == "keep"
    for heading in ("Joint ventures and associates", "Joint operations", "Equity method investees",
                    "Other unconsolidated investments", "Associates and joint ventures",
                    "JOINT VENTURES"):
        assert section_heading(heading) == "skip", heading


def _names(html):
    return [(e.name, e.jurisdiction) for e in parse_exhibit(html, ["Acme Corp."])]


def test_jurisdiction_in_square_brackets_and_trade_names_below():
    html = ("<p>Acme Stores, LLC [Delaware]</p><p>Also Doing Business As:</p><p>Corner Foods Co.</p><p>Main Market</p>"
            "<p>Acme Realty Company [Ohio]</p>")
    assert _names(html) == [("Acme Stores, LLC", "US-DE"), ("Acme Realty Company", "US-OH")]


def test_doing_business_as_after_the_legal_description():
    html = ("<div>1.&#160;&#160;&#160;&#160;Acme Grill, Inc., a Florida corporation, doing business as Grill House and Bay 9</div>"
            "<div>2.&#160;&#160;&#160;&#160;Acme N, LLC, a Texas limited liability company, doing business as Grill House</div>")
    assert _names(html) == [("Acme Grill, Inc.", "US-FL"), ("Acme N, LLC", "US-TX")]


def test_level_column_in_roman_numerals():
    row = "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>"
    html = "<table>" + row.format("I", "Acme Tools, Inc.", "100.0000", "Ohio") + row.format(
        "III", "Acme Joint, LLC", "50.0000", "Texas") + row.format("VIII", "Acme Pipes Ltd.", "100.0000", "Canada") + "</table>"
    assert _names(html) == [("Acme Tools, Inc.", "US-OH"), ("Acme Pipes Ltd.", "CA")]


RUNNING = ("Entity Jurisdiction of Organization Acme Corp. Delaware Acme Tools Company, LLC New York Acme Pipes S.A de C.V. Mexico "
           "Acme Canada Corporation Nova Scotia Acme (Asia) Pte Ltd Singapore Virginia Beach Acme, LLC Virginia "
           "Acme Fund North Carolina Acme Trust GP Corp. Canada Acme Services UK Limited England and Wales "
           "Acme West Ltd British Columbia Acme East, Inc. New Jersey ")


def test_running_text_of_an_exhibit_filed_as_images():
    assert len(RUNNING) > 300
    assert _names(f"<div><img src='x.jpg'><font>{RUNNING}</font></div>") == [
        ("Acme Tools Company, LLC", "US-NY"), ("Acme Pipes S.A de C.V.", "MX"), ("Acme Canada Corporation", "CA-NS"),
        ("Acme (Asia) Pte Ltd", "SG"), ("Virginia Beach Acme, LLC", "US-VA"),
        # "Acme Fund North Carolina Acme Trust GP Corp." may be two names: left out
        ("Acme Services UK Limited", "GB"), ("Acme West Ltd", "CA-BC"), ("Acme East, Inc.", "US-NJ")]


def test_running_text_with_columns_read_one_after_the_other_is_not_used():
    text = " ".join(f"Acme Unit {w} Holdings, LLC" for w in ("One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight",
                                                            "Nine", "Ten", "Eleven", "Twelve")) + " Delaware Ohio Texas"
    assert _names(f"<div>{text}</div>") == []


def test_legal_description_alone_is_not_a_name():
    assert _names("<p>Acme Stores, LLC</p><p>A limited liability company</p>") == [("Acme Stores, LLC", None)]


def test_running_text_with_country_state_and_percentage():
    text = ("LIST OF SUBSIDIARIES Name of Subsidiary Country (State) Percent Ownership "
            "Acme Holdings Inc. United States (Nevada) 100% Acme Player LLC United States (Delaware) 100% "
            "Acme (Global) Limited United Kingdom 100% Acme Dash LLC United States (Delaware) 95% "
            "Acme Minority LLC United States (Texas) 40% Acme Canada Ltd. Canada (Alberta) 100% "
            "Acme Tools Inc. United States (Ohio) 100% ") + "Acme Malta Limited Malta 100% " + " " * 5
    text = text + " ".join(f"Acme {w} LLC United States (Nevada) 100%" for w in ("Red", "Blue", "Green", "White"))
    entries = parse_exhibit(f"<p>{text}</p>", ["Parent Corp"])
    got = {e.name: e.jurisdiction for e in entries}
    assert got["Acme Player LLC"] == "US-DE" and got["Acme Dash LLC"] == "US-DE"
    assert got["Acme Tools Inc."] == "US-OH" and got["Acme Malta Limited"] == "MT"
    assert "Acme Canada Ltd." in got and "Acme (Global) Limited" in got
    assert "Acme Minority LLC" not in got                       # not a majority
    assert not [n for n in got if n.startswith("(") or "%" in n]


def test_number_of_a_nested_list_is_not_part_of_the_name():
    html = "<table><tr><td>(ii) Acme Hire Pty Ltd</td><td>Australia</td></tr></table>"
    assert [e.name for e in parse_exhibit(html, ["Parent Corp"])] == ["Acme Hire Pty Ltd"]
