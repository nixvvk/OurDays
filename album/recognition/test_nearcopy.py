import unittest
from itertools import combinations
from random import Random
from time import perf_counter

from .evaluation import Case, split
from .nearcopy import nearcopy_links, broad_groups


def row(photo, bits, event=None):
    return photo, event or photo, bits.to_bytes(8, "big")


def brute_force(rows):
    """Reference graph traversal on small fictional sets only."""
    data = {photo: int.from_bytes(raw, "big") for photo, _, raw in rows}
    dropped = {k for k, bits in data.items() if not 4 <= bits.bit_count() <= 60}
    graph = {k: set() for k in data if k not in dropped}
    for a, b in combinations(graph, 2):
        if (data[a] ^ data[b]).bit_count() <= 3:
            graph[a].add(b)
            graph[b].add(a)
    links = {}
    for start in sorted(graph):
        if start in links:
            continue
        todo = [start]
        while todo:
            current = todo.pop()
            if current in links:
                continue
            links[current] = (start,) if graph[start] else ()
            todo.extend(graph[current] - links.keys())
    return links, dropped


class NearCopyTests(unittest.TestCase):
    def test_radius_and_each_half(self):
        first = 0x55555555AAAAAAAA
        for high in range(5):
            for low in range(5):
                second = first ^ (((1 << high) - 1) << 32) ^ ((1 << low) - 1)
                links, dropped = nearcopy_links([row(2, first), row(1, second)])
                expected = (1,) if high + low <= 3 else ()
                self.assertEqual(links, {2: expected, 1: expected})
                self.assertFalse(dropped)

    def test_duplicate_and_transitive_bridge_then_event_closure(self):
        first = 0xA55A5AA5A55A5AA5
        rows = [row(3, first), row(5, first ^ 63), row(2, first ^ 7),
                row(1, first), row(4, first ^ 0xFFFFFFFF, event=5)]
        links, dropped = nearcopy_links(rows)
        self.assertEqual(links, {1: (1,), 2: (1,), 3: (1,), 4: (), 5: (1,)})
        plan = split([Case(i, i, event, 1, links[i]) for i, event, _ in rows], 51)
        self.assertEqual({a.block for a in plan.values()}, {1})
        self.assertFalse(dropped)
        self.assertEqual(nearcopy_links(reversed(rows)), (links, dropped))

    def test_flat_hashes_and_broad_links(self):
        ones = (1 << 64) - 1
        samples = [0, 7, ones, ones ^ 7, 15, ones ^ 15]
        rows = [row(k, h) for k, h in enumerate(samples, 1)]
        rows.extend(row(k, 0xA5A5A5A5A5A5A5A5) for k in range(7, 15))
        rows.append(row(15, 0xA5A5A5A5A5A5A5A5, event=8))
        links, dropped = nearcopy_links(rows)
        self.assertEqual(dropped, {1, 2, 3, 4})
        self.assertEqual(set(links), set(range(5, 16)))
        self.assertEqual(broad_groups(rows, links), {7: 8})
        self.assertEqual(broad_groups(rows, links, 9), {})

    def test_reject_bad_inputs(self):
        for rows in [[(1, 2, b"")], [(1, 2, b"123456789")], [(1, 2, 1)],
                     [(True, 1, bytes(8))], [(1, 0, bytes(8))],
                     [row(1, 1), row(1, 2)]]:
            with self.assertRaises(ValueError):
                nearcopy_links(rows)
        self.assertEqual(nearcopy_links([]), ({}, set()))

    def test_exact_against_brute_force(self):
        rng = Random(444)
        for _ in range(4):
            rows = []
            for base in (rng.getrandbits(64) for _ in range(32)):
                for n in range(7):
                    mask = sum(1 << i for i in rng.sample(range(64), n))
                    rows.append(row(len(rows) + 1, base ^ mask))
            rng.shuffle(rows)
            self.assertEqual(nearcopy_links(rows), brute_force(rows))

    def test_dense_half_and_neighbouring_bucket(self):
        rng = Random(101)
        samples = [(0x5555AAAA << 32) | rng.getrandbits(32) for _ in range(270)]
        samples.extend([samples[3] ^ 7, samples[7] ^ (1 << 57) ^ 3])
        for swap in (False, True):
            rows = [row(i, ((v & 0xFFFFFFFF) << 32 | v >> 32) if swap else v)
                    for i, v in enumerate(samples, 1)]
            self.assertEqual(nearcopy_links(rows), brute_force(rows))


def benchmark():
    rng = Random(88)
    rows = []
    for group in range(7000):
        base = rng.getrandbits(64)
        for offset, bits in enumerate((base, base, base ^ 0x8000000000400001)):
            rows.append(row(group * 3 + offset + 1, bits))
    rng.shuffle(rows)
    start = perf_counter()
    links, dropped = nearcopy_links(rows)
    elapsed = perf_counter() - start
    expected = {i: (i - (i - 1) % 3,) for i in range(1, 21001)}
    if links != expected or dropped:
        raise AssertionError("Unexpected links in speed check")
    print(f"21,000 photos, 7,000 components, {elapsed:.3f} seconds")


if __name__ == "__main__":
    benchmark()
