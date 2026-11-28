# Data sources

All sources are free. Only Companies House needs an API key, which is free. Requests are rate-limited per host (see `src/structurefinder/httpclient.py`) and cached for 24 hours.

## GLEIF: Legal Entity Identifier data

- **API:** `https://api.gleif.org/api/v1` (no key). Limit about 60 requests/minute; the tool waits about 1 s between requests.
- **Used for:** finding entities by name or registration number; legal name, jurisdiction and registration; **Level 2 relationship data** (`direct-parent-relationship`, `ultimate-parent-relationship`, `direct-child-relationships`, `ultimate-child-relationships`) and parent **reporting exceptions**.
- **Why it matters:** GLEIF relationships are accounting-consolidation relationships, which matches this tool's definition of control. Each relationship has a corroboration level:
  - `FULLY_CORROBORATED` or `PARTIALLY_CORROBORATED` (checked against audited accounts or regulatory filings) → tier A;
  - `ENTITY_SUPPLIED_ONLY` → tier B.
- **Coverage:** only entities that hold an LEI. Large groups, financial-sector entities and EU-regulated entities are well covered.
- **Terms:** GLEIF data is open data (CC0).

## SEC EDGAR

- **Endpoints:**
  - `https://www.sec.gov/files/company_tickers.json` (listed companies);
  - `https://data.sec.gov/submissions/CIK##########.json` (company metadata and filings);
  - filing indexes under `https://www.sec.gov/Archives/edgar/data/`;
  - full-text search at `https://efts.sec.gov/LATEST/search-index`.
- **Used for:**
  - the entity's own latest **Exhibit 21** (10-K) or **Exhibit 8** (20-F) subsidiary list (tier A);
  - **reverse lookup:** full-text search for other registrants whose recent Exhibit 21 lists the entity. The match must be the exact legal name in the same register for tier A; name-only matches are tier B.
- **Policy:** the SEC requires a User-Agent with contact details and at most 10 requests/second. The tool sends `structurefinder/<version> (<contact>)` and waits 0.15 s between requests. **If no contact is configured, SEC sources are skipped.** See <https://www.sec.gov/os/accessing-edgar-data>.
- **Coverage:** US-listed companies and other SEC registrants. Exhibit 21 lists only *significant* subsidiaries.
- **Parsing:** Exhibit 21 has no fixed format. The parser handles tables (name / jurisdiction / percent), `Name (Jurisdiction)`, `Name ..... Jurisdiction`, `Name, a Delaware corporation` and bare names with a legal form. See `src/structurefinder/sources/exhibit21.py`.

## Wikidata

- **Endpoint:** SPARQL at `https://query.wikidata.org/sparql`. Name search uses the `mwapi` EntitySearch service inside SPARQL, because the plain search API is aggressively rate-limited.
- **Used for:**
  - domain → organisation (P856 official website);
  - brand/product domain candidates: websites of the entity's brands (P1716) and of items it owns where the statement indicates control (P1830 "owner of", P127 "owned by"), skipping discontinued products (P2669, P730);
  - identifier cross-references (P1278 LEI, P5531 SEC CIK, P2622 Companies House number);
  - relationships: P749 parent organization, P355 has subsidiary, P127 owned by, all tier B. P127/P1830 count only with a stated stake above 50%, or for a sole owner of a company that isn't stock-exchange listed (P414);
  - official websites of parents/subsidiaries (domain discovery).
- **Filters:** deprecated statements, statements with an end time (P582) and dissolved organisations (P576) are ignored. Only items that look like organisations count: they carry an organisation-only property (legal form, headquarters, LEI, industry…) or are an instance of a common organisation class.
- **Policy:** a descriptive User-Agent is required (the contact is included if configured). The tool waits 1 s between queries.
- **Terms:** CC0.

## UK Companies House

- **API:** `https://api.company-information.service.gov.uk` (free key, HTTP basic auth). Limit 600 requests per 5 minutes.
- **Used for:** company profile, and the **Persons with Significant Control** register. A *corporate* PSC with majority control (more than 50% of shares or votes, or the right to appoint/remove directors) that hasn't ceased is a tier-A direct parent.
- **How the company number is found:** from GLEIF (`registeredAt` = Companies House), Wikidata (P2622), or the company website (UK companies must show their registered number).
- **Enable with:** `COMPANIES_HOUSE_API_KEY` or `--companies-house-key`.

## The company's website

- **Fetched:** the homepage plus up to four legal/about pages on the same domain (imprint/Impressum, legal notice, about, terms, privacy).
- **Extracted:**
  - schema.org JSON-LD `Organization` data (`legalName`, `parentOrganization`, `subOrganization`, `sameAs` links to Wikidata). Entries describing physical locations (branches, offices, stores) are ignored;
  - explicit statements such as "a wholly-owned subsidiary of X", "A X Company" and German "Tochtergesellschaft der X". Statements with negations nearby ("formerly", "no longer") are dropped, as are statements in sentences about trademarks ("… marks are wholly owned by X and used under license");
  - UK company registration numbers (only near words such as "England and Wales" or "Companies House");
  - the copyright holder.
- **Tier:** B at most.

## Microsoft Entra ID tenant discovery

- **Endpoint:** `https://login.microsoftonline.com/<domain>/.well-known/openid-configuration` (public, no key).
- **Used for:** verifying that a guessed or stated domain belongs to the same organisation as the analysed entity's domain. A domain can be verified in only one tenant, so a shared tenant ID shows common administration. This is never used to create a parent/subsidiary relationship.

## RDAP (domain registration data)

- **Endpoints:** IANA's RDAP bootstrap file `https://data.iana.org/rdap/dns.json` maps each TLD to its registry's RDAP server. For "thin" registries such as .com/.net, the registry record links to the registrar's RDAP server, which holds the registrant contact, and that link is followed.
- **Used for:** verifying that a domain belongs to the analysed company. The registrant *organisation* must match the company's name (e.g. facebook.com → "Meta Platforms, Inc."). Never used to create a parent/subsidiary relationship.
- **Limits:** since GDPR most personal registrant data is redacted, but corporate registrants' organisation names are often still published. Privacy/proxy services ("Domains By Proxy", "REDACTED FOR PRIVACY", …) are recognised and ignored. Some ccTLDs (e.g. .de) have no public RDAP service.

## Sources deliberately not used

- LinkedIn, Crunchbase, D&B, Bloomberg and search-engine result pages: terms of service forbid scraping, or the data is paywalled.
- OpenCorporates: its free API tier is too restricted for this use.
- Shared-hosting/DNS/SPF/MX similarity and TLS certificate fields: too prone to false positives (shared providers and MSSPs).
