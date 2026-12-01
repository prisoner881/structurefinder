#!/usr/bin/env python3
"""Regression harness: run structurefinder over the corpus and compare snapshots.

    python tools/regress.py run  OUTDIR [--only domain,...] [--sector NAICS] [--workers 4] [-- extra structurefinder args]
    python tools/regress.py diff OLD_OUTDIR NEW_OUTDIR
    python tools/regress.py report OUTDIR
    python tools/regress.py df [--only domain,...]      (domainfinder only, results kept in the store)
    python tools/regress.py import-df DIR               (keep existing domainfinder JSON files)

Every company goes through domainfinder first (project rule). domainfinder output is kept in
tools/domainfinder/ as gzipped JSON (df_<domain>.json.gz, or the corpus 'df' name + .gz) so that each
company is run only once per domainfinder minor version: `run` produces any missing output, one company at
a time, stores it there, and skips a company for which none can be produced. A stored output made by an
older minor version than the installed domainfinder (its "tool" field against `domainfinder --version`:
1.8.x when 1.9.5 is installed, but not 1.9.1) is produced again with the installed build; if that fails,
the older output is kept. SF_DF_REFRESH=0 keeps stored outputs whatever their version. domainfinder runs
one at a time across processes (a lock in the store), so `df` can run well ahead of `run`. Its SEC source
gets DOMAINFINDER_SEC_USER_AGENT, taken from STRUCTUREFINDER_CONTACT when unset. Each structurefinder
process keeps to 1/workers of every host's rate limit (STRUCTUREFINDER_RATE_SHARE), and on the SEC hosts
to a third of that while a domainfinder run holds the lock (STRUCTUREFINDER_SEC_RATE_SHARE), since
domainfinder makes its own SEC requests.

Environment: STRUCTUREFINDER_CONTACT (required by SEC), SF_DOMAINFINDER (domainfinder executable,
default "domainfinder"), SF_DF_STORE (overrides tools/domainfinder), SF_DF_TIMEOUT (seconds per domainfinder run,
default 3600), SF_CACHE_DIR, SF_FERC1_DB.  A snapshot keeps what matters for regressions: the
resolved entity, accepted parents and subsidiaries (names), group, and domain counts.
"""

from __future__ import annotations

import fcntl
import gzip
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent


def corpus() -> list[dict]:
    return json.loads((HERE / "corpus.json").read_text())["companies"]


def snapshot(d: dict) -> dict:
    e = d.get("entity")
    snap = {"status": d["resolution"]["status"], "version": d.get("version")}
    if not e:
        snap["candidates"] = [c["name"] for c in d["resolution"].get("candidates", [])]
        return snap
    g = d.get("group")
    snap.update({
        "entity": e["name"], "identifiers": e.get("identifiers", {}), "anchors": e.get("resolution_anchors", []),
        "parents": sorted(f"{p['name']} [{p['confidence']}]" for p in d.get("parents", [])),
        "subsidiaries": sorted(s["name"] for s in d.get("subsidiaries", [])),
        "subsidiaries_high": sum(1 for s in d.get("subsidiaries", []) if s.get("confidence") == "high"),
        "subsidiaries_with_domain": sum(1 for s in d.get("subsidiaries", []) if s.get("domain")),
        "brand_domains": len(d.get("brand_domains", [])),
        "client_domains": len(d.get("client_domains", [])),
        "group_top": g["top"]["name"] if g else None,
        "group_members": len(g["members"]) if g else 0,
        "group_members_with_domain": sum(1 for m in g["members"] if m.get("domain")) if g else 0,
        "related_attribution": (d.get("related_domains") or {}).get("by_attribution"),
    })
    return snap


DF_STORE = Path(os.environ.get("SF_DF_STORE") or HERE / "domainfinder")


def df_name(c: dict) -> str:
    return c.get("df") or f"df_{c['domain'].replace('.', '_')}.json"


def df_stored(c: dict) -> Path:
    return DF_STORE / (df_name(c) + ".gz")


def store_df(src: Path, c: dict) -> None:
    """Keep a domainfinder JSON output (gzipped) in the store."""
    json.loads(src.read_text("utf-8"))  # only valid JSON is kept
    DF_STORE.mkdir(parents=True, exist_ok=True)
    tmp = df_stored(c).with_suffix(".tmp")
    with open(src, "rb") as fin, gzip.open(tmp, "wb", compresslevel=9) as fout:
        shutil.copyfileobj(fin, fout)
    tmp.replace(df_stored(c))


def _version(text: str | None) -> tuple[int, ...] | None:
    """(1, 9, 1) from "domainfinder 1.9.1"."""
    try:
        return tuple(int(x) for x in text.split()[-1].split("."))
    except (AttributeError, IndexError, ValueError):
        return None


def installed_df_version(exe: str) -> tuple[int, ...] | None:
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return _version(r.stdout.strip()) if r.returncode == 0 else None


def _stored_meta(c: dict) -> dict:
    try:
        with gzip.open(df_stored(c), "rt", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def stored_df_version(c: dict) -> tuple[int, ...] | None:
    return _version(_stored_meta(c).get("tool"))


def df_env() -> dict:
    """domainfinder's environment: its SEC source (Exhibit 21 subsidiaries) needs a contact, which
    is taken from STRUCTUREFINDER_CONTACT unless DOMAINFINDER_SEC_USER_AGENT is set."""
    env = dict(os.environ)
    if not env.get("DOMAINFINDER_SEC_USER_AGENT") and env.get("STRUCTUREFINDER_CONTACT"):
        env["DOMAINFINDER_SEC_USER_AGENT"] = f"structurefinder-regress {env['STRUCTUREFINDER_CONTACT']}"
    return env


def df_current(c: dict, installed: tuple[int, ...] | None) -> bool:
    """A stored output exists and was made by a domainfinder of the installed build's minor version
    (1.9.x for 1.9.5) or a later one: patch releases do not call for a rerun."""
    if not df_stored(c).exists():
        return False
    if installed is None or os.environ.get("SF_DF_REFRESH") == "0":
        return True
    stored = stored_df_version(c)
    return stored is not None and stored[:2] >= installed[:2]


@contextmanager
def df_lock():
    """One domainfinder run at a time across processes (a prefetch running ahead of `run`)."""
    DF_STORE.mkdir(parents=True, exist_ok=True)
    with open(DF_STORE / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def df_busy() -> bool:
    """Whether another process is running domainfinder now (holds the store lock)."""
    try:
        with open(DF_STORE / ".lock", "a") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
            return False
    except BlockingIOError:
        return True
    except OSError:
        return False


# domainfinder paces SEC EDGAR like structurefinder (one request per 0.15 s, about 6.7 per
# second); while it runs alongside, the structurefinder workers together keep to a third of
# that on the SEC hosts only, so both stay inside SEC's 10 requests per second.
DF_BUSY_SHARE = 3


def ensure_domainfinder(jobs: list[dict], work: Path) -> None:
    """Run domainfinder for every company whose output is not in the store yet, or was made by an
    older minor version (serially, also across processes, so that domainfinder's own sources are
    not hit in parallel)."""
    exe = os.environ.get("SF_DOMAINFINDER", "domainfinder")
    installed = installed_df_version(exe)
    work.mkdir(parents=True, exist_ok=True)
    for c in jobs:
        if df_current(c, installed):
            continue
        with df_lock():
            if df_current(c, installed):      # produced meanwhile by another process
                continue
            refresh = df_stored(c).exists()
            out = work / df_name(c)
            out.unlink(missing_ok=True)
            t = time.time()
            try:
                with open(work / f"{out.stem}.err", "w") as err:
                    rc = subprocess.call([exe, c["domain"], "--json", "-o", str(out)], stdout=subprocess.DEVNULL,
                                         stderr=err, env=df_env(),
                                         timeout=float(os.environ.get("SF_DF_TIMEOUT", "3600")))
            except (OSError, subprocess.TimeoutExpired) as exc:
                rc = type(exc).__name__
            try:
                store_df(out, c)
                status = "stored" + (" (replaces older version)" if refresh else "")
            except (OSError, ValueError):
                status = "NO OUTPUT" + (", older version kept" if refresh else "")
        print(time.strftime("%H:%M:%S"), f"domainfinder {c['domain']}: {rc}, {round(time.time() - t)}s, {status}",
              flush=True)


def unpack_df(c: dict, work: Path) -> Path | None:
    """The stored domainfinder output as a plain JSON file for structurefinder."""
    if not df_stored(c).exists():
        return None
    out = work / df_name(c)
    with gzip.open(df_stored(c), "rb") as fin, open(out, "wb") as fout:  # always the stored version
        shutil.copyfileobj(fin, fout)
    return out


def run(outdir: Path, only: set[str] | None, workers: int, extra: list[str]) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, STRUCTUREFINDER_RATE_SHARE=str(workers))  # stay within each host's limit overall
    cache = env.get("SF_CACHE_DIR")
    ferc = env.get("SF_FERC1_DB")
    jobs = [c for c in corpus() if not only or c["domain"] in only]
    work = outdir / "domainfinder"
    ensure_domainfinder(jobs, work)

    def one(c: dict) -> str:
        tag = c["domain"].replace(".", "_")
        args = ["structurefinder", "-d", c["domain"], "--show-unconfirmed"] + (["-n", c["name"]] if c.get("name") else [])
        if cache:
            args += ["--cache-dir", cache]
        df = unpack_df(c, work)
        if df is None:
            return f"{c['domain']}: SKIPPED, no domainfinder output"
        args += ["--domainfinder", str(df)]
        if c.get("ferc") and ferc:
            args += ["--ferc1-db", ferc]
        args += extra
        t = time.time()
        with open(outdir / f"{tag}.json", "w") as o, open(outdir / f"{tag}.err", "w") as e:
            try:
                sec_share = workers * (DF_BUSY_SHARE if df_busy() else 1)
                rc = subprocess.call(args, stdout=o, stderr=e, timeout=2400,
                                     env=dict(env, STRUCTUREFINDER_SEC_RATE_SHARE=str(sec_share)))
            except subprocess.TimeoutExpired:
                rc = "timeout"
        try:
            snap = snapshot(json.loads((outdir / f"{tag}.json").read_text()))
        except (ValueError, KeyError) as exc:
            snap = {"status": "error", "error": str(exc)}
        snap["seconds"] = round(time.time() - t)
        snap["sector"] = c.get("sector")
        (outdir / f"{tag}.snap.json").write_text(json.dumps(snap, indent=1, ensure_ascii=False))
        return f"{c['domain']}: exit {rc}, {snap['seconds']}s, {snap['status']}"

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for line in pool.map(one, jobs):
            print(time.strftime("%H:%M:%S"), line, flush=True)


def load(outdir: Path) -> dict[str, dict]:
    return {p.name[:-len(".snap.json")]: json.loads(p.read_text()) for p in sorted(outdir.glob("*.snap.json"))}


def diff(old_dir: Path, new_dir: Path) -> int:
    old, new = load(old_dir), load(new_dir)
    problems = 0
    for tag in sorted(set(old) | set(new)):
        a, b = old.get(tag), new.get(tag)
        if a is None or b is None:
            print(f"{tag}: only in {'new' if a is None else 'old'}")
            continue
        out = []
        if a.get("status") != b.get("status") or a.get("entity") != b.get("entity"):
            out.append(f"ENTITY {a.get('status')}/{a.get('entity')} -> {b.get('status')}/{b.get('entity')}")
            problems += 1
        for key in ("parents", "subsidiaries"):
            sa, sb = set(a.get(key) or []), set(b.get(key) or [])
            if sa - sb:
                out.append(f"LOST {key} ({len(sa - sb)}): {sorted(sa - sb)[:8]}")
                problems += 1
            if sb - sa:
                out.append(f"new {key} ({len(sb - sa)}), review: {sorted(sb - sa)[:8]}")
        for key in ("subsidiaries_with_domain", "brand_domains", "client_domains", "group_members",
                    "group_members_with_domain"):
            if (a.get(key) or 0) != (b.get(key) or 0):
                out.append(f"{key}: {a.get(key)} -> {b.get(key)}")
        if a.get("group_top") != b.get("group_top"):
            out.append(f"group top: {a.get('group_top')} -> {b.get('group_top')}")
        if out:
            print(f"{tag}:")
            for o in out:
                print(f"    {o}")
    print(f"\n{problems} potential regression(s) (lost relationships or changed entity).")
    return problems


def report(outdir: Path) -> None:
    snaps = load(outdir)
    by_sector: dict[str, list] = {}
    for tag, s in snaps.items():
        by_sector.setdefault(s.get("sector") or "?", []).append((tag, s))
    for sector in sorted(by_sector):
        print(sector)
        for tag, s in by_sector[sector]:
            if not s.get("entity"):
                print(f"   {tag:24} {s['status'].upper():10} {s.get('candidates', '')}")
                continue
            print(f"   {tag:24} {s['entity'][:36]:36} parents={len(s['parents'])} subs={len(s['subsidiaries'])}"
                  f" (dom {s['subsidiaries_with_domain']}) group={s['group_members']} brands={s['brand_domains']}"
                  f" {s['seconds']}s")


if __name__ == "__main__":
    argv = sys.argv[1:]
    extra = []
    if "--" in argv:
        i = argv.index("--")
        argv, extra = argv[:i], argv[i + 1:]
    if not argv:
        sys.exit(__doc__)
    cmd = argv[0]
    if cmd == "run":
        only = None
        workers = 4
        if "--only" in argv:
            only = set(argv[argv.index("--only") + 1].split(","))
        if "--sector" in argv:  # NAICS code prefix, e.g. --sector 11 or --sector 31-33
            code = argv[argv.index("--sector") + 1]
            only = {c["domain"] for c in corpus() if c["sector"].split()[0] == code} & (only or {c["domain"] for c in corpus()})
        if "--workers" in argv:
            workers = int(argv[argv.index("--workers") + 1])
        run(Path(argv[1]), only, workers, extra)
    elif cmd == "diff":
        sys.exit(1 if diff(Path(argv[1]), Path(argv[2])) else 0)
    elif cmd == "df":
        # produce (and store) missing or outdated domainfinder output only, e.g. well ahead of `run`:
        #   regress.py df [--only a.com,b.com] [--sector 53,54,11]   (sectors in the order given)
        only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
        jobs = [c for c in corpus() if not only or c["domain"] in only]
        if "--sector" in argv:
            order = argv[argv.index("--sector") + 1].split(",")
            jobs = sorted((c for c in jobs if c["sector"].split()[0] in order),
                          key=lambda c: order.index(c["sector"].split()[0]))
        work = Path(os.environ.get("SF_DF_WORK", "/tmp/sf-domainfinder"))
        last = None
        for c in jobs:
            ensure_domainfinder([c], work)
            sector = c["sector"].split()[0]
            if last and sector != last:
                print(time.strftime("%H:%M:%S"), f"domainfinder sector {last} done", flush=True)
            last = sector
        if last:
            print(time.strftime("%H:%M:%S"), f"domainfinder sector {last} done", flush=True)
    elif cmd == "import-df":
        # keep existing domainfinder JSON files:  regress.py import-df DIR  (named like the corpus)
        src = Path(argv[1])
        for c in corpus():
            f = src / df_name(c)
            if f.exists() and not df_stored(c).exists():
                store_df(f, c)
                print("stored", df_stored(c).name)
    elif cmd == "report":
        report(Path(argv[1]))
    else:
        sys.exit(__doc__)
