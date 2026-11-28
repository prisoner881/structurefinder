"""Render a :class:`~structurefinder.pipeline.Result` as JSON, text or CSV."""

from __future__ import annotations

import csv
import io
import json

from .models import Relationship
from .pipeline import Result


def to_dict(result: Result, show_unconfirmed: bool = False) -> dict:
    res = result.resolution
    entity = res.entity.to_dict() if res.entity else None
    out = {
        "tool": "structurefinder",
        "version": result.version,
        "generated_at": result.generated_at,
        "input": result.input,
        "resolution": res.to_dict(),
        "entity": entity,
    }
    if res.entity:
        out["is_subsidiary"] = bool(result.accepted_parents)
        out["parent_status"] = result.parent_status
        out["parents"] = [p.to_dict() for p in result.accepted_parents]
        out["is_parent"] = bool(result.accepted_subsidiaries)
        out["subsidiaries"] = [s.to_dict() for s in result.accepted_subsidiaries]
        out["brand_domains"] = [b.to_dict() for b in result.brand_domains]
        out["summary"] = {
            "parents": len(result.accepted_parents),
            "subsidiaries": len(result.accepted_subsidiaries),
            "subsidiaries_with_domain": sum(1 for s in result.accepted_subsidiaries if s.domains),
            "subsidiaries_without_domain": sum(1 for s in result.accepted_subsidiaries if not s.domains),
            "brand_domains": len(result.brand_domains),
            "unconfirmed_claims_rejected": sum(1 for r in result.parents + result.subsidiaries if not r.accepted),
            "unconfirmed_brand_domains": len(result.brand_domains_unconfirmed),
        }
        if show_unconfirmed:
            out["unconfirmed"] = {
                "parents": [p.to_dict() for p in result.parents if not p.accepted],
                "subsidiaries": [s.to_dict() for s in result.subsidiaries if not s.accepted],
                "brand_domains": [b.to_dict() for b in result.brand_domains_unconfirmed],
            }
    out["warnings"] = result.warnings
    out["sources"] = result.sources
    return out


def to_json(result: Result, show_unconfirmed: bool = False) -> str:
    return json.dumps(to_dict(result, show_unconfirmed), indent=2, ensure_ascii=False)


def _domain_text(r: Relationship) -> str:
    if r.domains:
        return ", ".join(f.domain for f in r.domains)
    return r.domain_notice or "Domain could not be obtained."


def to_text(result: Result, show_unconfirmed: bool = False) -> str:
    lines: list[str] = []
    w = lines.append
    res = result.resolution
    inp = result.input
    w(f"structurefinder {result.version} - {result.generated_at}")
    w(f"Input: name={inp.get('name') or '-'} domain={inp.get('domain') or '-'}")
    w("")
    if not res.entity:
        w(f"Entity: {res.status.upper()}")
        for n in res.notes:
            w(f"  note: {n}")
        if res.status == "ambiguous":
            w("  Candidates:")
            for c in res.candidates:
                ids = ", ".join(f"{k}={v}" for k, v in c.org.identifiers().items())
                w(f"    - {c.org.name} [{c.org.jurisdiction or '?'}] {ids}")
        w("")
        w("No relationships reported because the entity could not be resolved unambiguously.")
    else:
        e = res.entity
        ids = ", ".join(f"{k}={v}" for k, v in e.org.identifiers().items())
        w(f"Entity: {e.org.name} [{e.org.jurisdiction or '?'}]")
        w(f"  identifiers: {ids or '-'}")
        w(f"  domains: {', '.join(e.domains) or '-'}")
        w(f"  resolved via: {', '.join(e.anchors)}")
        for n in res.notes:
            w(f"  note: {n}")
        w("")
        parents = result.accepted_parents
        w(f"1. Is it a subsidiary? {'YES' if parents else 'NO EVIDENCE'}"
          f"  ({result.parent_status.get('status')})")
        if result.parent_status.get("detail"):
            w(f"   {result.parent_status['detail']}")
        for p in parents:
            _rel_text(w, p)
        w("")
        subs = result.accepted_subsidiaries
        w(f"2. Is it a parent? {'YES' if subs else 'NO EVIDENCE'}  ({len(subs)} subsidiaries)")
        for s in subs:
            _rel_text(w, s)
        w("")
        brands = result.brand_domains
        w(f"3. Brand/product domains operated by the entity itself: {len(brands)}")
        for b in brands:
            w(f"   - {b.domain}  ({', '.join(b.brands) or '-'}; confidence {b.confidence})")
            w(f"       verified by: {'; '.join(b.signals)}")
        if show_unconfirmed:
            rejected = [r for r in result.parents + result.subsidiaries if not r.accepted]
            if rejected:
                w("")
                w("Unconfirmed claims (NOT reported as relationships):")
                for r in rejected:
                    w(f"  - [{r.relation}] {r.org.name}: {r.reason}")
            if result.brand_domains_unconfirmed:
                w("")
                w("Unconfirmed brand domains (NOT reported):")
                for b in result.brand_domains_unconfirmed:
                    w(f"  - {b.domain} ({', '.join(b.brands)}): {b.reason}")
    if result.warnings:
        w("")
        w("Warnings:")
        for x in result.warnings:
            w(f"  - {x}")
    w("")
    w("Sources: " + ", ".join(f"{k}={v}" for k, v in result.sources.items()))
    return "\n".join(lines) + "\n"


def _rel_text(w, r: Relationship) -> None:
    j = f" [{r.org.jurisdiction}]" if r.org.jurisdiction else ""
    w(f"   - {r.org.name}{j}  ({'/'.join(r.levels)}; confidence {r.confidence})")
    w(f"       domain: {_domain_text(r)}")
    w("       evidence: " + "; ".join(f"{e.source}[{e.tier}]" for e in r.evidence))


CSV_FIELDS = ["relation", "name", "jurisdiction", "relationship", "confidence", "domain", "all_domains",
              "domain_status", "domain_notice", "lei", "cik", "wikidata", "uk_company_number", "rssd", "fdic_cert",
              "evidence_sources", "evidence_urls"]


def to_csv(result: Result, show_unconfirmed: bool = False) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    writer.writeheader()
    rels = result.accepted_parents + result.accepted_subsidiaries
    if show_unconfirmed:
        rels += [r for r in result.parents + result.subsidiaries if not r.accepted]
    for r in rels:
        ids = r.org.identifiers()
        writer.writerow({
            "relation": r.relation if r.accepted else f"unconfirmed-{r.relation}",
            "name": r.org.name,
            "jurisdiction": r.org.jurisdiction or "",
            "relationship": "/".join(r.levels),
            "confidence": r.confidence or "",
            "domain": r.primary_domain or "",
            "all_domains": " ".join(f.domain for f in r.domains),
            "domain_status": r.domain_status,
            "domain_notice": r.domain_notice or "",
            "lei": ids.get("lei", ""),
            "cik": ids.get("cik", ""),
            "wikidata": ids.get("wikidata", ""),
            "uk_company_number": ids.get("uk_company_number", ""),
            "rssd": ids.get("rssd", ""),
            "fdic_cert": ids.get("fdic_cert", ""),
            "evidence_sources": " ".join(sorted({f"{e.source}:{e.tier}" for e in r.evidence})),
            "evidence_urls": " ".join(dict.fromkeys(e.url for e in r.evidence if e.url)),
        })
    for b in result.brand_domains + (result.brand_domains_unconfirmed if show_unconfirmed else []):
        writer.writerow({
            "relation": "brand-domain" if b.confidence else "unconfirmed-brand-domain",
            "name": "; ".join(b.brands),
            "confidence": b.confidence or "",
            "domain": b.domain,
            "all_domains": b.domain,
            "domain_status": "found" if b.confidence else "unconfirmed",
            "domain_notice": b.reason,
            "evidence_sources": " ".join(sorted({o.source for o in b.origins})),
            "evidence_urls": " ".join(dict.fromkeys(o.url for o in b.origins if o.url)),
        })
    return buf.getvalue()


RENDERERS = {"json": to_json, "text": to_text, "csv": to_csv}
