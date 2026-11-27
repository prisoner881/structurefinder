# Methodology

The design goal is **precision over recall**: it is better to leave a real parent/subsidiary relationship out than to report one that does not exist. Every rule below follows from that goal.

## 1. What "parent" and "subsidiary" mean here

A parent **controls** a subsidiary. In practice that means it consolidates the subsidiary in its financial statements, or holds more than 50% of shares or votes, or can appoint a majority of the board. The tool deliberately does **not** report:

- minority stakes, joint ventures (exactly 50%) or ordinary investors;
- brands, products, divisions or business units that are not separate legal entities;
- franchisees, partners or customers.

Exhibit 21 entries with a stated ownership of 50% or less are dropped. Wikidata "owned by" statements count only for a sole owner or for an owner with a stated share above 50%.

## 2. Entity resolution

Everything downstream depends on identifying the right legal entity, so resolution is strict.

Candidates are collected from Wikidata, GLEIF, SEC and Companies House.

**Identifiers taken from Wikidata are vetted before use.** A Wikidata item sometimes conflates a group with its national subsidiaries. For example, the item "Siemens" has carried the LEI and UK company number of Siemens plc, and trusting those would make siemens.com look like a subsidiary of Siemens AG. Therefore:

- an item with **more than one** value for an identifier (LEI, CIK, company number) or for its country gets no value at all;
- an LEI or CIK is kept only if the GLEIF/SEC record it points to has the same name (exactly, or apart from legal form when both jurisdictions are known) and a compatible jurisdiction;
- a UK company number is dropped if the item's country is not the UK;
- a subsidiary's stated website is used only if the Wikidata item's identifiers and name agree with that subsidiary. Candidates are merged when they share an identifier (LEI, CIK, Wikidata QID, UK company number), or when they have an identical legal name (including legal form) in the **same company register** (e.g. both Delaware). A country such as "US" alone does not identify a register.

Each candidate collects *anchors*:

| Anchor | Strength | Meaning |
|---|---|---|
| `domain:wikidata-website` | strong | the input domain is the candidate's official website in Wikidata |
| `domain:website-jsonld-sameas` | strong | the website's schema.org data links to the candidate's Wikidata item |
| `domain:website-uk-company-number` | strong | the website states exactly one UK company number, and it belongs to the candidate |
| `domain:website-legal-name:<how>` | weak | the website states a legal name (JSON-LD `legalName`/`name`, or copyright line) that exactly matches the candidate |
| `name:exact` / `name:core` | — | the supplied name equals the candidate's name exactly / apart from legal form |

Selection rules:

- **With a domain**, only candidates with a domain anchor are considered. Strong anchors win. A weak anchor alone is enough only if it agrees with the supplied name, or (with no name supplied) if it comes from the site's own schema.org `legalName`. A copyright line alone never resolves an entity, because subsidiaries' sites often carry the parent's copyright.
- When several organisations list the same website (for example, crowd-sourced data listing `https://instagram.com` as a football club's site), the tie is broken only if **exactly one** candidate's name equals the domain label.
- After selection, other candidates are folded in when their names agree, their jurisdictions are compatible and their identifiers don't conflict, **and** either:
  - they are also tied to the domain (e.g. Wikidata's "LinkedIn" and GLEIF's "LINKEDIN CORPORATION" named on linkedin.com), or
  - they are the **only** record whose legal name exactly equals the supplied name (e.g. GLEIF's "Siemens Aktiengesellschaft" for `--domain siemens.com --name "Siemens Aktiengesellschaft"`).
- **With only a name**, the candidate must be corroborated by at least two independent sources linked by identifiers (e.g. GLEIF and Wikidata via the LEI). Alternatively, the supplied name must include a legal form and match exactly **one** GLEIF record.
- If more than one candidate survives, the result is **ambiguous**: the candidates are listed and no relationships are reported.

## 3. Evidence tiers

| Tier | Meaning | Sources |
|---|---|---|
| **A** | authoritative, sufficient alone | GLEIF relationship with corroboration level `FULLY_CORROBORATED` or `PARTIALLY_CORROBORATED`; SEC Exhibit 21 of the entity's own latest annual report; SEC Exhibit 21 of another registrant listing the entity's exact legal name in the same register; Companies House corporate PSC with majority control |
| **B** | credible but noisy, needs a second independent source | GLEIF `ENTITY_SUPPLIED_ONLY` relationships; Wikidata P749/P355 and majority P127 statements; website statements and schema.org data; SEC Exhibit 21 matches that rest on the name only |
| **C** | hint only, never counted | Entra tenant matches (used only to verify *domains*) |

GLEIF records are discarded if the relationship is not `ACTIVE`, its relationship period has ended, or the record is retired/annulled/duplicate. A lapsed record that hasn't been updated for more than two years is downgraded one tier. Wikidata statements are discarded if deprecated, if they have an end time (P582), or if the organisation has a dissolution date (P576). Exhibit 21s older than about three years are ignored.

## 4. Acceptance rules

Claims from all sources are clustered by counterparty. Clustering uses shared identifiers, or matching names (exact, or equal apart from a missing legal form) with compatible jurisdictions and no conflicting identifiers. For each cluster:

- **accepted, confidence `high`**: at least one tier-A source;
- **accepted, confidence `medium`**: at least two **independent source families** at tier B or better. The families are `gleif`, `sec`, `wikidata`, `companies_house` and `website`, and two claims from the same family count once;
- **rejected** otherwise. Rejected claims are visible only with `--show-unconfirmed`, together with the reason.

A claim that refers to the entity itself is ignored.

### Parent status

| Status | Meaning |
|---|---|
| `has_parent` | at least one parent accepted |
| `no_parent_reported` | GLEIF reporting exception says there is no corporate parent (`NO_KNOWN_PERSON`, `NATURAL_PERSONS`) |
| `parent_not_disclosed` | GLEIF reporting exception for another reason (e.g. `NON_CONSOLIDATING`, `NON_PUBLIC`) |
| `none_found` | no parent found with sufficient evidence. **This is not proof that none exists.** |

### Relationship level

- Parents: `direct` and/or `ultimate` (from GLEIF or the Companies House PSC register), otherwise `unspecified`.
- Subsidiaries: `direct` (GLEIF direct child), `indirect` (GLEIF ultimate child but not direct), otherwise `unspecified`. SEC Exhibit 21s mix direct and indirect subsidiaries.

## 5. Domain discovery

Domains are looked up for every **accepted** parent and subsidiary.

1. **Stated website.** The organisation's official website in Wikidata, found directly or by looking up its LEI/CIK in Wikidata. URLs that are profiles on shared platforms (e.g. `facebook.com/acme`) are ignored.
2. **Guess and verify** (unless `--no-domain-guessing`). From the name without its legal form, up to three domains are tried: `acmewidgets.com`, `acmewidgets.<ccTLD of jurisdiction>` and `acme-widgets.com`. Names longer than three words are skipped. A guess is kept only if at least one of these holds:
   - it is verified in the **same Microsoft Entra tenant** as the analysed entity's domain. A domain can be verified in only one tenant, so this shows common administration;
   - it **redirects** to one of the analysed entity's domains;
   - its website **states** that it is part of / a subsidiary of the analysed entity;
   - its website shows the organisation's **full legal name with legal form** *and* names the analysed entity.

   A website that shows only the legal name is not enough, because another company with the same name in another state could own that domain.
3. If nothing is found, the relationship is still reported with `domain_status: "not_found"` and the notice **"Domain could not be obtained."** Organisations beyond `--max-domain-lookups` get `domain_status: "not_attempted"` and an explanatory notice.

Each domain lists the method and the verification signals that support it.

## 6. Known failure modes

- **Name collisions.** These are handled by requiring identifiers or same-register matches. Name-only evidence is always tier B.
- **Stale data.** Recent acquisitions or divestitures may not yet be reflected. Old Exhibit 21s are ignored, as are ended Wikidata statements and inactive GLEIF relationships.
- **Crowd-sourced errors in Wikidata.** Wikidata is tier B and always needs a second source.
- **Shared infrastructure.** Hosting providers and MSSPs can make unrelated domains look related. For that reason infrastructure is used only to verify domains, and only through the Entra tenant ID (a strong signal), never to create relationships.
