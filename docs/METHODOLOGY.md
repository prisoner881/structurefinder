# Methodology

The design goal is **precision over recall**: it is better to leave a real parent/subsidiary relationship out than to report one that does not exist. Every rule below follows from that goal.

## 1. What "parent" and "subsidiary" mean here

A parent **controls** a subsidiary. In practice that means it consolidates the subsidiary in its financial statements, or holds more than 50% of shares or votes, or can appoint a majority of the board. The tool deliberately does **not** report:

- minority stakes, joint ventures (exactly 50%) or ordinary investors;
- brands, products, divisions or business units that are not separate legal entities;
- franchisees, partners or customers.

Brands and products the company operates itself are not subsidiaries, but their domains are reported separately as **brand domains** (section 6).

Exhibit 21 entries with a stated ownership of 50% or less are dropped, and so are entries listed under a heading for joint ventures, joint operations, associates or equity-accounted investments. Wikidata ownership statements ("owned by", P127, and "owner of", P1830) also record investments; Wikidata lists Berkshire Hathaway as "owner of" Coca-Cola, for example. So they count as control only:

- with a stated stake (P1107) above 50%; or
- without a stated stake, if the owner is the **sole** recorded owner **and** the owned company is not *currently* stock-exchange listed (a P414 statement without an end time; acquired companies keep their old, ended listings).

## 2. Entity resolution

Everything downstream depends on identifying the right legal entity, so resolution is strict.

Candidates are collected from Wikidata, GLEIF, SEC and Companies House. Wikidata items are found by their official website on the input domain:

- by exact URL;
- by searching the domain label for items whose website is on the domain (a website recorded on a subdomain). If the exact query already found organisations, only items *named* like the label are added, so harvard.edu does not pull in Harvard College or Harvard Law School;
- through the single operator/owner/developer (P137/P127/P178) of a product or service item that lists the domain: the streaming service Netflix → Netflix, Inc.;
- if nothing was found, by the name the website gives itself (og:site_name, application-name, schema.org name), keeping only items whose website is on the domain.

If no item lists the domain and the whole site redirects to another domain (kp.org → kaiserpermanente.org), the same searches are made for the redirect target. If items list the domain but the result is ambiguous and the site redirects, the organisations listing the redirect target join the candidates and the top-of-group rule (below) is tried once more; it must choose one of them (anchor `domain:top-of-group-with-redirect-target`; kochind.com → kochinc.com → Koch, Inc.).

**Identifiers taken from Wikidata are vetted before use.** A Wikidata item sometimes conflates a group with its national subsidiaries. For example, the item "Siemens" has carried the LEI and UK company number of Siemens plc, and trusting those would make siemens.com look like a subsidiary of Siemens AG. Therefore:

- an item with **more than one** value for an identifier (LEI, CIK, company number) or for its country gets no value at all;
- an LEI or CIK is kept if the GLEIF/SEC record it points to has exactly the item's full legal name, legal form included ("Bunge Limited" / BUNGE LIMITED). The recorded countries may then differ, because Wikidata's country is often the head office rather than the place of incorporation (Switzerland vs Bermuda). The Dutch royal designation is optional here ("Ahold Delhaize N.V." / KONINKLIJKE AHOLD DELHAIZE N.V.);
- otherwise the jurisdictions must be compatible and the names must agree in one of these ways:
  - the same name;
  - identical apart from spacing, with the legal form on both sides ("ExxonMobil Corporation" / "Exxon Mobil Corporation");
  - the same words in another order, with the legal form on both sides (SEC lists some filers surname-first: "HORTON D R INC" for D.R. Horton, Inc.);
  - the same apart from legal form, when both jurisdictions are known;
- an LEI or CIK is also kept, with compatible jurisdictions, in two more cases:
  - the record's legal name is one of the item's own legal-name aliases ("3M Company" on the item "3M"; the alias must share the item's first word);
  - the record is named like the input domain, ignoring legal form, punctuation and trailing holding words ("holdings", "holding", "group", "& Co."). Examples: CAL-MAINE FOODS, INC. for calmainefoods.com; Leidos Holdings, Inc. for leidos.com; KKR & Co. Inc. for kkr.com. Other trailing words (bank, financial, services) are not ignored, so a subsidiary named after the group does not qualify;
- a US EIN (Wikidata P1297) is used only if the item has exactly one;
- a UK company number is dropped if the item's country is not the UK;
- a subsidiary's stated website is used only if the Wikidata item's identifiers and name agree with that subsidiary.

Candidates are merged when they share an identifier (LEI, CIK, Wikidata QID, UK company number), or when they have an identical legal name (including legal form) in the **same company register** (e.g. both Delaware). A country such as "US" alone does not identify a register.

Each candidate collects *anchors*:

| Anchor | Strength | Meaning |
|---|---|---|
| `domain:wikidata-website` | strong | the input domain is the candidate's official website in Wikidata |
| `domain:website-jsonld-sameas` | strong | the website's schema.org data links to the candidate's Wikidata item |
| `domain:website-uk-company-number` | strong | the website states exactly one UK company number, and it belongs to the candidate |
| `domain:website-legal-name:<how>` | weak | the website states a legal name (JSON-LD `legalName`/`name`, or copyright line) that exactly matches the candidate |
| `name:exact` / `name:core` | — | the supplied name equals the candidate's name exactly / apart from legal form |

Selection rules:

- **With a domain**, only candidates with a domain anchor are considered. If a name is supplied, candidates matching it are preferred, and an exact legal-name match beats a match that ignores the legal form ("Broadcom Inc." vs Broadcom Corporation's Wikidata label "Broadcom"). Strong anchors win. A weak anchor alone is enough only if it agrees with the supplied name, or (with no name supplied) if it comes from the site's own schema.org `legalName`, or if the site's schema.org `name` **and** its copyright line give the same legal name and a registry (GLEIF or SEC) holds exactly that name (The Fishin' Company: schema.org "The Fishin' Co.", copyright "The Fishin' Company", one GLEIF record). A copyright line alone resolves an entity only if the copyright holder is named like the domain (the label rule below) **and** is an exchange-listed SEC registrant of exactly that name (pultegroup.com: "© PulteGroup, Inc", SEC's PULTEGROUP INC). Otherwise it never does, because subsidiaries' sites often carry the parent's copyright. Each distinct spelling of a stated name is searched, and HTML escapes in schema.org text are decoded.
- When several organisations list the same website (for example, crowd-sourced data listing `https://instagram.com` as a football club's site), the tie is broken if **exactly one** candidate's name equals the domain label. Punctuation is ignored, and "&" may be read as "and" or dropped, so "AT&T" equals `att`. The label may also carry a trailing corporate word ("corp", "inc", "group", "holdings", "global", "usa", "hq") if at least three characters remain: exeloncorp.com → Exelon, not Exelon Generation. If no candidate matches that way and the top-of-group rule (below) does not decide either, a last resort lets the candidate's name drop a trailing "Holdings", "Group", "International" or "Worldwide" (mgmresorts.com → MGM Resorts International). It applies only to exactly one such candidate, and only if no other candidate is its parent (so ADM International Sarl is never chosen for adm.com). Several label-named candidates that are the same company (names equal apart from the legal form, no conflicting registry identifiers: the brand item "Instagram" and "Instagram, Inc.") are merged first, unless one is recorded as the other's parent ("Maersk" and its subsidiary "Maersk A/S"); then the top-of-group rule applies. Wikidata statements that make two same-named items each other's parent contradict each other and are ignored for this merge (a duplicate "ManpowerGroup" item listing ManpowerGroup Inc. as its subsidiary, while ManpowerGroup Inc.'s item lists the duplicate as both parent and subsidiary). For the top-of-group rule such a cycle still leaves the result ambiguous.
- Otherwise, when the candidates are **companies of one group**, the **top of the group** is chosen (anchor `domain:top-of-group`; the resolution notes say why). A candidate is the top if no other candidate is its parent, and every other candidate is either:
  - **below it**, transitively: through a GLEIF direct/ultimate parent relationship, a Wikidata parent/subsidiary statement or a controlling "owned by" statement, or its SEC Exhibit 21. An Exhibit 21 shared by two candidates (one combined annual report) is ignored, because it says nothing about who owns whom. Or:
  - **a record without an LEI or SEC CIK whose name is the top's distinctive name with more words** ("Verizon" / "Verizon South", "American Lung Association" / "… of the Midland States").

  - **a record with identifiers but no recorded parent among the candidates that carries the top's distinctive name** (same or longer: "Cargill SLU", "Cargill Deutschland"). This is common for foreign subsidiaries that report no parent to GLEIF (reporting exceptions such as NON_CONSOLIDATING). It is allowed only if all of these hold:
    - the top has an LEI or SEC CIK;
    - at least one candidate is recorded below it;
    - the records accepted on name alone do not outnumber the records recorded below it.

  Candidates whose LEI record GLEIF has retired (merged or dissolved companies whose Wikidata items still list the domain, e.g. ADM Mainz GmbH for adm.com) are set aside: they neither block nor become the top, and at least two live candidates must remain.

  Exactly one candidate may qualify. Cycles, unrelated candidates, a candidate recorded under another parent, or name-only records without any recorded link leave the result ambiguous. Example: cargill.com → Cargill, Incorporated, with most national Cargill companies reporting it as their GLEIF parent. Examples: broadcom.com → Broadcom Inc. (above Broadcom Corporation and its national companies); aa.com → American Airlines Group (above American Airlines, Inc.); lung.org → American Lung Association.
- After selection, other candidates are folded in when their names agree, their jurisdictions are compatible and their identifiers don't conflict, **and** either:
  - they are also tied to the domain (e.g. Wikidata's "LinkedIn" and GLEIF's "LINKEDIN CORPORATION" named on linkedin.com), or
  - they are the **only** record whose legal name exactly equals the supplied name (e.g. GLEIF's "Siemens Aktiengesellschaft" for `--domain siemens.com --name "Siemens Aktiengesellschaft"`).
- **SEC linking by stock ticker.** If the Wikidata item records a current ticker on a US exchange (P414 NYSE, Nasdaq or NYSE American with a P249 ticker, not deprecated, no end date), the ticker is looked up in SEC's list of exchange-listed companies. It is used only if exactly one ticker resolves to a registrant whose name is the item's distinctive name or extends it ("Nutrien Ltd." for Nutrien; "Exelon Corp" is not accepted for "Exelon Generation"). An entity without a CIK gets that registrant's CIK. An entity whose CIK is **no longer exchange-listed** (a predecessor, e.g. Cushman & Wakefield, Inc. for Cushman & Wakefield Ltd.) gets the listed registrant's CIK instead, and its LEI is dropped unless it is consistent with the new registrant, so that GLEIF linking can look the LEI up again by the SEC name. A CIK that is itself listed is never replaced. The notes record every such change.
- **SEC linking.** If the resolved entity has no SEC CIK, its exact legal name is looked up in SEC's company list. The CIK is kept only if exactly one filer matches and its state of incorporation is compatible. For filers incorporated outside the US, the jurisdiction is left unknown: Wikidata records the head-office country, so a US-based company incorporated in Curaçao or Ireland would otherwise look inconsistent with its own SEC record (SLB lost its CIK this way in 0.16.0).
- **GLEIF linking.** If the resolved entity has no LEI, its exact legal names are looked up in GLEIF. These are the names carrying a legal form, including the Wikidata item's legal-name aliases that share its first word ("Siemens AG" for the item "Siemens"). If the entity has an SEC CIK, only the SEC legal name is used, so that the LEI and the CIK belong to the same company. The LEI is kept only if exactly one live record matches, its jurisdiction is compatible and its identifiers don't conflict.
- **With only a name**, the candidate must be corroborated by at least two independent sources linked by identifiers (e.g. GLEIF and Wikidata via the LEI). Alternatively, the supplied name must include a legal form and match exactly **one** GLEIF record.
- If more than one candidate survives, the result is **ambiguous**: the candidates are listed and no relationships are reported.

## 3. Evidence tiers

| Tier | Meaning | Sources |
|---|---|---|
| **A** | authoritative, sufficient alone | GLEIF relationship with corroboration level `FULLY_CORROBORATED` or `PARTIALLY_CORROBORATED`; SEC Exhibit 21 of the entity's own latest annual report; SEC Exhibit 21 of another registrant listing the entity's exact legal name in the same register (never from a combined report the entity itself co-filed); Companies House corporate PSC with majority control; FDIC regulatory high holder; Federal Reserve NIC controlling relationship; CMS enrolment ownership above 50%; IRS Form 990 Schedule R of a US non-profit listing an organisation it controls (disregarded entity, controlled tax-exempt organisation, or a taxable partnership/corporation it controls or owns above 50%); Norwegian shareholder register holding above 50% of all shares; Danish CVR legal-owner register stake in a band starting above 50% (66.67% or more); FERC Form 1 schedule 103 (corporations controlled by the respondent) with more than 50% of voting stock |
| **B** | credible but noisy, needs a second independent source | a domain supplied as the group's (domainfinder) that is registered to the organisation; GLEIF `ENTITY_SUPPLIED_ONLY` relationships; Wikidata P749/P355 statements and P127 statements that indicate control (section 1); website statements and schema.org data; SEC Exhibit 21 matches that rest on the name only; the immediate or highest-level owner stated in an active SAM.gov registration with the entity's exact legal name (parents only; registrations that disagree are ignored); a Danish CVR stake in the 50–66.67% band (it may be exactly 50%); an interest above 50% in a current FCC ownership filing (Form 602/175) made in the last five years (layout inferred, see SOURCES); an organisation owner of a broker-dealer in FINRA BrokerCheck (no percentage); a FERC Form 1 schedule-103 entry without a percentage; a FERC Form 1 control statement naming the counterparty next to a control word (no stake of 50% or less, no joint venture, and for subsidiaries a reference to the respondent) |
| **C** | hint only, never counted | Entra tenant matches and RDAP registrants (used only to verify *domains*) |

GLEIF records are discarded if the relationship is not `ACTIVE`, its relationship period has ended, or the record is retired/annulled/duplicate. A lapsed record that hasn't been updated for more than two years is downgraded one tier. Wikidata statements are discarded if deprecated, if they have an end time (P582), or if the organisation has a dissolution date (P576). Exhibit 21s older than about three years are ignored.

## 4. Acceptance rules

Claims from all sources are clustered by counterparty. Clustering uses shared identifiers, or matching names (exact, or equal apart from a missing legal form) with compatible jurisdictions and no conflicting identifiers. For each cluster:

- **accepted, confidence `high`**: at least one tier-A source;
- **accepted, confidence `medium`**: a **current self-reported GLEIF relationship** (corroboration `ENTITY_SUPPLIED_ONLY`, active, published, not lapsed, updated within the last 18 months), even on its own; *or* at least two **independent source families** at tier B or better. The families are `gleif`, `sec`, `wikidata`, `companies_house`, `fdic`, `fed_nic`, `cms`, `irs990`, `sam`, `no_register`, `dk_cvr`, `fcc`, `ferc`, `brokercheck`, `website` and `domain_ownership`, and two claims from the same family count once;
- **rejected** otherwise. Rejected claims are visible only with `--show-unconfirmed`, together with the reason.

A claim that refers to the entity itself is ignored. An organisation accepted as the entity's parent is never also reported as its subsidiary. That claim is rejected: it arises from combined annual reports, whose subsidiary list starts with the holding company (United Airlines, Inc. files one 10-K with United Airlines Holdings, Inc.).

### Identifiers first, fuzzy matching only with corroboration

Names are a poor key, so clustering works in this order:

1. **Shared identifiers** (LEI, CIK, Wikidata ID, UK company number, RSSD, FDIC certificate).
2. **Assigned identifiers.** Name-only records (Exhibit 21 entries, domain registrants) get an LEI when GLEIF has exactly one live record with that exact legal name in a compatible jurisdiction (limited by `--max-identifier-lookups`).
3. **Deterministic names:** identical after normalisation, or identical apart from a missing legal form, with compatible jurisdictions and no conflicting identifiers.
   If a record matches several clusters this way (a group with dozens of "Acme Mobility" companies in different countries), it joins one only if exactly one of them shares an identifier with it, or else exactly one has the same jurisdiction, or else exactly one has the same full name including the legal form. Otherwise it is kept apart rather than attached to an arbitrary company. For example, domains registered to "Acme Mobility GmbH" go to the German Acme Mobility GmbH, not to a same-named company in another country listed earlier.
4. **Fuzzy names, only if corroborated.** A similarity of at least 90 (legal forms, punctuation and word order ignored; the first distinctive word must agree) merges two records only when something independent agrees: the same company register, a shared website domain, or the same Open PermID. Entries from the same authoritative list, and identical names with different legal forms, are never merged. Each merge is listed in `name_matching`.

An uncorroborated near-match (at least 85) is never merged. A rejected relationship that resembles an accepted one carries a `possible_match` note for a human to check.

### Parent status

| Status | Meaning |
|---|---|
| `has_parent` | at least one parent accepted |
| `no_parent_reported` | GLEIF reporting exception says there is no corporate parent (`NO_KNOWN_PERSON`, `NATURAL_PERSONS`) |
| `parent_not_disclosed` | GLEIF reporting exception for another reason (e.g. `NON_CONSOLIDATING`, `NON_PUBLIC`) |
| `none_found` | no parent found with sufficient evidence. **This is not proof that none exists.** |

### Relationship level

- Parents: `direct` (GLEIF, Companies House PSC, NIC) and/or `ultimate` (GLEIF, FDIC top-tier holding company), otherwise `unspecified`.
- Subsidiaries: `direct` (GLEIF direct child, NIC first level), `indirect` (GLEIF ultimate child but not direct, NIC deeper levels), otherwise `unspecified`. SEC Exhibit 21s mix direct and indirect subsidiaries, and FDIC links each bank to its *top-tier* holding company.

### US banking organisations

For banks and bank holding companies, two regulatory sources add tier-A relationships:

- **FDIC BankFind:** a holding company's active insured banks; a bank's top-tier holding company.
- **Federal Reserve NIC** (optional local files): every organisation the entity controls, banks and non-banks.

The entity is linked to FDIC only by an exact, unique legal-name match (FDIC abbreviations expanded), and to NIC by LEI or by the RSSD ID from FDIC. A non-bank matches nothing, so these sources add no claims for it.

## 5. Domain discovery

Domains are looked up for every **accepted** parent and subsidiary.

1. **Stated website.** The organisation's official website in Wikidata, found directly or by looking up its LEI/CIK in Wikidata. URLs that are profiles on shared platforms (e.g. `facebook.com/acme`) are ignored.
2. **Guess and verify** (unless `--no-domain-guessing`). From the name without its legal form, up to four domains are tried: `acmewidgets.com`, `acmewidgets.<ccTLD of jurisdiction>`, the brand core without generic trailing words (`Aerohive Networks` → `aerohive.com`) and `acme-widgets.com`. Names longer than three words are skipped. A guess is kept only if at least one strong or medium verification signal holds (see below).

   A website that shows only the legal name is not enough, because another company with the same name in another state could own that domain.
3. If nothing is found, the relationship is still reported with `domain_status: "not_found"` and the notice **"Domain could not be obtained."** Organisations beyond `--max-domain-lookups` get `domain_status: "not_attempted"` and an explanatory notice.

Each domain lists the method and the verification signals that support it.

### Verification signals

Domain verification is shared by subsidiary domains and brand domains (`src/structurefinder/verify.py`).

| Strength | Signal |
|---|---|
| strong | the domain is verified in the **same Microsoft Entra tenant** as one of the analysed entity's domains. A domain can be verified in only one tenant, so this shows common administration |
| strong | the domain's **RDAP registrant organisation** is the analysed entity (e.g. facebook.com → "Meta Platforms, Inc."). Privacy/proxy registrants are ignored |
| strong | the site **redirects** to one of the analysed entity's domains |
| medium | the RDAP registrant is the subsidiary itself by full legal name (another company with the same name could hold the domain) |
| medium | the site **states** that it is part of / a subsidiary of the analysed entity |
| medium | the site names the analysed entity as its **operator** (schema.org `legalName` or copyright line, with legal form) |
| medium | subsidiaries only: the site shows the subsidiary's **full legal name with legal form** *and* names the analysed entity |

A mere mention of the analysed entity in a site's text is **not** a signal. For example, the site of Meta's Oversight Board, an independent body funded by Meta, mentions "Meta Platforms, Inc."

## 6. Brand/product domains

Subsidiary discovery maps domains to *legal entities*. Many of a company's domains belong to no subsidiary because the company runs them itself. facebook.com and threads.net, for example, are operated by Meta Platforms, Inc. directly; Facebook, Inc. is Meta's former name, not a subsidiary. These domains are reported in a separate **brand domains** list. They are never presented as subsidiaries.

**Candidates:**

- official websites (Wikidata P856) of:
  - predecessors: organisations the entity "replaces" (P1365) or "follows" (P155), or that were "replaced by" (P1366), "followed by" (P156) or "merged into" (P7888) the entity. Predecessors without a recorded website contribute their name instead;
  - the entity's brands (P1716);
  - items it is "owner of" (P1830) or that are "owned by" it (P127), where the statement indicates control (section 1);
  - subsidiaries asserted only by Wikidata, which were rejected as legal relationships but whose websites can still be checked.

  Dissolved organisations and discontinued products/services (P576, P2669, P730) are skipped.
- FDIC (banks): websites of the entity's banks; names of banks merged into them (e.g. SunTrust Bank → Truist Bank, 2019); former names of the holding company (e.g. "BB&T CORP");
- domains derived from the entity's current and former names, for example "Facebook Inc" (a former name in SEC EDGAR) → facebook.com. Each name also yields a variant without generic trailing words ("SunTrust Bank" → suntrust.com) and one without "&" ("BB&T" → bbt.com).
- domains already reported for the entity or for an accepted parent or subsidiary are excluded.

**Confirmation:**

- **high** confidence: a strong verification signal (Entra tenant, RDAP registrant, redirect), or a redirect to a brand domain already confirmed with high confidence;
- **medium** confidence: a medium verification signal (the site states it is part of the entity, or names the entity as its operator);
- otherwise a Wikidata candidate is **unconfirmed**. It is listed only with `--show-unconfirmed`, with the reason. An unconfirmed domain derived from a name is dropped silently, since it is only a guess.

At most `--max-brand-lookups` candidates (default 100) are verified. Stated websites come first, then name-derived candidates, with FDIC predecessors most recent first. The rest are listed as unconfirmed ("not checked").

A confirmed brand domain means the domain is administered or registered by the company. It does not mean the product is current: Meta still holds parse.com and privatecore.com from earlier acquisitions. For attack-surface purposes those domains still belong to the company.

## 7. Related domains (domainfinder input)

Domains supplied with `--domainfinder` (only the **owned** section, and only scores of at least 70 by default) or as plain lists are taken to belong to the analysed company's group. domainfinder has already verified them on strong evidence, so structurefinder does not re-verify ownership. For each domain, it works out which legal entity operates it.

**Operating organisation.** The RDAP registrant organisation is used. If there is none, the TLS certificate's organisation is used instead, since certificates can belong to a hosting vendor. Registrars, brand-protection services, privacy proxies and infrastructure providers (CDNs, certificate authorities, cloud hosts) are not operators, unless they are the analysed company. For any domain without an organisation name (plain-list domains, or domainfinder results without a registrant), the registrant is looked up with RDAP.

**Attribution:**

| Outcome | Rule |
|---|---|
| entity | the entity's own domain; the operator is the analysed entity or a predecessor; or, with no usable operator name, the website redirects to the entity's domain. Reported as a brand domain: *high* confidence, or *medium* if only the domain name matches the entity's name |
| subsidiary / parent | the domain belongs to an accepted relationship, its operator matches one, its website redirects to one's domain, or the domain name equals an accepted subsidiary's name (attached to it) |
| unconfirmed-organisation | the operator is an organisation that no other source confirms as part of the group |
| undetermined | no operator could be identified, or the registrant is not an organisation (a private individual's name) |

An *undetermined* domain is still open to brand-domain verification (section 6). If it is one of the brand-domain candidates (a Wikidata brand's website, a domain derived from the entity's names) and verification confirms it (same Microsoft Entra tenant, RDAP registrant, redirect), it is attributed to the entity with those signals. A domain whose operator is a named organisation (*unconfirmed-organisation*) is not reassigned this way.

Matching rules:

- Domain-name and legal-form-insensitive matches count only if exactly **one** accepted relationship fits. A domain name matching several group companies is attributed to the entity as a group domain.
- A registrant whose distinctive core name equals exactly one accepted subsidiary's, but with another legal form, is taken as that subsidiary after a change of legal form ("Fiserv Solutions Inc." → "Fiserv Solutions, LLC").
- Domain names are also compared with the *brand core*: the name without trailing generic words such as networks, systems, software, technologies, bank or financial (enterasys.com → Enterasys Networks, Inc.).
- Registrant names with a trailing description after a complete legal name are trimmed.
- **Central registration.** Groups often register their subsidiaries' domains in the parent's name. A domain registered to the entity therefore goes to an accepted subsidiary if domain discovery found it for that subsidiary, or if the domain name is exactly one subsidiary's name (and not the entity's): admlogistics.com, registered to Archer-Daniels-Midland Company, belongs to ADM Logistics, Inc. Otherwise it is the entity's own (brand) domain.
- Related domains are reference points for domain verification (redirect targets, Microsoft Entra tenants), but they never stop domain discovery from finding a subsidiary's domain among them. Only the entity's own stated domains and the group top's domains are never assigned to another organisation.

Matching order: an exact name match (legal form included) with the entity or an accepted relationship comes first; then predecessors; then matches that ignore the legal form. So "Broadcom Corporation" goes to the subsidiary Broadcom Corporation even though Broadcom Inc.'s Wikidata label is "Broadcom". Short names are accepted when they carry a legal form ("CA, Inc."). A name counts as an organisation if it has a legal form or an organisation word (bank, trust, group, technologies, foundation, …).

**Predecessors and former names.** Organisations that merged into the entity or that it replaced (FDIC merger history, Wikidata "replaces"/"merged into"), and the entity's former names, are recognised. A domain operated by one of them is attributed to the entity, and no subsidiary claim is made for it: SunTrust Bank's domains belong to Truist, but SunTrust Bank is not a current subsidiary.

**Domains as subsidiary leads.** Domains operated by an organisation X (an organisation name, not a private individual's) that isn't the entity, its known parent or a predecessor create one **tier-B** claim (listing all of X's domains) (`domain_ownership` family) that X is a subsidiary. Under the acceptance rules this needs a second independent source, e.g. Wikidata or a GLEIF entity-supplied relationship, before X is reported. X is also looked up in GLEIF (exact legal name, unique): if its direct or ultimate parent is the analysed entity, that is a tier-A relationship.

Domains registered to a sister company (same parent) stay unconfirmed, unless the sister is a confirmed member of the entity's group (section 7a). Then they are attributed `group`.

**Reference points.** Related domains operated by the entity are added to domain verification (redirects to them, their Entra tenants).

## 7a. Group context (climbing to the top of the group)

The analysed entity is often not the top of its own group. For example, dell.com resolves to Dell Inc., an operating company of Dell Technologies Inc., and the group's subsidiaries are listed under the holding company. structurefinder therefore climbs from the entity to the top of its group, **without changing which entity is analysed**, and collects the top's subsidiaries as **group members**.

**When it climbs.** A parent is climbed to only if all three hold:

1. **Strong link.** The parent relationship is accepted with a tier-A source, or accepted with GLEIF evidence that it is the *ultimate* parent.
2. **Same business.** The parent shares the entity's distinctive name, or its website domain. Sharing the name means one brand core (name without legal form and trailing generic words such as holdings, group, technologies) is a word-prefix of the other: Dell / Dell Technologies, Jamf / Jamf Holding, Consolidated Edison Company of New York / Consolidated Edison. A single common leading word (American, National, United, First, Southern…) is not enough.
3. **Not a financial owner.** The parent is not a government, a fund or another financial investor (sovereign, pension, private-equity, "capital partners", "… Fund"). Their other holdings are not the entity's business.

Ultimate parents are preferred over direct ones. Climbing repeats from the parent reached, up to `--max-group-depth` levels (default 3). Google LLC is not climbed to Alphabet (different name and website), GEICO not to Berkshire Hathaway, and a company owned by a private-equity fund not to the fund.

**Group members.** The accepted subsidiaries of each company climbed to, under the normal acceptance rules, minus the entity itself, the companies on the climbing path and the entity's own subsidiaries and parents. They are reported in a separate `group` section, **never** as the entity's subsidiaries: most sources (Exhibit 21, GLEIF) do not say which of them sit under the entity and which beside it.

**Uses.** Group members get domains like subsidiaries do, with their own lookup budget of 100 domain guesses (none for branch offices). The top's names and domains become verification reference points (a domain registered to, or redirecting to, the group top is the group's). Related domains operated by a group member are attributed `group`. An unconfirmed subsidiary claim that turns out to be a confirmed group member is annotated as such. `--no-group` turns all of this off.

## 8. Known failure modes

- **Name collisions.** These are handled by requiring identifiers or same-register matches. Name-only evidence is always tier B.
- **Stale data.** Recent acquisitions or divestitures may not yet be reflected. Old Exhibit 21s are ignored, as are ended Wikidata statements and inactive GLEIF relationships.
- **Crowd-sourced errors in Wikidata.** Wikidata is tier B and always needs a second source.
- **Shared infrastructure.** Hosting providers and MSSPs can make unrelated domains look related. For that reason infrastructure is used only to verify domains, and only through the Entra tenant ID (a strong signal), never to create relationships.
