# structurefinder handoff

As of 2026-12-01.

## Status at a glance

structurefinder is at **0.21.0**, committed and pushed on branch `claude/pensive-newton-33opjq` of `prisoner881/structurefinder`; all offline tests pass. The final per-sector regression pass is one sector (finance) from done.

| Item | State |
| --- | --- |
| domainfinder runs for the whole corpus (271 companies, 1.9.5) | Done; outputs committed in `tools/domainfinder/`. domainfinder is now 1.9.16 (a patch release, so stored 1.9.5 outputs stay); the software company in sector 51 was rerun on 1.9.16 |
| Final sector reruns 11, 21, 22, 23, 31-33, 42, 44-45, 48-49 | Done and analysed |
| Sector 51 (information) | Done (part on 0.20.8, part on 0.20.9); all 37 resolve, no lost relationships; brand-domain drops not yet traced |
| Sector 52 (finance) | Final rerun interrupted by a container restart after 4 of 20 companies; rerun it |
| Sectors 53 to 92 | Analysed earlier on 0.19.x/0.20.x; not rerun on 0.20.9 |
| Scoring of evaluation loops 4 and 5 | Not started |
| Final recap of all changes for the project owner | Not started (the change table below is its raw material) |

The working environment (scratchpad scripts, regression outputs, caches) lived in an ephemeral container; only what is pushed to the branch survives. Like all documentation here, this file names no companies (CLAUDE.md); companies are described by industry and NAICS sector, and `tools/corpus.json` maps each sector to its domains.

## What the project is and its rules

Given a company's domain (and optionally its name), structurefinder finds its parents, subsidiaries, subsidiary domains and brand domains from free public sources only. It is conservative by design: the owner prefers accuracy, so omitting a real relationship beats reporting a false one.

Rules set by the owner (also in `CLAUDE.md`):

- **domainfinder first, always.** Every company, including one-off tests, is run through domainfinder on its root domain and its JSON is passed with `--domainfinder`. Keep every domainfinder output so each company runs once per domainfinder minor version; outputs from 1.9.x are kept, 1.8.x and older are rerun. domainfinder may run well ahead of structurefinder.
- **Generality.** Every fix must work for an arbitrary corpus of companies, never tuned to one. In practice: each fix gets a corpus-wide old-versus-new check over all stored snapshots (or a full resolution pass) before it is committed.
- **Acceptance is not loosened.** A relationship needs a tier-A source, two independent tier-B families, or a current self-reported GLEIF relationship. Any change to acceptance or resolution updates `docs/METHODOLOGY.md` and adds tests.
- **Versioning.** Version lives only in `src/structurefinder/__init__.py`. Major feature: second number (0.19.x to 0.20.0); minor fix: third number; never the first. Every change gets a `docs/CHANGELOG.md` entry and the version line in `docs/README.md`. Tool-, docs- and corpus-only changes go under [Unreleased].
- **No company names in documentation** (hard rule), except the data sources, services and pipeline tools the tool needs or works with (GLEIF, SEC, Wikidata, Microsoft Entra, RDAP, domainfinder, Hypermass and so on). Use industry descriptors, reserved domains (`example.com`, `.example`) and placeholder names (Acme, Example). This covers every file in `docs/`, past changelog entries included.
- **Client domains** (domains a provider runs for its clients) stay listed, but separately as `client_domains`, not as brands. The owner confirmed this treatment.
- **Sources:** free and public only; respect each source's rate limits and access policy; never get around bot protection or spoof user agents.
- **Privacy:** never send the owner's personal details to outside services. Runs use `STRUCTUREFINDER_CONTACT=admin@example.com`.
- **Git:** commit and push only to `claude/pensive-newton-33opjq`; no pull requests unless asked; commit trailers `Co-Authored-By` and `Claude-Session` as in earlier commits; no model identifiers in repo artifacts.
- **domainfinder's own repository** (`prisoner881/domainfinder`) is not modified; its problems are reported to the owner (section below).

## Code layout and run flow

A run first fixes who the entity is and which relationships are accepted (steps 1 to 4), then works out which domains belong to whom (steps 5 to 8). Most of this session's fixes sit in step 1 (`resolve.py`) and step 8 (`clientdomains.py`). Input: a domain, an optional name and domainfinder's JSON (`pipeline.py`).

1. **Resolve the entity** (`resolve.py`): anchors from Wikidata, GLEIF, SEC, the website's legal name and domainfinder's hints; selection and tie-breaks.
2. **Collect claims** (`collect.py`, `sources/`): parent and subsidiary claims per source (GLEIF, SEC Exhibit 21, Wikidata, registries).
3. **Aggregate and accept** (`aggregate.py`): cluster claims; accept on tier A, two tier-B families or a current GLEIF self-report.
4. **Group context** (`group.py`): climb to the group's top and list its members, for context and domain verification.
5. **Related domains** (`related.py`, `attribution.py`): domainfinder's domains attributed to the entity, a subsidiary, the group, or left undetermined.
6. **Verify domains** (`verify.py`, `domainfind.py`): Entra tenant, RDAP registrant, redirects and contact signals; subsidiary domains.
7. **Brand domains** (`brands.py`): domains the entity operates itself, confirmed by the same ownership signals.
8. **Client split** (`clientdomains.py`): templated domains run for clients move to `client_domains`; `report.py` writes the output.

Steps 1 and 3 are where the conservative rules live: a weak resolution or a loose acceptance rule spreads into every later step.

Other modules: `names.py`, `jurisdictions.py` and `domains.py` (matching helpers); `httpclient.py` (per-host rate limits, retries, disk cache; errors never raise); `cli.py` and `config.py` (options and environment). Tests are offline in `tests/` (`python -m pytest`); the regression harness is `tools/regress.py` with the corpus in `tools/corpus.json`.

## Working environment

Everything below except the repository was in an ephemeral cloud container: the scratchpad (`SP`) is lost when the container is reclaimed. A new session rebuilds it from the repository plus the recipe here.

| Piece | Where | Notes |
| --- | --- | --- |
| structurefinder | `/home/user/structurefinder` | Editable install: `structurefinder` runs this tree's `src/` |
| domainfinder 1.9.5 | `/home/user/prisoner881/domainfinder` (commit `9ee8f91`) | Read-only for us; installed editable into a venv `SP/dfvenv` |
| domainfinder outputs | `tools/domainfinder/df_<domain>.json.gz` | Committed; one per corpus company, 271 in all |
| HTTP cache | `SP/sfcache` (3.4 GB) | Shared by all runs; lost with the container, so the first runs in a new one are slow |
| Regression outputs | `SP/reg/<run>/` (1.6 GB) | `f_<sector>` final reruns, `s_<sector>` earlier sector runs, `base0172` baseline |
| FERC Form 1 data | `SP/dl/pudl/ferc1_xbrl.sqlite` | PUDL download for the utility sector |

Environment used for every run:

```bash
export STRUCTUREFINDER_CONTACT=admin@example.com SF_CACHE_DIR=$SP/sfcache SF_FERC1_DB=$SP/dl/pudl/ferc1_xbrl.sqlite SF_DOMAINFINDER=$SP/dfvenv/bin/domainfinder DOMAINFINDER_CACHE_DIR=$SP SF_DF_TIMEOUT=10800
```

Other switches: `SF_DF_REFRESH=0` keeps stored domainfinder outputs whatever their version; `SF_DF_STORE` moves the store; `STRUCTUREFINDER_RATE_SHARE` and `STRUCTUREFINDER_SEC_RATE_SHARE` (set by the harness) split host rate limits across parallel workers.

Scratchpad helper scripts (not in the repository; recreate from these descriptions):

- `prefetch.sh`: `regress.py df --sector 92,11,21,…,52`, domainfinder for whole sectors ahead of structurefinder, logging "domainfinder sector N done". Finished for all sectors.
- `final.sh N`: waits for that log line, runs `regress.py run $SP/reg/f_N --sector N --workers 4`, then writes `f_N.diff` (against `base0172`) and `f_N.prev.diff` (against `s_N`) and prints "done N".
- `affix5.py <src> <dirs…>`: lists every client template that `find_client_templates` from the given source tree finds over stored snapshots. Run once with the old and once with the new tree, then diff.
- `resall.py` / `resall.sh`: resolution only, for all 271 corpus companies, with a given source tree (stops right after `Resolver.resolve`); compare two JSON outputs.
- `dbg_res.py <domain> <df.json>`: one company's resolution with notes.
- `score_expect.py <snapshot dir> <loop>`: scores outputs against the corpus `expect` answer keys.
- `df_issues.txt`: the domainfinder issue log (summarised in the section below).

While a run is in progress, `src/` must not change under it: develop in a git worktree under `SP`, then fast-forward the main tree. Each company runs in its own process, so a fast-forward between companies only splits a sector across two versions.

## Regression workflow

One NAICS sector at a time: run, analyse, fix only general problems, prove each fix on the whole corpus, commit, then move to the next sector. The owner asked for this loop instead of one 255-company batch.

1. **domainfinder** for the sector (`regress.py df --sector N`, or a running prefetch). Outputs go to `tools/domainfinder/` and are committed.
2. **Run** the sector: `regress.py run <outdir> --sector N --workers 4`. Each company gets `<tag>.json`, `.err` and `.snap.json`.
3. **Diff** against the baseline and the previous sector run: `regress.py diff <old> <new>`. It flags lost subsidiaries and changed entities as potential regressions and lists count changes (subsidiaries with a domain, brand, client and group domains).
4. **Triage each flag.** Check `.err` for HTTP 429 and timeouts (rerun with `--only a.example,b.example`). Compare the two domainfinder outputs to tell a domainfinder change from a structurefinder one. Read the resolution notes and the evidence of new subsidiaries. Spot-check new client templates.
5. **Fix only general causes**, in a worktree. Write the rule so it would hold for any company; add unit tests for the case and for where it must not fire.
6. **Prove it corpus-wide before committing.** Resolution changes: `resall.py` with old and new trees over all 271 companies, on the same domainfinder files, then explain every difference. Client-template changes: `affix5.py` old versus new over all stored snapshots. Rate-limit or harness changes: rerun the affected companies. If a check shows an unintended change, tighten the rule and repeat.
7. **Release:** version bump, CHANGELOG entry, `docs/METHODOLOGY.md` (and README version line), `python -m pytest` with its exit code checked, commit, fast-forward the main tree, push.

First versions of three fixes this session changed results they should not have. Step 6 caught two before release (word-tail templates, the group-item rule). The third (own-brand templates) shipped in 0.20.7 with a failing unit test, hidden because the test output was piped through `tail`, and was corrected in 0.20.8.

## Changes this session

The session took structurefinder from 0.17.x to 0.20.9: one new evidence type (registration contacts), one new output group (client domains), and a run of resolution and classification fixes found by the sector loop. `docs/CHANGELOG.md` has the full text of each entry; newest first:

| Version | Change | Why | Measured impact |
| --- | --- | --- | --- |
| 0.21.0 | "Needs further research" list: accepted subsidiaries with a tier-A source and at least two independent source families but no domain (JSON `research_needed`, text section 5, CSV `needs_research`) | The owner asked for a list of certain subsidiaries whose domains need a person to find | 1,826 of 36,939 domainless subsidiaries listed, at 112 of 271 companies |
| 0.20.9 | A group item with no registry identifier or legal form takes in the legal company that domainfinder's GLEIF match and the domain's registration both name, unless a same-named GLEIF parent sits above it | An airline group resolved to a bare Wikidata group item; its own legal company showed as unconfirmed and its domains were lost | 4 of 271 resolutions change, each gaining the group top's LEI |
| 0.20.8 | Own-brand template check compares only with domains outside every client template | 0.20.7 would have hidden templates of providers serving one client in several templates | Same corpus result as intended for 0.20.7 |
| 0.20.7 | Template over the entity's own brands (a third of varying parts match its other domains) is not a client template | A grocery group's per-banner gift-card sites were listed as client domains | Removes that group's 2 templates; all others at most 16% |
| 0.20.6 | Joined suffix of up to 4 letters that most domains continue with one letter is a word tail, not a template | `<client>tion` and `<client>ect` templates | Removes exactly those 2 templates |
| 0.20.5 | `STRUCTUREFINDER_SEC_RATE_SHARE`: separate rate share for SEC hosts | Harness slowed all hosts while domainfinder ran; 2 large groups timed out | Timeouts gone |
| 0.20.4 | Parent of the group companies listing a website, when no top of group qualifies | An industrial group's domain was ambiguous between 3 national subsidiaries | 1 of 271 resolutions changes (ambiguous to resolved) |
| 0.20.3 | Up to 150 related domains' Entra tenants used as reference points (was 25, list-order dependent) | A construction group lost 13 subsidiaries' verified domains | That group: subsidiaries with domain 22 to 35; no relationship changes in a 7-company check |
| 0.20.2 | Template whose fixed part is a word of the entity's own name is not a client template | Insurer's and lab group's own product domains listed as client domains | Removes exactly those 2 templates |
| 0.20.0 / 0.20.1 | Copyright line plus the domain's registration (RDAP or certificate org) resolves a domain named after the company | Domains with only weak anchors stayed unresolved | New anchor `domain:registration-org`; 0.20.1 narrowed it to domains whose label starts with the name |
| 0.19.4 | Root of a template family stays a brand | An education publisher's own school brand listed as a client domain | Exactly that case |
| 0.19.3 | Membership networks' parent statements are not ownership | An accounting network's member firm accepted as a subsidiary | Exactly that case |
| 0.19.2 | Generic-word and legal-form templates are not client templates | A loyalty programme and joint-venture domains listed as client domains | Exactly those cases |
| 0.19.1 | Registrants on local-presence TLDs matched only to companies that can hold them | A Canadian domain attributed to a UK subsidiary under a former name | Exactly that case |
| 0.19.0 | New output group `client_domains` (domains run for clients, found by name templates) | Providers' client sites were reported as their brands | Several hundred domains across banking, wholesale, office supplies, marketing reclassified |
| 0.18.0 / 0.18.1 | RDAP registration contacts (e-mail at own domain, SEC phone, head-office address; technical-contact e-mail as medium) as domain verification evidence | Many domains have hidden registrants | Verification only; never creates a relationship |
| 0.17.3 to 0.17.7 | domainfinder-first harness; centrally registered subsidiary domains; same-named clustering; brand domains with domainfinder input | Owner's domainfinder-first rule and the losses it exposed | See CHANGELOG |

Unreleased (harness and docs only): per-minor-version domainfinder store with automatic refresh; serial domainfinder lock so it can run ahead; SEC source enabled for domainfinder; `SF_DF_TIMEOUT`; corpus root fixes for three redirect-only domains; harness shares SEC's rate limit with a concurrent domainfinder run; no company names anywhere in `docs/`, with the owner's pipeline tools named like the data sources.

## Sector results so far

Across the latest run of each sector, all 271 corpus companies have a run and 264 resolve to one entity, and no final rerun lost a real relationship that was not explained and fixed. The "latest run" is the final rerun (`f_`) for sectors 11 to 51 and the earlier sector run (`s_`) for 52 to 92.

| NAICS sector | Companies | Latest run (version) | Resolved | Not resolved, and why |
| --- | --- | --- | --- | --- |
| 11 Agriculture | 9 | f_11 (0.20.2) | 9 | |
| 21 Mining, oil and gas | 12 | f_21 (0.20.2) | 12 | |
| 22 Utilities | 12 | f_22 (0.20.2) | 11 | An electric cooperative: domainfinder 1.9.5 lost its GLEIF match (issue list) |
| 23 Construction | 10 | f_23 (0.20.2) | 10 | |
| 31-33 Manufacturing | 23 | f_31-33 (0.20.3) | 22 | An industrial group, ambiguous; resolves since 0.20.4 (checked on its own) |
| 42 Wholesale | 12 | f_42 (0.20.3/0.20.4) | 11 | An auto-parts distributor: its domain refuses automated clients and no registry lists it |
| 44-45 Retail | 17 | f_44-45 (0.20.4/0.20.5) | 17 | |
| 48-49 Transportation | 12 | f_48-49 (0.20.6 to 0.20.8) | 12 | |
| 51 Information | 37 | f_51 (0.20.8/0.20.9) | 37 | No lost relationships against its previous run; brand-domain drops (up to 8 per company) not yet traced |
| 52 Finance | 20 | s_52 (0.18.1) | 20 | Final rerun pending |
| 53 Real estate | 10 | s_53 (0.19.0) | 10 | |
| 54 Professional services | 16 | s_54 (0.19.2) | 16 | |
| 55 Management of companies | 9 | s_55 (0.19.3) | 8 | An investment firm whose site answers 403 |
| 56 Administrative services | 10 | s_56 (0.19.3) | 10 | |
| 61 Education | 10 | s_61 (0.19.3) | 9 | An online-school operator: two same-named listed companies, not separable |
| 62 Health care | 12 | s_62 (0.20.0) | 11 | A non-profit health system: no anchor strong enough |
| 71 Arts and entertainment | 9 | s_71 (0.20.2) | 9 | |
| 72 Accommodation and food | 10 | s_72 (0.20.2) | 10 | |
| 81 Other services | 12 | s_81 (0.20.2) | 12 | |
| 92 Public administration | 9 | s_92 (0.20.2) | 8 | A city government: ambiguous between the city and the state item |

Against the 0.17.2 baseline, every rerun sector gained subsidiaries with a domain and many brand domains (for example manufacturing: subsidiaries with a domain 318, brand domains 3,452). Most brand-domain gains come from domainfinder input. Most losses traced back to domainfinder recall in 1.9.5 or to transient fetch and rate-limit failures, not to structurefinder rules.

## Open work and next steps

The next owner finishes the finance sector, scores the two newest evaluation loops, and writes the owner's recap; nothing else is half done in the code.

- [ ] **Sector 52 (finance):** rerun it (`final.sh 52`; the first attempt was cut off by a container restart), then analyse `f_52.diff` and `f_52.prev.diff`; triage as in the workflow; commit any new domainfinder outputs.
- [ ] **Sector 51 leftovers:** trace the brand-domain drops against the previous run (a hosting provider 39 to 31, a CRM vendor 155 to 145 brand domains, the latter partly moved to 11 client domains); check the new marketing e-mail client template.
- [ ] **Sectors 53 to 92 on 0.20.9:** optional rerun; they were analysed on 0.19.0 to 0.20.2, so the 0.20.3 to 0.20.9 fixes are untested there except through corpus-wide checks.
- [ ] **Score evaluation loops 4 and 5** with `score_expect.py <snapshot dir> 4|5` (scores each corpus entry's `expect` answer key: an expected subsidiary counts as found if its distinctive words appear in a found name or its compacted name in a found domain). Loop 4: 22 private companies; loop 5: 18 telecoms and hosting providers.
- [ ] **Recap for the owner** (asked for when all runs and fixes are done): every change, why it was made, and its overall impact, from the change table above plus final corpus numbers.
- [ ] **Report the domainfinder issues** below to the owner; they own that repository.
- [ ] **Keep the helper scripts:** `final.sh`, `affix5.py`, `resall.py` and `score_expect.py` existed only in the scratchpad; commit them under `tools/` if the owner wants them kept.
- [x] **Hypermass naming:** the owner's footprint tool Hypermass (`prisoner881/hypermass`) stays named in the docs, like domainfinder; `CLAUDE.md`'s naming rule lists the owner's pipeline tools as an exception.

## Known limitations

These are accepted trade-offs of the conservative design or gaps in free data, not open bugs; each was looked at during the sector runs.

- **Stale public ownership data.** Wikidata and domain registrations can outlive a divestment or a restructuring. A retail group's former online-furniture unit and an office-supplies group's Canadian sister company (now held by the same owner, not by the group) are still accepted on two tier-B families.
- **GLEIF freshness.** Self-reported GLEIF relationships count alone only when updated within 18 months; older ones need corroboration, so some real relationships drop out as records age.
- **Same-named companies.** Two exchange-listed companies with the same name (an online-school operator) cannot be told apart; the result stays unresolved. A tie-break by registrant region was considered and not built.
- **Sites that refuse automated clients** (HTTP 403, connection resets) give no website evidence; three corpus companies stay unresolved for this or for lack of any strong anchor.
- **Client domains need a template.** A provider's single site for one client, with no shared prefix or suffix, stays a brand domain. A provider's own unit can still slip into a client template when its name looks like a client's; the guards (generic words, legal forms, entity naming, family roots, word tails, own brands) are heuristics, each checked corpus-wide.
- **Root domain under a subsidiary.** When Wikidata gives the entity's own domain as a subsidiary's website, the domain is listed there too (the output notes it).
- **Run-to-run noise.** Transient fetch failures, rate limiting and cache age move brand-domain counts by a few between runs; a single lost domain is usually this.
- **Brand-domain recall follows domainfinder.** Most brand domains come from domainfinder's owned list; when domainfinder finds fewer, structurefinder reports fewer (next section).
- **Group-item fold-in (0.20.9) needs domainfinder.** It fires only with domainfinder's GLEIF match and a registration naming the company exactly; without them, a bare group item stays the entity.

## domainfinder issues to report

domainfinder 1.9.5 finds far fewer owned domains for some large groups than 1.7.0 did, and that drop, not structurefinder, explains most lost brand domains in the final reruns. These go to the owner of `prisoner881/domainfinder`; we do not change that repository. Each case is described by industry and sector; its seed is that company's domain in `tools/corpus.json`.

| Seed (corpus sector) | What happens in 1.9.5 | Effect on structurefinder |
| --- | --- | --- |
| A household-products maker (31-33) | Owned 147 (1.7.0) to 23; product brands' country domains and a drink brand's domain that redirects to the seed are not even candidates; the seed's Canadian domain drops from owned (100) to needs_review (65) | Brand domains 57 to 22 |
| A pharmaceutical group (31-33) | Owned 282 to 113; product and oncology domains that redirect to the seed are not found; the seed's Chinese domain drops from owned (70) to needs_review (55) | Brand domains 74 to 45 |
| An oilfield-services group (21) | Three acquired software and geoscience brands' domains (redirecting to the seed) no longer found | Fewer brand domains |
| An oil major (21) | Its Singapore domain scores needs_review 52 although its registrant is the group's Singapore company | Fewer brand domains |
| An electric cooperative (22) | Organisation name taken from the copyright line (an abbreviation) finds no GLEIF match; 1.7.0 matched the cooperative's full legal name | Entity unresolved; 3 subsidiaries lost |
| A technology holding company and a Latin American telecoms group (51) | Zero owned domains | No brand domains from domainfinder |
| A cable and media group (51) | Exits with status 3 | Check its stored output |
| An online retailer (44-45), 1.9.16 | Its cloud division's domains are never candidates: the cloud's resource domain is on domainfinder's common-third-party skip list although it is registered to the seed's own organisation, and the cloud brand's own domain is reachable only through links on two owned domains' pages, which the second pass does not follow (it follows CSP and redirect targets) | The cloud subsidiary shows only the retailer's own domain |

Common thread: in several cases the lost domains **redirect to the seed**, which 1.7.0 scored as strong evidence. The runs went through a TLS-intercepting proxy, which may affect certificate-based evidence; worth ruling out before blaming the scoring.

## Gotchas and lessons

The costly mistakes this session were all about checking: a rule that looks general is often tuned to the case at hand until the whole corpus says otherwise.

- **Check exit codes, not tails.** `pytest … | tail` hides a failure from `&&` chains; 0.20.7 shipped with a failing test this way. Redirect to a log and test `$?` before committing.
- **First drafts of rules overfit.** Three of this session's rules changed unintended results on their first try (a real `academy` template, real pharmacy and store templates, two wrong legal companies). Only the corpus-wide comparison exposed them.
- **Rate limits are shared across tools.** SEC's 10 requests per second apply to everything using one contact address; four structurefinder workers plus domainfinder broke it and silently cost a company its Exhibit 21. Look for `HTTP 429` in `.err` files whenever subsidiaries vanish.
- **Throttle only the shared host.** Slowing every host to protect SEC made two large groups hit the 40-minute per-company limit.
- **Compare domainfinder outputs before blaming structurefinder.** Most brand-domain losses were domainfinder recall; diff its owned lists between versions first.
- **`python -I` ignores `PYTHONPATH`.** Debug scripts run with `-I` silently used the installed tree instead of the worktree.
- **Never edit `src/` under a running batch.** Use a worktree; a fast-forward between companies is acceptable, an edit mid-company is not.
- **Background waiters** need the maximum timeout and can still expire on long sectors; when one is killed, check the chain log and start a new waiter rather than rerunning the sector.
- **Commit domainfinder outputs often.** The session environment's stop hook asks for uncommitted files to be committed and pushed, and the outputs are the expensive part to recreate.
