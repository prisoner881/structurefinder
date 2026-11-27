# structurefinder: notes for contributors and coding agents

## Project rules

- **Documentation lives in `docs/`.** It must contain at least `README.md` and `CHANGELOG.md`. Any further documentation goes in `docs/` too (currently `METHODOLOGY.md`, `SOURCES.md`, `OUTPUT.md`). Keep these up to date with every change that affects behaviour, sources, options or output.
- **Version** is defined once, in `src/structurefinder/__init__.py` (`__version__`); `pyproject.toml` reads it from there. Bump it following semver and add a `docs/CHANGELOG.md` entry for every release.
- **Conservative by design.** Never loosen acceptance or resolution rules without updating `docs/METHODOLOGY.md` and adding tests. Omitting a real relationship is preferable to reporting a false one.
- Only free, publicly available sources. Respect each source's rate limits and access policy (see `docs/SOURCES.md`).

## Layout

- `src/structurefinder/`
  - `resolve.py`: entity resolution (anchors, selection rules)
  - `collect.py`: per-source claims
  - `aggregate.py`: clustering and acceptance rules
  - `domainfind.py`: subsidiary/parent domains
  - `sources/`: adapters (GLEIF, SEC + Exhibit 21 parser, Wikidata, Companies House, website, Entra)
  - `names.py` / `jurisdictions.py` / `domains.py`: matching helpers
  - `httpclient.py`: rate limiting, retries, disk cache
  - `report.py` / `cli.py`: output and CLI
- `tests/`: offline unit tests (`python -m pytest`).
