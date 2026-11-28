"""Group context: climb from the analysed entity to the top of its group.

The analysed entity is often not the top of its own group: dell.com resolves
to Dell Inc., an operating company of Dell Technologies Inc., and the group's
subsidiaries are listed under the holding company.  This module climbs (at
most ``max_group_depth`` levels) to the real top and collects *its*
subsidiaries as **group members**.  They are reported separately from the
entity's own subsidiaries, because most sources (Exhibit 21, GLEIF) do not say
which of them sit under the entity and which beside it.  They are also used to
attribute related domains and to verify brand and subsidiary domains.

The entity selection itself is never changed.

A parent is climbed to only if all of these hold:

* the relationship is accepted with a tier-A source, or accepted with GLEIF
  evidence of *ultimate* parenthood;
* it is the same business: the parent shares the entity's distinctive name
  (one brand core is a word-prefix of the other: "Dell" / "Dell Technologies",
  "Consolidated Edison Company of New York" / "Consolidated Edison") or its
  website domain;
* it is not a government, a fund or another financial investor.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from . import domains as dom
from . import names
from .aggregate import aggregate, drop_contradictions, same_counterparty
from .collect import Collector
from .matching import IdentifierAssigner
from .models import PARENT, SUBSIDIARY, TIER_A, ULTIMATE, Entity, OrgRef, Relationship
from .resolve import Candidate, Resolver
from .services import Services

log = logging.getLogger(__name__)

# owners whose other holdings are not the entity's business group
FINANCIAL_OWNER = re.compile(
    r"\b(government|ministry|state of|commonwealth of|republic of|kingdom of|united states of america|"
    r"municipal|city of|county of|province of|sovereign|pension|funds?|private equity|capital partners|"
    r"equity partners|investment partners|buyout|endowment|treasury)\b", re.I)
# single leading words too common to show two companies are one business
COMMON_LEAD = frozenset("""
american national united first general international global new north south east west pacific atlantic
southern northern central royal standard citizens community peoples people farmers union capital energy
health us usa great golden premier advanced allied
""".split())


@dataclass
class GroupStep:
    name: str
    identifiers: dict
    basis: str            # why this parent was climbed to


@dataclass
class Group:
    top: Entity
    path: list[GroupStep] = field(default_factory=list)
    members: list[Relationship] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"top": self.top.to_dict(),
                "path": [{"name": s.name, "identifiers": s.identifiers, "basis": s.basis} for s in self.path],
                "members": [m.to_dict() for m in self.members if m.accepted]}


def _brand_tokens(name: str) -> list[str]:
    toks = names.brand_core(name).split()
    return toks[1:] if toks[:1] == ["the"] and len(toks) > 1 else toks


def shared_name(a_names: list[str], b_names: list[str]) -> str | None:
    """The distinctive name two organisations share, if one's brand core is a
    word-prefix of the other's."""
    for a in a_names:
        ta = _brand_tokens(a)
        for b in b_names:
            tb = _brand_tokens(b)
            k = min(len(ta), len(tb))
            if not k or ta[:k] != tb[:k]:
                continue
            shared = ta[:k]
            core = " ".join(shared)
            if not names.is_distinctive(core) or len(core.replace(" ", "")) < 3:
                continue
            if len([t for t in shared if t not in names.GENERIC_WORDS]) == 1 and \
                    next(t for t in shared if t not in names.GENERIC_WORDS) in COMMON_LEAD:
                continue
            return core
    return None


def same_business(entity_org: OrgRef, entity_domains: list[str], parent: Relationship) -> str | None:
    shared = shared_name(entity_org.all_names(), parent.org.all_names())
    if shared:
        return f"shares the name '{shared}'"
    pdoms = {dom.website_domain(w) for w in parent.org.websites} | {f.domain for f in parent.domains}
    common = sorted(set(entity_domains) & {d for d in pdoms if d})
    if common:
        return f"shares the website domain {common[0]}"
    return None


def climbable(rel: Relationship) -> bool:
    if not rel.accepted:
        return False
    if any(e.tier == TIER_A for e in rel.evidence):
        return True
    return ULTIMATE in rel.levels and any(e.source == "gleif" for e in rel.evidence)


def financial_owner(org: OrgRef) -> bool:
    return any(FINANCIAL_OWNER.search(n) for n in org.all_names())


def pick_parent(entity: Entity, parents: list[Relationship]) -> tuple[Relationship, str] | None:
    """The parent to climb to: ultimate before direct, then the best supported."""
    ok = []
    for p in parents:
        if not climbable(p) or financial_owner(p.org):
            continue
        basis = same_business(entity.org, entity.domains, p)
        if basis:
            ok.append((p, basis))
    ok.sort(key=lambda t: (ULTIMATE not in t[0].levels, t[0].confidence != "high", t[0].org.name))
    return ok[0] if ok else None


class GroupBuilder:
    def __init__(self, svc: Services, entity: Entity):
        self.svc = svc
        self.ctx = svc.ctx
        self.entity = entity

    def _entity_for(self, org: OrgRef) -> Entity:
        r = Resolver(self.svc)
        c = Candidate(org=OrgRef(**{**org.__dict__, "other_names": list(org.other_names),
                                    "websites": list(org.websites), "website_sources": dict(org.website_sources)}))
        if org.lei:
            rec = self.svc.gleif.record(org.lei)
            if rec:
                c.absorb(r._from_gleif(rec))
        return r._to_entity(c, None)

    def build(self, parents: list[Relationship], subsidiaries: list[Relationship]) -> Group | None:
        max_depth = self.ctx.config.max_group_depth
        current, current_parents = self.entity, parents
        steps: list[GroupStep] = []
        levels: list[list[Relationship]] = []
        top = None
        seen = [self.entity.org]
        for _ in range(max_depth):
            picked = pick_parent(current, current_parents)
            if not picked:
                break
            rel, basis = picked
            if any(same_counterparty(rel.org, s) for s in seen):
                break
            log.info("group: climbing from %s to %s (%s)", current.org.name, rel.org.name, basis)
            top = self._entity_for(rel.org)
            seen.append(top.org)
            steps.append(GroupStep(top.org.name, top.org.identifiers(),
                                   f"{'ultimate' if ULTIMATE in rel.levels else 'direct'} parent of "
                                   f"{current.org.name} ({rel.confidence} confidence; {basis})"))
            claims, _info = Collector(self.svc, top, None).run()
            IdentifierAssigner(self.svc, self.ctx.config.max_identifier_lookups).assign(claims)
            top_subs = aggregate(claims, SUBSIDIARY, self.svc.permid)
            top_parents = aggregate(claims, PARENT, self.svc.permid)
            drop_contradictions(top_parents, top_subs)
            levels.append(top_subs)
            current, current_parents = top, top_parents
        if not top:
            return None
        own = [r for r in parents + subsidiaries if r.accepted]
        members: list[Relationship] = []
        for level in reversed(levels):   # the top's own list first
            for m in level:
                if not m.accepted:
                    continue
                if any(same_counterparty(m.org, o) for o in seen):
                    continue  # the entity itself or a company on the climbing path
                if any(same_counterparty(m.org, o.org) for o in own):
                    continue  # already reported as the entity's subsidiary or parent
                dup = next((x for x in members if same_counterparty(x.org, m.org)), None)
                if dup:
                    dup.org.absorb(m.org)
                    dup.evidence.extend(e for e in m.evidence if e not in dup.evidence)
                    continue
                members.append(m)
        members.sort(key=lambda r: (r.confidence != "high", r.org.name.lower()))
        # unconfirmed subsidiaries of the entity that turn out to be confirmed group members
        for r in subsidiaries:
            if not r.accepted:
                m = next((x for x in members if same_counterparty(r.org, x.org)), None)
                if m:
                    r.possible_match = f"confirmed as a member of the {top.org.name} group (see group)"
        return Group(top=top, path=steps, members=members)
