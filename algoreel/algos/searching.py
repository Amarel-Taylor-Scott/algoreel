"""Search on a sorted array: binary search (halving window) vs linear scan.

The event tape carries the *window* (RANGE) so the engine can draw the shrinking
lo..hi bracket, the PROBE it tested, and the CMP direction (-1 target is lower,
+1 target is higher, 0 hit) so probes can be coloured by outcome.
"""

from __future__ import annotations

from ..prng import Rng
from .events import CMP, FOUND, MISS, PROBE, RANGE

ALGOS = ("binary", "linear")


def make_values(n: int, rng: Rng, spread: int = 3) -> list[int]:
    """A sorted array with gaps, so 'absent' targets are actually possible."""
    vals = []
    v = rng.rand_int(1, spread)
    for _ in range(n):
        vals.append(v)
        v += rng.rand_int(1, spread)
    return vals


def pick_target(values: list[int], rng: Rng, present: bool = True) -> int:
    if present:
        return values[rng.rand_int(0, len(values) - 1)]
    lo, hi = values[0], values[-1]
    missing = [v for v in range(lo, hi + 1) if v not in set(values)]
    if not missing:
        return hi + 1
    return missing[rng.rand_int(0, len(missing) - 1)]


def binary(values: list[int], target: int) -> dict:
    ev: list[list[int]] = []
    lo, hi = 0, len(values) - 1
    probes = 0
    ev.append([RANGE, lo, hi])
    found = -1
    while lo <= hi:
        mid = (lo + hi) // 2
        ev.append([PROBE, mid])
        probes += 1
        v = values[mid]
        d = (v > target) - (v < target)
        ev.append([CMP, mid, d])
        if d == 0:
            found = mid
            ev.append([FOUND, mid])
            break
        if d > 0:
            hi = mid - 1
        else:
            lo = mid + 1
        if lo <= hi:
            ev.append([RANGE, lo, hi])
    if found < 0:
        ev.append([MISS, 0])
    return {"events": ev, "index": found,
            "result": {"probes": probes, "found": found, "events": len(ev)}}


def linear(values: list[int], target: int) -> dict:
    ev: list[list[int]] = [[RANGE, 0, len(values) - 1]]
    probes = 0
    found = -1
    for i, v in enumerate(values):
        ev.append([PROBE, i])
        probes += 1
        d = (v > target) - (v < target)
        ev.append([CMP, i, d])
        if d == 0:
            found = i
            ev.append([FOUND, i])
            break
    if found < 0:
        ev.append([MISS, 0])
    return {"events": ev, "index": found,
            "result": {"probes": probes, "found": found, "events": len(ev)}}


RUNNERS = {"binary": binary, "linear": linear}


def run(algo: str, values: list[int], target: int) -> dict:
    if algo not in RUNNERS:
        raise ValueError(f"unknown search algorithm {algo!r}")
    return RUNNERS[algo](values, target)
