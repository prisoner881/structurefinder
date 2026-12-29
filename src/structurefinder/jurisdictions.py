"""Jurisdiction names -> codes (ISO 3166-1 alpha-2, or ISO 3166-2 for US/CA).

Codes follow GLEIF's convention: ``US-DE`` for Delaware, ``GB`` for the UK,
``CA-ON`` for Ontario.  Used to read Exhibit 21 jurisdiction columns, compare
jurisdictions across sources and pick country-code TLDs when guessing domains.
"""

from __future__ import annotations

import re

US_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA",
    "colorado": "CO", "connecticut": "CT", "delaware": "DE", "district of columbia": "DC",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID", "illinois": "IL",
    "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI",
    "minnesota": "MN", "mississippi": "MS", "missouri": "MO", "montana": "MT",
    "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND",
    "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN",
    "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA",
    "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY",
}

CA_PROVINCES = {
    "alberta": "AB", "british columbia": "BC", "manitoba": "MB", "new brunswick": "NB",
    "newfoundland and labrador": "NL", "newfoundland": "NL", "nova scotia": "NS",
    "ontario": "ON", "prince edward island": "PE", "quebec": "QC", "saskatchewan": "SK",
    "northwest territories": "NT", "nunavut": "NU", "yukon": "YT",
}

COUNTRIES = {
    "afghanistan": "AF", "albania": "AL", "algeria": "DZ", "andorra": "AD", "angola": "AO",
    "anguilla": "AI", "antigua and barbuda": "AG", "argentina": "AR", "armenia": "AM",
    "aruba": "AW", "australia": "AU", "austria": "AT", "azerbaijan": "AZ", "bahamas": "BS",
    "the bahamas": "BS", "bahrain": "BH", "bangladesh": "BD", "barbados": "BB",
    "belarus": "BY", "belgium": "BE", "belize": "BZ", "benin": "BJ", "bermuda": "BM",
    "bhutan": "BT", "bolivia": "BO", "bosnia and herzegovina": "BA", "bosnia": "BA",
    "botswana": "BW", "brazil": "BR", "brasil": "BR", "british virgin islands": "VG",
    "virgin islands british": "VG", "bvi": "VG", "brunei": "BN", "brunei darussalam": "BN",
    "bulgaria": "BG", "burkina faso": "BF", "burundi": "BI", "cambodia": "KH",
    "cameroon": "CM", "canada": "CA", "cape verde": "CV", "cabo verde": "CV",
    "cayman islands": "KY", "cayman": "KY", "chad": "TD", "chile": "CL", "china": "CN",
    "peoples republic of china": "CN", "prc": "CN", "the peoples republic of china": "CN",
    "mainland china": "CN", "colombia": "CO", "congo": "CG",
    "democratic republic of the congo": "CD", "costa rica": "CR", "cote divoire": "CI",
    "ivory coast": "CI", "croatia": "HR", "cuba": "CU", "curacao": "CW", "cyprus": "CY",
    "czech republic": "CZ", "czechia": "CZ", "denmark": "DK", "djibouti": "DJ",
    "dominica": "DM", "dominican republic": "DO", "ecuador": "EC", "egypt": "EG",
    "el salvador": "SV", "estonia": "EE", "eswatini": "SZ", "ethiopia": "ET", "fiji": "FJ",
    "finland": "FI", "france": "FR", "french polynesia": "PF", "gabon": "GA", "gambia": "GM",
    "germany": "DE", "federal republic of germany": "DE", "ghana": "GH", "gibraltar": "GI",
    "greece": "GR", "greenland": "GL", "grenada": "GD", "guam": "GU", "guatemala": "GT",
    "guernsey": "GG", "guinea": "GN", "guyana": "GY", "haiti": "HT", "honduras": "HN",
    "hong kong": "HK", "hong kong sar": "HK", "hong kong s a r": "HK", "hungary": "HU",
    "iceland": "IS", "india": "IN", "indonesia": "ID", "iran": "IR", "iraq": "IQ",
    "ireland": "IE", "republic of ireland": "IE", "isle of man": "IM", "israel": "IL",
    "italy": "IT", "jamaica": "JM", "japan": "JP", "jersey": "JE", "jordan": "JO",
    "kazakhstan": "KZ", "kenya": "KE", "korea": "KR", "south korea": "KR",
    "republic of korea": "KR", "korea republic of": "KR", "kosovo": "XK", "kuwait": "KW",
    "kyrgyzstan": "KG", "laos": "LA", "latvia": "LV", "lebanon": "LB", "lesotho": "LS",
    "liberia": "LR", "libya": "LY", "liechtenstein": "LI", "lithuania": "LT",
    "luxembourg": "LU", "grand duchy of luxembourg": "LU", "macau": "MO", "macao": "MO",
    "madagascar": "MG", "malawi": "MW", "malaysia": "MY", "maldives": "MV", "mali": "ML",
    "malta": "MT", "marshall islands": "MH", "mauritania": "MR", "mauritius": "MU",
    "mexico": "MX", "moldova": "MD", "monaco": "MC", "mongolia": "MN", "montenegro": "ME",
    "morocco": "MA", "mozambique": "MZ", "myanmar": "MM", "namibia": "NA", "nepal": "NP",
    "netherlands": "NL", "the netherlands": "NL", "holland": "NL",
    "netherlands antilles": "AN", "new caledonia": "NC", "new zealand": "NZ",
    "nicaragua": "NI", "niger": "NE", "nigeria": "NG", "north macedonia": "MK",
    "macedonia": "MK", "norway": "NO", "oman": "OM", "pakistan": "PK", "panama": "PA",
    "papua new guinea": "PG", "paraguay": "PY", "peru": "PE", "philippines": "PH",
    "the philippines": "PH", "poland": "PL", "portugal": "PT", "puerto rico": "PR",
    "qatar": "QA", "romania": "RO", "russia": "RU", "russian federation": "RU",
    "rwanda": "RW", "saint kitts and nevis": "KN", "saint lucia": "LC",
    "samoa": "WS", "san marino": "SM", "saudi arabia": "SA", "kingdom of saudi arabia": "SA",
    "senegal": "SN", "serbia": "RS", "seychelles": "SC", "sierra leone": "SL",
    "singapore": "SG", "slovakia": "SK", "slovak republic": "SK", "slovenia": "SI",
    "south africa": "ZA", "republic of south africa": "ZA", "spain": "ES", "sri lanka": "LK",
    "sudan": "SD", "suriname": "SR", "sweden": "SE", "switzerland": "CH", "syria": "SY",
    "taiwan": "TW", "republic of china": "TW", "taiwan roc": "TW", "tajikistan": "TJ",
    "tanzania": "TZ", "thailand": "TH", "togo": "TG", "trinidad and tobago": "TT",
    "trinidad": "TT", "tunisia": "TN", "turkey": "TR", "turkiye": "TR",
    "turkmenistan": "TM", "turks and caicos islands": "TC", "turks and caicos": "TC",
    "uganda": "UG", "ukraine": "UA", "united arab emirates": "AE", "uae": "AE",
    "dubai": "AE", "abu dhabi": "AE", "united kingdom": "GB", "uk": "GB",
    "great britain": "GB", "england": "GB", "england and wales": "GB", "wales": "GB",
    "scotland": "GB", "northern ireland": "GB", "united states": "US",
    "united states of america": "US", "usa": "US", "us": "US", "u s": "US",
    "uruguay": "UY", "us virgin islands": "VI", "u s virgin islands": "VI",
    "virgin islands us": "VI", "uzbekistan": "UZ", "vanuatu": "VU", "venezuela": "VE",
    "vietnam": "VN", "viet nam": "VN", "zambia": "ZM", "zimbabwe": "ZW",
}

# Country-code TLD used for corporate websites, where it differs from iso2.lower()
CC_TLD = {
    "GB": "co.uk", "AU": "com.au", "JP": "co.jp", "NZ": "co.nz", "ZA": "co.za",
    "BR": "com.br", "MX": "com.mx", "KR": "co.kr", "AR": "com.ar", "TR": "com.tr",
    "IL": "co.il", "CN": "cn", "HK": "com.hk", "SG": "com.sg", "MY": "com.my",
    "IN": "in", "US": None,
}

_LOOKUP: dict[str, str] = {}
for _name, _code in US_STATES.items():
    _LOOKUP[_name] = f"US-{_code}"
    _LOOKUP[f"state of {_name}"] = f"US-{_code}"
    _LOOKUP[f"{_name} usa"] = f"US-{_code}"
    _LOOKUP[f"{_name} us"] = f"US-{_code}"
    _LOOKUP[f"{_name} united states"] = f"US-{_code}"
_LOOKUP.pop("georgia usa", None)
for _name, _code in CA_PROVINCES.items():
    _LOOKUP[_name] = f"CA-{_code}"
    _LOOKUP[f"{_name} canada"] = f"CA-{_code}"
for _name, _code in COUNTRIES.items():
    _LOOKUP.setdefault(_name, _code)
# "Georgia" alone in a US filing nearly always means the state.
_LOOKUP["georgia"] = "US-GA"
_LOOKUP["georgia usa"] = "US-GA"
_LOOKUP["republic of georgia"] = "GE"
_LOOKUP["u s a"] = "US"
# federally chartered institutions name their charter or regulator instead of a state
for _fed in ("federal", "united states federal", "federal united states", "office of the comptroller of the currency",
             "comptroller of the currency", "occ", "federally chartered", "national bank", "u s federal"):
    _LOOKUP[_fed] = "US"
_LOOKUP["washington d c"] = "US-DC"
_LOOKUP["washington dc"] = "US-DC"
_LOOKUP["d c"] = "US-DC"
# Names to look for inside running text (no abbreviations: "co", "de" and "sa" are also words of names)
JURISDICTION_NAMES = frozenset(j for j in _LOOKUP if len(j) >= 4)


def _clean(text: str) -> str:
    from .names import _ascii

    s = _ascii(text).lower()
    s = re.sub(r"['’]", "", s)
    s = re.sub(r"[^a-z]+", " ", s).strip()
    return s


def normalize_jurisdiction(text: str | None) -> str | None:
    """Map a jurisdiction string to a code, or None if not recognised."""
    if not text or len(text) > 80:
        return None
    s = _clean(text)
    if not s:
        return None
    if s in _LOOKUP:
        return _LOOKUP[s]
    # "Delaware, U.S.A." / "Ontario (Canada)" / "Cayman Islands - BWI"
    parts = [p for p in re.split(r"[,/;()]|\s-\s", text) if p.strip()]
    if len(parts) > 1:
        codes = [normalize_jurisdiction(p) for p in parts]
        codes = [c for c in codes if c]
        if codes:
            codes.sort(key=len, reverse=True)  # most specific first (US-DE over US)
            return codes[0]
    return None


def is_bare_jurisdiction(text: str | None) -> bool:
    """True if the whole string is a jurisdiction name (no splitting)."""
    return bool(text) and _clean(text) in _LOOKUP


def normalize_gleif_jurisdiction(code: str | None) -> str | None:
    if not code:
        return None
    return code.strip().upper() or None


def country_of(code: str | None) -> str | None:
    return code[:2] if code else None


# Countries whose company registers are sub-national (names are only unique
# within a state/province register).
SUBNATIONAL_REGISTRIES = {"US", "CA"}


def same_registry(a: str | None, b: str | None) -> bool:
    """True if two jurisdiction codes denote the same company register."""
    if not a or not b or a != b:
        return False
    if len(a) == 2 and a in SUBNATIONAL_REGISTRIES:
        return False  # "US" alone does not identify a register
    return True


def compatible(a: str | None, b: str | None) -> bool:
    """False only when two known jurisdictions clearly differ."""
    if not a or not b:
        return True
    if a == b:
        return True
    if len(a) == 2 or len(b) == 2:
        return country_of(a) == country_of(b)
    return False


def cctld(code: str | None) -> str | None:
    country = country_of(code)
    if not country:
        return None
    if country in CC_TLD:
        return CC_TLD[country]
    return country.lower()


# Country-code TLDs whose registry admits only registrants with a local presence
# (a company registered in the country, or, by exception, the owner of a local
# trademark).  A company of another jurisdiction holds such a domain only under
# its exact name (the trademark exception), so a registrant there that merely
# resembles a foreign group company's name is a local company of the same name.
LOCAL_PRESENCE_TLDS = {
    "ca": "CA",   # Canadian Presence Requirements
    "au": "AU",   # Australian eligibility rules (com.au, net.au, org.au, ...)
    "us": "US",   # US nexus requirement
    "no": "NO",   # Norwegian organisation number
    "jp": "JP",   # local address in Japan
    "br": "BR",   # Brazilian CPF/CNPJ
}


def local_presence_country(domain: str | None) -> str | None:
    """The country a domain's registrant must be established in, if its TLD
    enforces local presence (``acme.ca`` -> "CA", ``acme.com.au`` -> "AU")."""
    if not domain or "." not in domain:
        return None
    return LOCAL_PRESENCE_TLDS.get(domain.rstrip(".").rsplit(".", 1)[1].lower())
