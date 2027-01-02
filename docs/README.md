# structurefinder

`structurefinder` is a best-effort Python tool that takes a company name and/or root domain and answers two questions:

1. **Is the company a subsidiary of another company?** If so, which one(s).
2. **Is the company a parent of subsidiaries?** If so, which ones, and a **web domain for each subsidiary** where one can be found. If no domain is found, the subsidiary is still listed with the notice *"Domain could not be obtained."* Subsidiaries whose ownership is beyond reasonable doubt (a tier-A source and at least two independent source families) but which have no domain are also collected in a **"needs further research"** list.

When the company belongs to a larger group of the same business (for example, a national operating company of a logistics group), it also **climbs to the top of the group** and lists the group's other members, kept separate from the company's own subsidiaries.

It also lists **brand/product domains** operated by the company itself rather than by a subsidiary, for example the separate app and messaging domains of a social-media company. Each one is confirmed independently, through a shared Microsoft Entra tenant, the domain's registration record (RDAP: registrant organisation, or registration contacts at the company's own domain, phone or head-office address) or the site itself. Domains a service provider runs for its customers and names after them (hosted banking portals, client marketing e-mail, client-branded stores) are listed separately as **client domains**.

It uses only free, publicly available sources: GLEIF, SEC EDGAR, Wikidata, UK Companies House (free API key), the FDIC BankFind API and (optionally, from downloaded files) the Federal Reserve's National Information Center for US banks, CMS ownership data for US healthcare providers, IRS Form 990 Schedule R for US non-profits, SAM.gov owner data for US federal contractors (optional, free key), the Norwegian Brønnøysund registers and shareholder register (the latter from a downloaded file), the Danish CVR legal-owner register (optional, free credentials), FCC wireless ownership disclosures, FINRA BrokerCheck for broker-dealers, FERC Form 1 for electric utilities (from a downloaded PUDL database), the company's own website, Microsoft Entra tenant discovery and RDAP domain registration data.

The tool is **conservative by design**. It is better to omit a real relationship than to report one that does not exist. Every reported relationship carries the evidence behind it. "No parent found" means only that no parent was found with enough evidence, not that the company has none.

Version: **0.32.1**. See the [changelog](CHANGELOG.md).

## Installation

Requires Python 3.10+.

```bash
git clone https://github.com/prisoner881/structurefinder.git
```

```bash
cd structurefinder && pip install .
```

For development (adds pytest):

```bash
pip install -e ".[dev]"
```

## Configuration

| Setting | CLI flag | Environment variable | Needed for |
|---|---|---|---|
| Contact e-mail | `--contact` | `STRUCTUREFINDER_CONTACT` | **SEC EDGAR** (its fair-access policy requires a User-Agent with contact details). Also sent to Wikidata. Without it, SEC sources are skipped. |
| Companies House API key | `--companies-house-key` | `COMPANIES_HOUSE_API_KEY` | UK parent detection via the PSC register. Free key: <https://developer.company-information.service.gov.uk/> |
| FERC Form 1 database | `--ferc1-db` | `STRUCTUREFINDER_FERC1_DB` | Optional, for US electric utilities: PUDL's `ferc1_xbrl.sqlite` (download <https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/stable/ferc1_xbrl.sqlite.zip>, ~250 MB, and unzip, ~2 GB). |
| Norwegian shareholder register | `--norway-shareholders` | `STRUCTUREFINDER_NO_SHAREHOLDERS` | Optional, for Norwegian companies: the Tax Administration's shareholder register (Aksjonærregisteret) as a downloaded .csv/.zip with its Norwegian column headers. Without it, Norwegian entities are still identified by organisation number through the Brønnøysund API (no key). |
| Danish CVR credentials | `--cvr-user`, `--cvr-password` | `STRUCTUREFINDER_CVR_USER`, `STRUCTUREFINDER_CVR_PASSWORD` | Optional, for Danish companies: free system-to-system access to the CVR register, requested from the Danish Business Authority (Erhvervsstyrelsen). **The CVR service only accepts plain HTTP, so these credentials travel unencrypted.** |
| SAM.gov API key | `--sam-key` | `STRUCTUREFINDER_SAM_KEY` | Optional: owners reported by US federal contractors. Free public key from a SAM.gov account (Account Details → Public API Key). Without a role it allows 10 requests/day; answers are cached 30 days. |
| Open PermID token | `--permid-key` | `STRUCTUREFINDER_PERMID_KEY` | Optional: corroborates fuzzy name matches only. |
| Live progress | – | `STRUCTUREFINDER_PROGRESS_DIR` | Optional: a directory in which each run keeps `structurefinder-<pid>.json` up to date while it works. |
| Public-suffix list | – | `STRUCTUREFINDER_SUFFIX_LIST` | Optional: a newer list than the one bundled with tldextract, as a file in publicsuffix.org's format. |
| Federal Reserve NIC data | `--nic-dir` | `STRUCTUREFINDER_NIC_DIR` | Optional, for US banking organisations: a directory holding NIC's bulk files `CSV_ATTRIBUTES_ACTIVE` and `CSV_RELATIONSHIPS` (.csv or .zip), downloaded in a browser from the NIC *Data Download* page (<https://www.ffiec.gov/npw/FinancialReport/DataDownload>). The NIC site blocks automated downloads, so the tool cannot fetch these itself. Refresh them occasionally. |

Responses are cached on disk for 24 hours (`~/.cache/structurefinder`; change with `--cache-dir`, `--cache-ttl` or `--no-cache`). Re-running the same company is fast.

## Usage

**Run [domainfinder](https://github.com/prisoner881/domainfinder) on the company's root domain first, for every company**, and pass its JSON output with `--domainfinder` (see [Related domains](#related-domains-from-domainfinder-and-other-lists)). Its owned domains and its GLEIF match feed entity resolution and subsidiary domains.

```bash
export STRUCTUREFINDER_CONTACT="you@example.com"
```

```bash
domainfinder example.com --json -o df_example.json
```

```bash
structurefinder --domain example.com --domainfinder df_example.json --format text
```

```bash
structurefinder --name "Example Social, Inc." --domain example.com --domainfinder df_example.json --output example.json
```

```bash
structurefinder --name "Example Holdings Inc." --format csv --output example.csv
```

Supplying **both name and domain** gives the most reliable entity resolution. Use the full legal name if you know it (e.g. `--name "Example Aktiengesellschaft"` for an industrial conglomerate known on its website only by its short name): it lets the tool link registry records that the domain alone cannot. A name on its own is accepted only if a second source corroborates it, or if it exactly matches a full legal name, including the legal form (e.g. "Inc."), that appears once in GLEIF.

Example text output for a social-media company (abridged; names, domains and identifiers are placeholders):

```
Entity: Example Social, Inc. [US-DE]
  identifiers: lei=<LEI>, cik=<CIK>, wikidata=<QID>
  domains: example.com

1. Is it a subsidiary? NO EVIDENCE  (no_parent_reported)
   GLEIF direct-parent reporting exception: NO_KNOWN_PERSON

2. Is it a parent? YES  (14 subsidiaries)
   - Example Photos, LLC [US-DE]  (unspecified; confidence high)
       domain: examplephotos.example
       evidence: sec[A]; wikidata[B]
   - Example Social Holdings, LLC [US-DE]  (unspecified; confidence high)
       domain: Domain could not be obtained.
       evidence: sec[A]
   ...

3. Brand/product domains operated by the entity itself: 17
   - examplechat.example  (Example Chat; confidence high)
       verified by: domain registered to Example Social, Inc. (RDAP)
   - examplevr.example  (Example VR; confidence high)
       verified by: same Microsoft Entra tenant as the analysed entity's domain
   ...
```

For a company inside a larger group, a "2b. Group" section follows the subsidiaries (here for a national operating company of a logistics group):

```
2b. Group: the entity belongs to the Example Logistics Group group  (7 further group members)
   climbed to Example Logistics Group: ultimate parent of Example Logistics International GmbH (high confidence; shares the name 'example logistics')
   Group members are subsidiaries of the group top; the sources do not say whether each one
   sits under the analysed entity or beside it.
   - Example Express (India) Limited  (unspecified; confidence high)
       domain: exampleexpress.example
   ...
```

### Related domains from domainfinder (and other lists)

**Run domainfinder first, for every company**, and pass the mapped domains in: structurefinder doesn't re-check ownership. It works out which legal entity runs each domain, and uses domains registered to unfamiliar organisations as leads for subsidiaries. The intended pipeline:

1. domainfinder on the root domain (plus any attested domains);
2. Hypermass on domainfinder's results; its "other domains" go back through domainfinder as candidates;
3. structurefinder with both domainfinder result files:

```bash
structurefinder --domain example.com --domainfinder df_run1.json --domainfinder df_run2.json -f text
```

Only domainfinder's **owned** domains with a score of at least 70 are used (`--domainfinder-min-score` changes the threshold; `needs_review` is always ignored). Plain lists work too (`--related-domains FILE`, `--related-domain a.com,b.com`), with registrants looked up via RDAP. A domain registered to an organisation that no other source confirms as a subsidiary stays in the *unconfirmed* list: domain ownership counts as one weaker (tier-B) source, never as proof on its own.

### Options

| Option | Meaning |
|---|---|
| `-n, --name` | Company name (ideally the full legal name) |
| `-d, --domain` | Company root domain (URLs and subdomains are reduced to the registrable domain) |
| `-f, --format` | `json` (default), `text` or `csv` |
| `-o, --output` | Write to a file instead of stdout |
| `--show-unconfirmed` | Also list claims that did not meet the evidence threshold, clearly marked as unconfirmed |
| `--no-domain-guessing` | Use only stated websites for subsidiary domains |
| `--max-domain-lookups N` | Limit domain guessing to N organisations (default 250). Any beyond the limit are reported with a "not attempted" notice. |
| `--no-brand-domains` | Skip the search for brand/product domains operated by the company itself |
| `--max-brand-lookups N` | Verify at most N candidate brand domains (default 100) |
| `--domainfinder FILE` | domainfinder JSON output (`-o results.json`); repeatable |
| `--domainfinder-min-score N` | Only use domainfinder owned domains scoring at least N (default 70) |
| `--related-domains FILE` / `--related-domain LIST` | Plain lists of the group's domains; repeatable |
| `--ownership-history FILE` | Who held the company's domains according to earlier scans; fills gaps only ([SOURCES.md](SOURCES.md)) |
| `--max-related-lookups N` / `--max-related-orgs N` | Limits for RDAP lookups on plain-list domains (300) and GLEIF checks of organisations named on them (40) |
| `--max-tenant-references N` | Related domains whose Microsoft Entra tenant is used as a reference point for domain verification (150) |
| `--norway-shareholders FILE` | Norwegian shareholder register file (Aksjonærregisteret, .csv or .zip) for Norwegian entities (env `STRUCTUREFINDER_NO_SHAREHOLDERS`) |
| `--cvr-user USER` / `--cvr-password PW` | Danish CVR system-to-system credentials; dormant without them (env `STRUCTUREFINDER_CVR_USER` / `STRUCTUREFINDER_CVR_PASSWORD`) |
| `--sam-key KEY` | SAM.gov public API key: immediate/highest owners reported by US federal contractors; dormant without a key (env `STRUCTUREFINDER_SAM_KEY`) |
| `--permid-key KEY` | Open PermID token; only used to corroborate fuzzy name matches (env `STRUCTUREFINDER_PERMID_KEY`) |
| `--max-identifier-lookups N` | GLEIF lookups giving name-only organisations an LEI (default 60) |
| `--no-irs990` | Skip IRS Form 990 Schedule R (US non-profits). The first non-profit run downloads the IRS yearly index (~60–90 MB), cached for a week |
| `--no-group` | Don't climb to the top of the entity's group (same business only) to collect group members |
| `--max-group-depth N` | Climb at most N parent levels (default 3) |
| `--no-fcc` | Skip FCC ULS ownership disclosures (weekly ~7 MB bulk file) |
| `--no-brokercheck` | Skip FINRA BrokerCheck. FINRA allows BrokerCheck only for investor protection, academic, compliance and regulatory use: disable it if your use is not one of these |
| `--ferc1-db FILE` | PUDL `ferc1_xbrl.sqlite` (FERC Form 1) for US electric utilities (env `STRUCTUREFINDER_FERC1_DB`) |
| `--nic-dir DIR` | Read Federal Reserve NIC bulk files from DIR (see Configuration) |
| `--no-reverse-sec` | Skip the SEC full-text search for registrants that list the company as a subsidiary |
| `--workers N` | Parallel workers for domain verification (default 12) |
| `-v` / `-vv` | Progress / debug logging (including every HTTP request) to stderr |

Exit codes: `0` when the entity was resolved, `2` for a usage error, and `3` when the entity was unresolved or ambiguous. Output is still written in the last case.

## Shared source cache (used by default)

When [sourcecache](https://github.com/prisoner881/sourcecache) is running, structurefinder uses it with no settings: at start-up it asks sourcecache's admin port (`http://127.0.0.1:8099/discover`) for its proxy, web port and CA certificate. Lookups at public sources then go through its proxy and company websites through its web port, and structurefinder keeps no disk cache of its own. When it is not running, everything is asked directly and the disk cache is used. `-v` shows which (`source cache: ...`). `--no-source-cache` or `STRUCTUREFINDER_SOURCE_CACHE=off` turns it off; `STRUCTUREFINDER_SOURCE_CACHE=<url>` names another discovery address; addresses given by hand (below) win.

**`--fresh`** (`STRUCTUREFINDER_FRESH=1`): for an organization that has just been bought or sold, merged or renamed. sourcecache fetches again every answer this run needs, even unexpired ones, keeps the new ones and serves them (the run's start time goes with every request through it). Repeats later in the run, and other tools, get the new copies.

By hand, for example with sourcecache elsewhere:

```
structurefinder --domain example.com --source-proxy http://127.0.0.1:3128 --source-ca /path/to/sourcecache-ca.pem
```

(or `STRUCTUREFINDER_SOURCE_PROXY` and `STRUCTUREFINDER_SOURCE_CA`). Lookups at public sources (GLEIF, SEC, Wikidata, RDAP, Entra and the others) then go through it. Company websites go through its web port when `--web-proxy http://127.0.0.1:3129` (`STRUCTUREFINDER_WEB_PROXY`) is set, which keeps them for 30 days; without it they are fetched directly. Don't use `HTTPS_PROXY` for this: it would apply to everything. Hosts the cache does not serve are asked directly. With both ports set, `--no-cache` loses nothing: sourcecache keeps every answer and gives an expired one when a fresh lookup fails.

## How it works (short version)

1. **Resolve the entity.** The name/domain is tied to one legal entity using identifiers: LEI, SEC CIK, Wikidata QID and UK company number. Candidates come from Wikidata items whose official website is the domain, the site's own statements (schema.org data, legal name, UK company number) and domainfinder's GLEIF match. Identifiers borrowed from Wikidata are vetted against the registry record they point to. When several companies of one group list the same website, the top of the group is chosen. Missing identifiers are linked by exact legal name (SEC, GLEIF) or by the item's US stock ticker, which also replaces a predecessor's stale SEC CIK. If two or more unrelated candidates remain, the run stops and reports them.
2. **Collect claims** about parents and subsidiaries from every source. Each claim is graded by evidence tier:
   - **A**: authoritative. GLEIF corroborated relationships, SEC Exhibit 21 (Exhibit 8 for 20-F filers), the Companies House PSC register, FDIC and Federal Reserve NIC control records, CMS ownership above 50%, IRS Form 990 Schedule R, the Norwegian and Danish ownership registers, FERC Form 1.
   - **B**: credible but noisy. Wikidata, the company website, GLEIF entity-supplied data, name-based SEC matches, SAM.gov, FCC, BrokerCheck, domain registration.
   - **C**: hints only.
3. **Accept** a relationship only with at least one tier-A source (high confidence), a current self-reported GLEIF relationship, or at least two independent source families at tier B (medium confidence). A single source such as Wikidata on its own is never enough.
4. **Find domains** for accepted relationships. Stated websites come first. Otherwise a few candidate domains are guessed from the name and kept only if verified, for example by sharing the parent's Microsoft Entra tenant, being registered to the parent, or the site naming the parent. Subsidiaries with very strong ownership evidence but no domain are listed for further research.
5. **Find brand/product domains** the company operates itself, including those of merged predecessors. Candidates come from Wikidata, from FDIC merger history for banks, and from the company's current and former names. Each is confirmed independently before it is reported.
6. **Group context.** If the entity has a parent of the same business (a strong link, and a shared name or domain), the tool climbs to the top of the group (at most `--max-group-depth` levels) and lists the group's members.
7. **Related domains.** The domains domainfinder found are attributed to the legal entities that operate them.

More detail:

- [METHODOLOGY.md](METHODOLOGY.md): resolution anchors, evidence tiers, acceptance rules, domain verification.
- [SOURCES.md](SOURCES.md): each data source, what it is used for, rate limits and terms.
- [OUTPUT.md](OUTPUT.md): JSON/CSV output reference.
- [HANDOFF.md](HANDOFF.md): project handoff: current status, working environment, regression workflow, changes with their impact, open work, known limitations and domainfinder issues.

## Known limitations

- Coverage is best for US public companies, companies with an LEI and UK companies. US state registries do not publish ownership, so **small private US companies will usually come back as "none found"**. That is the intended conservative result.
- **Large private companies** (for example, family-owned confectionery, media and industrial conglomerates) have no Exhibit 21 and often no LEI for the group's top company. Their subsidiaries are often known only to Wikidata, which on its own is not enough evidence; such claims appear only with `--show-unconfirmed`.
- Exhibit 21 lists that are scanned images without text cannot be read. A text that runs all names together is read only where nearly every name has a legal form followed by its jurisdiction; otherwise it is skipped, and names it cannot separate with certainty are left out.
- SEC Exhibit 21 lists only *significant* subsidiaries, and GLEIF only covers entities that have an LEI. Neither is a complete list.
- Many subsidiaries (holding companies, finance vehicles) have no website of their own. These are listed with "Domain could not be obtained."
- Brand domains depend on Wikidata listing the brand or on the company's own names. A brand domain whose registrant is hidden by a privacy service, that publishes no usable registration contacts and that isn't in the company's Microsoft Entra tenant, can usually not be confirmed. It is then reported only with `--show-unconfirmed`.
- Domain guessing only tries simple forms (`acmewidgets.com`, `acmewidgets.<country TLD>`, `acme-widgets.com`). Brand domains that differ from the legal name are found only when a source states them.
- Relationships change. Results reflect the sources' latest data, which may lag recent acquisitions and divestitures.

## Running the tests

```bash
python -m pytest
```

The unit tests run offline.

## Development

- Unit tests (offline): `python -m pytest`.
- Regression runs (live sources) over the evaluation corpus in `tools/corpus.json`:
  `python tools/regress.py run OUTDIR`, then `python tools/regress.py diff OLD_OUTDIR NEW_OUTDIR` (lists lost relationships, changed entities and new relationships to review) and `python tools/regress.py report OUTDIR` (summary by NAICS sector). Set `STRUCTUREFINDER_CONTACT`; optionally `SF_DOMAINFINDER` (the domainfinder executable), `SF_CACHE_DIR` and `SF_FERC1_DB`. Every company goes through domainfinder first. Its output is kept, gzipped, in `tools/domainfinder/` so that each company is run only once per domainfinder minor version: `run` produces any missing output (one company at a time) before running structurefinder, produces it again when the stored output was made by an older minor version of domainfinder than the installed one (`SF_DF_REFRESH=0` keeps stored output; domainfinder's SEC source gets `DOMAINFINDER_SEC_USER_AGENT`, taken from `STRUCTUREFINDER_CONTACT` when unset), and skips a company without output. `python tools/regress.py df [--only …] [--sector 53,54,…]` produces missing or outdated output without running structurefinder, so it can run well ahead of `run` (domainfinder runs one at a time across processes); `import-df DIR` stores existing domainfinder JSON files.

