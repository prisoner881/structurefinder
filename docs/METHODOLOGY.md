# Methodology

The design goal is **precision over recall**: it is better to leave a real parent/subsidiary relationship out than to report one that does not exist. Every rule below follows from that goal.

## 1. What "parent" and "subsidiary" mean here

A parent **controls** a subsidiary. In practice that means it consolidates the subsidiary in its financial statements, or holds more than 50% of shares or votes, or can appoint a majority of the board. The tool deliberately does **not** report:

- minority stakes, joint ventures (exactly 50%) or ordinary investors;
- brands, products, divisions or business units that are not separate legal entities;
- franchisees, partners or customers.

Brands and products the company operates itself are not subsidiaries, but their domains are reported separately as **brand domains** (section 6).

Exhibit 21 entries with a stated ownership of 50% or less are dropped, and so are entries listed under a heading for joint ventures, joint operations, associates or equity-accounted investments. Wikidata ownership statements ("owned by", P127, and "owner of", P1830) also record investments; Wikidata lists an investment conglomerate as "owner of" a listed beverage company in which it holds a minority stake, for example. So they count as control only:

- with a stated stake (P1107) above 50%; or
- without a stated stake, if the owner is the **sole** recorded owner **and** the owned company is not *currently* stock-exchange listed (a P414 statement without an end time; acquired companies keep their old, ended listings).

## 2. Entity resolution

Everything downstream depends on identifying the right legal entity, so resolution is strict.

Candidates are collected from Wikidata, GLEIF, SEC and Companies House. Wikidata items are found by their official website on the input domain:

- by exact URL;
- by searching the domain label for items whose website is on the domain (a website recorded on a subdomain). If the exact query already found organisations, only items *named* like the label are added, so a university's domain does not pull in its separately recorded colleges and schools;
- through the single operator/owner/developer (P137/P127/P178) of a product or service item that lists the domain: a streaming-service item → the company that operates it;
- if nothing was found, by the name the website gives itself (og:site_name, application-name, schema.org name), keeping only items whose website is on the domain.

If no item lists the domain and the whole site redirects to another domain (acme.example → acmehealth.example), the same searches are made for the redirect target. If items list the domain but the result is ambiguous and the site redirects, the organisations listing the redirect target join the candidates and the top-of-group rule (below) is tried once more; it must choose one of them (anchor `domain:top-of-group-with-redirect-target`; acmeind.example → acmeinc.example → Acme, Inc.).

**Identifiers taken from Wikidata are vetted before use.** A Wikidata item sometimes conflates a group with its national subsidiaries. For example, the item "Acme" (an industrial conglomerate) has carried the LEI and UK company number of its UK subsidiary Acme plc, and trusting those would make acme.example look like a subsidiary of Acme AG. Therefore:

- an item with **more than one** value for an identifier (LEI, CIK, company number) or for its country gets no value at all;
- an LEI or CIK is kept if the GLEIF/SEC record it points to has exactly the item's full legal name, legal form included ("Acme Limited" / ACME LIMITED). The recorded countries may then differ, because Wikidata's country is often the head office rather than the place of incorporation (Switzerland vs Bermuda). The Dutch royal designation is optional here ("Acme N.V." / KONINKLIJKE ACME N.V.);
- otherwise the jurisdictions must be compatible and the names must agree in one of these ways:
  - the same name;
  - identical apart from spacing, with the legal form on both sides ("AcmeOil Corporation" / "Acme Oil Corporation");
  - the same words in another order, with the legal form on both sides (SEC lists some filers surname-first: "SMITH J R INC" for J.R. Smith, Inc.);
  - the same apart from legal form, when both jurisdictions are known;
- an LEI or CIK is also kept, with compatible jurisdictions, in two more cases:
  - the record's legal name is one of the item's own legal-name aliases ("Acme Company" on the item "Acme"; the alias must share the item's first word);
  - the record is named like the input domain, ignoring legal form, punctuation and trailing holding words ("holdings", "holding", "group", "& Co."). Examples: ACME FOODS, INC. for acmefoods.example; Acme Holdings, Inc. for acme.example; Beta & Co. Inc. for beta.example. Other trailing words (bank, financial, services) are not ignored, so a subsidiary named after the group does not qualify;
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
| `domain:registration-org` | weak | the domain's own registration (RDAP registrant) or TLS certificate, as domainfinder recorded it for the seed domain, names exactly the organisation the copyright line names (only set on candidates that copyright line produced) |
| `name:exact` / `name:core` | — | the supplied name equals the candidate's name exactly / apart from legal form |

Selection rules:

- **With a domain**, only candidates with a domain anchor are considered. If a name is supplied, candidates matching it are preferred, and an exact legal-name match beats a match that ignores the legal form ("Acme Inc." vs its subsidiary Acme Corporation, whose Wikidata label is "Acme"). Strong anchors win. A weak anchor alone is enough only if it agrees with the supplied name, or (with no name supplied) if it comes from the site's own schema.org `legalName`, or if the site's schema.org `name` **and** its copyright line give the same legal name and a registry (GLEIF or SEC) holds exactly that name (a seafood company: schema.org "The Example Co.", copyright "The Example Company", one GLEIF record), or if the copyright line and the domain's own registration or certificate organisation (from the domainfinder run on that domain, privacy services excluded) give the same legal name, a registry holds exactly that name, and the domain label begins with that name (acmelearning.example for "Acme, Inc."; at least 4 characters). The label condition matters because a subsidiary's or brand's domain is often registered to the parent and carries the parent's copyright: brightquiz.example registered to and copyrighted by Acme, Inc. does not resolve to Acme. Two registry records of that exact name (namesakes in different states) leave the result ambiguous. A copyright line alone resolves an entity only if the copyright holder is named like the domain (the label rule below) **and** is an exchange-listed SEC registrant of exactly that name (acmegroup.example: "© AcmeGroup, Inc", SEC's ACMEGROUP INC). Otherwise it never does, because subsidiaries' sites often carry the parent's copyright. Each distinct spelling of a stated name is searched, and HTML escapes in schema.org text are decoded.
- **The listed company behind a domain (no name given).** Exchange-listed SEC registrants named like a candidate, like the name the site gives itself or like the domain are looked at (at most eight). The name only decides whose annual report is read. If exactly one report gives the domain as the filer's website, that registrant is the organisation, even if another source pointed elsewhere.
- **Old and new company of the same name.** After a spin-off or a change of name, two organisations can be linked to one domain. If the other tie-breaks leave more than one, the only candidate whose newest SEC annual report gives the domain as its website is chosen. If none or several do, the result stays ambiguous.
- **A listed company known only to the SEC.** If no candidate is tied to the domain and the supplied full legal name is exactly the name of **one** exchange-listed SEC registrant, that registrant is accepted only if its **newest annual report gives the domain as its own website** ("our website address is www.acme.example"; anchor `domain:sec-annual-report-website`). The name alone is not enough: unrelated companies in different states do share exact legal names. Other organisations' websites that a report mentions don't count, and neither does the address in the filing's XBRL namespace, which filing agents sometimes make up from the filer's name. Without a domain the result stays ambiguous.
- When several organisations list the same website (for example, crowd-sourced data listing a social-media app's domain as a football club's site), the tie is broken if **exactly one** candidate's name equals the domain label. Punctuation is ignored, and "&" may be read as "and" or dropped, so "A&B" equals `ab`. The label may also carry a trailing corporate word ("corp", "inc", "group", "holdings", "global", "usa", "hq") if at least three characters remain: acmecorp.example → Acme, not Acme Generation. If no candidate matches that way and neither the top-of-group rule nor the parent rule (both below) decides, a last resort lets the candidate's name drop a trailing "Holdings", "Group", "International" or "Worldwide" (acmeresorts.example → Acme Resorts International). It applies only to exactly one such candidate, and only if no other candidate is its parent (so a subsidiary such as Acme International Sarl is never chosen for acme.example). Several label-named candidates that are the same company (names equal apart from the legal form, no conflicting registry identifiers: the brand item "Acme" and "Acme, Inc.") are merged first, unless one is recorded as the other's parent ("Acme" and its subsidiary "Acme A/S"); then the top-of-group rule applies. Wikidata statements that make two same-named items each other's parent contradict each other and are ignored for this merge (a duplicate "AcmeGroup" item listing AcmeGroup Inc. as its subsidiary, while AcmeGroup Inc.'s item lists the duplicate as both parent and subsidiary). For the top-of-group rule such a cycle still leaves the result ambiguous.
- Otherwise, when the candidates are **companies of one group**, the **top of the group** is chosen (anchor `domain:top-of-group`; the resolution notes say why). A candidate is the top if no other candidate is its parent, and every other candidate is either:
  - **below it**, transitively: through a GLEIF direct/ultimate parent relationship, a Wikidata parent/subsidiary statement or a controlling "owned by" statement, or its SEC Exhibit 21. An Exhibit 21 shared by two candidates (one combined annual report) is ignored, because it says nothing about who owns whom. Or:
  - **a record without an LEI or SEC CIK whose name is the top's distinctive name with more words** ("Acme" / "Acme South", "Example Health Association" / "… of the Midland States").

  - **a record with identifiers but no recorded parent among the candidates that carries the top's distinctive name** (same or longer: "Acme SLU", "Acme Deutschland"). This is common for foreign subsidiaries that report no parent to GLEIF (reporting exceptions such as NON_CONSOLIDATING). It is allowed only if all of these hold:
    - the top has an LEI or SEC CIK;
    - at least one candidate is recorded below it;
    - the records accepted on name alone do not outnumber the records recorded below it.

  Candidates whose LEI record GLEIF has retired (merged or dissolved companies whose Wikidata items still list the domain, e.g. a merged German subsidiary's item that still lists the group's domain) are set aside: they neither block nor become the top, and at least two live candidates must remain.

  Exactly one candidate may qualify. Cycles, unrelated candidates, a candidate recorded under another parent, or name-only records without any recorded link leave the result ambiguous. Examples: an agribusiness group's domain → its top company, with most of the group's national companies reporting it as their GLEIF parent; a semiconductor company's domain → its holding company (above the former operating company and its national companies); an airline's domain → its group holding company (above the operating airline); a health non-profit's domain → the national association.
- If no candidate qualifies as the top, the companies listing the website may all belong to a **parent that is tied to the domain only on weaker evidence** (a domainfinder GLEIF match, a legal name on the site, or the copyright line and the domain's registration together, as above). A typical case is a group that has renamed its own website item to a new brand while its national subsidiaries still list the group's domain. That parent is chosen (anchor `domain:parent-of-website-listers`) only if all of these hold:
  - it is the **only** such candidate, and it is recorded below none of the companies listing the website;
  - **at least one** of those companies is recorded below it (GLEIF, Wikidata or Exhibit 21, transitively, as for the top of the group);
  - **each of the others** is a record **without an LEI or SEC CIK** whose name is the parent's distinctive name, or the domain label, followed by more words ("Acme (India)", "AC Italia Holding" on ac.example for ACME CORPORATION).

  A company listing the website that has its own identifiers and is not recorded below the parent, or an unrelated organisation, leaves the result ambiguous.
- After selection, other candidates are folded in when their names agree, their jurisdictions are compatible and their identifiers don't conflict, **and** either:
  - they are also tied to the domain (e.g. Wikidata's "Acme" and GLEIF's "ACME CORPORATION" named on acme.example), or
  - they are the **only** record whose legal name exactly equals the supplied name (e.g. GLEIF's "Acme Aktiengesellschaft" for `--domain acme.example --name "Acme Aktiengesellschaft"`).
- A chosen entity **without any registry identifier or legal form** (a Wikidata item for the group or brand, "Acme Group") also takes in the legal company behind it whose name does not otherwise agree ("Deutsche Acme Aktiengesellschaft"). All of these must hold:
  - domainfinder's GLEIF match for the domain is that company;
  - the domain's own registration (RDAP registrant or certificate organisation) names it exactly;
  - the entity's distinctive name is part of its name;
  - no GLEIF parent of the company carries that name or its distinctive first word. Such a parent ("Acme Sohn AG" above "Acme Pharma GmbH") is the group's top, and the registrant is only one of its operating companies. A parent with another name, such as a family holding, does not prevent it.

  Jurisdictions must still be compatible and identifiers must not conflict.
- **SEC linking by stock ticker.** If the Wikidata item records a current ticker on a US exchange (P414 NYSE, Nasdaq or NYSE American with a P249 ticker, not deprecated, no end date), the ticker is looked up in SEC's list of exchange-listed companies. It is used only if exactly one ticker resolves to a registrant whose name is the item's distinctive name or extends it ("Acme Ltd." for Acme; "Acme Corp" is not accepted for "Acme Generation"). An entity without a CIK gets that registrant's CIK. An entity whose CIK is **no longer exchange-listed** (a predecessor, e.g. Acme & Partners, Inc. for Acme & Partners Ltd.) gets the listed registrant's CIK instead, and its LEI is dropped unless it is consistent with the new registrant, so that GLEIF linking can look the LEI up again by the SEC name. A CIK that is itself listed is never replaced. The notes record every such change.
- **SEC linking.** If the resolved entity has no SEC CIK, its exact legal name is looked up in SEC's company list. The CIK is kept only if exactly one filer matches and its state of incorporation is compatible. For filers incorporated outside the US, the jurisdiction is left unknown: Wikidata records the head-office country, so a US-based company incorporated in Curaçao or Ireland would otherwise look inconsistent with its own SEC record (an oilfield-services company lost its CIK this way in 0.16.0).
- **GLEIF linking.** If the resolved entity has no LEI, its exact legal names are looked up in GLEIF. These are the names carrying a legal form, including the Wikidata item's legal-name aliases that share its first word ("Acme AG" for the item "Acme"). If the entity has an SEC CIK, only the SEC legal name is used, so that the LEI and the CIK belong to the same company. The LEI is kept only if exactly one live record matches, its jurisdiction is compatible and its identifiers don't conflict.
- **With only a name**, the candidate must be corroborated by at least two independent sources linked by identifiers (e.g. GLEIF and Wikidata via the LEI). When a domain was given but nothing ties a company to it, this is enough only if the company's own website is named like the domain under another ending (acme.net for acme.com): unrelated companies of different countries share short names. Alternatively, the supplied name must include a legal form and match exactly **one** GLEIF record.
- **A domain that forwards to its owner's website.** If only name matches are left and the domain forwards elsewhere, a candidate is chosen (anchor `domain:forwards-to-listing-parent`) when the SEC filer that runs the target website lists it, by its exact legal name and in a compatible jurisdiction, as a subsidiary. The filer runs the website if its annual report gives the address or the website's copyright notice names it. Exactly one candidate may qualify. If the company is in no registry, or only its owner was found, the filer's list is searched for the supplied name instead: exactly one entry must have it, legal form apart, and that entry is the company. The filers considered are those tied to the domain and up to three that list a company of that name.
- **The company's own statement, as a last resort.** Many privately held companies are in no registry this tool can search. If the rules above identified no company, the full legal name stated by the company's website (copyright line, schema.org) or by the domain's registration is used (anchor `domain:stated-legal-name`). All of these must hold: Institutions (colleges, school districts, towns, counties, churches) have no legal form in their name: for them the supplied name itself is accepted when the website or the registration gives exactly that name, the domain does not forward elsewhere, and nothing points to an owner.
  - the name has a legal form;
  - its first words spell the domain label, or it begins with the supplied name. Brand websites often carry only their owner's name ("© Globex LLC" on widget.example), which is not the company asked for;
  - a name known only from the registration **is** the domain label or the supplied name, legal form apart. Large groups register their domains to a service, licence or trust company ("Acme Services, Inc.");
  - it is not merely the beginning of the supplied name ("Acme SE" for "Acme Brasil" is the group);
  - it is not a company that holds the trademarks or licences ("Acme IP Holdings, LLC");
  - no second name qualifies.

  In "Widget Holdings LLC dba Acme" and "Acme is a DBA of Widget Holdings LLC" the trade name has to be the domain label or the supplied name, and the company is Widget Holdings LLC.

  If neither the copyright line, schema.org data nor the registration gives such a name, the running text of the company's own pages is read (anchor `domain:website-legal-name:own-pages`): the supplied name or the domain label, followed by a legal form, with at most three generic words between them ("Technologies", "Group"): "Acme Investment Advisors LLC" is an arm of Acme, not Acme. A name without such extra words counts from two mentions and comes first; a longer one needs three. Two names of the same kind leave the company unidentified, and "Company" in a menu is not a legal form.

  Such an entity usually has no identifiers, so its parents rest on names and need two independent sources. A note in the result says where the name comes from.
- If more than one candidate survives, the result is **ambiguous**: the candidates are listed and no relationships are reported.

### Leads to the owner of an unidentified company

When no entity is identified, the acceptance rules below have nothing to work on. The run then reports `possible_owners`, from the website and the domain's registration only:

| Evidence | Meaning | Confidence |
|---|---|---|
| The domain forwards to a page *within* another organisation's website (language pages do not count) | a brand, product or bought company of it | medium |
| The domain forwards to another website's front page | the company was renamed, or belongs to it | low |
| The company's own website says it is a subsidiary of, or owned by, another company, or names a `parentOrganization` | part of that company | medium |
| A slogan ("A Globex Company") | same, but such phrases can also be praise | low |
| The domain's registration or certificate names another company | part of it, or its supplier or former owner | low; medium when the website names that company too |

Two kinds that agree on one organisation give high confidence.

Left out: a name that may be the company itself (longer, shorter or abbreviated), pages that offer the domain for sale, hosting platforms, the same name under another ending, companies that only hold trademarks, private persons who registered the domain, and statements in which the company itself is not named (a director's biography names other companies' owners). If the registration also names the company's own legal name, another registered name counts only when the website names it too.

## 3. Evidence tiers

| Tier | Meaning | Sources |
|---|---|---|
| **A** | authoritative, sufficient alone | GLEIF relationship with corroboration level `FULLY_CORROBORATED` or `PARTIALLY_CORROBORATED`; SEC Exhibit 21 of the entity's own latest annual report; SEC Exhibit 21 of another registrant listing the entity's exact legal name in the same register (never from a combined report the entity itself co-filed); Companies House corporate PSC with majority control; FDIC regulatory high holder; Federal Reserve NIC controlling relationship; CMS enrolment ownership above 50% (an ownership or general partnership interest, never a loan secured on the provider or a management role); IRS Form 990 Schedule R of a US non-profit listing an organisation it controls (disregarded entity, controlled tax-exempt organisation, or a taxable partnership/corporation it controls or owns above 50%); Norwegian shareholder register holding above 50% of all shares; Danish CVR legal-owner register stake in a band starting above 50% (66.67% or more); FERC Form 1 schedule 103 (corporations controlled by the respondent) with more than 50% of voting stock |
| **B** | credible but noisy, needs a second independent source | a domain supplied as the group's (domainfinder) that is registered to the organisation; GLEIF `ENTITY_SUPPLIED_ONLY` relationships; Wikidata P749/P355 statements and P127 statements that indicate control (section 1); website statements and schema.org data; SEC Exhibit 21 matches that rest on the name only; the immediate or highest-level owner stated in an active SAM.gov registration with the entity's exact legal name (parents only; registrations that disagree are ignored); a Danish CVR stake in the 50–66.67% band (it may be exactly 50%); an interest above 50% in a current FCC ownership filing (Form 602/175) made in the last five years (layout inferred, see SOURCES); an organisation owner of a broker-dealer in FINRA BrokerCheck (no percentage); a FERC Form 1 schedule-103 entry without a percentage; a FERC Form 1 control statement naming the counterparty next to a control word (no stake of 50% or less, no joint venture, and for subsidiaries a reference to the respondent) |
| **C** | hint only, never counted | Entra tenant matches, RDAP registrants and registration contacts (used only to verify *domains*) |

GLEIF records are discarded if the relationship is not `ACTIVE`, its relationship period has ended, or the record is retired/annulled/duplicate. A lapsed record that hasn't been updated for more than two years is downgraded one tier. Wikidata statements are discarded if deprecated, if they have an end time (P582), or if the organisation has a dissolution date (P576). Exhibit 21s older than about three years are ignored.

## 4. Acceptance rules

Claims from all sources are clustered by counterparty. Clustering uses shared identifiers, or matching names (exact, or equal apart from a missing legal form) with compatible jurisdictions and no conflicting identifiers. For each cluster:

- **accepted, confidence `high`**: at least one tier-A source;
- **accepted, confidence `medium`**: a **current self-reported GLEIF relationship** (corroboration `ENTITY_SUPPLIED_ONLY`, active, published, not lapsed, updated within the last 18 months), even on its own; *or* at least two **independent source families** at tier B or better. The families are `gleif`, `sec`, `wikidata`, `companies_house`, `fdic`, `fed_nic`, `cms`, `irs990`, `sam`, `no_register`, `dk_cvr`, `fcc`, `ferc`, `brokercheck`, `website`, `parent_website` and `domain_ownership`, and two claims from the same family count once;
- **rejected** otherwise. Rejected claims are visible only with `--show-unconfirmed`, together with the reason.

**Membership networks.** Some brands are networks of independent firms rather than groups: in an accounting or professional-services network, each country's member firm is a separate legal entity owned by its own partners, not by the network. Wikidata records member firms with "parent organization" (P749) / "has subsidiary" (P355), and member firms register the network's domains, so the two-source rule would accept a member firm as a subsidiary from evidence that only shows membership. When the analysed entity's Wikidata item is an instance of a membership-network class ("professional services network"), its P749/P355 statements and the domain registrations of its member firms are therefore tier C (listed among unconfirmed relationships, never accepted). The same applies to a "parent organization" that is such a network. Tier-A sources (filings, consolidation data) and Wikidata "owned by" statements with a controlling stake still count.

A claim that refers to the entity itself is ignored. An organisation accepted as the entity's parent is never also reported as its subsidiary. That claim is rejected: it arises from combined annual reports, whose subsidiary list starts with the holding company (an airline's operating company files one 10-K with its holding company).

### Identifiers first, fuzzy matching only with corroboration

Names are a poor key, so clustering works in this order:

1. **Shared identifiers** (LEI, CIK, Wikidata ID, UK company number, RSSD, FDIC certificate).
2. **Assigned identifiers.** Name-only records (Exhibit 21 entries, domain registrants) get an LEI when GLEIF has exactly one live record with that exact legal name in a compatible jurisdiction (limited by `--max-identifier-lookups`).
3. **Deterministic names:** identical after normalisation, or identical apart from a missing legal form, with compatible jurisdictions and no conflicting identifiers.
   If a record matches several clusters this way (a group with dozens of "Acme Mobility" companies in different countries), it joins one only if exactly one of them shares an identifier with it, or else exactly one has the same jurisdiction, or else exactly one has the same full name including the legal form. Otherwise it is kept apart rather than attached to an arbitrary company. For example, domains registered to "Acme Mobility GmbH" go to the German Acme Mobility GmbH, not to a same-named company in another country listed earlier.
4. **Fuzzy names, only if corroborated.** A similarity of at least 90 (legal forms, punctuation and word order ignored; the first distinctive word must agree) merges two records only when something independent agrees: the same company register, a shared website domain, or the same Open PermID. Entries from the same authoritative list, and identical names with different legal forms, are never merged. Each merge is listed in `name_matching`.

An uncorroborated near-match (at least 85) is never merged. A rejected relationship that resembles an accepted one carries a `possible_match` note for a human to check.

### The company's website as a second source

The website is a source family of its own (tier B), read last, after the other sources have named possible parents:

- **It supports a claimed parent** when one of its pages names that parent as copyright holder ("© 2026 Globex Corporation") or as owner ("Widget LLC, a Globex company"). The name must be complete: "© Globex Energy" does not name Globex. Denials and past tense ("formerly a Globex company") do not count. A name in a copyright notice that no other source connects with the company is ignored: agencies and platforms print theirs on customers' sites.
- **It introduces a parent** only when three facts agree: the company's domain forwards to another website; that website's copyright notice names an organisation; and the company's domain is registered to that organisation (source family `registrant`). The entity itself, under any known name, and its own subsidiaries are excluded.

- **It confirms a parent that lists the company in its SEC filing** when the company's domain forwards to that parent's own website.

**The supposed parent's website** is a family of its own (`parent_website`, tier B), because it is another party's statement. It is read only for a parent that exactly one tier-B source names, and supports it when it links to the company's domain from its home page, or links to or names the company on a page that presents its own companies or brands. Pages about customers, partners, news and investment portfolios do not count: investors list minority stakes and companies already sold. When one source names several parents (a joint venture, former owners), none of them is checked.

The registrant alone never counts. After a sale or a spin-off, domains often stay registered to the former parent for years.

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

- **FDIC BankFind:** a holding company's active insured banks; a bank's top-tier holding company. An employee stock ownership plan recorded there is a shareholder and is not reported as a parent.
- **Federal Reserve NIC** (optional local files): every organisation the entity controls, banks and non-banks.

The entity is linked to FDIC only by an exact, unique legal-name match (FDIC abbreviations expanded), and to NIC by LEI or by the RSSD ID from FDIC. A non-bank matches nothing, so these sources add no claims for it.

## 5. Domain discovery

Domains are looked up for every **accepted** parent and subsidiary.

1. **Stated website.** The organisation's official website in Wikidata, found directly or by looking up its LEI/CIK in Wikidata. URLs that are profiles on shared platforms (e.g. a company page on a social network) are ignored.
2. **Guess and verify** (unless `--no-domain-guessing`). From the name without its legal form, up to four domains are tried: `acmewidgets.com`, `acmewidgets.<ccTLD of jurisdiction>`, the brand core without generic trailing words (`Acme Networks` → `acme.com`) and `acme-widgets.com`. Names longer than three words are skipped. A guess is kept only if at least one strong or medium verification signal holds (see below).

   A website that shows only the legal name is not enough, because another company with the same name in another state could own that domain.
3. If nothing is found, the relationship is still reported with `domain_status: "not_found"` and the notice **"Domain could not be obtained."** Organisations beyond `--max-domain-lookups` get `domain_status: "not_attempted"` and an explanatory notice.
4. **Needs further research.** An accepted subsidiary without a domain is also listed in `research_needed` when its ownership is beyond reasonable doubt: it is accepted at high confidence (a tier-A source) **and** supported by at least two independent source families at tier A or B (for example GLEIF and SEC Exhibit 21, or GLEIF and Wikidata). Those companies belong to the entity; what is missing is their domain, which a person can look for. They may have none (holding, finance and service companies often do not), share the entity's own domains, or use one the sources do not reveal. Subsidiaries accepted on a single source family are not listed, nor are group members, parents or unconfirmed claims. The list changes nothing about acceptance or domain discovery.

Each domain lists the method and the verification signals that support it.

### Verification signals

Domain verification is shared by subsidiary domains and brand domains (`src/structurefinder/verify.py`).

| Strength | Signal |
|---|---|
| strong | the domain is verified in the **same Microsoft Entra tenant** as one of the analysed entity's domains. A domain can be verified in only one tenant, so this shows common administration |
| strong | the domain's **RDAP registrant organisation** is the analysed entity (e.g. acme.example → "Acme Platforms, Inc."). Privacy/proxy registrants are ignored |
| strong | the site **redirects** to one of the analysed entity's domains |
| strong | a **registration contact's e-mail address** (registrant or administrative contact, RDAP) is at one of the analysed entity's domains (`domains@acme.example` on `acme-brand.example`): the entity administers the registration |
| medium | the RDAP registrant is the subsidiary itself by full legal name (another company with the same name could hold the domain) |
| medium | the site **states** that it is part of / a subsidiary of the analysed entity |
| medium | the site names the analysed entity as its **operator** (schema.org `legalName` or copyright line, with legal form) |
| medium | subsidiaries only: the site shows the subsidiary's **full legal name with legal form** *and* names the analysed entity |
| medium | a **technical contact's e-mail address** is at one of the analysed entity's domains (technical contacts are often the DNS or hosting provider, hence medium only) |
| medium | a registration contact's **phone number** is the entity's business phone (SEC), allowing for a missing country code |
| medium | a registration contact's **postal address** is the entity's head-office address (SEC business address, GLEIF headquarters address): same postcode, same house number and a distinctive word of the street name |

**Registration contacts** (`src/structurefinder/contacts.py`). Registrant and administrative contacts are used in full. For technical contacts, which are often the DNS or hosting provider, only an e-mail address at the entity's own domain counts (medium), and not at all when the analysed entity is itself an infrastructure provider (CDN, cloud host, registrar…), which may be the technical contact for its customers. Contacts are ignored when:
- the contact belongs to a privacy or proxy service, a registrar, or a brand-protection or corporate domain-management service (by organisation name or e-mail domain), or the phone number is the registrar's own;
- the analysed entity is itself the domain's registrar or reseller (a registrar or hosting company acting for a customer);
- the RDAP registrant is a named organisation other than the entity (or the subsidiary being checked): the registrant name takes precedence.

GLEIF *legal* addresses are not used, because they are often a registered agent's; head-office addresses that are a known registered agent's address are dropped as well. For the top of the entity's group, its phone and head-office addresses count as the entity's, as its names already do.

A mere mention of the analysed entity in a site's text is **not** a signal. For example, the site of an independent oversight body funded by a social-media company mentions that company's legal name.

## 6. Brand/product domains

Subsidiary discovery maps domains to *legal entities*. Many of a company's domains belong to no subsidiary because the company runs them itself. A social-media company's flagship site and its newer app's domain, for example, are operated by the company directly; the name the flagship site carries is the company's former name, not a subsidiary. These domains are reported in a separate **brand domains** list. They are never presented as subsidiaries.

**Candidates:**

- official websites (Wikidata P856) of:
  - predecessors: organisations the entity "replaces" (P1365) or "follows" (P155), or that were "replaced by" (P1366), "followed by" (P156) or "merged into" (P7888) the entity. Predecessors without a recorded website contribute their name instead;
  - the entity's brands (P1716);
  - items it is "owner of" (P1830) or that are "owned by" it (P127), where the statement indicates control (section 1);
  - subsidiaries asserted only by Wikidata, which were rejected as legal relationships but whose websites can still be checked.

  Dissolved organisations and discontinued products/services (P576, P2669, P730) are skipped.
- FDIC (banks): websites of the entity's banks; names of banks merged into them (e.g. Example Bank → Acme Bank after a merger); former names of the holding company (e.g. "A&B CORP");
- domains derived from the entity's current and former names, for example "Acme Inc" (a former name in SEC EDGAR) → acme.com. Each name also yields a variant without generic trailing words ("Example Bank" → example.com) and one without "&" ("A&B" → ab.com).
- domains already reported for the entity or for an accepted parent or subsidiary are excluded.

**Confirmation:**

- **high** confidence: a strong verification signal (Entra tenant, RDAP registrant, redirect), or a redirect to a brand domain already confirmed with high confidence;
- **medium** confidence: a medium verification signal (the site states it is part of the entity, or names the entity as its operator);
- otherwise a Wikidata candidate is **unconfirmed**. It is listed only with `--show-unconfirmed`, with the reason. An unconfirmed domain derived from a name is dropped silently, since it is only a guess.

At most `--max-brand-lookups` candidates (default 100) are verified. Stated websites come first, then name-derived candidates, with FDIC predecessors most recent first. The rest are listed as unconfirmed ("not checked").

A confirmed brand domain means the domain is administered or registered by the company. It does not mean the product is current: a social-media company still holds the domains of start-ups it acquired and closed years ago. For attack-surface purposes those domains still belong to the company.

### Domains operated for clients

Service providers register and run domains on behalf of their customers: hosted online banking for client banks (`secure-<bank>.example`), marketing e-mail for client brands (`<client>-email.example`), client-branded merchandise stores (`<client>store.example`), patient portals for pharmaceutical clients (`<drug>portal.example`). The ownership signals rightly tie these domains to the provider, but they are not its brands. They are listed separately, as **client domains** (`client_domains`), and stay reported as operated by the entity; a related domain's attribution stays "entity", with the template added to its basis.

A confirmed brand domain is a client domain when its name follows a **template** shared by several of the entity's brand domains (a fixed prefix or suffix) and the varying part names a client rather than the entity:

- at least **4** domains share a hyphen-separated prefix or suffix (`secure-…`, `…-email`), or at least **10** share a suffix written without a hyphen (`…ips`, `…store`), each with a different varying part of at least 4 characters;
- the template is widened while three quarters of its domains share the next character, so it ends where the names start to differ (`con-…` over `con-way…`, `impact-…` over `impact-trailblazer<region>`): one programme in several regions or variants is not a set of clients;
- the fixed part is not the entity's name, a subsidiary's or the group's, nor the name of one of their domains or of the entity's brand domains (`<brand>-<country>` families stay brands), and none of its hyphen-separated words is such a name, however short;
- the fixed part is not a word marking an environment or a marketing form of the entity's own sites (`test-…`, `staging-…`, `demo-…`, `my-…`, `get…`);
- the fixed part is not a legal form (`<name>-llc`: such domains name companies, such as joint ventures, not client sites);
- a short suffix written without a hyphen (up to 4 letters) must be a word of its own, not the tail of a longer one: when more than half of its domains continue it with the same letter (`…collection`, `…recognition`, `…promotion` sharing `tion`; `…direct`, `…connect` sharing `ect`), it is not a template;
- at most half of the varying parts are generic words (program, rewards, bonus, club, card, offers, shop, store, members, …): `extra-bonus`, `extra-program`, `extra-reward` are a programme of the entity's own, not sites named after clients;
- a template over the entity's own brands is not for clients: when at least a third of the varying parts name another of the entity's domains (by prefix, either way: `<banner>giftcards` beside `<banner>market.example`, `<banner>.pharmacy`), the domains are the entity's own, one per brand or division. Only domains outside every candidate template count, because a provider often runs several services for the same client (`secure-<bank>`, `<bank>-email`);
- the entity's own naming style is not a client template: a fixed part that is a word of the entity's (or its group's) own name (`<product>health` for Example Health, Inc.) never is, and a domain containing the distinctive first word of the entity's name (`myacme`, `testwithacme` for Acme Diagnostics, Inc.; at least 4 letters, not a common word such as American, National, First or Health) stays a brand domain;
- the root of a family stays a brand domain: when the varying parts of other domains extend one domain's varying part (`<place>linksacademy` and `linksacademy`), that domain is the entity's own brand and the others its local editions;
- a domain whose name carries the entity's (or a subsidiary's or the group's) own name stays a brand domain, as does one whose varying part contains another of the entity's brand-domain names (`<brand>-latam`).

Detection only moves domains between two lists of domains the entity operates; it never adds or removes one.

## 7. Related domains (domainfinder input)

Domains supplied with `--domainfinder` (only the **owned** section, and only scores of at least 70 by default) or as plain lists are taken to belong to the analysed company's group. domainfinder has already verified them on strong evidence, so structurefinder does not re-verify ownership. For each domain, it works out which legal entity operates it.

**Operating organisation.** The RDAP registrant organisation is used. If there is none, the TLS certificate's organisation is used instead, since certificates can belong to a hosting vendor. Registrars, brand-protection services, privacy proxies and infrastructure providers (CDNs, certificate authorities, cloud hosts) are not operators, unless they are the analysed company. For any domain without an organisation name (plain-list domains, or domainfinder results without a registrant), the registrant is looked up with RDAP. Registration contacts come from domainfinder's RDAP data or from that lookup; they are used only for domains with no usable operator name and never override a registrant organisation.

**Earlier scans** (`--ownership-history`). When today's sources name no organisation for a domain, the one an earlier scan saw takes that place, with its date in the evidence. Today's sources always win: an earlier name can be a former owner's. The newest registrant counts, if it was seen within 400 days; without one, the certificates that are still valid count, and only if all of them name the same organisation (a certificate can be shared by several customers of one host). For the root domain, a registrant last seen up to two years ago or a certificate that expired up to two years ago is still reported as a *possible owner* of low confidence, but never used as evidence. Such a name carries no more weight than the same name would have today: an organisation not yet known stays a tier-B lead that needs a second source.

**Attribution:**

| Outcome | Rule |
|---|---|
| entity | the entity's own domain; the operator is the analysed entity or a predecessor; or, with no usable operator name, the website redirects to the entity's domain, or a registration contact's e-mail address is at one of the entity's domains, or its phone number or postal address is the entity's (section 5, registration contacts). Reported as a brand domain: *high* confidence, or *medium* if only the domain name matches the entity's name |
| subsidiary / parent | the domain belongs to an accepted relationship, its operator matches one, its website redirects to one's domain, (with no usable operator name) a registration contact's e-mail address is at the domain of exactly one accepted organisation, or the domain name equals an accepted subsidiary's name (attached to it) |
| unconfirmed-organisation | the operator is an organisation that no other source confirms as part of the group |
| undetermined | no operator could be identified, or the registrant is not an organisation (a private individual's name) |

An *undetermined* domain is still open to brand-domain verification (section 6). If it is one of the brand-domain candidates (a Wikidata brand's website, a domain derived from the entity's names) and verification confirms it (same Microsoft Entra tenant, RDAP registrant or registration contact, redirect), it is attributed to the entity with those signals. A domain whose operator is a named organisation (*unconfirmed-organisation*) is not reassigned this way.

Matching rules:

- Domain-name and legal-form-insensitive matches count only if exactly **one** accepted relationship fits. A domain name matching several group companies is attributed to the entity as a group domain.
- A registrant whose distinctive core name equals exactly one accepted subsidiary's, but with another legal form, is taken as that subsidiary after a change of legal form ("Acme Solutions Inc." → "Acme Solutions, LLC").
- Domain names are also compared with the *brand core*: the name without trailing generic words such as networks, systems, software, technologies, bank or financial (acme.example → Acme Networks, Inc.).
- Registrant names with a trailing description after a complete legal name are trimmed.
- **Domains named after one subsidiary.** Groups often register their subsidiaries' domains in the name of the parent or of a holding or brand company, redirect them to the parent's website, or hide the registrant. The domain belongs to the group either way, so its name decides which company it goes to: if it is exactly one accepted subsidiary's name (and not the entity's), it goes to that subsidiary. acmelogistics.example belongs to Acme Logistics, Inc., whether it is registered to Acme Company or to Acme Brands Holding, Inc., or redirects to acme.example. A domain registered to the entity also goes to a subsidiary if domain discovery found it for that subsidiary. Otherwise the registrant, the redirect or the contacts decide as in the table. A registrant that is not confirmed as part of the group still gives *unconfirmed-organisation*.
- **Local-presence TLDs.** Some country-code registries admit only registrants established in the country: .ca (Canadian presence requirements), .au (com.au, net.au, …), .us (US nexus), .no (Norwegian organisation number), .jp (address in Japan) and .br (Brazilian CPF/CNPJ). A foreign company holds such a domain only by exception (as owner of a local trademark), and then under its own exact name. So a registrant on these TLDs is matched to a group company of another jurisdiction only by that company's exact current name. A former name, a match ignoring the legal form, a change of legal form or the domain name alone does not count: acme.ca registered to "Acme Example Limited", a former name of the UK Acme Limited, is a Canadian company of that name (unconfirmed organisation), and acmelogistics.com.au is not the Dutch Acme Logistics B.V.'s domain (it is attributed to the entity as a group domain). For the same reason, the tier-B claim made for such a registrant (below) carries the registry's country, so it does not merge with a foreign namesake, and its GLEIF lookup only accepts a record from that country.
- Related domains are reference points for domain verification (redirect targets, Microsoft Entra tenants), but they never stop domain discovery from finding a subsidiary's domain among them. Only the entity's own stated domains and the group top's domains are never assigned to another organisation.

Matching order: an exact name match (legal form included) with the entity or an accepted relationship comes first; then predecessors; then matches that ignore the legal form. So "Acme Corporation" goes to the subsidiary Acme Corporation even though its parent Acme Inc.'s Wikidata label is "Acme". Short names are accepted when they carry a legal form ("AB, Inc."). A name counts as an organisation if it has a legal form or an organisation word (bank, trust, group, technologies, foundation, …).

**Predecessors and former names.** Organisations that merged into the entity or that it replaced (FDIC merger history, Wikidata "replaces"/"merged into"), and the entity's former names, are recognised. A domain operated by one of them is attributed to the entity, and no subsidiary claim is made for it: the domains of a bank merged into the entity belong to the entity, but the merged bank is not a current subsidiary.

**Domains as a lead to a listed parent.** A brand company is often named differently in its parent's SEC filing than on its website. Registrants whose subsidiary list contains the entity's name without its legal form are therefore looked at too. The claim is made only if the same list also holds a second organisation, with another name, that operates domains supplied as the entity's (or the registrant operates them itself). The two facts are tier B, from the families `sec` and `domain_ownership`, so the parent is accepted with confidence `medium`. Names of one short or common word are left out.

**Domains as subsidiary leads.** Domains operated by an organisation X (an organisation name, not a private individual's) that isn't the entity, its known parent or a predecessor create one **tier-B** claim (listing all of X's domains) (`domain_ownership` family) that X is a subsidiary. Under the acceptance rules this needs a second independent source, e.g. Wikidata or a GLEIF entity-supplied relationship, before X is reported. X is also looked up in GLEIF (exact legal name, unique): if its direct or ultimate parent is the analysed entity, that is a tier-A relationship.

Domains registered to a sister company (same parent) stay unconfirmed, unless the sister is a confirmed member of the entity's group (section 7a). Then they are attributed `group`.

**Reference points.** Related domains operated by the entity are added to domain verification (redirects to them, their Entra tenants). The Entra tenants of up to 150 of them are used (`--max-tenant-references`), so that large groups, whose subsidiaries are often administered in a divisional tenant that only a few group domains share, do not depend on where those domains fall in the list.

## 7a. Group context (climbing to the top of the group)

The analysed entity is often not the top of its own group. For example, acme.example resolves to Acme Inc., an operating company of Acme Technologies Inc., and the group's subsidiaries are listed under the holding company. structurefinder therefore climbs from the entity to the top of its group, **without changing which entity is analysed**, and collects the top's subsidiaries as **group members**.

**When it climbs.** A parent is climbed to only if all three hold:

1. **Strong link.** The parent relationship is accepted with a tier-A source, or accepted with GLEIF evidence that it is the *ultimate* parent.
2. **Same business.** The parent shares the entity's distinctive name, or its website domain. Sharing the name means one brand core (name without legal form and trailing generic words such as holdings, group, technologies) is a word-prefix of the other: Acme / Acme Technologies, Example / Example Holding, Acme Electric Company of New York / Acme Electric. A single common leading word (American, National, United, First, Southern…) is not enough.
3. **Not a financial owner.** The parent is not a government, a fund or another financial investor (sovereign, pension, private-equity, "capital partners", "… Fund"). Their other holdings are not the entity's business.

Ultimate parents are preferred over direct ones. Climbing repeats from the parent reached, up to `--max-group-depth` levels (default 3). A search company is not climbed to its differently named holding company (different name and website), an insurer not to the conglomerate that owns it, and a company owned by a private-equity fund not to the fund.

**Group members.** The accepted subsidiaries of each company climbed to, under the normal acceptance rules, minus the entity itself, the companies on the climbing path and the entity's own subsidiaries and parents. They are reported in a separate `group` section, **never** as the entity's subsidiaries: most sources (Exhibit 21, GLEIF) do not say which of them sit under the entity and which beside it.

**Uses.** Group members get domains like subsidiaries do, with their own lookup budget of 100 domain guesses (none for branch offices). The top's names and domains become verification reference points (a domain registered to, or redirecting to, the group top is the group's). Related domains operated by a group member are attributed `group`. An unconfirmed subsidiary claim that turns out to be a confirmed group member is annotated as such. `--no-group` turns all of this off.

## 7b. Separately listed companies (evidence of what is not the entity's)

After a spin-off, a split or a change of name, two listed companies can share a name, an address or a domain registrant although neither owns the other. `separate_companies` lists such companies. One is listed only if all of these hold:

- the entity is an SEC registrant, and its **newest annual report** names the other company by its full legal name next to separation wording (spin-off, former parent, separation, tax matters or transition services agreement) or to a statement of common control;
- the other company is in the SEC's list of **exchange-listed** companies today. A legal name that is not in the list is looked up once in EDGAR's company search, which also knows former names; it counts only if exactly one registrant has or had that name;
- the other company's own newest annual report **states a website of its own** that is none of the entity's;
- it is not an accepted parent or subsidiary of the entity.

A name that is only the end of a longer name does not count. The list adds and removes no parent, subsidiary or domain. It is incomplete: a separation described in other words is missed, and a company still in the entity's latest Exhibit 21 is left out until the next annual report.

## 8. Known failure modes

- **Name collisions.** These are handled by requiring identifiers or same-register matches. Name-only evidence is always tier B.
- **Stale data.** Recent acquisitions or divestitures may not yet be reflected. Old Exhibit 21s are ignored, as are ended Wikidata statements and inactive GLEIF relationships.
- **Crowd-sourced errors in Wikidata.** Wikidata is tier B and always needs a second source.
- **Shared infrastructure.** Hosting providers and MSSPs can make unrelated domains look related. For that reason infrastructure is used only to verify domains, and only through the Entra tenant ID (a strong signal), never to create relationships.
