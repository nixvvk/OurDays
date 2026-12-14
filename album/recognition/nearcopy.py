"""Exact 64-bit difference-hash links for evaluation splits. Python 3.12+."""

from itertools import combinations


_MASK = (1 << 32) - 1
_BITS = tuple(1 << i for i in range(32))
_HALF_FLIPS = (0, *_BITS)
_TWO_FLIPS = _HALF_FLIPS + tuple(a | b for a, b in combinations(_BITS, 2))
_THREE_FLIPS = _TWO_FLIPS + tuple(a | b | c for a, b, c in combinations(_BITS, 3))


def _matches(index, left, right):
    """Find earlier hashes whose indexed half differs in at most one bit."""
    for flip in _HALF_FLIPS:
        bucket = index.get(left ^ flip)
        if not bucket:
            continue
        # A dense bucket can arise from a common background. Bound the work
        # even if every image has the same half. Its other 32 bits must be
        # within the remaining budget of two or three flips.
        if len(bucket) > 256:
            for mask in (_TWO_FLIPS if flip else _THREE_FLIPS):
                other = bucket.get(right ^ mask)
                if other is not None:
                    yield other
        else:
            budget = 2 if flip else 3
            for bits, other in bucket.items():
                if (right ^ bits).bit_count() <= budget:
                    yield other


def nearcopy_links(rows):
    """Return ({photo_id: link_tuple}, dropped_photo_ids).

    Each input row is (positive photo ID, positive event ID, 8-byte dHash).
    Link all retained photos at Hamming distance <= 3, including chains.
    Pass each link tuple to evaluation.Case and retain its original event ID.
    The split function closes the remaining connections through events.
    """
    parent, representative, dropped = {}, {}, set()
    high_index, low_index = {}, {}

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def join(a, b):
        a, b = find(a), find(b)
        parent[max(a, b)] = min(a, b)

    for photo, event, raw in rows:
        if type(photo) is not int or photo <= 0 or type(event) is not int or event <= 0:
            raise ValueError("Photo and event IDs must be positive integers")
        if photo in parent or photo in dropped:
            raise ValueError("Supply each photo once")
        if not isinstance(raw, (bytes, bytearray, memoryview)) or memoryview(raw).nbytes != 8:
            raise ValueError("Supply an eight-byte dHash")
        bits = int.from_bytes(raw, "big")
        if bits.bit_count() <= 3 or bits.bit_count() >= 61:
            dropped.add(photo)
            continue
        parent[photo] = photo
        if bits in representative:
            join(photo, representative[bits])
            continue
        representative[bits] = photo
        high, low = bits >> 32, bits & _MASK
        # Three differences cannot put two in both halves. Search both
        # orientations to guarantee recall, then merge exact matches.
        for index, first, second in ((high_index, high, low), (low_index, low, high)):
            for other in _matches(index, first, second):
                join(photo, other)
            index.setdefault(first, {})[second] = photo

    roots = {k: find(k) for k in parent}
    linked = {root for k, root in roots.items() if k != root}
    return {k: (root,) if root in linked else () for k, root in roots.items()}, dropped


def broad_groups(rows, links, min_events=8):
    """Return retained hash components spanning many events for review."""
    if type(min_events) is not int or min_events < 2:
        raise ValueError("Use an integer threshold of at least two events")
    events = {}
    for photo, event, _ in rows:
        for link in links.get(photo, ()):
            events.setdefault(link, set()).add(event)
    return {link: len(ids) for link, ids in events.items() if len(ids) >= min_events}
