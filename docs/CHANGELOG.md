# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Documentation
- README brought up to date: version line (it still said 0.6.0), domainfinder first in the usage examples, group context, current resolution and acceptance rules, tier-A/B sources, limitations for large private companies and image-only Exhibit 21s. The README's version line is now kept in step with each release (CLAUDE.md).
- The README no longer names specific companies: examples use industry descriptors, reserved example domains and placeholder names and identifiers.

### Regression harness
- `tools/regress.py`: the per-run domainfinder time limit (default one hour) can be raised with `SF_DF_TIMEOUT` (seconds), for the largest groups whose domainfinder runs take longer.
- Corpus: three entries used a domain that only redirects to the company's real root (domainfinder flagged the supplied root as wrong): now `kochinc.com`, `global.toyota` and `tva.com`, so domainfinder runs on the real root. The redirect-resolution path they used to exercise stays covered by unit tests.

## [0.17.7] - 2026-11-29

### Fixed
- **Brand domains lost when a domainfinder file was supplied.** Brand-domain discovery skipped every domain in the domainfinder input, on the assumption that attribution would place it. When attribution could not identify an operator (hidden registrant, no organisation certificate, no redirect), the domain was reported nowhere. A grocery retailer lost 14 of its 15 store-banner domains this way, even though brand-domain verification confirms them through the shared Microsoft Entra tenant. Brand discovery now skips only the supplied domains that attribution placed. A domain it confirms that attribution left *undetermined* is attributed to the entity, giving the verification signals (METHODOLOGY section 7). Domains whose registrant names another organisation are not reassigned.

## [0.17.6] - 2026-11-29

### Fixed
- **Clustering picked the first of several same-named companies.** A record known only by name (an Exhibit 21 entry, a domain registrant) joined the first cluster whose name matched apart from the legal form. In a group with dozens of companies called "<brand> Mobility" in different countries, domains registered to the German "<brand> Mobility GmbH" were attached to a same-named Bulgarian subsidiary, which was then also shown under the German name. When a record matches several clusters, it now joins one only if exactly one shares an identifier with it, has the same jurisdiction, or has the same full name including the legal form, tried in that order. Otherwise it is kept apart (METHODOLOGY section 4).
- Effect on the corpus so far (sectors 11 to 31-33): no lost relationships. Some domains now go to the right subsidiary: a Brazilian registrant's domain goes to that Brazilian subsidiary rather than being listed as a group brand domain. A few records are no longer matched. For example, a Wikidata item that names only "<brand> Rail Services" (country US) matches both a "<brand> Rail Services Corporation" and a "<brand> Rail Services LLC" from the Exhibit 21, so it is no longer merged with either. Its stated website is lost as a result: omitted rather than guessed.

## [0.17.5] - 2026-11-29

### Fixed
- **Subsidiary domains registered centrally by the parent.** With domainfinder input, domains registered to the entity were all attributed to the entity as brand domains, even when named after one specific subsidiary, and domain discovery no longer offered them to subsidiaries (ADM lost the domains of nine subsidiaries, such as admlogistics.com for ADM Logistics, Inc.). Such a domain now goes to the subsidiary it was found for, or to the only subsidiary whose name it is. Related domains still serve as verification reference points.

## [0.17.4] - 2026-11-29

### Removed
- The warning when structurefinder runs without domainfinder output (0.17.3): enforcing the domainfinder-first rule is up to whoever runs the pipeline.

### Changed
- The regression harness keeps domainfinder output in `tools/domainfinder/` (gzipped JSON) instead of `SF_DF_DIR`.

## [0.17.3] - 2026-11-29

### Changed
- **Every company goes through domainfinder first** (project rule). The regression harness produces any missing domainfinder output (one company at a time; `SF_DOMAINFINDER` names the executable) before running structurefinder, and skips a company without it. domainfinder output is kept gzipped in `tools/domainfinder/`, so each company is run only once (`regress.py df`, `regress.py import-df`).

### Added
- Evaluation corpus loop 5: telecoms and hosting providers, US and non-US (Vodafone, Deutsche Telekom, Orange, BT, Telefónica, América Movil, Lumen, Charter, GoDaddy, Akamai, Cloudflare, Rackspace, DigitalOcean, IONOS, OVHcloud, Newfold Digital, Hetzner), plus Worldpay.

## [0.17.2] - 2026-11-29

### Fixed
- **Exhibit 21 section headings** are recognised only when they start with the keyword in its heading form and have at least two words ("Joint ventures and associates", "Equity method investees"). In 0.17.1 entries such as "Columbia Midtown Joint Venture" or "P&L Associates" were taken for headings, and HCA, MetLife, CVS Health and Quest Diagnostics lost the subsidiaries listed after them. A heading that also names subsidiaries ("Subsidiaries, Joint Ventures and Affiliates") keeps its entries.

### Changed
- **Redirected domains:** if several companies list the domain itself and the domain redirects to another site, the organisations listing the redirect target join the candidates and the top-of-group rule is tried again. It must choose one of them (kochind.com → kochinc.com: Koch, Inc. above the Koch subsidiaries that still list kochind.com).

## [0.17.1] - 2026-11-29

### Fixed
- **The last-resort domain-label match** (a name without "International", "Group"…) now runs only after the top-of-group rule, and never picks a candidate whose parent is among the candidates. In 0.17.0 it chose ADM International Sarl for adm.com.
- **Exhibit 21/8 parsing:** a leading row-number column ("1.", "(12)") is no longer read as the company name (BHP's Exhibit 8 gave no entries).
- **Exhibit 21/8 parsing:** sections for joint ventures, joint operations, associates and equity-accounted or unconsolidated investments are skipped, so these entities are not reported as subsidiaries.

## [0.17.0] - 2026-11-29

### Added
- **SEC linking by stock ticker.** A Wikidata item's current ticker on NYSE, Nasdaq or NYSE American is looked up in SEC's ticker file. If exactly one ticker leads to a registrant named like the item, the entity gets that CIK (Nutrien, Chipotle). A CIK that is no longer exchange-listed is replaced by the listed registrant's (Cushman & Wakefield, Inc. → Cushman & Wakefield Ltd.); an LEI inconsistent with the new registrant is dropped and looked up again.
- Evaluation corpus loop 4: 22 privately held companies (Koch, Mars, SC Johnson, Cox, Hearst, Bertelsmann, LEGO, Red Bull, Schwarz Group and others). These are harder cases: little or no SEC data, and brands that are often divisions rather than subsidiaries. Each entry carries an `expect` answer key of known subsidiaries, brands or a known parent.

### Changed
- **Top of group:** candidates whose LEI record GLEIF has retired (merged or dissolved companies whose Wikidata items still list the domain) are set aside (adm.com: ADM Mainz GmbH no longer blocks Archer-Daniels-Midland).
- **Domain-label tie-break:** the label may carry a trailing corporate word ("exeloncorp" → Exelon); as a last resort the candidate's name may drop "Holdings", "Group", "International" or "Worldwide" (mgmresorts.com → MGM Resorts International).
- **Same-named candidates** are merged even if Wikidata makes them each other's parent, since such statements contradict each other (a duplicate "ManpowerGroup" item). Top-of-group selection still treats such a cycle as ambiguous.
- **A copyright line alone** resolves the entity when the holder is named like the domain and is an exchange-listed SEC registrant of exactly that name (pultegroup.com).
- **Identifier vetting** treats the Dutch royal designation "Koninklijke" as optional in otherwise identical legal names (Ahold Delhaize).

## [0.16.1] - 2026-11-28

### Fixed
- **Reverted the SEC jurisdiction change from 0.16.0.** Filers incorporated outside the US again get no jurisdiction from SEC. Wikidata's country is the head office, so SLB (US head office, incorporated in Curaçao) lost its SEC CIK in identifier vetting, and with it its Exhibit 21 subsidiaries. The same would have hit other US-based companies incorporated in Ireland, Switzerland or Bermuda.

## [0.16.0] - 2026-11-28

### Added
- **GLEIF linking by exact legal name.** An entity resolved without an LEI gets one if exactly one live GLEIF record carries one of its exact legal names and has a compatible jurisdiction. The names searched include the Wikidata item's legal-name aliases that share its first word ("Siemens AG" for the item "Siemens"). An entity with an SEC CIK is looked up by its SEC name only.
- **SEC filers incorporated outside the US** get the jurisdiction SEC records ("Ireland", "Bermuda") instead of none.
- Evaluation corpus loop 3: 65 new companies, three or four per NAICS sector (231 in total).

### Changed
- **Identifier vetting** accepts:
  - an identical full legal name, legal form included, even when the recorded countries differ (Wikidata's head-office country vs the place of incorporation: Bunge Limited);
  - the same words in another order, with the legal form on both sides (SEC's "HORTON D R INC");
  - a record named like the domain apart from trailing holding words ("Leidos Holdings, Inc." for leidos.com, "KKR & Co. Inc." for kkr.com).
- **The domain-label tie-break ignores punctuation** and reads "&" as "and" or drops it, so "AT&T" matches att.com.
- **The top-of-group rule tolerates same-named records that lack a parent link.** Examples are foreign subsidiaries that report no parent to GLEIF, such as Cargill SLU. This applies only when the top has an LEI or CIK, at least one candidate is recorded below it, and such records do not outnumber the linked ones.
- Display names prefer Latin script (Toyota instead of its Japanese legal name).

## [0.15.2] - 2026-11-28

### Fixed
- **Same-named candidates linked by ownership are not merged.** In 0.15.0, maersk.com moved from the group ("Maersk") to its subsidiary Maersk A/S; the top-of-group rule decides such cases again.

### Added
- Evaluation corpus loop 2: 67 new companies, three or four per NAICS sector, weighted towards US and multinational organisations.

## [0.15.1] - 2026-11-28

### Fixed
- **Regression in 0.15.0: Exhibit 21 tables were destroyed when a filing wrapped them in an inline-block container.** The new handling of PDF-converted pages unwrapped every element styled `display:inline…`. Only leaf elements (spacers between words) are unwrapped now. The regression corpus caught it: the subsidiary lists of 54 companies had shrunk, for example Accenture from 659 to 26 and AES from 1,570 to 18.
- Column headings such as "Company and country of incorporation" are no longer read as subsidiaries (Rio Tinto).

## [0.15.0] - 2026-11-28

### Added
- **Product/service operators.** A product or service item listing the domain leads to its single operator/owner/developer. netflix.com now resolves to Netflix, Inc., not Netflix International B.V.
- **The website's own name as a Wikidata search term** (og:site_name, application-name, schema.org name), used when nothing else was found, with the item's website required to be on the domain. kp.org → Kaiser Permanente, chosen as the top of the group over its medical centres.
- **Same-named label candidates are merged** ("Instagram" and "Instagram, Inc."), so the domain-label tie-break still applies.

### Fixed
- **Exhibit 21 documents converted from PDF** (absolutely positioned blocks with spacer elements between words) are read row by row. Names were cut apart before ("Foods, Inc." instead of "Cal-Maine Foods, Inc."); Cal-Maine now gets 14 complete entries with jurisdictions and percentages.
- **The 0.14.0 label search no longer makes harvard.edu ambiguous.** When exact-URL candidates exist, only items named like the domain label are added.

## [0.14.0] - 2026-11-28

Fixes for general failure patterns found in loop 1 of the corpus evaluation (66 new companies, 20 NAICS sectors).

### Changed
- **Wikidata identifier vetting** also accepts an LEI or CIK whose record bears one of the item's own legal-name aliases, or is named exactly like the input domain; jurisdictions must still agree. Previously the identifiers of 3M, FedEx, The Goldman Sachs Group and Cal-Maine Foods were discarded, leaving them without subsidiaries.
- **Wikidata items are also found by domain label** when another item already lists the domain exactly. Previously netflix.com resolved to Netflix International B.V., because Netflix, Inc.'s website is recorded on a subdomain.
- **Redirected domains:** if no item lists the input domain and the whole site redirects elsewhere, items listing the redirect target are used (kp.org → kaiserpermanente.org).

### Added
- **US EIN from Wikidata (P1297)**, single-valued only, used for the IRS Form 990 lookup without name matching (Harvard, American Red Cross, YMCA, United Way).

## [0.13.1] - 2026-11-28

### Added
- `STRUCTUREFINDER_RATE_SHARE=N`: when N processes run side by side, each keeps to 1/N of every host's rate limit, so together they stay within it. `tools/regress.py` sets it to its worker count.
- Evaluation corpus extended with loop 1: 66 new companies, three or four from each of the 20 NAICS sectors (public, private, foreign, non-profit and government organisations).

## [0.13.0] - 2026-11-28

### Added
- **Small private companies identified from their own website.** If the site's schema.org `name` and its copyright line agree on a legal name, and exactly one GLEIF or SEC record has that exact name, the domain resolves to it. A copyright line alone still never does. Example: fishinco.com → THE FISHIN' COMPANY (LEI 549300KNWTFD13X3D218), previously unresolved.
- **Regression harness** `tools/regress.py` with the evaluation corpus `tools/corpus.json` (34 companies across NAICS sectors). It runs the corpus, keeps a snapshot per company, and diffs snapshots, flagging lost relationships and changed entities.

### Fixed
- HTML escapes in schema.org text are decoded ("The Fishin&#039; Co.").
- Every spelling of a website-stated legal name is searched in GLEIF/SEC, not only the first.
- The top-of-group note no longer says a name extends the top's legal name when it extends another of its names.

### Verified (0.12.0 tie-break, live)
- broadcom.com → Broadcom Inc. (above Broadcom Corporation and its Canadian, Irish and UK companies).
- aa.com → American Airlines Group.
- verizon.com → Verizon Communications.
- lung.org → American Lung Association.

## [0.12.0] - 2026-11-28

### Added
- **Top-of-group tie-break in entity resolution.** When several companies of one group list the same website, the top of the group is chosen instead of reporting the domain as ambiguous (METHODOLOGY section 2; anchor `domain:top-of-group`).
  - The other candidates must be below it: transitively, through GLEIF parent relationships, Wikidata parent/subsidiary/controlling-owner statements, or its Exhibit 21. A combined Exhibit 21 shared by two candidates doesn't count.
  - Alternatively, another candidate may be a record without an LEI or CIK whose name extends the top's distinctive name.
  - Exactly one candidate may qualify; anything else stays ambiguous.

## [0.11.1] - 2026-11-28

### Fixed
- **A parent reported as a subsidiary.** United Airlines, Inc. files a combined 10-K with United Airlines Holdings, Inc., whose Exhibit 21 starts with the holding company itself, so the holding company was reported as a high-confidence *subsidiary* of United Airlines, Inc. An organisation accepted as the entity's parent is now never also accepted as its subsidiary.

## [0.11.0] - 2026-11-28

### Added
- **Group context.** structurefinder climbs from the analysed entity to the top of its group and reports the top's subsidiaries as **group members**, in a separate `group` section; the entity selection is unchanged (METHODOLOGY section 7a).
  - It climbs only along a strong link (tier A, or GLEIF ultimate parent) to a parent of the same business (shared distinctive name or website domain), never to a government, fund or financial investor, and at most 3 levels (`--max-group-depth`).
  - Group members get domains (separate budget of 100 lookups, no guessing for branch offices). The group top's names and domains count as the group's for domain verification.
  - Related domains operated by a group member are attributed `group`. Unconfirmed subsidiary claims that are confirmed group members are annotated.
  - `--no-group` turns it off.
  - Dell: dell.com still resolves to Dell Inc. (0 own subsidiaries), and now also reports the Dell Technologies group with 244 members.

## [0.10.3] - 2026-11-28

### Fixed
- **Wikidata identifier vetting** accepts names that are identical apart from spacing, legal form included. Wikidata's "ExxonMobil Corporation" against SEC/GLEIF's "Exxon Mobil Corporation" had caused ExxonMobil's CIK and LEI to be discarded, leaving it with no subsidiaries. Without a legal form on both sides, such names still don't count.

## [0.10.2] - 2026-11-28

### Fixed
- ProPublica's "no organisation found" answer (HTTP 404) is no longer reported as an `irs990` source error (seen for King & Spalding).

## [0.10.1] - 2026-11-28

### Fixed
- **Reverse Exhibit 21 search and combined reports.** A combined annual report, filed jointly by a holding company and its subsidiary (e.g. Consolidated Edison, Inc. and Consolidated Edison Company of New York), lists the holding company's subsidiaries. It was read as the subsidiary listing its own parent as a subsidiary. Exhibits from filings the entity itself co-filed are now skipped.
- **FERC control statements** were split into sentences after abbreviations such as "Inc." and "Co.", which cut "Consolidated Edison, Inc. (CEI) was established as the holding company for …" in two and lost the match.
- **IRS Form 990 EIN lookup** no longer uses ProPublica's state to choose between organisations with the same name. That state is the mailing address, not the state of incorporation: for example, it excluded the American Cancer Society (incorporated in New York, based in Georgia).

## [0.10.0] - 2026-11-28

### Added
- **FCC ULS ownership disclosures** (Forms 602/175; weekly bulk file, no key; new source family `fcc`, opt out with `--no-fcc`).
  - Interests above 50% in current filings from the last five years give parents and subsidiaries.
  - They are tier B, because the record layout had to be inferred from the data (the FCC's definitions page refuses automated clients).
  - Xcel Energy: FCC corroborates four utility subsidiaries. Verizon: 14 subsidiaries are confirmed by FCC and SEC together; 163 FCC-only ones stay unconfirmed.
- **FINRA BrokerCheck** owners of broker-dealers (new source family `brokercheck`, tier B, parents only; opt out with `--no-brokercheck`).
  - Enabled for compliance and regulatory use, which FINRA's terms allow; the condition is documented.
  - E.g. Charles Schwab & Co. → Schwab Holdings; Goldman Sachs & Co. LLC → The Goldman Sachs Group.
- **FERC Form 1 via PUDL** for US electric utilities (`--ferc1-db`, local SQLite, dormant without it; new source family `ferc`).
  - Schedule 103 (corporations controlled, voting stock above 50%) is tier A.
  - Schedule 102 control statements are matched by name as tier-B evidence: they corroborate parents, and find utilities controlled by the entity (with their LEIs), e.g. Black Hills, Southern Company, Xcel and AEP subsidiaries.
- Polite request intervals for BrokerCheck, SAM.gov, Brreg, ProPublica and the IRS.

## [0.9.0] - 2026-11-28

### Added
- **Norway** (new source family `no_register`).
  - The Brønnøysund **Enhetsregisteret API** (no key) identifies Norwegian entities by organisation number (unique exact legal name). It also supplies the name, former names and stated website of their Norwegian subsidiaries.
  - The **shareholder register** (Aksjonærregisteret) is read from a local file (`--norway-shareholders`). Holdings above 50% of all shares give tier-A parents and direct subsidiaries.
  - Equinor ASA now resolves with its organisation number 923609016.
- **Denmark: CVR legal-owner register** (`--cvr-user` / `--cvr-password`, dormant without credentials; new source family `dk_cvr`). Stakes in a band starting above 50% are tier A; the 50–66.67% band is tier B.
- **New identifiers** `no_orgnr` and `dk_cvr` in JSON and CSV output.

### Fixed
- SEC's placeholder EIN `000000000` (foreign filers) is no longer recorded as an identifier.

## [0.8.0] - 2026-11-28

### Added
- **SAM.gov Entity Management API** (optional; `--sam-key` / `STRUCTUREFINDER_SAM_KEY`, dormant without a key; new source family `sam`).
  - Reads the immediate and highest-level owner reported by active registrations with the entity's exact legal name. These are tier-B parent claims (self-reported), so they need a second source family, or a current GLEIF link, to be accepted.
  - Registrations that disagree on the owner are ignored, with a warning.
  - Because non-federal keys allow 10 requests a day, a run makes at most two requests and answers are cached for 30 days; the key is never cached.

### Changed
- API keys passed in query strings are masked in log and error output.

## [0.7.0] - 2026-11-28

### Added
- **IRS Form 990 Schedule R** for US non-profits (no key; new source family `irs990`).
  - The entity's EIN comes from SEC, or from ProPublica's Nonprofit Explorer search when exactly one organisation has its exact legal name.
  - The latest Form 990 is found in the IRS yearly e-file index (downloaded once, cached for a week), and its XML is read out of the multi-GB IRS batch ZIP with HTTP range requests.
  - Organisations the filer controls are tier-A subsidiaries: disregarded entities (Part I), controlled tax-exempt organisations (Part II), and partnerships/corporations it controls or owns above 50% (Parts III–IV). Non-controlled related organisations are ignored.
  - Robert Morris University: RMC Colonial Corporation (100% owned).
  - `--no-irs990` turns it off.
- **EIN identifier** (`ein`) on organisations, taken from SEC submissions and Schedule R, shown in JSON and CSV output.

### Changed
- The HTTP cache key includes the `Range` header.

## [0.6.0] - 2026-11-28

### Added
- **CMS "All Owners" data** (data.cms.gov, no key) for US healthcare providers: hospitals, skilled nursing facilities, home health agencies, hospices, FQHCs and rural health clinics.
  - Providers in which the entity holds a stated ownership interest **above 50%** become tier-A subsidiaries (direct or indirect, per the filing's role).
  - An ownership role without a percentage is tier B.
  - If the entity is itself an enrolled provider, its organisation owners above 50% become parents.
  - Non-healthcare companies match nothing.
  - HCA Healthcare: 149 providers from CMS, 153 confirmed by both CMS and SEC.
- **SEC CIK linking by exact legal name.** An entity resolved without a CIK (e.g. Wikidata has none) is looked up in SEC's company list. The CIK is kept only if exactly one filer has that exact legal name and its state of incorporation is compatible. HCA Healthcare now reads its Exhibit 21 (2,571 subsidiaries).

### Changed
- Wikidata SPARQL requests retry up to three times, honouring the endpoint's `Retry-After` after HTTP 429.

## [0.5.0] - 2026-11-28

### Added
- **Identifier-first matching.** Name-only organisations (Exhibit 21 entries, related-domain registrants) are given an **LEI** when GLEIF has exactly one live record with that exact legal name in a compatible jurisdiction. They then cluster with other sources on the identifier. The limit is `--max-identifier-lookups` (default 60), and evidence records it as `lei_assigned`.
- **Corroborated fuzzy name matching** (new dependency `rapidfuzz`).
  - A second clustering pass merges records whose names score at least 90 (legal forms, punctuation and word order ignored; the first distinctive word must agree), but **only if something independent agrees**: the same company register, a shared website domain, or the same Open PermID.
  - Two guards stop it merging what the sources keep apart: entries from the same authoritative list (one Exhibit 21) are never merged, and identical names with different legal forms ("Aerohive Networks, Inc." / "Aerohive Networks, LLC") stay separate.
  - Merges are explained in a new `name_matching` field.
  - Rejected relationships that closely resemble an accepted one (at least 85, uncorroborated) carry a `possible_match` note instead.
- **Open PermID** (LSEG) as an optional identifier bridge. It has no parent data. `--permid-key` / `STRUCTUREFINDER_PERMID_KEY`, dormant without a key; results are cached on disk because of the free tier's record limit.

### Changed
- **A current self-reported GLEIF relationship is accepted on its own at medium confidence.** That means `ENTITY_SUPPLIED_ONLY`, active, published (not lapsed) and updated within the last 18 months. Stale or lapsed ones still need a second source. In the large-company batch these were the main source of misses (822 across five organisations, and a sample proved accurate): Oracle 14 → 26 subsidiaries, Amazon 31 → 76. Acquired companies whose LEI has lapsed (e.g. Cerner under Oracle) still need a second source.

## [0.4.6] - 2026-11-28

Found by a batch of large organisations (Oracle, Amazon, Wells Fargo, JPMorgan Chase, Bank of America).

### Fixed
- **SEC filer names with a disambiguation tag** ("WELLS FARGO & COMPANY/MN", "… /CA/", "… /NEW/") are compared without the tag. The tag had made the SEC CIK on Wells Fargo's Wikidata item look inconsistent, so it was discarded and the company's Exhibit 21 never read. Wells Fargo now has 17 subsidiaries instead of 6.
- "Domain Licenses" (a domain-licensing service) is ignored as a domain operator.

## [0.4.5] - 2026-11-28

Tuning from a 10-organisation batch (ADP, DocuSign, Jamf, Robert Morris University, Global Payments, Fiserv, Dell, Informa D&B, Extreme Networks, Truist), each run through domainfinder and then structurefinder.

### Fixed
- **Exhibit 21 rows that stack several entries** (each cell holding one line per company, e.g. ADP's "ADP Benefit Services KY, Inc. / ADP Brasil Ltda") are split into one entry per line. Jurisdictions given as a federal charter or regulator ("Office of the Comptroller of the Currency", "Federal") map to `US`.
- **Domain-name matches must be unique.** A related domain whose name matches several subsidiaries (adp.bio → "ADP, Inc." and "ADP Private Limited") is attributed to the entity as a group domain, instead of to the first match.
- **Changes of legal form.** A registrant whose distinctive core name equals exactly one accepted subsidiary's, but with another legal form ("Fiserv Solutions Inc." vs "Fiserv Solutions, LLC"), is attributed to that subsidiary, and no separate subsidiary claim is made for it. For Fiserv, domains on unconfirmed organisations fell from 39 to 5.
- **Brand cores.** Trailing generic words (networks, systems, software, technologies, solutions, communications, labs, services, international, plus the existing bank/financial/holdings words) are dropped:
  - for subsidiary domain guesses ("Aerohive Networks, Inc." → aerohive.com);
  - for brand candidates;
  - for domain-name attribution (enterasys.com → Enterasys Networks, Inc.).

  For Extreme Networks, subsidiaries with a domain went from 0 to 4.
- More privacy/registrar names are ignored as operators (DNStination, Domain Under Protection, …).
- Registrant names with a trailing description ("ADP Brasil LTDA - Sede ADP Labs") are trimmed to the legal name.
- Wikidata aliases that are legal names sharing the entity's first core word ("BB&T Corporation" for Truist) are added as entity names.

## [0.4.4] - 2026-11-28

Found by running domainfinder's output for broadcom.com (555 owned domains) through structurefinder. Undetermined domains fell from 446 to 137.

### Fixed
- **Short organisation names with a legal form** (e.g. "CA, Inc.") are accepted as domain operators. 280 domains registered to CA, Inc. had been left undetermined.
- **Exact names first.** A registrant that exactly matches an accepted subsidiary is attributed to it before any match with the entity that ignores the legal form. "Broadcom Corporation" domains had gone to Broadcom Inc., whose Wikidata label is "Broadcom".
- **Redirects attribute domains.** A related domain with no usable organisation name, whose website (as recorded by domainfinder) redirects to the entity's domain or to a subsidiary's domain, is attributed to that organisation (ca.com and symantec.com → Broadcom Inc.).
- **Private individuals are not organisations.** A registrant with neither a legal form nor an organisation word (bank, trust, group, technologies, …) creates no subsidiary claim, and its domain is left undetermined.
- A related domain whose name equals the entity's or a subsidiary's name is matched down to two letters (ca.com).

## [0.4.3] - 2026-11-28

### Changed
- domainfinder input is limited to `owned` domains with a **score of at least 70** (`--domainfinder-min-score N` to change it). domainfinder's owned list can contain lower scores, for example attested domains or runs with a lowered threshold, and those are now ignored. The JSON `related_domains.inputs` section reports `owned_below_min_score_ignored` and `domainfinder_min_score`.

## [0.4.2] - 2026-11-28

Found by a test run on broadcom.com.

### Fixed
- **Exact legal-name match preferred when a domain is shared.** With `--domain broadcom.com --name "Broadcom Inc."`, two domain-linked candidates matched the name: Broadcom Inc. (exactly) and Broadcom Corporation, whose Wikidata label is just "Broadcom". The run ended as ambiguous. Exact legal-name matches now win over matches that ignore the legal form, as they already did for name-only lookups.
- **Ended stock listings no longer count as "listed".** The Wikidata ownership rule (P127/P1830 without a stated stake counts only for companies that are not stock-exchange listed) only considers listings (P414) without an end time. Acquired companies keep their old, ended listings, and these had disqualified them.

## [0.4.1] - 2026-11-28

Found by an end-to-end run on domainfinder's real output for truist.com.

### Fixed
- **Predecessors and former names never become subsidiary claims.** Organisations that merged into the entity or that it replaced (FDIC merger history, Wikidata), and its former names, are recognised on related domains. Their domains are attributed to the entity ("registrant names SunTrust Bank, a predecessor …"), and no `domain_ownership` claim is made for them. Before, a domain registered to "SunTrust Bank" (merged into Truist Bank in 2019) would have produced a subsidiary claim, and a stale Wikidata entry could have pushed it to medium confidence.
- The registrant is now looked up (RDAP, capped by `--max-related-lookups`) for **every** related domain without an organisation name, including domainfinder results whose fingerprint has none, not only plain-list domains. For Truist this cut undetermined domains from 20 to 1, and it restores domains such as bbt.com and suntrust.com as brand domains.
- `domain_ownership` evidence is grouped: one claim per organisation listing its domains, instead of one per domain.

## [0.4.0] - 2026-11-28

### Added
- **Related-domain input** from the user's domain-discovery pipeline, typically domainfinder run on the root domain, then again on Hypermass's "other domains":
  - `--domainfinder FILE`: domainfinder JSON output (`-o results.json`), repeatable. Only the `owned` section is used; `needs_review` and `rejected` are ignored.
  - `--related-domains FILE` (repeatable; `-` reads stdin) and `--related-domain a.com,b.com` take plain lists. For these, the registrant is looked up with RDAP (`--max-related-lookups`, default 300).
- **Attribution of each related domain** to the legal entity operating it, based on its registrant or, failing that, its certificate organisation. Registrars, privacy proxies and infrastructure providers are ignored unless they are the analysed company. Outcomes:
  - the analysed entity itself → reported as a brand domain;
  - an accepted subsidiary or parent → attached to that organisation. A related domain whose name equals an accepted subsidiary's name is attached to it too;
  - an organisation not confirmed as part of the group;
  - not determined.

  Output: a JSON `related_domains` section, text section "4. Related domains", and CSV rows `related-domain:<attribution>`.
- **New evidence family `domain_ownership` (tier B).** "A domain supplied as the group's is registered to organisation X" counts as one weaker source that X is a subsidiary. A second independent source is still required, so X is accepted with medium confidence only together with, e.g., Wikidata or a GLEIF entity-supplied relationship. Domains registered to the entity's known parent never create subsidiary claims.
- **GLEIF upward check** for organisations named on related domains (`--max-related-orgs`, default 40). If GLEIF shows the organisation's direct or ultimate parent is the analysed entity, that is a tier-A relationship.
- Related domains operated by the entity are added to domain verification as reference points (redirects, Entra tenants).
- domainfinder's GLEIF match for the same seed domain is a weak anchor for entity resolution. Its root and parent warnings are repeated in the warnings.

## [0.3.1] - 2026-11-28

### Fixed
- Name matching treats "National Association" as the legal form "N.A." (and "Federal Savings Bank" as "FSB"), so "JPMorgan Chase Bank, National Association" matches GLEIF's "JPMORGAN CHASE BANK, N.A.". A name-only lookup of the bank had been reported as ambiguous. It now resolves, and its parent JPMorgan Chase & Co. is confirmed by FDIC and GLEIF.

## [0.3.0] - 2026-11-28

### Added
- **FDIC BankFind** (`api.fdic.gov`, no key) for US banking organisations. All FDIC relationships are tier A.
  - If the entity is a bank holding company, its active insured banks are reported as subsidiaries, each with its FDIC-stated website as its domain.
  - If the entity is a bank, its top-tier holding company is reported as its parent.
  - The link to FDIC is an exact, unique legal-name match with FDIC abbreviations expanded. The entity gains `rssd` / `fdic_cert` identifiers.
  - Non-banks match nothing, at the cost of one or two small queries.
- **Federal Reserve NIC (optional, local files).** The official register of US banking organisations and who controls them.
  - The NIC website blocks automated clients, so the tool never fetches it. Instead it reads the public bulk CSV/ZIP files (`CSV_ATTRIBUTES_ACTIVE`, `CSV_RELATIONSHIPS`), downloaded once in a browser and pointed to with `--nic-dir` / `STRUCTUREFINDER_NIC_DIR`.
  - Controlling parents and all controlled organisations (direct and indirect) are reported, tier A. The entity is linked by LEI or by the RSSD ID found through FDIC.
  - Tested only against sample files built to NIC's published column layout, not against a real download.
- **Brand domains of predecessors.** New candidates (each still verified):
  - organisations the entity replaced or that merged into it, per Wikidata (P1365, P155, P1366, P156, P7888);
  - banks merged into the entity's banks and former holding-company names, per FDIC.

  For Truist this adds suntrust.com, bbt.com, nationalpenn.com, bankatlantic.com and others.
- Name-derived domain candidates gain:
  - a shorter variant without generic trailing words ("SunTrust Bank" → suntrust.com);
  - a variant without "&" ("BB&T" → bbt.com);
  - three-letter names, for brand candidates only.
- Stated domains name their source (`stated-website (FDIC)`, `stated-website (Fed NIC)`, `stated-website (Wikidata)`).

### Fixed
- A Wikidata item found through a subsidiary's LEI or CIK is only adopted after it is confirmed to be that subsidiary. Truist Bank had been given the Wikidata ID of Truist Financial, whose item also carries the bank's LEI.

## [0.2.1] - 2026-11-28

### Fixed
- Website statements: ownership phrases in trademark notices are no longer read as statements about the site's operator. For example, truist.com says "Zelle and the Zelle related marks are wholly owned by Early Warning Services, LLC", which had produced an (unconfirmed) parent claim. Any control phrase in a sentence that mentions marks, trademarks, logos, licences or ®/™ is ignored.
- Website schema.org data: `subOrganization` / `parentOrganization` entries that describe a physical location rather than an organisation are ignored. Such entries have geo coordinates, opening hours, a branch/location/store URL, or a name like "Headquarters", "Branch" or "Office" with no legal name. truist.com listed "Truist Bank Headquarters" (a branch) as a sub-organisation.

## [0.2.0] - 2026-11-28

### Added
- **Brand/product domains**: a new section listing domains operated by the analysed company itself rather than by a subsidiary, such as facebook.com, threads.net and oculus.com for Meta Platforms, Inc. (Facebook, Inc. is Meta's former name, not a subsidiary).
  - Candidates come from the official websites in Wikidata of the company's brands (P1716), of items it owns where the statement indicates control (P1830 / P127), and of subsidiaries asserted only by Wikidata. Further candidates are derived from the company's current and former names.
  - Each candidate must be independently confirmed. **High** confidence means the same Microsoft Entra tenant, an RDAP registrant matching the company, or a redirect to the company's domain. **Medium** means the site states it is part of the company or names it as its operator.
  - Unconfirmed Wikidata candidates appear only with `--show-unconfirmed`.
  - New options `--no-brand-domains` and `--max-brand-lookups N` (default 100).
  - JSON output gains `brand_domains` and new `summary` counters; text output gains a section "3. Brand/product domains"; CSV rows use `relation` = `brand-domain`.
- **RDAP registrant lookup** (IANA bootstrap → registry → registrar). It is used to verify domain ownership for brand domains and for guessed subsidiary domains. Privacy/proxy registrants are ignored.
- Shared domain-verification module (`verify.py`) used by both subsidiary and brand domain discovery.

### Changed
- Wikidata "owned by" (P127) and "owner of" (P1830) count as control only with a stated stake above 50%. Without a stake, they count only for a sole owner of a company that is **not** stock-exchange listed. Wikidata records investments this way (e.g. Berkshire Hathaway as "owner of" Coca-Cola), and these were previously able to become weak subsidiary claims.
- Wikidata details now skip discontinued products and services (P2669, P730).
- Addresses on special-use TLDs (`.onion`, `.i2p`, …) are no longer treated as domains.

## [0.1.0] - 2026-11-27

First release.

### Added
- Command-line tool `structurefinder` (also `python -m structurefinder`) that takes a company name and/or root domain and reports:
  - whether the company is a subsidiary, and of which company (direct/ultimate where known);
  - whether the company is a parent, and its subsidiaries;
  - a web domain for each subsidiary and parent, or the notice "Domain could not be obtained."
- Entity resolution tied to identifiers (LEI, SEC CIK, Wikidata QID, UK company number), with explicit "ambiguous"/"unresolved" outcomes instead of guesses. Identifiers borrowed from Wikidata are vetted against the registry record they point to.
- Source adapters:
  - GLEIF Level 2 relationship data (direct/ultimate parents and children, reporting exceptions, corroboration levels);
  - SEC EDGAR: company lookup, Exhibit 21 / 20-F Exhibit 8 subsidiary lists with a tolerant parser, and full-text search for registrants that list the company as a subsidiary;
  - Wikidata SPARQL: domain-to-organisation lookup, identifier cross-references, parent/subsidiary and majority-ownership statements, official websites;
  - UK Companies House: corporate persons with significant control (requires a free API key);
  - the company's own website: schema.org JSON-LD, "subsidiary of" statements, UK company numbers, copyright holder;
  - Microsoft Entra tenant discovery (corroborates domain ownership only).
- Evidence tiers (A/B/C) and acceptance rules: one tier-A source, or two independent tier-B sources.
- Subsidiary domain discovery from stated websites, plus guess-and-verify (same Entra tenant, redirect to the parent's domain, site states its parent, or site shows the legal name and names the parent).
- JSON (default), text and CSV output. `--show-unconfirmed` lists rejected claims with the reason.
- Per-host rate limiting, retries and a 24-hour on-disk HTTP cache.
- Offline unit test suite.
- Documentation in `docs/`: README, CHANGELOG, METHODOLOGY, SOURCES, OUTPUT.
