# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.32.1] - 2027-01-02

### Changed
- Wikidata questions go to version 2 of its query service (`query-next.wikidata.org`), which replaces the overloaded first one. The answers are the same.

## [0.32.0] - 2027-01-01

### Added
- A private company no registry knows is now also identified by the full legal name in the text of its own pages (terms, privacy notice, "about us"), not only by its copyright line or schema.org data. The name must be the supplied name or the domain label followed by a legal form, be mentioned several times, and be the only one of its kind.
- Trade names: "Widget Holdings LLC dba Acme" and "Acme is a registered DBA of Widget Holdings LLC" identify the company Widget Holdings LLC when the trade name is the supplied name or the domain label.
- A parent that only one source names is confirmed when that parent's own website presents the company as one of its companies or brands (source family `parent_website`). When one source names several parents, as for a joint venture, none is confirmed this way.

### Fixed
- With a domain given, a company known only by the same name was accepted when two registries described it, so a company of another country could be reported. It now also needs a website named like the domain; otherwise the result is "ambiguous".
- A product's Wikidata item that lists its maker's website (a search engine with its owner's domain) was reported as the company. The maker is used when it is the only one recorded and the domain is named after it.
- Copyright and trademark signs, and a description of the owner ("Acme, LLC. A Globex company"), are no longer part of a company's name.

## [0.31.0] - 2026-12-31

### Added
- A parent is now also found in an SEC registrant's subsidiary list when the company is known by its brand name or under another legal form than in the filing ("Widget Company" and "Widget Corporation"). The same list must also contain another organisation that holds the company's domains, or the registrant must hold them itself; a matching name alone is never enough.

### Fixed
- Medicare enrolment data (CMS) also lists lenders, managers, directors and trustees of a provider, with percentages. A bank holding a mortgage or security interest was reported as the provider's parent, and its borrowers as its subsidiaries. Only ownership and partnership interests count now, and a limited partner's share is never control.
- When the data has several rows for the same owner and provider, the strongest ownership row is used; before it was the first row, so a loan or a management role could hide a full ownership.
- A public hospital district or county that holds the licence of a nursing home run by a company is no longer reported as that company's subsidiary.

## [0.30.0] - 2026-12-31

### Added
- `--ownership-history FILE`: who held the company's domains according to earlier scans (registrants and certificate organisations, with dates). Used only for domains about which today's sources name no organisation; old facts are leads to a possible owner, never evidence.

### Fixed
- Domain resellers (such as the holder of an expired domain that is for sale) and further brand-protection services are no longer taken for the organisation operating a domain.

## [0.29.1] - 2026-12-31

### Fixed
- When Wikidata's API says that it is too busy (an error in an answer with HTTP 200), the question is asked again after 10 and 30 seconds, at a new address so that a cache cannot repeat the error. Before, the name search was given up.

## [0.29.0] - 2026-12-31

### Changed
- Wikidata is asked the way its operators recommend: names and known items at the Action API (`wbsearchentities`, `wbgetentities` with up to 50 items per request), and the query service only for relationships and for items by website or identifier. An item's aliases, tickers, network membership and operators come from the same answer as its details, so a company needs fewer questions.

## [0.28.4] - 2026-12-31

### Fixed
- Colleges, school districts, towns and other institutions ended as "unresolved" when no registry knew them, because their full name has no legal form. The supplied name is now accepted when it is an institution's name and the domain's own website or registration gives exactly that name. It is not when these also point to an owner, when the domain forwards to another website, or for any other name without a legal form (it could be a brand).

## [0.28.3] - 2026-12-31

### Fixed
- A server that asked for a longer wait (`Retry-After`) was asked again after 30 seconds, up to three times. A wait of up to two minutes is now kept in full; when more is asked for, the request is not repeated. A run while a source is blocked no longer spends a minute waiting for it.

## [0.28.2] - 2026-12-31

### Added
- MIT license.

### Fixed
- A `--contact` (or `STRUCTUREFINDER_CONTACT`) without an e-mail or web address in it was sent to the data services as it was. It is now left out of the User-Agent.

## [0.28.1] - 2026-12-31

### Fixed
- A private person who registered the domain was reported as a possible owner. Only registrants that look like an organisation are.

## [0.28.0] - 2026-12-31

### Added
- **Possible owner of a company that could not be identified** (JSON `possible_owners`, also in the text output). Brands and bought companies are often in no registry, so the run ended "unresolved" although their website says whose they are. Now reported as leads with their evidence: the domain forwards to a page within another organisation's website; the company's own website calls it another company's subsidiary; or the domain's registration or certificate names another company. They are not accepted parents, and an identified company never gets them. In a test with 169 unidentified companies, 46 got at least one lead.

### Fixed
- A company name with an initial ("John D. Acme Company") was cut after the initial when read from a website.

## [0.27.1] - 2026-12-31

### Fixed
- When the Medicare ownership data (CMS) refused a question, each of the up to 12 questions per name was still retried twice with long waits, which added about 10 minutes to a run. After a refusal, the remaining ones are asked only once.

## [0.27.0] - 2026-12-31

### Added
- **A company no registry knows is identified by the legal name it states itself**: on its own website (copyright line, schema.org) or in its domain's registration. Such runs used to end with "unresolved", without asking any source about owners. The name needs a legal form and must begin with the domain label or the supplied name (a name known only from the registration must equal it), and only one such name may be stated. A group's name is not taken for its national company.
- **A bought company whose domain forwards to its owner's website**: when several registry records match its name, the one the owner lists as a subsidiary in its SEC filing is used. If no record matches, or the owner itself was taken for the company, the one entry with its name on the owner's list is used. The forwarding is also a second source, beside that list, for the owner as parent.

### Fixed
- Raised footnote numbers in an Exhibit 21 became part of the name ("Acme Tools, Inc. 2"), so the subsidiary was not found by its legal name. They are dropped, unless the list has companies that differ only by such a number.
- An employee stock ownership plan recorded by the FDIC as a bank's top holder was reported as its parent company with high confidence. It is a shareholder: the run now says so in a warning.
- "© Copyright 2026 Acme, Inc." was read as a company named "Copyright 2026 Acme, Inc.".

## [0.26.0] - 2026-12-30

### Added
- **The company's own website as a second source for its parent.** A parent that another source claims is supported when the website names it as copyright holder or owner ("Widget LLC, a Globex company"). In a test of seven bought companies, four parents had been found and rejected for want of a second source.
- **A parent found through a forwarded domain**: the company's domain forwards to another website, that website names an organisation as its copyright holder, and the company's domain is registered to that organisation. All three must agree; the registrant alone never counts, because companies that were sold or spun off often keep domains in the former parent's name.
- **Live progress** (`STRUCTUREFINDER_PROGRESS_DIR`): stage, counts, newest finds, sources and warnings of a running lookup in a small JSON file, for dashboards. With `-v` every stage is logged.
- `STRUCTUREFINDER_SUFFIX_LIST`: a file in publicsuffix.org's format, used instead of the public-suffix snapshot bundled with tldextract. A path that does not exist stops the run.

### Changed
- After a refusal by Wikidata (HTTP 403 or 429, its robot policy) nothing more is asked of it in that run, and the report says so. Asking on keeps the block alive.

### Fixed
- A name under a privately run public ending (`acme.eu.com`, `acme.uk.com`, `acme.co.com`) was cut down to the ending itself, which belongs to its operator. It is now a domain of its own. Pages on the listed shared platforms are recognised as before.

## [0.25.0] - 2026-12-29

### Changed
- **A related domain named after exactly one subsidiary goes to that subsidiary, whoever in the group registered it.** The rule applied only when the registrant was the entity itself. It was passed over when a sister company (often a holding or brand company) was the registrant, when the website redirects to the entity, and when the registrant is hidden or names no organisation. The subsidiary was then reported without a domain although domainfinder had found it. Which domains belong to the group does not change, only which of its companies they are assigned to. See METHODOLOGY §7.

### Fixed
- Exhibit 21 lists filed as one run of text with the columns "Country (State) Percent": state and percentage were read as the beginning of the next company's name, "(Nevada) 100% Acme LLC". They now give the jurisdiction and the share, so minority holdings are left out. The numbers of nested lists, "(ii) Acme Pty Ltd", are no longer part of the name.

## [0.24.0] - 2026-12-29

### Added
- **Separately listed companies** (`separate_companies`, text section 2c): other exchange-listed companies that the entity's own annual report ties to it by a spin-off, a former parent or common control, each with the website it states itself. They are not the entity's; domainfinder can use them as evidence against ownership. No parent, subsidiary or domain result changes. Checked over 349 listed companies: 25 have at least one. See METHODOLOGY §7b.

## [0.23.0] - 2026-12-29

### Added
- **The shared source cache by default.** With no addresses given, structurefinder asks sourcecache's `/discover` (sourcecache 0.17.1) and uses its proxy, web port and CA certificate, with no disk cache of its own; when it is not running, everything is asked directly. `--no-source-cache` / `STRUCTUREFINDER_SOURCE_CACHE=off` turns it off.
- **`--fresh`** (`STRUCTUREFINDER_FRESH=1`): sourcecache fetches again every answer the run needs, even unexpired ones (header `X-Source-Cache-Fresh-After`), for an organization that has just been bought or sold, merged or renamed.
- **Company websites through the shared cache's web port** (sourcecache 0.12.0), off unless set: `--web-proxy` / `STRUCTUREFINDER_WEB_PROXY`. The cache keeps the pages for 30 days and stands in with a recent copy for a bot check or a site that does not answer. Its error for a site it could not reach (`X-Source-Cache: ERROR`) counts as no answer, not as the site's own status. With both ports set, structurefinder needs no disk cache of its own (`--no-cache`).

### Fixed
- Exhibit 21 lists in four more layouts are read: jurisdictions in square brackets, "doing business as" behind or below a name, a level column in Roman numerals, and exhibits filed as page images whose only text is one run of names and jurisdictions. Before, such a list gave no or only a few subsidiaries. Trade names below a company are no longer listed as companies.
- A malformed link on a web page (such as `http://[link]`) no longer stops the run; the link is skipped.
- No subsidiary found is reported as "not known", no longer as "is not a parent": `is_parent` is null instead of false, and the new `subsidiary_status` says whether the subsidiaries come from a filed list, are single finds, or the structure is not known.
- With only a domain given, the listed company behind it is found by its annual report: among exchange-listed registrants named like a candidate, the site or the domain, the only one whose newest report gives the domain as its website is used. Before, the result could be a Wikidata item without identifiers, a lower company of the group or a renamed former namesake, and the subsidiary list was missing.
- A domain linked to several organisations, such as a renamed company and the new company that took over its old name, is settled by the annual report: the only candidate whose newest report gives the domain as its website is chosen. Before, the result was "ambiguous".
- **Listed companies without a GLEIF record are resolved.** Given a full legal name and a domain, a company that only the SEC knows came out as "ambiguous". It is now accepted if exactly one exchange-listed registrant has exactly that legal name **and** its newest annual report gives the domain as its own website. An unrelated company of the same name is not accepted. See METHODOLOGY.

### Documentation
- README brought up to date: version line (it still said 0.6.0), domainfinder first in the usage examples, group context, current resolution and acceptance rules, tier-A/B sources, limitations for large private companies and image-only Exhibit 21s. The README's version line is now kept in step with each release (CLAUDE.md).
- No documentation in `docs/` names specific companies any more, apart from the data sources the tool uses: README, METHODOLOGY, SOURCES, OUTPUT and this changelog (including past entries) use industry descriptors, reserved example domains and placeholder names and identifiers instead. The project rule in CLAUDE.md now covers all documentation. The owner's own pipeline tools (domainfinder, Hypermass) stay named, like the data sources.
- New `HANDOFF.md`: project handoff (status, working environment, regression workflow, changes with their impact, open work, known limitations, domainfinder issues to report).

### Regression harness
- `tools/regress.py`: stored domainfinder output is kept per domainfinder minor version. An output made by an older minor version than the installed domainfinder (1.8.x when 1.9.5 is installed; 1.9.1 output is kept) (its `tool` field against `domainfinder --version`) is produced again with the installed build before structurefinder runs; if that run fails, the older output is kept. `SF_DF_REFRESH=0` keeps stored outputs whatever their version.
- `tools/regress.py`: domainfinder's SEC source (Exhibit 21 subsidiaries) is enabled for regression runs: `DOMAINFINDER_SEC_USER_AGENT` is taken from `STRUCTUREFINDER_CONTACT` when not set. Output already made without it is not rerun for that reason alone.
- `tools/regress.py`: domainfinder runs one at a time across processes (a lock file in the store), so `regress.py df --sector 53,54,…` can produce output well ahead of `run`, in the order of the sectors given; it reports when each sector is done. Stored output is always unpacked afresh for each run.
- `tools/regress.py`: the per-run domainfinder time limit (default one hour) can be raised with `SF_DF_TIMEOUT` (seconds), for the largest groups whose domainfinder runs take longer.
- `tools/regress.py`: while a domainfinder run holds the store lock (a prefetch running ahead), each structurefinder worker keeps to a third of its usual share of SEC EDGAR's rate limit (`STRUCTUREFINDER_SEC_RATE_SHARE`, 0.20.5). A first version slowed every host this way, and two of the largest groups then exceeded the per-company time limit. domainfinder makes its own SEC requests at about 6.7 per second; together with four workers at their full share, SEC EDGAR's limit of 10 per second was exceeded and one company lost its Exhibit 21 subsidiaries to HTTP 429 responses.
- Corpus: three entries (a private conglomerate, a carmaker and a federal power utility) used a domain that only redirects to the company's real root (domainfinder flagged the supplied root as wrong). They now use the real root, so domainfinder runs on it. The redirect-resolution path they used to exercise stays covered by unit tests.

## [0.22.0] - 2026-12-15

### Added
- **Lookups at public sources through a shared cache** ([sourcecache](https://github.com/prisoner881/sourcecache)), off unless set: `--source-proxy` / `STRUCTUREFINDER_SOURCE_PROXY` and `--source-ca` / `STRUCTUREFINDER_SOURCE_CA`. Company websites never go through it. Hosts it does not serve (keyed services such as Companies House or SAM.gov) are asked directly from then on. A run stops at the start if the cache does not answer; one that fails later is a failed lookup like any other, never a reason to go around it. structurefinder's own disk cache still comes first.

## [0.21.0] - 2026-12-03

### Added
- **"Needs further research" list.** Accepted subsidiaries whose ownership is beyond reasonable doubt but for which no domain was found are listed separately for a person to research: JSON `research_needed` (with a note and each company's source families) and `summary.research_needed`, text section "5. Needs further research", and a new last CSV column `needs_research`. A subsidiary qualifies when it is accepted at high confidence (a tier-A source) and supported by at least two independent source families at tier A or B (METHODOLOGY §5); single-family subsidiaries, group members, parents and unconfirmed claims are not listed. Acceptance and domain discovery are unchanged. Over the stored corpus results, 1,826 of the 36,939 accepted subsidiaries without a domain qualify (about 5%), at 112 of 271 companies; a software company gets 5 of its 28.

## [0.20.9] - 2026-12-01

### Fixed
- **Group items take in the registered legal company.** An airline group's domain resolved to a Wikidata item for the group that has no registry identifier, so the group's own legal company (the domain's registrant, and domainfinder's GLEIF match) was reported as an unconfirmed organisation and the domains registered to it were not listed as brand domains. A chosen entity without any registry identifier or legal form now takes in that legal company when domainfinder's GLEIF match and the domain's registration both name it exactly, the entity's distinctive name is part of its name, and no GLEIF parent of it carries that name too (such a parent is the group's top and the registrant only an operating company; METHODOLOGY §2). Resolving all 271 corpus companies with the old and the new rules changes four results, each gaining its group's top legal company and LEI (an airline group, a shipping group, a toy maker and a housing non-profit). A first version also matched a pharmaceutical group's German operating company and a confectioner's holding for an item that is itself a legal company; the last two conditions exclude them.

## [0.20.8] - 2026-12-01

### Fixed
- **Own-brand check of 0.20.7: clients served in several templates.** The check compared a template's varying parts with all of the entity's other domains, including those of other client templates. A provider running several services for the same clients (`secure-<bank>`, `<bank>-email`, `<bank>ips`) would have had its client templates taken for its own brands; a unit test caught this. Only the entity's domains outside every candidate template are compared now. Over all stored snapshots the result is the same as 0.20.7 intended: only the grocery group's gift-card templates are removed.

## [0.20.7] - 2026-12-01

### Fixed
- **Client templates over the entity's own brands.** A grocery group's corporate gift-card domains, one per store banner (`<banner>corporategiftcards`), were listed as operated for clients. When at least a third of a template's varying parts name another of the entity's own domains outside the template (by prefix, either way), the template is the entity's own scheme, one domain per brand or division, and its domains stay brand domains (METHODOLOGY §6). Over all stored snapshots this removes exactly that group's two templates; in every other template at most 16% of the varying parts match the entity's other domains.

## [0.20.6] - 2026-12-01

### Fixed
- **Client templates: word tails.** An office-supplies group's merchandise domains ending in "…collection", "…recognition" and "…promotion" formed the template `<client>tion`, and a drug wholesaler's "…direct" and "…connect" domains formed `<client>ect`, so generic names (`merchandisecollection`, `onlinecollection`) and the wholesaler's own unit's domains were listed as operated for clients. A suffix written without a hyphen of up to 4 letters is no longer a template when more than half of its domains continue it with the same letter: it is the tail of a longer word (METHODOLOGY §6). Over all stored snapshots this removes exactly those two templates; every other template, including short ones such as `<client>ips`, `<client>fcu` and `<client>shop`, is unchanged.

## [0.20.5] - 2026-12-01

### Added
- `STRUCTUREFINDER_SEC_RATE_SHARE=M`: a separate rate share for the SEC EDGAR hosts only (default: `STRUCTUREFINDER_RATE_SHARE`). SEC's limit of 10 requests per second applies per user across all tools, so when another tool (such as domainfinder) queries SEC at the same time, only the SEC hosts need to slow down (docs/SOURCES.md).

## [0.20.4] - 2026-12-01

### Fixed
- **The parent of the companies listing a website.** An industrial group's domain stayed ambiguous: three of its national subsidiaries list the domain as their website in Wikidata, while the group's own item now lists a new brand's site, so the group itself was tied to the domain only on weaker evidence (domainfinder's GLEIF match, the domain's registration and the site's copyright line). When no candidate is the top of the group, a parent tied to the domain on that weaker evidence is now chosen (anchor `domain:parent-of-website-listers`), but only if it is the only such candidate, at least one of the companies listing the website is recorded below it, and each of the others is a record without an LEI or SEC CIK named after the parent or the domain label (METHODOLOGY §2). A listing company with its own identifiers that is not recorded below the parent, or an unrelated one, still leaves the result ambiguous. Resolving all 271 corpus companies with the old and the new rules changes exactly that one result.

## [0.20.3] - 2026-12-01

### Fixed
- **Entra reference tenants no longer depend on list order.** Only the first 25 related domains' Microsoft Entra tenants were used as reference points for domain verification. With a larger, alphabetically sorted domainfinder output, a construction group's divisional tenant (shared by only a few of its 69 related domains, all late in the alphabet) dropped out, and 13 subsidiaries lost the domains they had been verified by. Up to 150 related domains are now used (`--max-tenant-references`). Over the corpus, 125 of 271 companies have more than 25 related domains operated by the entity. Reference tenants only corroborate domains for relationships that are already accepted; they never create a relationship.

## [0.20.2] - 2026-11-30

### Fixed
- **Client templates: the entity's own naming.** A health insurer's own product domains (`<product>health`, the last word of its own name) and a laboratory group's campaign domains (containing the first word of its name) were listed as operated for clients. A template whose fixed part is a word of the entity's or its group's own name is no longer a client template, and a domain containing the distinctive first word of the entity's name stays a brand domain (METHODOLOGY §6). Over all stored snapshots this removes exactly those two false templates; every other template is unchanged.

## [0.20.1] - 2026-11-30

### Fixed
- **Copyright-plus-registration rule (0.20.0) narrowed.** The two statements are not independent where a subsidiary's or brand's domain is registered to the parent and carries the parent's copyright, so the rule could have resolved such a domain to the parent. It now also requires the domain label to begin with the stated company's name (at least 4 characters). Corpus-wide, the client-template root rule of 0.19.4 was checked over all stored snapshots: it changes only the one family it was written for.

## [0.20.0] - 2026-11-30

### Added
- **Copyright line confirmed by the domain's registration.** A domain now resolves when the website's copyright line and the domain's own registration (RDAP registrant) or TLS certificate organisation, as recorded by the domainfinder run on that domain, name the same legal entity and a registry (GLEIF or SEC) holds exactly that name (new weak anchor `domain:registration-org`, METHODOLOGY §2). A copyright line alone still never resolves. An education company's domain, previously unresolved, now lists its two same-named registry records (a listed company and an unrelated namesake in another state) as an ambiguous result rather than guessing.

## [0.19.4] - 2026-11-30

### Fixed
- **Client templates: the family's root.** An education publisher's own virtual-school brand domain was listed among domains operated for clients, because its local editions (`<state>…academy`) formed a template and the brand's own name fitted it with a shorter varying part. A domain whose varying part the others extend is now kept as a brand domain (METHODOLOGY §6).

## [0.19.3] - 2026-11-30

### Fixed
- **Membership networks.** An accounting network's US member firm was accepted as the network's subsidiary on a Wikidata "parent organization" statement plus a domain registered to the member firm. Both show membership, not ownership: member firms of professional-services networks are independent legal entities. When the analysed entity (or a stated parent) is a Wikidata "professional services network", its parent/subsidiary statements and its member firms' domain registrations are now tier C; tier-A sources and controlling "owned by" statements still count (METHODOLOGY §4).

## [0.19.2] - 2026-11-30

### Fixed
- **Client templates.** A manufacturer's loyalty programme (`extra-bonus`, `extra-program`, `extra-reward`, …) was listed as client domains, and in an older snapshot a construction group's joint-venture domains (`<name>-llc`) qualified as a template. A template whose varying parts are mostly generic words, or whose fixed part is a legal form, is no longer a client template (METHODOLOGY §6). Over the regression snapshots only the four service providers' templates remain.

## [0.19.1] - 2026-11-30

### Fixed
- **Registrants on local-presence TLDs.** A Canadian domain registered to a former name of a group's UK subsidiary was attributed to the UK company, and the UK company was then reported under that former name; a Brazilian insurer's domain went to the group's Mexican insurer of nearly the same name, and Canadian domains of a Canadian company went to a Brazilian namesake. Registries such as .ca, .au, .us, .no, .jp and .br admit only local registrants (or, by trademark exception, a foreign company under its exact name). A registrant there now matches a group company of another jurisdiction only by its exact current name; former names, legal-form-insensitive and domain-name matches across jurisdictions no longer count, and the registrant's tier-B claim carries the registry's country (METHODOLOGY §7).

## [0.19.0] - 2026-11-30

### Added
- **Client domains.** Service providers register and run domains for their customers, named after them: hosted online banking for client banks and credit unions (`secure-<bank>…`, `<bank>ips…`), marketing e-mail for client brands (`<client>-email…`), client-branded merchandise stores and patient portals for pharmaceutical clients. Ownership signals (a named registrant, a registration contact at the provider's domain) rightly tie them to the provider, and with domainfinder 1.9 and the 0.18 contact signals a payment processor's brand list held some 60 of them. They are now listed separately (`client_domains`, text section 3b, CSV `client-domain`) instead of as the provider's brands. Detection is by name template: several of the entity's brand domains share a fixed prefix or suffix whose varying part names none of the entity's organisations, domains or brands (METHODOLOGY §6). Over the regression corpus it moved domains for four service providers only; brand families such as `<brand>-<country>` stay brands. Related-domain attributions are unchanged ("entity"), with the template added to the basis.

### Regression harness
- Snapshots and `regress.py diff` include the number of client domains.

## [0.18.1] - 2026-11-29

### Changed
- **Technical contacts.** Many country-code registries publish only a domain's technical contact, so 0.18.0's registrant/administrative-only rule placed almost none of the domains with a hidden registrant (one of over 260 in a four-company check). A technical contact's e-mail address at one of the entity's own domains now counts as a **medium** signal. Technical contacts are often the DNS or hosting provider, whose address is then at the provider's domain, so nothing else about them is used; and when the analysed entity is itself an infrastructure provider (CDN, cloud host, registrar…), which may be the technical contact for its customers, technical contacts are ignored (METHODOLOGY §5).

## [0.18.0] - 2026-11-29

### Added
- **Domain registration contacts as verification evidence.** RDAP (WHOIS) registrant and administrative contacts, where still published, now help to show who operates a domain (new `contacts.py`):
  - **strong:** a contact e-mail address at one of the entity's own domains;
  - **medium:** a contact phone number equal to the entity's SEC business phone, or a contact postal address equal to its head-office address (SEC business address, GLEIF headquarters address: same postcode, house number and street word).
- They apply to subsidiary and brand-domain verification, and to related-domain attribution for domains whose registrant names no organisation (a contact e-mail address at exactly one accepted organisation's domain attributes the domain to it). A named registrant always takes precedence.
- Exclusions keep this conservative: technical contacts are not used; contacts of privacy or proxy services, registrars and brand-protection or domain-management services are ignored, as are registrar phone numbers, registered-agent addresses and GLEIF legal addresses; and when the analysed entity is itself a domain's registrar or reseller, that domain's contacts are ignored.
- Contacts are read from domainfinder's RDAP data where supplied, otherwise from structurefinder's own RDAP lookup (the registrar's record is also read when the registry publishes no contacts). Never used to create a parent/subsidiary relationship (METHODOLOGY §5 and §7, SOURCES).

## [0.17.7] - 2026-11-29

### Fixed
- **Brand domains lost when a domainfinder file was supplied.** Brand-domain discovery skipped every domain in the domainfinder input, on the assumption that attribution would place it. When attribution could not identify an operator (hidden registrant, no organisation certificate, no redirect), the domain was reported nowhere. A grocery retailer lost 14 of its 15 store-banner domains this way, even though brand-domain verification confirms them through the shared Microsoft Entra tenant. Brand discovery now skips only the supplied domains that attribution placed. A domain it confirms that attribution left *undetermined* is attributed to the entity, giving the verification signals (METHODOLOGY section 7). Domains whose registrant names another organisation are not reassigned.

## [0.17.6] - 2026-11-29

### Fixed
- **Clustering picked the first of several same-named companies.** A record known only by name (an Exhibit 21 entry, a domain registrant) joined the first cluster whose name matched apart from the legal form. In a group with dozens of companies called "<brand> Mobility" in different countries, domains registered to the German "<brand> Mobility GmbH" were attached to a same-named Bulgarian subsidiary, which was then also shown under the German name. When a record matches several clusters, it now joins one only if exactly one shares an identifier with it, has the same jurisdiction, or has the same full name including the legal form, tried in that order. Otherwise it is kept apart (METHODOLOGY section 4).
- Effect on the corpus so far (sectors 11 to 31-33): no lost relationships. Some domains now go to the right subsidiary: a Brazilian registrant's domain goes to that Brazilian subsidiary rather than being listed as a group brand domain. A few records are no longer matched. For example, a Wikidata item that names only "<brand> Rail Services" (country US) matches both a "<brand> Rail Services Corporation" and a "<brand> Rail Services LLC" from the Exhibit 21, so it is no longer merged with either. Its stated website is lost as a result: omitted rather than guessed.

## [0.17.5] - 2026-11-29

### Fixed
- **Subsidiary domains registered centrally by the parent.** With domainfinder input, domains registered to the entity were all attributed to the entity as brand domains, even when named after one specific subsidiary, and domain discovery no longer offered them to subsidiaries (an agribusiness group lost the domains of nine subsidiaries, such as its logistics subsidiary's domain). Such a domain now goes to the subsidiary it was found for, or to the only subsidiary whose name it is. Related domains still serve as verification reference points.

## [0.17.4] - 2026-11-29

### Removed
- The warning when structurefinder runs without domainfinder output (0.17.3): enforcing the domainfinder-first rule is up to whoever runs the pipeline.

### Changed
- The regression harness keeps domainfinder output in `tools/domainfinder/` (gzipped JSON) instead of `SF_DF_DIR`.

## [0.17.3] - 2026-11-29

### Changed
- **Every company goes through domainfinder first** (project rule). The regression harness produces any missing domainfinder output (one company at a time; `SF_DOMAINFINDER` names the executable) before running structurefinder, and skips a company without it. domainfinder output is kept gzipped in `tools/domainfinder/`, so each company is run only once (`regress.py df`, `regress.py import-df`).

### Added
- Evaluation corpus loop 5: 17 telecoms and hosting providers, US and non-US (national telecoms operators, cable and fibre carriers, domain registrars, CDNs and cloud and web-hosting providers), plus a payment processor.

## [0.17.2] - 2026-11-29

### Fixed
- **Exhibit 21 section headings** are recognised only when they start with the keyword in its heading form and have at least two words ("Joint ventures and associates", "Equity method investees"). In 0.17.1 entries such as "Example Midtown Joint Venture" or "A&B Associates" were taken for headings, and a hospital operator, an insurer, a pharmacy chain and a laboratory company lost the subsidiaries listed after them. A heading that also names subsidiaries ("Subsidiaries, Joint Ventures and Affiliates") keeps its entries.

### Changed
- **Redirected domains:** if several companies list the domain itself and the domain redirects to another site, the organisations listing the redirect target join the candidates and the top-of-group rule is tried again. It must choose one of them (a private conglomerate's old domain redirecting to its new one: the holding company is chosen above the subsidiaries that still list the old domain).

## [0.17.1] - 2026-11-29

### Fixed
- **The last-resort domain-label match** (a name without "International", "Group"…) now runs only after the top-of-group rule, and never picks a candidate whose parent is among the candidates. In 0.17.0 it chose an agribusiness group's Swiss subsidiary ("… International Sarl") for the group's domain.
- **Exhibit 21/8 parsing:** a leading row-number column ("1.", "(12)") is no longer read as the company name (a mining group's Exhibit 8 gave no entries).
- **Exhibit 21/8 parsing:** sections for joint ventures, joint operations, associates and equity-accounted or unconsolidated investments are skipped, so these entities are not reported as subsidiaries.

## [0.17.0] - 2026-11-29

### Added
- **SEC linking by stock ticker.** A Wikidata item's current ticker on NYSE, Nasdaq or NYSE American is looked up in SEC's ticker file. If exactly one ticker leads to a registrant named like the item, the entity gets that CIK (a fertiliser company, a restaurant chain). A CIK that is no longer exchange-listed is replaced by the listed registrant's (a real-estate services firm's predecessor "Acme & Partners, Inc." → "Acme & Partners Ltd."); an LEI inconsistent with the new registrant is dropped and looked up again.
- Evaluation corpus loop 4: 22 privately held companies (conglomerates, confectionery, household-products, media, toy, beverage and retail groups and others). These are harder cases: little or no SEC data, and brands that are often divisions rather than subsidiaries. Each entry carries an `expect` answer key of known subsidiaries, brands or a known parent.

### Changed
- **Top of group:** candidates whose LEI record GLEIF has retired (merged or dissolved companies whose Wikidata items still list the domain) are set aside (an agribusiness group: a merged German subsidiary no longer blocks the parent).
- **Domain-label tie-break:** the label may carry a trailing corporate word ("acmecorp" → Acme); as a last resort the candidate's name may drop "Holdings", "Group", "International" or "Worldwide" (acmeresorts.example → Acme Resorts International).
- **Same-named candidates** are merged even if Wikidata makes them each other's parent, since such statements contradict each other (a staffing company's duplicate item). Top-of-group selection still treats such a cycle as ambiguous.
- **A copyright line alone** resolves the entity when the holder is named like the domain and is an exchange-listed SEC registrant of exactly that name (a homebuilder).
- **Identifier vetting** treats the Dutch royal designation "Koninklijke" as optional in otherwise identical legal names (a Dutch grocery group).

## [0.16.1] - 2026-11-28

### Fixed
- **Reverted the SEC jurisdiction change from 0.16.0.** Filers incorporated outside the US again get no jurisdiction from SEC. Wikidata's country is the head office, so an oilfield-services company (US head office, incorporated in Curaçao) lost its SEC CIK in identifier vetting, and with it its Exhibit 21 subsidiaries. The same would have hit other US-based companies incorporated in Ireland, Switzerland or Bermuda.

## [0.16.0] - 2026-11-28

### Added
- **GLEIF linking by exact legal name.** An entity resolved without an LEI gets one if exactly one live GLEIF record carries one of its exact legal names and has a compatible jurisdiction. The names searched include the Wikidata item's legal-name aliases that share its first word ("Acme AG" for the item "Acme"). An entity with an SEC CIK is looked up by its SEC name only.
- **SEC filers incorporated outside the US** get the jurisdiction SEC records ("Ireland", "Bermuda") instead of none.
- Evaluation corpus loop 3: 65 new companies, three or four per NAICS sector (231 in total).

### Changed
- **Identifier vetting** accepts:
  - an identical full legal name, legal form included, even when the recorded countries differ (Wikidata's head-office country vs the place of incorporation: an agribusiness company incorporated in Bermuda);
  - the same words in another order, with the legal form on both sides (SEC's "SMITH J R INC" for J.R. Smith, Inc.);
  - a record named like the domain apart from trailing holding words ("Acme Holdings, Inc." for acme.example, "Beta & Co. Inc." for beta.example).
- **The domain-label tie-break ignores punctuation** and reads "&" as "and" or drops it, so "A&B" matches ab.example.
- **The top-of-group rule tolerates same-named records that lack a parent link.** Examples are foreign subsidiaries that report no parent to GLEIF, such as an agribusiness group's Spanish subsidiary. This applies only when the top has an LEI or CIK, at least one candidate is recorded below it, and such records do not outnumber the linked ones.
- Display names prefer Latin script (a Japanese carmaker's English name instead of its Japanese legal name).

## [0.15.2] - 2026-11-28

### Fixed
- **Same-named candidates linked by ownership are not merged.** In 0.15.0, a shipping group's domain moved from the group ("Acme") to its subsidiary Acme A/S; the top-of-group rule decides such cases again.

### Added
- Evaluation corpus loop 2: 67 new companies, three or four per NAICS sector, weighted towards US and multinational organisations.

## [0.15.1] - 2026-11-28

### Fixed
- **Regression in 0.15.0: Exhibit 21 tables were destroyed when a filing wrapped them in an inline-block container.** The new handling of PDF-converted pages unwrapped every element styled `display:inline…`. Only leaf elements (spacers between words) are unwrapped now. The regression corpus caught it: the subsidiary lists of 54 companies had shrunk, for example a consulting firm's from 659 to 26 and a power company's from 1,570 to 18.
- Column headings such as "Company and country of incorporation" are no longer read as subsidiaries (a mining group).

## [0.15.0] - 2026-11-28

### Added
- **Product/service operators.** A product or service item listing the domain leads to its single operator/owner/developer. A streaming service's domain now resolves to its US parent company, not its Dutch international subsidiary.
- **The website's own name as a Wikidata search term** (og:site_name, application-name, schema.org name), used when nothing else was found, with the item's website required to be on the domain. A health-care group's domain → the group, chosen as the top of the group over its medical centres.
- **Same-named label candidates are merged** ("Acme" and "Acme, Inc."), so the domain-label tie-break still applies.

### Fixed
- **Exhibit 21 documents converted from PDF** (absolutely positioned blocks with spacer elements between words) are read row by row. Names were cut apart before ("Foods, Inc." instead of "Acme Foods, Inc."); an egg producer now gets 14 complete entries with jurisdictions and percentages.
- **The 0.14.0 label search no longer makes a university's domain ambiguous.** When exact-URL candidates exist, only items named like the domain label are added.

## [0.14.0] - 2026-11-28

Fixes for general failure patterns found in loop 1 of the corpus evaluation (66 new companies, 20 NAICS sectors).

### Changed
- **Wikidata identifier vetting** also accepts an LEI or CIK whose record bears one of the item's own legal-name aliases, or is named exactly like the input domain; jurisdictions must still agree. Previously the identifiers of an industrial conglomerate, a parcel carrier, an investment bank and an egg producer were discarded, leaving them without subsidiaries.
- **Wikidata items are also found by domain label** when another item already lists the domain exactly. Previously a streaming service's domain resolved to its Dutch international subsidiary, because the parent's website is recorded on a subdomain.
- **Redirected domains:** if no item lists the input domain and the whole site redirects elsewhere, items listing the redirect target are used (acme.example → acmehealth.example).

### Added
- **US EIN from Wikidata (P1297)**, single-valued only, used for the IRS Form 990 lookup without name matching (a university and several national charities).

## [0.13.1] - 2026-11-28

### Added
- `STRUCTUREFINDER_RATE_SHARE=N`: when N processes run side by side, each keeps to 1/N of every host's rate limit, so together they stay within it. `tools/regress.py` sets it to its worker count.
- Evaluation corpus extended with loop 1: 66 new companies, three or four from each of the 20 NAICS sectors (public, private, foreign, non-profit and government organisations).

## [0.13.0] - 2026-11-28

### Added
- **Small private companies identified from their own website.** If the site's schema.org `name` and its copyright line agree on a legal name, and exactly one GLEIF or SEC record has that exact name, the domain resolves to it. A copyright line alone still never does. Example: a small seafood company's domain now resolves to its single GLEIF record, previously unresolved.
- **Regression harness** `tools/regress.py` with the evaluation corpus `tools/corpus.json` (34 companies across NAICS sectors). It runs the corpus, keeps a snapshot per company, and diffs snapshots, flagging lost relationships and changed entities.

### Fixed
- HTML escapes in schema.org text are decoded ("The Example&#039;s Co.").
- Every spelling of a website-stated legal name is searched in GLEIF/SEC, not only the first.
- The top-of-group note no longer says a name extends the top's legal name when it extends another of its names.

### Verified (0.12.0 tie-break, live)
- A semiconductor company → its holding company (above the former operating company and its Canadian, Irish and UK companies).
- An airline → its group holding company.
- A telecoms carrier → its holding company.
- A health non-profit → the national association.

## [0.12.0] - 2026-11-28

### Added
- **Top-of-group tie-break in entity resolution.** When several companies of one group list the same website, the top of the group is chosen instead of reporting the domain as ambiguous (METHODOLOGY section 2; anchor `domain:top-of-group`).
  - The other candidates must be below it: transitively, through GLEIF parent relationships, Wikidata parent/subsidiary/controlling-owner statements, or its Exhibit 21. A combined Exhibit 21 shared by two candidates doesn't count.
  - Alternatively, another candidate may be a record without an LEI or CIK whose name extends the top's distinctive name.
  - Exactly one candidate may qualify; anything else stays ambiguous.

## [0.11.1] - 2026-11-28

### Fixed
- **A parent reported as a subsidiary.** An airline's operating company files a combined 10-K with its holding company, whose Exhibit 21 starts with the holding company itself, so the holding company was reported as a high-confidence *subsidiary* of the operating company. An organisation accepted as the entity's parent is now never also accepted as its subsidiary.

## [0.11.0] - 2026-11-28

### Added
- **Group context.** structurefinder climbs from the analysed entity to the top of its group and reports the top's subsidiaries as **group members**, in a separate `group` section; the entity selection is unchanged (METHODOLOGY section 7a).
  - It climbs only along a strong link (tier A, or GLEIF ultimate parent) to a parent of the same business (shared distinctive name or website domain), never to a government, fund or financial investor, and at most 3 levels (`--max-group-depth`).
  - Group members get domains (separate budget of 100 lookups, no guessing for branch offices). The group top's names and domains count as the group's for domain verification.
  - Related domains operated by a group member are attributed `group`. Unconfirmed subsidiary claims that are confirmed group members are annotated.
  - `--no-group` turns it off.
  - A computer maker: its domain still resolves to the operating company (0 own subsidiaries), and now also reports the holding company's group with 244 members.

## [0.10.3] - 2026-11-28

### Fixed
- **Wikidata identifier vetting** accepts names that are identical apart from spacing, legal form included. Wikidata's "AcmeOil Corporation" against SEC/GLEIF's "Acme Oil Corporation" had caused an oil major's CIK and LEI to be discarded, leaving it with no subsidiaries. Without a legal form on both sides, such names still don't count.

## [0.10.2] - 2026-11-28

### Fixed
- ProPublica's "no organisation found" answer (HTTP 404) is no longer reported as an `irs990` source error (seen for a law firm).

## [0.10.1] - 2026-11-28

### Fixed
- **Reverse Exhibit 21 search and combined reports.** A combined annual report, filed jointly by a holding company and its subsidiary (e.g. a utility holding company and its operating utility), lists the holding company's subsidiaries. It was read as the subsidiary listing its own parent as a subsidiary. Exhibits from filings the entity itself co-filed are now skipped.
- **FERC control statements** were split into sentences after abbreviations such as "Inc." and "Co.", which cut "Acme Edison, Inc. (AEI) was established as the holding company for …" in two and lost the match.
- **IRS Form 990 EIN lookup** no longer uses ProPublica's state to choose between organisations with the same name. That state is the mailing address, not the state of incorporation: for example, it excluded a national cancer charity (incorporated in New York, based in Georgia).

## [0.10.0] - 2026-11-28

### Added
- **FCC ULS ownership disclosures** (Forms 602/175; weekly bulk file, no key; new source family `fcc`, opt out with `--no-fcc`).
  - Interests above 50% in current filings from the last five years give parents and subsidiaries.
  - They are tier B, because the record layout had to be inferred from the data (the FCC's definitions page refuses automated clients).
  - A utility group: FCC corroborates four utility subsidiaries. A telecoms carrier: 14 subsidiaries are confirmed by FCC and SEC together; 163 FCC-only ones stay unconfirmed.
- **FINRA BrokerCheck** owners of broker-dealers (new source family `brokercheck`, tier B, parents only; opt out with `--no-brokercheck`).
  - Enabled for compliance and regulatory use, which FINRA's terms allow; the condition is documented.
  - E.g. a brokerage's broker-dealer → its holding company; an investment bank's broker-dealer → its group holding company.
- **FERC Form 1 via PUDL** for US electric utilities (`--ferc1-db`, local SQLite, dormant without it; new source family `ferc`).
  - Schedule 103 (corporations controlled, voting stock above 50%) is tier A.
  - Schedule 102 control statements are matched by name as tier-B evidence: they corroborate parents, and find utilities controlled by the entity (with their LEIs), e.g. the subsidiaries of four utility holding companies.
- Polite request intervals for BrokerCheck, SAM.gov, Brreg, ProPublica and the IRS.

## [0.9.0] - 2026-11-28

### Added
- **Norway** (new source family `no_register`).
  - The Brønnøysund **Enhetsregisteret API** (no key) identifies Norwegian entities by organisation number (unique exact legal name). It also supplies the name, former names and stated website of their Norwegian subsidiaries.
  - The **shareholder register** (Aksjonærregisteret) is read from a local file (`--norway-shareholders`). Holdings above 50% of all shares give tier-A parents and direct subsidiaries.
  - A Norwegian energy company now resolves with its organisation number.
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
  - A university: its wholly owned operating corporation (100% owned).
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
  - A hospital operator: 149 providers from CMS, 153 confirmed by both CMS and SEC.
- **SEC CIK linking by exact legal name.** An entity resolved without a CIK (e.g. Wikidata has none) is looked up in SEC's company list. The CIK is kept only if exactly one filer has that exact legal name and its state of incorporation is compatible. A hospital operator now reads its Exhibit 21 (2,571 subsidiaries).

### Changed
- Wikidata SPARQL requests retry up to three times, honouring the endpoint's `Retry-After` after HTTP 429.

## [0.5.0] - 2026-11-28

### Added
- **Identifier-first matching.** Name-only organisations (Exhibit 21 entries, related-domain registrants) are given an **LEI** when GLEIF has exactly one live record with that exact legal name in a compatible jurisdiction. They then cluster with other sources on the identifier. The limit is `--max-identifier-lookups` (default 60), and evidence records it as `lei_assigned`.
- **Corroborated fuzzy name matching** (new dependency `rapidfuzz`).
  - A second clustering pass merges records whose names score at least 90 (legal forms, punctuation and word order ignored; the first distinctive word must agree), but **only if something independent agrees**: the same company register, a shared website domain, or the same Open PermID.
  - Two guards stop it merging what the sources keep apart: entries from the same authoritative list (one Exhibit 21) are never merged, and identical names with different legal forms ("Acme Networks, Inc." / "Acme Networks, LLC") stay separate.
  - Merges are explained in a new `name_matching` field.
  - Rejected relationships that closely resemble an accepted one (at least 85, uncorroborated) carry a `possible_match` note instead.
- **Open PermID** (LSEG) as an optional identifier bridge. It has no parent data. `--permid-key` / `STRUCTUREFINDER_PERMID_KEY`, dormant without a key; results are cached on disk because of the free tier's record limit.

### Changed
- **A current self-reported GLEIF relationship is accepted on its own at medium confidence.** That means `ENTITY_SUPPLIED_ONLY`, active, published (not lapsed) and updated within the last 18 months. Stale or lapsed ones still need a second source. In the large-company batch these were the main source of misses (822 across five organisations, and a sample proved accurate): a software company 14 → 26 subsidiaries, an online retailer 31 → 76. Acquired companies whose LEI has lapsed (e.g. a health-IT company under the software company) still need a second source.

## [0.4.6] - 2026-11-28

Found by a batch of five large organisations (a software company, an online retailer and three large US banks).

### Fixed
- **SEC filer names with a disambiguation tag** ("ACME & COMPANY/MN", "… /CA/", "… /NEW/") are compared without the tag. The tag had made the SEC CIK on a large bank's Wikidata item look inconsistent, so it was discarded and the company's Exhibit 21 never read. The bank now has 17 subsidiaries instead of 6.
- A domain-licensing service is ignored as a domain operator.

## [0.4.5] - 2026-11-28

Tuning from a 10-organisation batch (payroll, e-signature, device-management, payments, financial-technology, computer, information-services and networking companies, a university and a bank holding company), each run through domainfinder and then structurefinder.

### Fixed
- **Exhibit 21 rows that stack several entries** (each cell holding one line per company, e.g. "Acme Benefit Services KY, Inc. / Acme Brasil Ltda") are split into one entry per line. Jurisdictions given as a federal charter or regulator ("Office of the Comptroller of the Currency", "Federal") map to `US`.
- **Domain-name matches must be unique.** A related domain whose name matches several subsidiaries (acme.example → "Acme, Inc." and "Acme Private Limited") is attributed to the entity as a group domain, instead of to the first match.
- **Changes of legal form.** A registrant whose distinctive core name equals exactly one accepted subsidiary's, but with another legal form ("Acme Solutions Inc." vs "Acme Solutions, LLC"), is attributed to that subsidiary, and no separate subsidiary claim is made for it. For a financial-technology company, domains on unconfirmed organisations fell from 39 to 5.
- **Brand cores.** Trailing generic words (networks, systems, software, technologies, solutions, communications, labs, services, international, plus the existing bank/financial/holdings words) are dropped:
  - for subsidiary domain guesses ("Acme Networks, Inc." → acme.com);
  - for brand candidates;
  - for domain-name attribution (acme.example → Acme Networks, Inc.).

  For a networking company, subsidiaries with a domain went from 0 to 4.
- More privacy/registrar names are ignored as operators (brand-protection registrars' proxy names and similar).
- Registrant names with a trailing description ("Acme Brasil LTDA - Sede Acme Labs") are trimmed to the legal name.
- Wikidata aliases that are legal names sharing the entity's first core word (a bank holding company's former name "A&B Corporation") are added as entity names.

## [0.4.4] - 2026-11-28

Found by running domainfinder's output for a semiconductor and software company (555 owned domains) through structurefinder. Undetermined domains fell from 446 to 137.

### Fixed
- **Short organisation names with a legal form** (e.g. "AB, Inc.") are accepted as domain operators. 280 domains registered to an acquired software subsidiary with a two-letter name had been left undetermined.
- **Exact names first.** A registrant that exactly matches an accepted subsidiary is attributed to it before any match with the entity that ignores the legal form. "Acme Corporation" domains had gone to its parent Acme Inc., whose Wikidata label is "Acme".
- **Redirects attribute domains.** A related domain with no usable organisation name, whose website (as recorded by domainfinder) redirects to the entity's domain or to a subsidiary's domain, is attributed to that organisation (the domains of two acquired software companies → the parent).
- **Private individuals are not organisations.** A registrant with neither a legal form nor an organisation word (bank, trust, group, technologies, …) creates no subsidiary claim, and its domain is left undetermined.
- A related domain whose name equals the entity's or a subsidiary's name is matched down to two letters (ab.example).

## [0.4.3] - 2026-11-28

### Changed
- domainfinder input is limited to `owned` domains with a **score of at least 70** (`--domainfinder-min-score N` to change it). domainfinder's owned list can contain lower scores, for example attested domains or runs with a lowered threshold, and those are now ignored. The JSON `related_domains.inputs` section reports `owned_below_min_score_ignored` and `domainfinder_min_score`.

## [0.4.2] - 2026-11-28

Found by a test run on a semiconductor company.

### Fixed
- **Exact legal-name match preferred when a domain is shared.** With `--domain acme.example --name "Acme Inc."`, two domain-linked candidates matched the name: Acme Inc. (exactly) and its subsidiary Acme Corporation, whose Wikidata label is just "Acme". The run ended as ambiguous. Exact legal-name matches now win over matches that ignore the legal form, as they already did for name-only lookups.
- **Ended stock listings no longer count as "listed".** The Wikidata ownership rule (P127/P1830 without a stated stake counts only for companies that are not stock-exchange listed) only considers listings (P414) without an end time. Acquired companies keep their old, ended listings, and these had disqualified them.

## [0.4.1] - 2026-11-28

Found by an end-to-end run on domainfinder's real output for a bank holding company.

### Fixed
- **Predecessors and former names never become subsidiary claims.** Organisations that merged into the entity or that it replaced (FDIC merger history, Wikidata), and its former names, are recognised on related domains. Their domains are attributed to the entity ("registrant names Example Bank, a predecessor …"), and no `domain_ownership` claim is made for them. Before, a domain registered to a bank that had merged into the entity's bank years earlier would have produced a subsidiary claim, and a stale Wikidata entry could have pushed it to medium confidence.
- The registrant is now looked up (RDAP, capped by `--max-related-lookups`) for **every** related domain without an organisation name, including domainfinder results whose fingerprint has none, not only plain-list domains. For a bank holding company this cut undetermined domains from 20 to 1, and it restores its predecessors' domains as brand domains.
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
- Name matching treats "National Association" as the legal form "N.A." (and "Federal Savings Bank" as "FSB"), so "Acme Bank, National Association" matches GLEIF's "ACME BANK, N.A.". A name-only lookup of a large national bank had been reported as ambiguous. It now resolves, and its parent holding company is confirmed by FDIC and GLEIF.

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

  For a bank holding company this adds the domains of the banks it merged with, and others.
- Name-derived domain candidates gain:
  - a shorter variant without generic trailing words ("Example Bank" → example.com);
  - a variant without "&" ("A&B" → ab.com);
  - three-letter names, for brand candidates only.
- Stated domains name their source (`stated-website (FDIC)`, `stated-website (Fed NIC)`, `stated-website (Wikidata)`).

### Fixed
- A Wikidata item found through a subsidiary's LEI or CIK is only adopted after it is confirmed to be that subsidiary. A bank had been given the Wikidata ID of its holding company, whose item also carries the bank's LEI.

## [0.2.1] - 2026-11-28

### Fixed
- Website statements: ownership phrases in trademark notices are no longer read as statements about the site's operator. For example, a bank's site says "<payment service> and the related marks are wholly owned by <payment network operator>, LLC", which had produced an (unconfirmed) parent claim. Any control phrase in a sentence that mentions marks, trademarks, logos, licences or ®/™ is ignored.
- Website schema.org data: `subOrganization` / `parentOrganization` entries that describe a physical location rather than an organisation are ignored. Such entries have geo coordinates, opening hours, a branch/location/store URL, or a name like "Headquarters", "Branch" or "Office" with no legal name. A bank's site listed "Example Bank Headquarters" (a branch) as a sub-organisation.

## [0.2.0] - 2026-11-28

### Added
- **Brand/product domains**: a new section listing domains operated by the analysed company itself rather than by a subsidiary, such as a social-media company's flagship site and its app and VR-headset domains (the flagship's name is the company's former name, not a subsidiary).
  - Candidates come from the official websites in Wikidata of the company's brands (P1716), of items it owns where the statement indicates control (P1830 / P127), and of subsidiaries asserted only by Wikidata. Further candidates are derived from the company's current and former names.
  - Each candidate must be independently confirmed. **High** confidence means the same Microsoft Entra tenant, an RDAP registrant matching the company, or a redirect to the company's domain. **Medium** means the site states it is part of the company or names it as its operator.
  - Unconfirmed Wikidata candidates appear only with `--show-unconfirmed`.
  - New options `--no-brand-domains` and `--max-brand-lookups N` (default 100).
  - JSON output gains `brand_domains` and new `summary` counters; text output gains a section "3. Brand/product domains"; CSV rows use `relation` = `brand-domain`.
- **RDAP registrant lookup** (IANA bootstrap → registry → registrar). It is used to verify domain ownership for brand domains and for guessed subsidiary domains. Privacy/proxy registrants are ignored.
- Shared domain-verification module (`verify.py`) used by both subsidiary and brand domain discovery.

### Changed
- Wikidata "owned by" (P127) and "owner of" (P1830) count as control only with a stated stake above 50%. Without a stake, they count only for a sole owner of a company that is **not** stock-exchange listed. Wikidata records investments this way (e.g. an investment conglomerate as "owner of" a listed beverage company), and these were previously able to become weak subsidiary claims.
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
