"""The event tape / snapshot machinery: the part the engine trusts blindly."""

from __future__ import annotations

import pytest

from algoreel.algos import (build_run, build_snapshots, decode_state,
                            encode_state, final_state, initial_state, state_at)
from algoreel.prng import Rng
from algoreel.scene import resolve_algos, resolve_params
from tests.scenes import ALL_SCENES

RUNS = [(s["scene"], build_run(s["scene"], resolve_algos(s), resolve_params(s), Rng(77)))
        for s in ALL_SCENES]
IDS = [f"{kind}-{len(run['tracks'])}" for kind, run in RUNS]


@pytest.mark.parametrize("kind,run", RUNS, ids=IDS)
def test_snapshot_replay_equals_full_replay_at_every_index(kind, run):
    for tr in run["tracks"]:
        setup = {**run["setup"], **(tr["ctx"] or {})}
        events, snaps = tr["events"], tr["snapshots"]
        for idx in range(0, len(events) + 1, max(1, len(events) // 37)):
            with_snaps = state_at(kind, setup, events, idx, snaps)
            without = state_at(kind, setup, events, idx, None)
            assert with_snaps == without, f"{kind} disagrees at index {idx}"


@pytest.mark.parametrize("kind,run", RUNS, ids=IDS)
def test_state_is_a_pure_function_of_the_index(kind, run):
    """Asking for the same index twice — and out of order — must not drift."""
    tr = run["tracks"][0]
    setup = {**run["setup"], **(tr["ctx"] or {})}
    n = len(tr["events"])
    order = [n // 2, 0, n, n // 3, n // 2, 1, n]
    seen = {}
    for idx in order:
        st = state_at(kind, setup, tr["events"], idx, tr["snapshots"])
        if idx in seen:
            assert st == seen[idx], f"{kind} index {idx} changed on revisit"
        seen[idx] = st


@pytest.mark.parametrize("kind,run", RUNS, ids=IDS)
def test_encode_decode_roundtrips(kind, run):
    for tr in run["tracks"]:
        setup = {**run["setup"], **(tr["ctx"] or {})}
        st = final_state(kind, setup, tr["events"])
        assert decode_state(kind, encode_state(kind, st)) == st


@pytest.mark.parametrize("kind,run", RUNS, ids=IDS)
def test_index_is_clamped_not_wrapped(kind, run):
    tr = run["tracks"][0]
    setup = {**run["setup"], **(tr["ctx"] or {})}
    n = len(tr["events"])
    assert state_at(kind, setup, tr["events"], -50, tr["snapshots"]) == \
        initial_state(kind, setup)
    assert state_at(kind, setup, tr["events"], n + 500, tr["snapshots"]) == \
        final_state(kind, setup, tr["events"])


def test_snapshot_cadence_bounds_the_replay_cost():
    run = build_run("sort", ["bubble"], {"size": 48}, Rng(5))
    tr = run["tracks"][0]
    every = run["snap_every"]
    assert len(tr["snapshots"]) == len(tr["events"]) // every + 1
    for idx in range(0, len(tr["events"]) + 1, 13):
        nearest = max(sn["i"] for sn in tr["snapshots"] if sn["i"] <= idx)
        assert idx - nearest <= every


def test_snapshots_are_json_small():
    """Snapshots ride inside the HTML; a fat encoding would balloon every reel."""
    run = build_run("pathfind", ["astar"], {"size": 21}, Rng(5))
    tr = run["tracks"][0]
    for sn in tr["snapshots"]:
        assert isinstance(sn["s"]["s"], str), "grid state must ship as a digit string"


@pytest.mark.parametrize("kind,run", RUNS, ids=IDS)
def test_events_are_small_int_lists(kind, run):
    for tr in run["tracks"]:
        for ev in tr["events"]:
            assert 1 <= len(ev) <= 3
            assert all(isinstance(v, int) and not isinstance(v, bool) for v in ev)


def test_build_snapshots_matches_incremental_state():
    run = build_run("traverse", ["dfs"], {"size": 9}, Rng(2))
    tr = run["tracks"][0]
    setup = {**run["setup"], **tr["ctx"]}
    snaps = build_snapshots("traverse", setup, tr["events"], 5)
    for sn in snaps:
        assert decode_state("traverse", sn["s"]) == \
            state_at("traverse", setup, tr["events"], sn["i"], None)
