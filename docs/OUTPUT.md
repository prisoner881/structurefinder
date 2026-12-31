# Output reference

## JSON (default)

```jsonc
{
  "tool": "structurefinder",
  "version": "0.1.0",
  "generated_at": "2026-11-27T21:56:07+00:00",
  "input": {"name": "Example Social", "domain": "example.com"},

  "resolution": {
    "status": "resolved",            // resolved | ambiguous | unresolved
    "notes": ["..."],                // optional
    "candidates": [...]              // only when ambiguous
  },

  "entity": {                        // null unless resolved
    "name": "Example Social, Inc.",
    "identifiers": {"lei": "...", "cik": "0000000000", "wikidata": "Q00000", "uk_company_number": "...",
                    "rssd": "...", "fdic_cert": "...", "ein": "...",
                    "no_orgnr": "...", "dk_cvr": "..."},
                    // rssd/fdic_cert: US banking organisations; ein: US employer identification number (SEC, IRS Form 990);
                    // no_orgnr: Norwegian organisation number; dk_cvr: Danish CVR number
    "jurisdiction": "US-DE",         // ISO 3166 code; US/CA use the state/province
    "other_names": ["EXAMPLE SOCIAL, INC.", "Example Social"],
    "domains": ["example.com"],
    "resolution_anchors": ["domain:wikidata-website", "name:exact"],
    "sources": ["gleif", "sec", "wikidata"]
  },

  // The fields below are present only when the entity was resolved.
  "is_subsidiary": false,            // true if at least one parent was accepted
  "parent_status": {"status": "no_parent_reported", "detail": "..."},
  "parents": [ <relationship>, ... ],
  "is_parent": true,                 // true if at least one subsidiary was accepted, null if none was found (not known)
  "subsidiary_status": {"status": "filed_list", "detail": "..."},  // filed_list, partial (single finds) or not_known
  "subsidiaries": [ <relationship>, ... ],
  "separate_companies": [ {"name": "...", "cik": "...", "website": "example.com",   // other listed companies tied to the
                           "relation": "separate", "source": "<annual report>"} ],   // entity by a separation; NOT its own
  "brand_domains": [ <brand domain>, ... ],   // domains operated by the entity itself
  "client_domains": [ <client domain>, ... ], // domains the entity operates for its clients (named after them)
  "summary": {
    "parents": 0, "subsidiaries": 14,
    "subsidiaries_with_domain": 2, "subsidiaries_without_domain": 12,
    "brand_domains": 17,
    "client_domains": 0,
    "unconfirmed_claims_rejected": 36,
    "unconfirmed_brand_domains": 5,
    "research_needed": 3
  },
  "research_needed": {                         // accepted subsidiaries with very strong evidence but no domain
    "note": "Needs further research: these subsidiaries belong to the entity beyond reasonable doubt ...",
    "subsidiaries_without_domain": [
      {"name": "Acme Holdings B.V.", "identifiers": {"lei": "..."}, "jurisdiction": "NL",
       "relationship": ["direct"], "confidence": "high", "source_families": ["gleif", "sec"],
       "evidence": [ <evidence>, ... ]}
    ]
  },
  "related_domains": {                         // only when related domains were supplied
    "inputs": {"domainfinder": [{"file": "df_run1.json", "seed": "examplebank.example", "owned_used": 42,
                                 "owned_below_min_score_ignored": 0, "needs_review_ignored": 7}],
               "domainfinder_min_score": 70, "lists": []},
    "total": 42,
    "by_attribution": {"entity": 20, "subsidiary": 9, "unconfirmed-organisation": 3, "undetermined": 10},
    "attribution": [
      {"domain": "examplesecurities.example", "attributed_to": "subsidiary", "organisation": "Example Securities, Inc.",
       "basis": "registrant names Example Securities, Inc.", "sources": ["domainfinder df_run1.json (score 95)"],
       "domainfinder_score": 95}
    ]
  },
  "unconfirmed": {"parents": [...], "subsidiaries": [...], "brand_domains": [...]},   // only with --show-unconfirmed

  "warnings": [],
  "sources": {"gleif": "ok", "sec": "ok", "wikidata": "ok", "website": "ok", "entra": "ok",
              "rdap": "ok", "fdic": "ok", "fed_nic": "skipped: no local NIC bulk data (see --nic-dir)",
              "companies_house": "skipped: no API key (set COMPANIES_HOUSE_API_KEY)"}
}
```

### Possible owners (only when the entity was not identified)

`possible_owners` is present when `entity` is null; it is empty when nothing was found.

```jsonc
"possible_owners": [
  {"organisation": "Example Group, LLC",   // null when only the domain is known
   "domain": "examplegroup.example",       // where the company's domain forwards to; null otherwise
   "relationship": "part_of",              // part_of | renamed_or_part_of (forwards to a front page: may be a new name)
   "confidence": "high",                   // high: two kinds of evidence agree; medium; low
   "evidence": [{"kind": "forwards", "statement": "..."}, {"kind": "registered", "statement": "..."}]}
]
```

These are leads to check, not confirmed parents. See [METHODOLOGY.md](METHODOLOGY.md#leads-to-the-owner-of-an-unidentified-company).

### Group section

Present when the entity was climbed to the top of its group (METHODOLOGY section 7a):

```jsonc
"group": {
  "top": { /* entity object of the group top */ },
  "path": [{"name": "Acme Technologies Inc.", "identifiers": {...},
            "basis": "ultimate parent of Acme Inc. (medium confidence; shares the name 'acme')"}],
  "members": [ /* relationship objects: accepted subsidiaries of the group top that are not
                  the entity's own subsidiaries */ ]
}
```

`summary` then also carries `group_top`, `group_members` and `group_members_with_domain`. Related domains can be attributed to `group` (operated by a group member).

### Relationship object

```jsonc
{
  "name": "Example Photos, LLC",
  "identifiers": {"wikidata": "Q00001"},
  "jurisdiction": "US-DE",
  "other_names": ["Example Photos"],
  "relationship": ["unspecified"],   // parents: direct/ultimate; subsidiaries: direct/indirect; else unspecified
  "confidence": "high",              // high (tier-A source) | medium (two independent tier-B sources)
  "domain": "examplephotos.example", // primary domain, or null
  "domain_status": "found",          // found | not_found | not_attempted
  "domains": [
    {"domain": "examplephotos.example", "method": "guessed-and-verified",
     "signals": ["same Microsoft Entra tenant as the analysed entity's domain"]}
  ],
  "domain_notice": null,             // "Domain could not be obtained." when not found
  "evidence": [
    {"source": "sec", "method": "sec:exhibit21", "tier": "A",
     "statement": "Listed as a subsidiary in Example Social, Inc.'s 10-K EX-21.1 filed 2026-01-29 (jurisdiction: Delaware).",
     "url": "https://www.sec.gov/Archives/edgar/data/0000000/.../exhibit211.htm",
     "as_of": "2026-01-29"}
  ]
}
```

In `--show-unconfirmed` output, rejected relationships carry `rejected_because` instead of `confidence`, and possibly a `possible_match` note naming an accepted relationship with a very similar name (not merged, because nothing independent corroborated it). Accepted relationships formed by a corroborated fuzzy merge list each merge in `name_matching`. Evidence whose organisation was given an LEI by exact name and jurisdiction carries `details.lei_assigned`.

Domain `method` values:

| Method | Meaning |
|---|---|
| `stated-website (<source>)` | A website stated by a source: `Wikidata` (official website), `FDIC` (the bank's web address) or `Fed NIC` (the organisation's URL). `note` says if it is the analysed entity's own domain. |
| `guessed-and-verified` | Derived from the name and verified. `signals` lists the verification that succeeded. |

Verification signals (in `signals`, and in a related domain's `basis`) are short sentences. Those from domain registration contacts name the contact role and what matched, for example `registrant contact e-mail address at the entity's domain example.com (RDAP)`, `administrative contact phone number is the entity's (SEC business phone) (RDAP)` or `registrant contact address is the entity's (GLEIF headquarters address) (RDAP)`.

### Brand domain object

```jsonc
{
  "domain": "examplechat.example",
  "brands": ["Example Chat", "Example Chat Inc"],
  "confidence": "high",               // high | medium; unconfirmed entries carry "unconfirmed_because" instead
  "signals": ["domain registered to Example Social, Inc. (RDAP)"],
  "origins": [
    {"source": "wikidata", "detail": "Wikidata: \"Example Chat\" (Q00002) - owned by the entity (P127)",
     "url": "https://www.wikidata.org/wiki/Q00002"},
    {"source": "entity-name", "detail": "derived from the entity name \"Example Chat Inc\""}
  ]
}
```

### Client domain object

A domain the entity registers or runs for one of its clients (METHODOLOGY §6, "Domains operated for clients"). Same fields as a brand domain, without `brands`, plus:

```jsonc
{
  "domain": "secure-harborbank.example",
  "operated_for": "a client of the entity",
  "template": "secure-<client>",
  "confidence": "high",
  "signals": ["supplied as a group domain (domainfinder df_example_com.json (score 100))",
              "registrant contact e-mail address at the entity's domain example.com (RDAP)",
              "operated for a client: name follows the template secure-<client>, shared by 40 of the entity's domains"],
  "origins": [{"source": "related-domain", "detail": "domainfinder df_example_com.json (score 100)"}]
}
```

## Text

A human-readable summary: the entity (when it was not identified, its possible owners), then "1. Is it a subsidiary?", "2. Is it a parent?" (each relationship with its domain or the notice, and evidence tiers), "2b. Group" (the group top, how it was reached, and the group members), "3. Brand/product domains" (each domain with its brands, confidence and verification), "3b. Domains the entity operates for its clients" (when there are any) and, when related domains were supplied, "4. Related domains" (grouped by attribution), and "5. Needs further research" (accepted subsidiaries with very strong ownership evidence but no domain, each with its source families), followed by warnings and source status.

## CSV

One row per accepted parent/subsidiary (`relation` = `parent` / `subsidiary`) and group member (`relation` = `group_member`), then one per related domain (`relation` = `related-domain:<attribution>`, `name` = operating organisation, `domain_notice` = basis), then one per confirmed brand domain (`relation` = `brand-domain`; `name` lists the brands) and client domain (`relation` = `client-domain`). With `--show-unconfirmed`, `unconfirmed-*` rows are added. Columns:

`relation, name, jurisdiction, relationship, confidence, domain, all_domains, domain_status, domain_notice, lei, cik, wikidata, uk_company_number, rssd, fdic_cert, ein, no_orgnr, dk_cvr, evidence_sources, evidence_urls, needs_research`

`needs_research` is `yes` on a subsidiary row that is in the "needs further research" list (JSON `research_needed`), and empty otherwise.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | entity resolved (whether or not relationships were found) |
| 2 | usage error |
| 3 | entity unresolved or ambiguous (output is still written) |
