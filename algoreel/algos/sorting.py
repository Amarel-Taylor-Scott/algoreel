"""Sorting algorithms, instrumented into event tapes.

Every mutation the algorithm performs is emitted as a SWAP or SET event at the
moment it happens, so replaying the tape against the initial array reproduces
the sorted array exactly (tests/test_sorting.py pins this — the events ARE the
animation, so an unfaithful tape is a broken reel).

DONE events are emitted only where the algorithm genuinely knows an index has
reached its final place (bubble's tail, selection's prefix, quicksort's pivot,
heapsort's extracted max). Anything still unmarked is flushed to DONE at the
end so the last frame reads "sorted".
"""

from __future__ import annotations

from ..prng import Rng
from .events import CMP, DONE, PIVOT, RANGE, SET, SWAP

ORDERS = ("shuffled", "reversed", "sorted", "nearly_sorted", "few_unique")


def make_values(n: int, order: str, rng: Rng) -> list[int]:
    """The bar heights to sort. Deterministic in the scene seed."""
    if order == "sorted":
        return list(range(1, n + 1))
    if order == "reversed":
        return list(range(n, 0, -1))
    if order == "nearly_sorted":
        vals = list(range(1, n + 1))
        for _ in range(max(1, n // 8)):
            i = rng.rand_int(0, n - 2)
            vals[i], vals[i + 1] = vals[i + 1], vals[i]
        return vals
    if order == "few_unique":
        levels = [1 + round(k * (n - 1) / 4) for k in range(5)]
        return [rng.choice(levels) for _ in range(n)]
    return rng.shuffled(range(1, n + 1))


class _Tape:
    """Array + event log. Every read/write goes through here so the tape and
    the array can never drift apart."""

    def __init__(self, values: list[int]):
        self.a = list(values)
        self.ev: list[list[int]] = []
        self.done = [0] * len(values)

    # -- instrumented primitives -------------------------------------
    def less(self, i: int, j: int) -> bool:
        self.ev.append([CMP, i, j])
        return self.a[i] < self.a[j]

    def greater(self, i: int, j: int) -> bool:
        self.ev.append([CMP, i, j])
        return self.a[i] > self.a[j]

    def cmp_val(self, i: int, value: int, other: int | None = None) -> int:
        """Compare a[i] against a value already lifted out of the array
        (insertion's key). Still one comparison; `other` is the slot the value
        came from, so the engine can highlight both bars."""
        self.ev.append([CMP, i, i if other is None else other])
        return (self.a[i] > value) - (self.a[i] < value)

    def cmp_pair(self, i: int, j: int) -> int:
        self.ev.append([CMP, i, j])
        return (self.a[i] > self.a[j]) - (self.a[i] < self.a[j])

    def swap(self, i: int, j: int) -> None:
        self.a[i], self.a[j] = self.a[j], self.a[i]
        self.ev.append([SWAP, i, j])

    def write(self, i: int, value: int) -> None:
        self.a[i] = value
        self.ev.append([SET, i, value])

    def mark(self, i: int) -> None:
        if 0 <= i < len(self.done) and not self.done[i]:
            self.done[i] = 1
            self.ev.append([DONE, i])

    def window(self, lo: int, hi: int) -> None:
        self.ev.append([RANGE, lo, hi])

    def pivot(self, i: int) -> None:
        self.ev.append([PIVOT, i])

    def finish(self) -> None:
        self.ev.append([RANGE, 0, len(self.a) - 1])
        for i in range(len(self.a)):
            self.mark(i)


# --------------------------------------------------------------- algorithms

def bubble(t: _Tape) -> None:
    n = len(t.a)
    for end in range(n - 1, 0, -1):
        t.window(0, end)
        swapped = False
        for i in range(end):
            if t.greater(i, i + 1):
                t.swap(i, i + 1)
                swapped = True
        t.mark(end)
        if not swapped:
            break


def insertion(t: _Tape) -> None:
    n = len(t.a)
    for i in range(1, n):
        t.window(0, i)
        key = t.a[i]
        j = i - 1
        while j >= 0 and t.cmp_val(j, key, i) > 0:
            t.write(j + 1, t.a[j])
            j -= 1
        if j + 1 != i:
            t.write(j + 1, key)


def selection(t: _Tape) -> None:
    n = len(t.a)
    for i in range(n - 1):
        t.window(i, n - 1)
        m = i
        for j in range(i + 1, n):
            if t.less(j, m):
                m = j
        if m != i:
            t.swap(i, m)
        t.mark(i)
    t.mark(n - 1)


def quick(t: _Tape) -> None:
    """Quicksort, **Lomuto** partition, last element as pivot."""

    def part(lo: int, hi: int) -> int:
        t.pivot(hi)
        i = lo
        for j in range(lo, hi):
            if t.cmp_pair(j, hi) < 0:
                if i != j:
                    t.swap(i, j)
                i += 1
        if i != hi:
            t.swap(i, hi)
        return i

    def rec(lo: int, hi: int) -> None:
        if lo > hi:
            return
        if lo == hi:
            t.mark(lo)
            return
        t.window(lo, hi)
        p = part(lo, hi)
        t.mark(p)
        rec(lo, p - 1)
        rec(p + 1, hi)

    rec(0, len(t.a) - 1)


def merge(t: _Tape) -> None:
    """Top-down merge sort. The merge writes back into the array with SET
    events, which is exactly what the engine animates as a value morph."""

    def rec(lo: int, hi: int) -> None:
        if lo >= hi:
            return
        mid = (lo + hi) // 2
        rec(lo, mid)
        rec(mid + 1, hi)
        t.window(lo, hi)
        left = t.a[lo:mid + 1]
        right = t.a[mid + 1:hi + 1]
        i = j = 0
        k = lo
        while i < len(left) and j < len(right):
            t.ev.append([CMP, lo + i, mid + 1 + j])
            if left[i] <= right[j]:
                t.write(k, left[i])
                i += 1
            else:
                t.write(k, right[j])
                j += 1
            k += 1
        while i < len(left):
            t.write(k, left[i])
            i += 1
            k += 1
        while j < len(right):
            t.write(k, right[j])
            j += 1
            k += 1

    rec(0, len(t.a) - 1)


def heap(t: _Tape) -> None:
    n = len(t.a)

    def sift(root: int, end: int) -> None:
        while True:
            child = 2 * root + 1
            if child >= end:
                return
            if child + 1 < end and t.less(child, child + 1):
                child += 1
            if t.less(root, child):
                t.swap(root, child)
                root = child
            else:
                return

    t.window(0, n - 1)
    for start in range(n // 2 - 1, -1, -1):
        sift(start, n)
    for end in range(n - 1, 0, -1):
        t.window(0, end)
        t.swap(0, end)
        t.mark(end)
        sift(0, end)
    t.mark(0)


ALGOS = {
    "bubble": bubble,
    "insertion": insertion,
    "selection": selection,
    "quick": quick,
    "merge": merge,
    "heap": heap,
}


def run(algo: str, values: list[int]) -> dict:
    """Run one sort, returning its event tape plus honest counters."""
    if algo not in ALGOS:
        raise ValueError(f"unknown sort algorithm {algo!r}")
    t = _Tape(values)
    ALGOS[algo](t)
    t.finish()
    cmps = sum(1 for e in t.ev if e[0] == CMP)
    swaps = sum(1 for e in t.ev if e[0] == SWAP)
    writes = sum(1 for e in t.ev if e[0] == SET)
    return {
        "events": t.ev,
        "final": t.a,
        "result": {"comparisons": cmps, "swaps": swaps, "writes": writes,
                   "events": len(t.ev)},
    }


def replay(values: list[int], events: list) -> list[int]:
    """Independent reference replay used by the fidelity tests (deliberately
    not the shared reducer, so a bug in the reducer cannot hide itself)."""
    a = list(values)
    for ev in events:
        if ev[0] == SWAP:
            a[ev[1]], a[ev[2]] = a[ev[2]], a[ev[1]]
        elif ev[0] == SET:
            a[ev[1]] = ev[2]
    return a
