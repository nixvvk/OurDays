"""Offline benchmark on one-name, one-face examples with provisional labels."""

from collections import Counter
from dataclasses import dataclass, field

from .benchmark import Probe, choose, count
from .evaluation import Case, split
from .matcher import Gallery
from .nearcopy import broad_groups, nearcopy_links
from .opencv import Face


@dataclass(frozen=True)
class Picture:
    key: int
    event: int
    year: int
    digest: bytes = field(repr=False)
    faces: tuple[Face, ...] = field(repr=False)
    # Omit for group shots, ambiguous labels, non-members and unlabeled photos.
    sole_member: int | None = None
    # Extra cross-event series and copy groups use their own positive ID space.
    links: tuple[int, ...] = ()


def run(pictures, *, seed, error_percent):
    """Return aggregate tag agreement, with no case IDs, vectors or photo hashes.

    Include *all* photos for leakage checks, even ones without reference labels.
    Use a fixed snapshot and seed. Never tune on these returned test results.
    """
    pictures = list(pictures)
    if not pictures:
        raise ValueError("Supply the full snapshot")
    for p in pictures:
        if type(p.year) is not int or p.year <= 0:
            raise ValueError("Supply a positive year")
        if p.sole_member is not None and (type(p.sole_member) is not int or p.sole_member <= 0):
            raise ValueError("Expected a single positive member ID or None")
        if any(type(x) is not int or x <= 0 for x in p.links):
            raise ValueError("Links must be positive integers")
    rows = [(p.key, p.event, p.digest) for p in pictures]
    links, dropped = nearcopy_links(rows)
    offset = max(p.key for p in pictures)
    plan = split((Case(p.key, p.key, p.event, p.year,
                       links[p.key] + tuple(offset + link for link in p.links))
                  for p in pictures if p.key in links), seed)
    blocks = Counter(a.block for a in plan.values())
    result = dict(photos=len(rows), excluded=len(dropped), blocks=len(blocks),
                  largest_block=max(blocks.values(), default=0),
                  broad_clusters=len(broad_groups(rows, links)),
                  partition_sizes=dict(Counter(a.part for a in plan.values())))
    result["partition_blocks"] = {part: len({a.block for a in plan.values() if a.part == part})
                                  for part in result["partition_sizes"]}
    if result["broad_clusters"]:
        return dict(result, status="inspect_copy_links")
    labeled = [p for p in pictures if p.key in plan and p.sole_member and len(p.faces) == 1]
    result["single_face_examples"] = len(labeled)
    result["single_face_blocks"] = len({plan[p.key].block for p in labeled})
    refs = [p for p in labeled if plan[p.key].part == "train" and p.faces[0].usable(reference=True)]
    result["references"] = len(refs)
    result["reference_blocks"] = len({plan[p.key].block for p in refs})
    occasions = Counter(member for member, _ in {
        (p.sole_member, plan[p.key].block) for p in refs
    })
    if sum(n >= 3 for n in occasions.values()) < 2:
        return dict(result, status="insufficient_references")

    gallery = Gallery([p.faces[0].vector for p in refs], members=[p.sole_member for p in refs],
                      cases=[p.key for p in refs], blocks=[plan[p.key].block for p in refs],
                      years=[p.year for p in refs])

    def probes(part):
        query = [p for p in labeled if plan[p.key].part == part]
        if not query:
            return []
        ranks = gallery.rank([p.faces[0].vector for p in query],
                             blocks=[plan[p.key].block for p in query],
                             years=[p.year for p in query])
        return [Probe(p.sole_member, tuple(rank), p.faces[0].usable(), plan[p.key].block)
                for p, rank in zip(query, ranks)]

    validation = probes("validation")
    rule = choose(validation, error_percent=error_percent)
    if rule is None:
        return dict(result, status="no_validation_rule")
    holdout = probes("holdout")
    if not holdout:
        return dict(result, status="no_holdout_examples")
    return dict(result, status="proxy_only", score=rule.score, margin=rule.margin,
                validation=count(validation, rule), holdout=count(holdout, rule))
