# Output reference

## JSON (default)

```jsonc
{
  "tool": "structurefinder",
  "version": "0.1.0",
  "generated_at": "2026-11-27T21:56:07+00:00",
  "input": {"name": "Meta Platforms", "domain": "meta.com"},

  "resolution": {
    "status": "resolved",            // resolved | ambiguous | unresolved
    "notes": ["..."],                // optional
    "candidates": [...]              // only when ambiguous
  },

  "entity": {                        // null unless resolved
    "name": "Meta Platforms, Inc.",
    "identifiers": {"lei": "...", "cik": "0001326801", "wikidata": "Q380", "uk_company_number": "..."},
    "jurisdiction": "US-DE",         // ISO 3166 code; US/CA use the state/province
    "other_names": ["META PLATFORMS, INC.", "Meta Platforms"],
    "domains": ["meta.com"],
    "resolution_anchors": ["domain:wikidata-website", "name:exact"],
    "sources": ["gleif", "sec", "wikidata"]
  },

  // The fields below are present only when the entity was resolved.
  "is_subsidiary": false,            // true if at least one parent was accepted
  "parent_status": {"status": "no_parent_reported", "detail": "..."},
  "parents": [ <relationship>, ... ],
  "is_parent": true,                 // true if at least one subsidiary was accepted
  "subsidiaries": [ <relationship>, ... ],
  "summary": {
    "parents": 0, "subsidiaries": 14,
    "subsidiaries_with_domain": 2, "subsidiaries_without_domain": 12,
    "unconfirmed_claims_rejected": 29
  },
  "unconfirmed": {"parents": [...], "subsidiaries": [...]},   // only with --show-unconfirmed

  "warnings": [],
  "sources": {"gleif": "ok", "sec": "ok", "wikidata": "ok", "website": "ok", "entra": "ok",
              "companies_house": "skipped: no API key (set COMPANIES_HOUSE_API_KEY)"}
}
```

### Relationship object

```jsonc
{
  "name": "Instagram, LLC",
  "identifiers": {"wikidata": "Q141112259"},
  "jurisdiction": "US-DE",
  "other_names": ["Instagram"],
  "relationship": ["unspecified"],   // parents: direct/ultimate; subsidiaries: direct/indirect; else unspecified
  "confidence": "high",              // high (tier-A source) | medium (two independent tier-B sources)
  "domain": "instagram.com",         // primary domain, or null
  "domain_status": "found",          // found | not_found | not_attempted
  "domains": [
    {"domain": "instagram.com", "method": "guessed-and-verified",
     "signals": ["same Microsoft Entra tenant as the analysed entity's domain"]}
  ],
  "domain_notice": null,             // "Domain could not be obtained." when not found
  "evidence": [
    {"source": "sec", "method": "sec:exhibit21", "tier": "A",
     "statement": "Listed as a subsidiary in Meta Platforms, Inc.'s 10-K EX-21.1 filed 2026-01-29 (jurisdiction: Delaware).",
     "url": "https://www.sec.gov/Archives/edgar/data/1326801/.../meta-12312025x10kexhibit211.htm",
     "as_of": "2026-01-29"}
  ]
}
```

In `--show-unconfirmed` output, rejected relationships carry `rejected_because` instead of `confidence`.

Domain `method` values:

| Method | Meaning |
|---|---|
| `stated-website (Wikidata)` | The organisation's official website in Wikidata. `note` says if it is the analysed entity's own domain. |
| `guessed-and-verified` | Derived from the name and verified. `signals` lists the verification that succeeded. |

## Text

A human-readable summary: the entity, then "1. Is it a subsidiary?" and "2. Is it a parent?", each relationship with its domain (or the notice) and evidence tiers, followed by warnings and source status.

## CSV

One row per accepted parent/subsidiary (plus `unconfirmed-*` rows with `--show-unconfirmed`). Columns:

`relation, name, jurisdiction, relationship, confidence, domain, all_domains, domain_status, domain_notice, lei, cik, wikidata, uk_company_number, evidence_sources, evidence_urls`

## Exit codes

| Code | Meaning |
|---|---|
| 0 | entity resolved (whether or not relationships were found) |
| 2 | usage error |
| 3 | entity unresolved or ambiguous (output is still written) |
