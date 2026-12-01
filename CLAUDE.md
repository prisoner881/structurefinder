# structurefinder: notes for contributors and coding agents

## Project rules

- **Documentation lives in `docs/`.** It must contain at least `README.md` and `CHANGELOG.md`. Any further documentation goes in `docs/` too (currently `METHODOLOGY.md`, `SOURCES.md`, `OUTPUT.md`, `HANDOFF.md`). Keep these up to date with every change that affects behaviour, sources, options or output.
- **Version** is defined once, in `src/structurefinder/__init__.py` (`__version__`); `pyproject.toml` reads it from there. Every change gets a version bump and a `docs/CHANGELOG.md` entry:
  - each **major feature** → increment the second number and reset the third (0.1.3 → 0.2.0);
  - each **minor bug fix** → increment the third number (0.2.0 → 0.2.1);
  - **never change the first number** unless the project owner explicitly says so.
  - keep the version line in `docs/README.md` in step.
- **No documentation names specific companies (hard rule).** This covers every file in `docs/` (README, CHANGELOG including past entries, METHODOLOGY, SOURCES, OUTPUT and any new ones). The only exception is the data sources, services and pipeline tools the tool needs or works with (GLEIF, SEC, Wikidata, Microsoft Entra, RDAP registries, domainfinder, Hypermass, …). Refer to companies by generic, industry-based descriptors ("a social-media company", "a logistics group"); examples use reserved domains (`example.com`, `.example`) and placeholder names (Acme, Example) and identifiers.
- **Conservative by design.** Never loosen acceptance or resolution rules without updating `docs/METHODOLOGY.md` and adding tests. Omitting a real relationship is preferable to reporting a false one.
- **Every company goes through domainfinder first.** Run domainfinder on the company's root domain and pass its JSON output to structurefinder (`--domainfinder`) for every run, including tests on single companies. `tools/regress.py run` enforces this and keeps every domainfinder output in `tools/domainfinder/` (gzipped), so each company is run only once per domainfinder minor version. Use the latest domainfinder build from its repository; outputs from an older minor version (e.g. 1.8.x under 1.9.5) are rerun automatically, patch releases are not. `regress.py df --sector …` can run domainfinder well ahead of structurefinder.
- Only free, publicly available sources. Respect each source's rate limits and access policy (see `docs/SOURCES.md`).

## Layout

- `src/structurefinder/`
  - `resolve.py`: entity resolution (anchors, selection rules)
  - `collect.py`: per-source claims
  - `aggregate.py`: clustering and acceptance rules
  - `domainfind.py`: subsidiary/parent domains
  - `brands.py`: brand/product domains operated by the entity itself
  - `clientdomains.py`: domains the entity operates for its clients (name templates), split from the brand domains
  - `verify.py`: shared domain-ownership verification signals
  - `group.py`: group context (climbing to the top of the entity's group, group members)
  - `related.py` / `attribution.py`: user-supplied related domains (domainfinder JSON, lists) and their attribution to legal entities
  - `sources/`: adapters (GLEIF, SEC + Exhibit 21 parser, Wikidata, Companies House, FDIC, Fed NIC, CMS, IRS Form 990, SAM.gov, Brreg + Norwegian shareholder register, Danish CVR, FCC ULS ownership, FERC Form 1 (PUDL), FINRA BrokerCheck, PermID, website, Entra, RDAP)
  - `names.py` / `jurisdictions.py` / `domains.py`: matching helpers
  - `httpclient.py`: rate limiting, retries, disk cache
  - `report.py` / `cli.py`: output and CLI
- `tests/`: offline unit tests (`python -m pytest`).
- `tools/`: regression harness (`regress.py`), evaluation corpus (`corpus.json`) and stored domainfinder output (`domainfinder/`); run before and after changes and diff the snapshots.
