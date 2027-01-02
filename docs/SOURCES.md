# Data sources

All sources are free. Only Companies House needs an API key, which is free. Requests are rate-limited per host (see `src/structurefinder/httpclient.py`) and cached for 24 hours.

## GLEIF: Legal Entity Identifier data

- **API:** `https://api.gleif.org/api/v1` (no key). Limit about 60 requests/minute; the tool waits about 1 s between requests.
- **Used for:** finding entities by name or registration number; legal name, jurisdiction and registration; **Level 2 relationship data** (`direct-parent-relationship`, `ultimate-parent-relationship`, `direct-child-relationships`, `ultimate-child-relationships`) and parent **reporting exceptions**.
- **Why it matters:** GLEIF relationships are accounting-consolidation relationships, which matches this tool's definition of control. Each relationship has a corroboration level:
  - `FULLY_CORROBORATED` or `PARTIALLY_CORROBORATED` (checked against audited accounts or regulatory filings) → tier A;
  - `ENTITY_SUPPLIED_ONLY` → tier B.
- **Also used for:** the entity's headquarters address (not its legal address, which is often a registered agent's), compared with domain registration contacts.
- **Coverage:** only entities that hold an LEI. Large groups, financial-sector entities and EU-regulated entities are well covered.
- **Terms:** GLEIF data is open data (CC0).

## SEC EDGAR

- **Endpoints:**
  - `https://www.sec.gov/files/company_tickers.json` (listed companies);
  - `https://data.sec.gov/submissions/CIK##########.json` (company metadata and filings);
  - filing indexes under `https://www.sec.gov/Archives/edgar/data/`;
  - full-text search at `https://efts.sec.gov/LATEST/search-index`;
  - company search at `https://www.sec.gov/cgi-bin/browse-edgar` (former names, for separately listed companies).
- **Used for:**
  - the entity's own latest **Exhibit 21** (10-K) or **Exhibit 8** (20-F) subsidiary list (tier A);
  - **identifier linking:** the ticker file maps a Wikidata item's US stock ticker to its CIK, and tells whether a CIK is still exchange-listed (a delisted CIK on a Wikidata item is usually a predecessor; see METHODOLOGY §2);
  - **head-office details:** the business phone and business address in the submissions record, compared with domain registration contacts;
  - **reverse lookup:** full-text search for other registrants whose recent Exhibit 21 lists the entity. The match must be the exact legal name in the same register for tier A; name-only matches are tier B.
- **Annual report (main document)** of 10-K/20-F filers: read only to confirm that a registrant of the supplied legal name states the supplied domain as its own website.
- **Policy:** the SEC requires a User-Agent with contact details and at most 10 requests/second. The tool sends `structurefinder/<version> (<contact>)` and waits 0.15 s between requests. **If no contact is configured, SEC sources are skipped.** See <https://www.sec.gov/os/accessing-edgar-data>.
- **Coverage:** US-listed companies and other SEC registrants. Exhibit 21 lists only *significant* subsidiaries.
- **Parsing:** Exhibit 21 has no fixed format. The parser handles tables (name / jurisdiction / percent), `Name (Jurisdiction)`, `Name ..... Jurisdiction`, `Name [Jurisdiction]`, `Name, a Delaware corporation` (also with ", doing business as …" behind it) and bare names with a legal form, ignoring a leading row-number or level (I, II, III) column. Trade names listed below a company ("Also doing business as:") are not entries. The hidden running text of an exhibit filed as page images (`Name, Inc. Delaware Other Name, LLC Texas …`) is split where a legal form is directly followed by a jurisdiction, and only if that holds for at least 80% of its legal forms. Sections introduced by a heading for joint ventures, joint operations or arrangements, associates, equity-accounted or unconsolidated investments are skipped until a heading for subsidiaries. A heading must start with the keyword in its heading form and have at least two words, so entries named "… Joint Venture" or "… Associates" are kept; a heading that also names subsidiaries keeps its entries (20-F Exhibit 8 lists often append such sections). See `src/structurefinder/sources/exhibit21.py`.

## Wikidata

- **Endpoints**, by the job each is meant for (<https://www.wikidata.org/wiki/Wikidata:Data_access>):
  - **names → items:** the Action API, `https://www.wikidata.org/w/api.php`, `wbsearchentities`;
  - **known items** (labels, aliases, identifiers, websites, tickers, networks, operators): the Action API's `wbgetentities`, up to 50 items per request. Each item is asked for once per run;
  - **relationships, and items by website or identifier:** SPARQL at `https://query-next.wikidata.org/sparql`. The country codes are one small query, the same in every run.
- **Used for:**
  - domain → organisation (P856 official website);
  - brand/product domain candidates: websites of the entity's brands (P1716) and of items it owns where the statement indicates control (P1830 "owner of", P127 "owned by"), skipping discontinued products (P2669, P730);
  - identifier cross-references (P1278 LEI, P5531 SEC CIK, P2622 Companies House number), and current tickers on US exchanges (P414 with a P249 qualifier) for linking SEC registrants;
  - relationships: P749 parent organization, P355 has subsidiary, P127 owned by, all tier B. P127/P1830 count only with a stated stake above 50%, or for a sole owner of a company that isn't stock-exchange listed (P414);
  - membership networks: an item that is an instance of "professional services network" (Q7248095) is a network of independent firms; its P749/P355 statements are tier C (METHODOLOGY §4);
  - official websites of parents/subsidiaries (domain discovery).
- **Filters:** deprecated statements, statements with an end time (P582) and dissolved organisations (P576) are ignored. Only items that look like organisations count: they carry an organisation-only property (legal form, headquarters, LEI, industry…) or are an instance of a common organisation class.
- **Policy:** a descriptive User-Agent is required (the contact is included if configured). The tool asks one question at a time and waits 1 s between questions. After a 403 or 429 it asks nothing more in that run. The API allows an identified tool 200 requests a minute.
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

## FDIC BankFind Suite (US insured banks)

- **API:** `https://api.fdic.gov/banks` (no key): `/institutions` and `/history`.
- **Used for:**
  - **Bank holding companies:** active insured banks whose top-tier holding company (`RSSDHCR`, the "regulatory high holder") is the entity become subsidiaries (tier A). Each bank's `WEBADDR` is its stated domain.
  - **Banks:** the bank's top-tier holding company becomes its parent (tier A).
  - **Brand-domain candidates:** banks merged into the entity's banks (`/history`, most recent 30 per bank) and every name the holding company has had (e.g. "A&B CORP" and "EXAMPLE NATIONAL CORP" for a bank holding company that has changed its name). Candidates must still be verified.
- **Linking:** the entity is matched to FDIC by an exact legal-name match after expanding FDIC's abbreviations ("FINL", "BCORP", …), and the match must be unique. The holding company's Federal Reserve RSSD ID then links everything else.
- **Non-banks:** one or two small queries that return nothing.
- **Limits:** only FDIC-insured banks are covered. Non-bank subsidiaries of a holding company (broker-dealers, insurers) are not in FDIC data; NIC has them.

## Federal Reserve National Information Center (NIC)

- **What:** the official register of US banking organisations and the relationships between them (who controls whom), maintained by the Federal Reserve.
- **Access:** the NIC website (`www.ffiec.gov/npw`) blocks automated clients with a bot challenge. structurefinder respects that and **never fetches NIC**. Instead, download the public bulk files once in a browser from the NIC *Data Download* page, and point the tool at the directory with `--nic-dir` or `STRUCTUREFINDER_NIC_DIR`:
  - `CSV_ATTRIBUTES_ACTIVE` (.csv or .zip), **required**: organisations (`ID_RSSD`, `NM_LGL`, `ID_LEI`, `URL`, state, country);
  - `CSV_RELATIONSHIPS` (.csv or .zip), **required**: parent/offspring relationships (`ID_RSSD_PARENT`, `ID_RSSD_OFFSPRING`, `CTRL_IND`, `D_DT_END`);
  - `CSV_ATTRIBUTES_CLOSED`, optional.
- **Used for:** controlling parents and all controlled organisations (direct and indirect) of the entity, tier A. Only relationships with `CTRL_IND` = 1 and an end date of 9999-12-31 count. Each organisation's `URL` is its stated domain.
- **Linking:** by LEI (`ID_LEI`) or by the RSSD ID found through FDIC.
- **Caveats:**
  - Column names are matched case-insensitively and a leading `#` is ignored. The importer has only been tested against sample files built to NIC's published layout, not against a real download; please report any mismatch.
  - Large banks control thousands of entities (funds, SPVs), so `--max-domain-lookups` limits the domain work.

## RDAP (domain registration data)

- **Endpoints:** IANA's RDAP bootstrap file `https://data.iana.org/rdap/dns.json` maps each TLD to its registry's RDAP server. For "thin" registries such as .com/.net, the registry record links to the registrar's RDAP server, which holds the registrant contact, and that link is followed.
- **Used for:** verifying that a domain belongs to the analysed company. The registrant *organisation* must match the company's name (e.g. acme.example → "Acme Platforms, Inc."). Where published, the registrant and administrative **contacts** (e-mail address, phone, postal address) are compared with the company's own domains, its SEC business phone and its head-office address (METHODOLOGY §5). Never used to create a parent/subsidiary relationship.
- **Limits:** since GDPR most personal registrant data is redacted, but corporate registrants' organisation names are often still published. Privacy/proxy services (proxy-registration services, "REDACTED FOR PRIVACY", …) are recognised and ignored, as are contacts of registrars and brand-protection or domain-management services. When the registry publishes no contacts, the registrar's RDAP record is also read. Some ccTLDs (e.g. .de) have no public RDAP service.

## User-supplied related domains (domainfinder)

- **Inputs:** domainfinder's JSON output (`--domainfinder`, only `owned` domains scoring at least 70 (`--domainfinder-min-score`), with their RDAP registrant, registration contacts and certificate organisation), and plain domain lists (`--related-domains`, `--related-domain`).
- **Seed domain:** for the domain being analysed, domainfinder's GLEIF match and the organisation named by the domain's own registration or certificate (`seed_fingerprint.org_names`) are weak resolution anchors (METHODOLOGY section 2).
- **Earlier scans** (`--ownership-history FILE`, optional): JSON with the registrants and certificate organisations that whoever scans the same companies repeatedly saw before: `{"format": 1, "domains": {"example.com": [{"kind": "registrant", "organisation": "…", "seen": "2026-05-01"}, {"kind": "certificate", "organisation": "…", "seen": "2026-05-01", "valid_until": "2027-01-31"}]}}`. Used only for a domain about which today's sources name no organisation. The rules are in [METHODOLOGY.md](METHODOLOGY.md), section 7.
- **Trust:** the domains are taken as belonging to the group without re-verification. The organisation names on them are evidence only through the rules in METHODOLOGY section 7: tier B for subsidiary claims, and attribution of domains.
- **Lookups:** RDAP registrant for plain-list domains (capped), and GLEIF name searches for organisations named on related domains (capped).

## CMS "All Owners" (US healthcare providers)

- **API:** `https://data.cms.gov/data-api/v1/dataset/{uuid}/data` (no key), with CONTAINS filters on the owner or provider name. Datasets: Hospital, Skilled Nursing Facility, Home Health Agency, Hospice, FQHC and Rural Health Clinic "All Owners" (stable "latest" UUIDs, in `src/structurefinder/sources/cms.py`).
- **Content:** for every Medicare-enrolled provider, each organisation or person with a 5%-or-greater direct or indirect ownership interest, the percentage, and owner-type flags (holding company, private equity, REIT…). Identifiers are PECOS associate IDs.
- **Used for:**
  - providers owned by the entity: above 50% is tier A; a role without a percentage is tier B;
  - organisation owners of the entity if it is an enrolled provider (parents).
- **Not used:** the same files list security and mortgage interests (lenders), managing control, directors, officers and trustees, also with percentages. None of these is ownership. A limited partnership interest is tier B at any percentage. A public body (hospital district, hospital authority, county) is never a subsidiary: it holds the licence of a home that a company runs, and the stake listed is in the home.
- **Updates:** monthly (hospitals, nursing facilities) or quarterly (others).

## Running several processes at once

Rate limits are kept per process. When several structurefinder processes run side by side (batch or regression runs), set `STRUCTUREFINDER_RATE_SHARE` to the number of processes, so that together they stay within each host's limit (e.g. SEC's 10 requests per second). `STRUCTUREFINDER_SEC_RATE_SHARE` sets a separate share for the SEC hosts only (default: the general share), for when another tool queries SEC at the same time: SEC's limit applies per user across all tools. `tools/regress.py` sets both automatically; while a domainfinder run is in progress it triples the SEC share, because domainfinder makes its own SEC requests at about two thirds of SEC's limit.

## IRS Form 990 Schedule R (US non-profits)

- **EIN from Wikidata:** a single-valued Wikidata EIN (P1297) is used directly, so non-profits whose common name differs from their legal name ("Example University" / "President and Fellows of Example College") need no name search.

- **Name → EIN:** ProPublica Nonprofit Explorer search API, `https://projects.propublica.org/nonprofits/api/v2/search.json?q=…` (no key). Used only when exactly one organisation has the entity's exact legal name. ProPublica's state is the mailing address, not the state of incorporation, so it is never used to choose between same-named organisations. An EIN already known from SEC is used directly. ProPublica's XML download pages are disallowed for robots and are **not** used.
- **EIN → filing:** the IRS yearly e-file index `https://apps.irs.gov/pub/epostcard/990/xml/{year}/index_{year}.csv` (~60–90 MB). It is downloaded once into the cache directory (`irs990/`) and refreshed after a week; the latest `990` return for the EIN in the current or the two previous years' index is used. Needs the disk cache (skipped with `--no-cache`).
- **Filing XML:** read out of the IRS monthly batch ZIP (`…/{year}/{XML_BATCH_ID}.zip`, often several GB) with HTTP range requests: the ZIP's central directory, then only that return's `{OBJECT_ID}_public.xml`. A run reads a few hundred KB, not the archive.
- **Used for (tier A, subsidiaries only):** Part I disregarded entities; Part II related tax-exempt organisations flagged as *controlled*; Part III related partnerships and Part IV related corporations/trusts that are flagged as controlled or owned above 50%. Related organisations that are not controlled (sister organisations, minority stakes, parents) are ignored. Rows naming another direct controlling entity are reported as indirect.
- **Not covered:** Form 990-EZ/990-PF filers (no Schedule R), organisations not required to file (e.g. churches), and parent lookups (Schedule R has no "controls the filer" flag).
- **Opt out:** `--no-irs990`.
- **Updates:** the IRS publishes new batches monthly; returns appear months after the tax year ends.

## SAM.gov Entity Management API (optional)

- **API:** `GET https://api.sam.gov/entity-information/v4/entities?api_key=…&legalBusinessName=…&includeSections=entityRegistration,coreData,integrityInformation&registrationStatus=A`. Needs a free SAM.gov account and public API key: `--sam-key` / `STRUCTUREFINDER_SAM_KEY`. **Dormant without one.** If the key may not read `integrityInformation`, the request is repeated once without it.
- **Content:** each registration's legal business name, UEI, CAGE code and address, and the immediate and highest-level owner the registrant reports (FAR 52.204-17 / 52.212-3): `integrityInformation.corporateRelationships.immediateOwner` / `highestOwner` (legal name, CAGE), or `coreData.entityHierarchyInformation.immediateParentEntity` / `ultimateParentEntity` (legal name, UEI), whichever is present.
- **Used for (tier B, parents only):** owners stated by active registrations whose legal business name is exactly the entity's, in a compatible jurisdiction. If the registrations name different owners at the same level, none is used. A public key cannot search by owner, so subsidiaries are not available.
- **Limits:** a non-federal personal key without a SAM.gov role allows **10 requests per day** (1,000 with a role). A run makes one request (two if the integrity section is refused), and answers are cached in `sam_entities.json` in the cache directory for 30 days. The key is never written to the cache, and it is masked in log output.
- **Caveat:** the response layout follows GSA's published documentation; it has not been tested here against a live key.

## Norway: Brønnøysund registers and the shareholder register

- **Enhetsregisteret API** (no key): `https://data.brreg.no/enhetsregisteret/api/enheter?navn=…` and `…/enheter/{orgnr}`. Gives the organisation number, legal name, former names (`historiskeNavn`), stated website (`hjemmeside`) and bankruptcy/winding-up flags. It holds **no ownership data**. It is used to identify a Norwegian entity exactly (the unique active entity with its exact legal name), and to add the current name, former names and stated website of its Norwegian subsidiaries (up to 50 lookups per run).
- **Aksjonærregisteret** (Norwegian Tax Administration): all shareholders of every Norwegian AS/ASA at year end, with share counts per share class. It has no open API, so it is read from a **local file** (`--norway-shareholders` / `STRUCTUREFINDER_NO_SHAREHOLDERS`, .csv or .zip). Columns are recognised by their Norwegian headers (`Orgnr`, `Selskap`, `Aksjeklasse`, `Navn aksjonær`, `Fødselsår/orgnr`, `Landkode`, `Antall aksjer`, `Antall aksjer selskap`); `;` or `,` delimiters.
- **Used for (tier A):** shareholders holding more than 50% of all shares (classes added together) become parents. Companies in which the entity holds more than 50% become direct subsidiaries. Only Norwegian entities (jurisdiction `NO`) are looked up; one level only.
- **Caveat:** the register is a year-end snapshot, so it can be up to about 18 months old.

## Denmark: CVR legal-owner register (optional)

- **Access:** `POST http://distribution.virk.dk/cvr-permanent/virksomhed/_search` (Elasticsearch) with HTTP basic authentication. Credentials are free on request from the Danish Business Authority ("CVR system-til-system adgang"): `--cvr-user` / `--cvr-password` or `STRUCTUREFINDER_CVR_USER` / `STRUCTUREFINDER_CVR_PASSWORD`. **Dormant without them.** The service offers **plain HTTP only**, so the credentials are sent unencrypted.
- **Content:** legal owners with at least 5% of capital or votes (`EJERREGISTER`), the stake given as the lower bound of a band (5, 10, 15, 20, 25, 33.33, 50, 66.67, 90, 100%), with validity periods.
- **Used for:** current owners of a Danish entity (identified by CVR number or a unique exact name), and companies in which it is a current legal owner. A band starting above 50% (66.67% or more) is tier A. The 50–66.67% band is tier B, because it may be exactly 50%. Personal owners are ignored.
- **Caveat:** the document layout follows the CVR data model as published. It has not been tested here against live credentials.

## FCC ULS ownership disclosures (telecoms)

- **File:** `https://data.fcc.gov/download/pub/uls/complete/owner.zip` (~7 MB, pipe-delimited, refreshed weekly by the FCC), downloaded into the cache directory (`fcc/owner.zip`) and refreshed after a week. Needs the disk cache. Opt out with `--no-fcc`.
- **Content:** Form 602 (wireless licensees) and Form 175 (auction applicants) ownership disclosures: interest holders of 10% or more in the filer with their percentage (`D` records), FCC-regulated businesses of the filer (`F`) and of each holder (`H`) with percentages, and the filing itself (`O`). Holders and businesses carry FCC Registration Numbers (FRNs).
- **Layout:** the FCC's definitions page refuses automated clients, so the field positions were **inferred from the data**: the record links resolve 100% (every `H` holder FRN appears in its filing's `D` records). The positions used are documented in `src/structurefinder/sources/fcc.py`. Because the meaning of the percentage fields could not be checked against the official definition, all FCC evidence is **tier B**.
- **Used for:** the entity is found by exact name among filers and entity holders (one FRN only). Interests above 50% in its current filing give parents (entity holders only, never individuals). Businesses in which it holds above 50%, and filers in which it is a holder above 50%, give subsidiaries. Disclosed interests may be indirect, so the level is "unspecified". Only current (`C`) filings made in the last five years, the latest per filer, are used.

## FINRA BrokerCheck (broker-dealers)

- **API:** the JSON endpoints behind the BrokerCheck website: `https://api.brokercheck.finra.org/search/firm?query=…` and `…/search/firm/{CRD}` (no key). Kept to one request per second.
- **Terms of use:** FINRA permits BrokerCheck to be used for investor protection, academic, compliance and regulatory purposes only. The project owner's use (compliance and regulatory) qualifies. Anyone else must confirm their use does too, or run with `--no-brokercheck`.
- **Content:** a firm's direct owners (Form BD Schedule A) and indirect owners (Schedule B), with position titles but no percentages. Officers and directors appear in the same list.
- **Used for (tier B, parents only):** organisation owners (names in the "LAST, FIRST" form of individuals are dropped) whose position is an ownership position (shareholder, member, owner, partner…), of the unique active firm with the entity's exact name and a compatible state of formation.

## FERC Form 1 via PUDL (electric utilities, optional)

- **File:** Catalyst Cooperative's PUDL conversion of FERC's XBRL filings, `ferc1_xbrl.sqlite` (CC-BY-4.0): download `https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/stable/ferc1_xbrl.sqlite.zip` (~250 MB) and unzip it (~2 GB). Then pass it with `--ferc1-db` / `STRUCTUREFINDER_FERC1_DB`. **Dormant without it.** It is opened read-only.
- **Tables:** `identification_001_duration` (respondent legal name, LEI, report year); `corporations_controlled_by_respondent_103_duration` and `_instant` (companies the respondent controls, kind of business, voting stock owned); `control_over_respondent_102_duration` (free-text statement of who controls the respondent).
- **Used for:**
  - schedule 103 of the entity's latest filing: more than 50% of voting stock is a tier-A subsidiary, no percentage tier B, 50% or less ignored;
  - the entity's control statement corroborates parents found by other sources (tier B) when it names them next to a control word;
  - respondents filed in the last three years whose control statement names the entity (with its legal form, not as the start of a longer name such as "… Holdco, LLC") next to a control word and refers to the respondent become tier-B subsidiaries, with the respondent's LEI where reported. Sentences mentioning a stake of 50% or less, or a joint venture, are ignored.
- The entity is matched to a respondent by LEI, or by a unique exact legal name.

## LSEG Open PermID (optional)

- **API:** record matching, `POST https://api-eit.refinitiv.com/permid/match`. Needs a free API token: `--permid-key` / `STRUCTUREFINDER_PERMID_KEY`. **Dormant without one.**
- **Used for:** corroborating a fuzzy name match only. Two names that resolve to the same PermID with an "Excellent" match (≥ 0.9) are the same organisation. Open PermID has **no parent/subsidiary data**.
- **Limits:** the free tier allows about 5,000 matched records per token, so results are cached on disk and only names in fuzzy candidate pairs are sent. The licence is CC-BY 4.0.
- **Caveat:** the request layout follows LSEG's published tutorial. It has not been tested here against a live token.

## Sources deliberately not used

- Professional-networking sites, start-up databases, commercial credit-reference and financial-data providers, and search-engine result pages: terms of service forbid scraping, or the data is paywalled.
- Commercial company-data aggregators: their free API tiers are too restricted for this use.
- Open Ownership register: closed in November 2024. Its republished data is a stale copy of GLEIF and UK PSC data that the tool reads directly.
- NAIC (insurance group codes): blocks automated clients, and its company/group data is a paid product.
- FCC broadcast ownership (Form 323 / LMS): blocks automated clients. (Wireless ownership disclosures in ULS are used; see above.)
- SEC Form ADV owners (Schedules A/B): from 2025 they are available only as per-firm PDFs.
- EIA-860 ownership: records co-ownership of power plants, not corporate control.
- Shared-hosting/DNS/SPF/MX similarity and TLS certificate fields: too prone to false positives (shared providers and MSSPs).
