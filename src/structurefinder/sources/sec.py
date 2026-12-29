"""SEC EDGAR: company lookup, subsidiary exhibits and full-text search.

SEC fair-access policy requires a User-Agent that identifies the requester
with contact details, and at most 10 requests per second.  The adapter is
disabled when no contact is configured.
https://www.sec.gov/os/accessing-edgar-data
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import date, timedelta

from bs4 import BeautifulSoup

from .. import domains as dom, names
from ..context import Context
from ..models import OrgRef
from .exhibit21 import Ex21Entry, parse_exhibit

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_nodash}/"
BROWSE_URL = "https://www.sec.gov/cgi-bin/browse-edgar"
EFTS_URL = "https://efts.sec.gov/LATEST/search-index"

ANNUAL_FORMS = ("10-K", "10-K405", "10-KT", "20-F", "10-K/A", "20-F/A")
MAX_EXHIBIT_AGE = timedelta(days=3 * 365 + 60)

# SEC appends a disambiguating tag to some filer names: "WELLS FARGO & COMPANY/MN",
# "BROADCOM CORP /CA/", "XYZ INC /NEW/", "ABC PLC \\ADR\\"
_SEC_NAME_TAG = re.compile(r"\s*[/\\]\s*[A-Z]{2,4}\s*[/\\]?\s*$")


def clean_sec_name(name: str | None) -> str:
    """A filer name without SEC's trailing disambiguation tag."""
    return _SEC_NAME_TAG.sub("", (name or "").strip()).strip()


@dataclass
class SubsidiaryList:
    cik: str
    filer_name: str
    form: str
    accession: str
    filing_date: str
    report_date: str | None
    exhibit_type: str
    url: str
    entries: list[Ex21Entry]


@dataclass
class AnnualReport:
    name: str               # the filer's current name
    url: str
    text: str
    websites: list[str]     # stated as the filer's own


class Sec:
    family = "sec"
    clean_name = staticmethod(clean_sec_name)

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.enabled = bool(ctx.config.contact)
        if not self.enabled:
            ctx.mark(self.family, "skipped: no contact configured (SEC requires one; use --contact)")
        self._tickers: list[dict] | None = None
        self._sub_cache: dict[str, SubsidiaryList | None] = {}
        self._reports: dict[int, AnnualReport | None] = {}

    def _get(self, url: str, params: dict | None = None):
        resp = self.ctx.http.get(url, params=params)
        if resp.status == 404:
            return None
        if not resp.ok:
            self.ctx.error(self.family, f"{url}: {resp.describe()}")
            return None
        self.ctx.mark(self.family, "ok")
        return resp

    def _json(self, url: str, params: dict | None = None):
        resp = self._get(url, params)
        if not resp:
            return None
        try:
            return resp.json()
        except ValueError:
            self.ctx.error(self.family, f"{url}: invalid JSON")
            return None

    # -- company lookup ----------------------------------------------------
    def tickers(self) -> list[dict]:
        if self._tickers is None:
            data = self._json(TICKERS_URL) if self.enabled else None
            self._tickers = list(data.values()) if isinstance(data, dict) else []
        return self._tickers

    @staticmethod
    def _norm_ticker(t: str | None) -> str:
        # Wikidata writes share classes "BRK.B", SEC "BRK-B"
        return (t or "").strip().upper().replace(".", "-").replace("/", "-")

    def by_ticker(self, ticker: str) -> dict | None:
        """The exchange-listed registrant trading under ``ticker`` (SEC ticker file)."""
        key = self._norm_ticker(ticker)
        for t in self.tickers():
            if key and self._norm_ticker(t.get("ticker")) == key:
                return t
        return None

    def is_listed(self, cik: str | int) -> bool:
        """Is the registrant in SEC's list of exchange-listed companies?"""
        return any(int(t["cik_str"]) == int(cik) for t in self.tickers())

    def search_by_name(self, name: str) -> list[dict]:
        """Exchange-listed SEC registrants whose name matches (deduplicated by CIK)."""
        out: dict[int, dict] = {}
        for t in self.tickers():
            if names.names_match(name, clean_sec_name(t.get("title"))):
                out.setdefault(int(t["cik_str"]), t)
        return list(out.values())

    def submissions(self, cik: str | int) -> dict | None:
        if not self.enabled:
            return None
        return self._json(SUBMISSIONS_URL.format(cik=int(cik)))

    def orgref(self, cik: str | int) -> OrgRef | None:
        sub = self.submissions(cik)
        if not sub:
            return None
        state = (sub.get("stateOfIncorporation") or "").strip().upper()
        juris = f"US-{state}" if len(state) == 2 and state.isalpha() else None
        # Places of incorporation outside the US ("D0" Bermuda, "L2" Ireland) are left
        # unknown on purpose: Wikidata records the head-office country, so a US-based
        # company incorporated abroad would look inconsistent with its own SEC record.
        return OrgRef(
            name=clean_sec_name(sub.get("name")),
            cik=f"{int(cik):010d}",
            jurisdiction=juris,
            other_names=[clean_sec_name(f.get("name")) for f in sub.get("formerNames", []) if f.get("name")],
            websites=[w for w in (sub.get("website"),) if w],
            ein=valid_ein(sub.get("ein")),
        )

    # -- the registrant's own website ----------------------------------------
    def states_website(self, cik: str | int, domain: str) -> bool:
        """Does the registrant's newest annual report give ``domain`` as its own website?"""
        target = dom.registrable_domain(domain)
        report = self.annual_report(cik) if target else None
        return bool(report) and target in report.websites

    def annual_report(self, cik: str | int) -> AnnualReport | None:
        """The registrant's newest annual report (none older than the oldest usable exhibit)."""
        if int(cik) not in self._reports:
            self._reports[int(cik)] = self._annual_report(cik)
        return self._reports[int(cik)]

    def _annual_report(self, cik: str | int) -> AnnualReport | None:
        sub = self.submissions(cik)
        if not sub:
            return None
        for filing in self._annual_filings(sub):
            if not filing["document"] or filing["form"].endswith("/A"):
                continue        # an amendment often repeats only a part of the report
            try:
                if date.today() - date.fromisoformat(filing["filing_date"]) > MAX_EXHIBIT_AGE:
                    return None
            except ValueError:
                continue
            url = ARCHIVE_URL.format(cik=int(cik), acc_nodash=filing["accession"].replace("-", "")) + filing["document"]
            resp = self._get(url)
            if not resp:
                return None
            return AnnualReport(clean_sec_name(sub.get("name")), url, plain_text(resp.text),
                                stated_websites(resp.text, sub.get("name")))
        return None

    def cik_by_any_name(self, name: str) -> int | None:
        """The one registrant that has or had exactly this name (EDGAR's company search also
        finds former names); None when it lists several or the name differs."""
        if not self.enabled:
            return None
        resp = self._get(BROWSE_URL, {"action": "getcompany", "company": name.replace(",", "").rstrip("."),
                                      "type": "10-K", "count": "10", "output": "atom"})
        if not resp:
            return None
        ciks = {int(c) for c in re.findall(r"<cik>(\d+)</cik>", resp.text)}
        if len(ciks) != 1:
            return None
        found = [html.unescape(n) for n in re.findall(r"<(?:conformed-name|name)>([^<]+)</", resp.text)]
        return ciks.pop() if any(names.names_match(name, clean_sec_name(n)) for n in found) else None

    # -- subsidiary exhibits -----------------------------------------------
    def _annual_filings(self, sub: dict) -> list[dict]:
        recent = sub.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        out = []
        for i, form in enumerate(forms):
            if form in ANNUAL_FORMS:
                out.append({
                    "form": form,
                    "accession": recent["accessionNumber"][i],
                    "document": (recent.get("primaryDocument") or [""] * len(forms))[i],
                    "filing_date": recent["filingDate"][i],
                    "report_date": (recent.get("reportDate") or [None] * len(forms))[i] or None,
                })
        return out

    def _exhibit_url(self, cik: int, accession: str, form: str) -> tuple[str, str] | None:
        base = ARCHIVE_URL.format(cik=cik, acc_nodash=accession.replace("-", ""))
        resp = self._get(base + f"{accession}-index.htm")
        if not resp:
            return None
        soup = BeautifulSoup(resp.text, "lxml")
        candidates = []
        for tr in soup.select("table.tableFile tr"):
            tds = [td.get_text(strip=True) for td in tr.find_all("td")]
            link = tr.find("a")
            if len(tds) < 4 or not link or not link.get("href"):
                continue
            ex_type = tds[3].upper()
            # Exhibit 21 for 10-K; Exhibit 8 is the subsidiary list only on 20-F.
            if re.match(r"^EX-21(\.\d+)?$", ex_type) or (form.startswith("20-F") and re.match(r"^EX-8(\.\d+)?$", ex_type)):
                href = link["href"]
                if href.startswith("/ix?doc="):
                    href = href[len("/ix?doc="):]
                candidates.append((ex_type, "https://www.sec.gov" + href))
        return candidates[0] if candidates else None

    def subsidiary_list(self, cik: str | int) -> SubsidiaryList | None:
        """Entries from the most recent annual-report subsidiary exhibit (if not stale)."""
        if not self.enabled:
            return None
        key = str(int(cik))
        if key in self._sub_cache:
            return self._sub_cache[key]
        result = None
        sub = self.submissions(cik)
        if sub:
            filer_names = [clean_sec_name(sub.get("name"))] + [clean_sec_name(f.get("name"))
                                                               for f in sub.get("formerNames", [])]
            for filing in self._annual_filings(sub)[:4]:
                try:
                    filed = date.fromisoformat(filing["filing_date"])
                except ValueError:
                    continue
                if date.today() - filed > MAX_EXHIBIT_AGE:
                    break
                found = self._exhibit_url(int(cik), filing["accession"], filing["form"])
                if not found:
                    continue  # often "incorporated by reference" - try the previous filing
                ex_type, url = found
                resp = self._get(url)
                if not resp:
                    continue
                entries = parse_exhibit(resp.text, filer_names)
                result = SubsidiaryList(
                    cik=f"{int(cik):010d}", filer_name=clean_sec_name(sub.get("name")), form=filing["form"],
                    accession=filing["accession"], filing_date=filing["filing_date"],
                    report_date=filing["report_date"], exhibit_type=ex_type, url=url, entries=entries)
                break
        self._sub_cache[key] = result
        return result

    # -- full-text search (reverse lookup) ---------------------------------
    def filers_listing(self, legal_name: str, max_filers: int = 5) -> list[str]:
        """CIKs of registrants whose recent subsidiary exhibits mention ``legal_name``."""
        if not self.enabled:
            return []
        end = date.today()
        start = end - MAX_EXHIBIT_AGE
        data = self._json(EFTS_URL, {
            "q": f'"{legal_name}"', "forms": "10-K,20-F",
            "dateRange": "custom", "startdt": start.isoformat(), "enddt": end.isoformat(),
        })
        if not data:
            return []
        ciks: list[str] = []
        for hit in data.get("hits", {}).get("hits", []):
            src = hit.get("_source", {})
            ftype = (src.get("file_type") or "").upper()
            if not (ftype.startswith("EX-21") or (ftype.startswith("EX-8") and "20-F" in (src.get("root_forms") or []))):
                continue
            for cik in src.get("ciks") or []:
                if cik not in ciks:
                    ciks.append(cik)
        return ciks[:max_filers]


# "our website (address) is www.example.com", "the Company's Internet site at example.com",
# "we maintain a website at ...", "Acme's website, ...".  The owner before "website" keeps out
# other organisations' sites that a report also names ("Nasdaq's website", www.sec.gov)
_SITE = (r"(?:[a-z-]+\s+){0,4}?(?:web ?-?sites?|web ?-?pages?|home ?-?page|internet (?:address|site)|web address)\b")
_SELF = r"the (?:company|corporation|registrant|partnership|trust|bank|fund|group|issuer)"
_HOST = re.compile(r"(?<![@\w.-])(?:https?://)?((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,24})(?![\w-]|\.[a-z0-9])", re.I)
OWN_SITE_WINDOW = 160       # characters after "our website" in which its address follows


def plain_text(document: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", document)))


def stated_websites(document: str, filer: str | None = None) -> list[str]:
    """Registrable domains an annual report states as the filer's own website, in order of
    appearance.  The filing's XBRL namespace is no evidence: filing agents make such
    addresses up from the filer's name or reuse another filer's."""
    text = plain_text(document).replace("\u2019", "'")
    first_word = re.match(r"[A-Za-z0-9.&-]{3,}", filer or "")
    self_ = _SELF + (("|" + re.escape(first_word.group(0))) if first_word else "")
    own = re.compile(rf"\b(?:(?:our|its|(?:{self_})(?: [a-z.,&]+){{0,3}}?'s?)\s+{_SITE}"
                     rf"|(?:we|{self_})(?: [a-z.,&]+){{0,3}}? (?:also )?(?:maintains?|has|have|operates?|hosts?) an? {_SITE})", re.I)
    out: list[str] = []
    for m in own.finditer(text):
        host = _HOST.search(text, m.end(), m.end() + OWN_SITE_WINDOW)
        site = dom.registrable_domain(host.group(1)) if host else None
        if site and site != "sec.gov" and site not in out:
            out.append(site)
    return out


def valid_ein(value) -> str | None:
    """A 9-digit EIN, or None (SEC reports 000000000 for filers without one)."""
    v = str(value or "").strip()
    return v if len(v) == 9 and v.isdigit() and v.strip("0") else None

