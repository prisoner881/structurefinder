# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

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
