#!/usr/bin/env python3
"""Regression harness: run structurefinder over the corpus and compare snapshots.

    python tools/regress.py run  OUTDIR [--only domain,...] [--workers 4] [-- extra structurefinder args]
    python tools/regress.py diff OLD_OUTDIR NEW_OUTDIR
    python tools/regress.py report OUTDIR

Every company goes through domainfinder first (project rule): `run` first produces any missing
domainfinder output, one company at a time, and skips a company for which none can be produced.

Environment: STRUCTUREFINDER_CONTACT (required by SEC), SF_DF_DIR (required: domainfinder JSON files,
named in the corpus or df_<domain>.json), SF_DOMAINFINDER (domainfinder executable, default
"domainfinder"), SF_CACHE_DIR, SF_FERC1_DB.  A snapshot keeps what matters for regressions: the
resolved entity, accepted parents and subsidiaries (names), group, and domain counts.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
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
        "group_top": g["top"]["name"] if g else None,
        "group_members": len(g["members"]) if g else 0,
        "group_members_with_domain": sum(1 for m in g["members"] if m.get("domain")) if g else 0,
        "related_attribution": (d.get("related_domains") or {}).get("by_attribution"),
    })
    return snap


def df_path(df_dir: Path, c: dict) -> Path:
    return df_dir / (c.get("df") or f"df_{c['domain'].replace('.', '_')}.json")


def ensure_domainfinder(df_dir: Path, jobs: list[dict]) -> None:
    """Run domainfinder for every company that has no domainfinder output yet (serially, so
    that domainfinder's own sources are not hit in parallel)."""
    exe = os.environ.get("SF_DOMAINFINDER", "domainfinder")
    df_dir.mkdir(parents=True, exist_ok=True)
    for c in jobs:
        path = df_path(df_dir, c)
        if path.exists():
            continue
        t = time.time()
        try:
            rc = subprocess.call([exe, c["domain"], "--json", "-o", str(path)], stdout=subprocess.DEVNULL,
                                 stderr=open(df_dir / f"{path.stem}.err", "w"), timeout=3600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            rc = type(exc).__name__
        print(time.strftime("%H:%M:%S"), f"domainfinder {c['domain']}: {rc}, {round(time.time() - t)}s,",
              "ok" if path.exists() else "NO OUTPUT", flush=True)


def run(outdir: Path, only: set[str] | None, workers: int, extra: list[str]) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, STRUCTUREFINDER_RATE_SHARE=str(workers))  # stay within each host's limit overall
    cache = env.get("SF_CACHE_DIR")
    if not env.get("SF_DF_DIR"):
        sys.exit("SF_DF_DIR is required: every company goes through domainfinder first.")
    df_dir = Path(env["SF_DF_DIR"])
    ferc = env.get("SF_FERC1_DB")
    jobs = [c for c in corpus() if not only or c["domain"] in only]
    ensure_domainfinder(df_dir, jobs)

    def one(c: dict) -> str:
        tag = c["domain"].replace(".", "_")
        args = ["structurefinder", "-d", c["domain"], "--show-unconfirmed"] + (["-n", c["name"]] if c.get("name") else [])
        if cache:
            args += ["--cache-dir", cache]
        if not df_path(df_dir, c).exists():
            return f"{c['domain']}: SKIPPED, no domainfinder output"
        args += ["--domainfinder", str(df_path(df_dir, c))]
        if c.get("ferc") and ferc:
            args += ["--ferc1-db", ferc]
        args += extra
        t = time.time()
        with open(outdir / f"{tag}.json", "w") as o, open(outdir / f"{tag}.err", "w") as e:
            try:
                rc = subprocess.call(args, stdout=o, stderr=e, env=env, timeout=2400)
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
        for key in ("subsidiaries_with_domain", "brand_domains", "group_members", "group_members_with_domain"):
            if a.get(key) != b.get(key):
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
        if "--workers" in argv:
            workers = int(argv[argv.index("--workers") + 1])
        run(Path(argv[1]), only, workers, extra)
    elif cmd == "diff":
        sys.exit(1 if diff(Path(argv[1]), Path(argv[2])) else 0)
    elif cmd == "report":
        report(Path(argv[1]))
    else:
        sys.exit(__doc__)
