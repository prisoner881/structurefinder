"""Render a :class:`~structurefinder.pipeline.Result` as JSON, text or CSV."""

from __future__ import annotations

import csv
import io
import json

from .aggregate import needs_domain_research, source_families
from .models import Relationship
from .pipeline import Result


def subsidiary_status(result: Result) -> dict:
    """What the number of subsidiaries is worth: a filed list, single finds, or nothing known."""
    subs = result.accepted_subsidiaries
    if not subs:
        return {"status": "not_known", "detail": "The company structure is not known: no subsidiary was found with "
                "sufficient evidence. This is not proof that none exists."}
    if any(e.source == "sec" for s in subs for e in s.evidence):
        return {"status": "filed_list", "detail": "Based on a subsidiary list filed with the SEC, which may leave out "
                "minor subsidiaries."}
    return {"status": "partial", "detail": "Single finds without a filed subsidiary list; others may exist."}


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
    if not res.entity:
        out["possible_owners"] = [p.to_dict() for p in result.possible_owners]
    if res.entity:
        out["is_subsidiary"] = bool(result.accepted_parents)
        out["parent_status"] = result.parent_status
        out["parents"] = [p.to_dict() for p in result.accepted_parents]
        # no subsidiary found is no proof that there is none (private companies publish no list)
        out["is_parent"] = True if result.accepted_subsidiaries else None
        out["subsidiary_status"] = subsidiary_status(result)
        out["subsidiaries"] = [s.to_dict() for s in result.accepted_subsidiaries]
        out["separate_companies"] = [c.to_dict() for c in result.separate_companies]
        out["brand_domains"] = [b.to_dict() for b in result.brand_domains]
        out["client_domains"] = [b.to_dict() for b in result.client_domains]
        out["summary"] = {
            "parents": len(result.accepted_parents),
            "subsidiaries": len(result.accepted_subsidiaries),
            "subsidiaries_with_domain": sum(1 for s in result.accepted_subsidiaries if s.domains),
            "subsidiaries_without_domain": sum(1 for s in result.accepted_subsidiaries if not s.domains),
            "brand_domains": len(result.brand_domains),
            "client_domains": len(result.client_domains),
            "unconfirmed_claims_rejected": sum(1 for r in result.parents + result.subsidiaries if not r.accepted),
            "unconfirmed_brand_domains": len(result.brand_domains_unconfirmed),
            "research_needed": len(result.research_needed),
        }
        out["research_needed"] = {
            "note": RESEARCH_NOTE,
            "subsidiaries_without_domain": [_research_dict(s) for s in result.research_needed],
        }
        if result.group:
            out["group"] = result.group.to_dict()
            members = [m for m in result.group.members if m.accepted]
            out["summary"]["group_top"] = result.group.top.org.name
            out["summary"]["group_members"] = len(members)
            out["summary"]["group_members_with_domain"] = sum(1 for m in members if m.domains)
        if result.related is not None:
            counts: dict[str, int] = {}
            for a in result.attributions:
                counts[a.attributed_to] = counts.get(a.attributed_to, 0) + 1
            out["related_domains"] = {
                "inputs": {
                    "domainfinder": [{"file": r.path, "seed": r.seed, "owned_used": r.owned,
                                      "owned_below_min_score_ignored": r.ignored_low_score,
                                      "needs_review_ignored": r.ignored_review} for r in result.related.runs],
                    "domainfinder_min_score": result.domainfinder_min_score,
                    "lists": result.related.lists,
                },
                "total": len(result.related.domains),
                "by_attribution": counts,
                "attribution": [a.to_dict() for a in result.attributions],
            }
            out["summary"]["related_domains"] = len(result.related.domains)
        if show_unconfirmed:
            out["unconfirmed"] = {
                "parents": [p.to_dict() for p in result.parents if not p.accepted],
                "subsidiaries": [s.to_dict() for s in result.subsidiaries if not s.accepted],
                "brand_domains": [b.to_dict() for b in result.brand_domains_unconfirmed],
            }
    out["warnings"] = result.warnings
    out["sources"] = result.sources
    return out


RESEARCH_NOTE = ("Needs further research: these subsidiaries belong to the entity beyond reasonable doubt "
                 "(a tier-A source and at least two independent source families), but no domain could be "
                 "found or verified for them. They may have none, share the entity's domains, or use a "
                 "domain the sources do not reveal.")


def _research_dict(r: Relationship) -> dict:
    d = r.org.to_dict()
    d["relationship"] = r.levels
    d["confidence"] = r.confidence
    d["source_families"] = source_families(r)
    d["evidence"] = [e.to_dict() for e in r.evidence]
    return d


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
        if result.possible_owners:
            w("")
            w("Possible owner (a lead with its evidence, not a confirmed parent):")
            for p in result.possible_owners:
                w(f"  - {p.organisation or p.domain} ({p.relationship}, confidence: {p.confidence})"
                  + (f" {p.domain}" if p.organisation and p.domain else ""))
                for _, statement in p.evidence:
                    w(f"      {statement}")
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
        w(f"2. Is it a parent? {'YES' if subs else 'NOT KNOWN'}  ({len(subs)} subsidiaries found)")
        w(f"   {subsidiary_status(result)['detail']}")
        for s in subs:
            _rel_text(w, s)
        w("")
        if result.group:
            g = result.group
            members = [m for m in g.members if m.accepted]
            w(f"2b. Group: the entity belongs to the {g.top.org.name} group  ({len(members)} further group members)")
            for s in g.path:
                w(f"   climbed to {s.name}: {s.basis}")
            w("   Group members are subsidiaries of the group top; the sources do not say whether each one")
            w("   sits under the analysed entity or beside it.")
            for m in members:
                _rel_text(w, m)
            w("")
        if result.separate_companies:
            w(f"2c. Separately listed companies, NOT part of this one: {len(result.separate_companies)}")
            w("   Named in its annual report next to a separation or common control; each states its own website.")
            for c in result.separate_companies:
                w(f"   - {c.name}  ({c.website}; CIK {c.cik})")
            w("")
        brands = result.brand_domains
        w(f"3. Brand/product domains operated by the entity itself: {len(brands)}")
        for b in brands:
            w(f"   - {b.domain}  ({', '.join(b.brands) or '-'}; confidence {b.confidence})")
            w(f"       verified by: {'; '.join(b.signals)}")
        if result.client_domains:
            w(f"3b. Domains the entity operates for its clients: {len(result.client_domains)}")
            w("   Registered or run by the entity, but named after a client (not the entity's brands).")
            for b in result.client_domains:
                w(f"   - {b.domain}  (template {b.template}; confidence {b.confidence})")
        if result.related is not None:
            _related_text(w, result)
        research = result.research_needed
        w("")
        w(f"5. Needs further research: subsidiaries with very strong ownership evidence but no domain: {len(research)}")
        if research:
            w("   Tier-A source and at least two independent source families; no domain found or verified.")
            for r in research:
                j = f" [{r.org.jurisdiction}]" if r.org.jurisdiction else ""
                w(f"   - {r.org.name}{j}  (sources: {', '.join(source_families(r))})")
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


def _related_text(w, result: Result) -> None:
    attrs = result.attributions
    w("")
    w(f"4. Related domains supplied: {len(result.related.domains)}")
    labels = [("entity", "operated by the entity itself"), ("subsidiary", "operated by a subsidiary"),
              ("parent", "operated by a parent"), ("group", "operated by another member of the group"),
              ("unconfirmed-organisation", "operated by an organisation not confirmed as part of the group"),
              ("undetermined", "operating entity not determined")]
    for key, text in labels:
        group = [a for a in attrs if a.attributed_to == key]
        if not group:
            continue
        w(f"   {text}: {len(group)}")
        for a in group:
            org = f" -> {a.organisation}" if a.organisation and key != "entity" else ""
            w(f"     - {a.domain}{org}  ({a.basis})")


def _rel_text(w, r: Relationship) -> None:
    j = f" [{r.org.jurisdiction}]" if r.org.jurisdiction else ""
    w(f"   - {r.org.name}{j}  ({'/'.join(r.levels)}; confidence {r.confidence})")
    w(f"       domain: {_domain_text(r)}")
    w("       evidence: " + "; ".join(f"{e.source}[{e.tier}]" for e in r.evidence))


CSV_FIELDS = ["relation", "name", "jurisdiction", "relationship", "confidence", "domain", "all_domains",
              "domain_status", "domain_notice", "lei", "cik", "wikidata", "uk_company_number", "rssd", "fdic_cert", "ein", "no_orgnr", "dk_cvr",
              "evidence_sources", "evidence_urls", "needs_research"]


def to_csv(result: Result, show_unconfirmed: bool = False) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    writer.writeheader()
    rels = result.accepted_parents + result.accepted_subsidiaries
    group_ids = set()
    if result.group:
        members = [m for m in result.group.members if m.accepted]
        group_ids = {id(m) for m in members}
        rels += members
    if show_unconfirmed:
        rels += [r for r in result.parents + result.subsidiaries if not r.accepted]
    for r in rels:
        ids = r.org.identifiers()
        relation = "group_member" if id(r) in group_ids else r.relation
        writer.writerow({
            "relation": relation if r.accepted else f"unconfirmed-{r.relation}",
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
            "ein": ids.get("ein", ""),
            "no_orgnr": ids.get("no_orgnr", ""),
            "dk_cvr": ids.get("dk_cvr", ""),
            "evidence_sources": " ".join(sorted({f"{e.source}:{e.tier}" for e in r.evidence})),
            "evidence_urls": " ".join(dict.fromkeys(e.url for e in r.evidence if e.url)),
            "needs_research": "yes" if id(r) not in group_ids and needs_domain_research(r) else "",
        })
    for a in result.attributions:
        writer.writerow({
            "relation": f"related-domain:{a.attributed_to}",
            "name": a.organisation or "",
            "domain": a.domain,
            "all_domains": a.domain,
            "domain_status": a.attributed_to,
            "domain_notice": a.basis,
            "evidence_sources": "; ".join(a.related.sources),
        })
    for b in result.brand_domains + result.client_domains + (result.brand_domains_unconfirmed if show_unconfirmed else []):
        writer.writerow({
            "relation": ("client-domain" if b.template else "brand-domain") if b.confidence else "unconfirmed-brand-domain",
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
