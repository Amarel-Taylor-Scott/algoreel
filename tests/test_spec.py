"""Spec building: determinism, timing envelope, and honest statistics."""

from __future__ import annotations

import json

import pytest

from algoreel.spec import (DUR_MAX, DUR_MIN, RUN_STRETCH_MAX, build_spec,
                           build_stats, new_seed)
from algoreel.themes import THEMES
from tests.scenes import (ALL_SCENES, GOOD_NQUEENS, GOOD_PATHFIND, GOOD_SEARCH,
                          GOOD_SORT, GOOD_TRAVERSE)


@pytest.mark.parametrize("scene", ALL_SCENES, ids=lambda s: s["title"][:18])
def test_same_seed_same_spec(scene):
    a = build_spec(scene, seed=1234, theme="terminal")
    b = build_spec(scene, seed=1234, theme="terminal")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_different_seeds_give_different_reels():
    a = build_spec(GOOD_SORT, seed=1, theme="terminal")
    b = build_spec(GOOD_SORT, seed=2, theme="terminal")
    assert a["run"]["setup"]["values"] != b["run"]["setup"]["values"]


@pytest.mark.parametrize("scene", ALL_SCENES, ids=lambda s: s["title"][:18])
@pytest.mark.parametrize("theme", list(THEMES))
def test_duration_stays_inside_the_envelope(scene, theme):
    spec = build_spec(scene, seed=5, theme=theme)
    assert DUR_MIN - 0.01 <= spec["duration"] <= DUR_MAX + 0.01
    tl = spec["timeline"]
    assert abs(tl["title_dur"] + tl["viz_dur"] + tl["outro_dur"] - spec["duration"]) < 0.05


def test_big_and_tiny_tapes_both_land_in_range():
    big = build_spec({**GOOD_SORT, "algos": ["bubble", "selection"],
                      "params": {"n": 64, "order": "reversed"}}, seed=3, theme="synth")
    tiny = build_spec({**GOOD_TRAVERSE, "params": {"nodes": 5, "extra_edges": 0}},
                      seed=3, theme="synth")
    for spec in (big, tiny):
        assert DUR_MIN - 0.01 <= spec["duration"] <= DUR_MAX + 0.01


def test_short_tapes_play_slower_instead_of_freezing():
    """A 40-event scene must not become 7 s of motion and 12 s of still frame."""
    spec = build_spec({**GOOD_TRAVERSE, "params": {"nodes": 5, "extra_edges": 0}},
                      seed=9, theme="chalk")
    tm = spec["timing"]
    assert tm["settle"] <= 3.0, "the hold absorbed the padding instead of the replay"
    assert tm["run_dur"] <= RUN_STRETCH_MAX + 0.01


def test_rate_maps_the_last_event_inside_the_replay_window():
    for scene in ALL_SCENES:
        spec = build_spec(scene, seed=6, theme="blueprint")
        tm, run = spec["timing"], spec["run"]
        assert run["n_events"] / tm["rate"] <= tm["run_dur"] + 0.01
        for tr in run["tracks"]:
            assert tr["end"] <= tm["run_dur"] + 0.01
            assert abs(tr["end"] - tr["n"] / tm["rate"]) < 0.01


def test_all_tracks_share_one_clock():
    spec = build_spec(GOOD_SORT, seed=7, theme="terminal")
    a, b = spec["run"]["tracks"]
    # The cheaper algorithm finishes earlier ON SCREEN — that is the format.
    assert (a["n"] < b["n"]) == (a["end"] < b["end"])


def test_unknown_theme_is_rejected():
    with pytest.raises(ValueError):
        build_spec(GOOD_SORT, seed=1, theme="chartreuse")


def test_invalid_scene_is_rejected_with_every_error():
    with pytest.raises(ValueError) as e:
        build_spec({"scene": "sort"}, seed=1)
    assert "title" in str(e.value) and "takeaway" in str(e.value)


def test_music_can_be_switched_off():
    spec = build_spec(GOOD_SORT, seed=1, theme="terminal", music=False)
    assert spec["music"] == {"enabled": False}


def test_new_seed_is_a_uint32():
    for _ in range(20):
        s = new_seed()
        assert 0 <= s <= 0xFFFFFFFF


# ------------------------------------------------------------------ statistics

def test_stats_report_the_numbers_the_run_produced():
    spec = build_spec(GOOD_SORT, seed=8, theme="terminal")
    rows = spec["stats"]["rows"]
    assert len(rows) == 2
    for row, tr in zip(rows, spec["run"]["tracks"]):
        assert str(tr["result"]["comparisons"]) in row["value"].replace(",", "")
        assert row["big_o"] == tr["big_o"]


def test_comparison_note_names_the_cheaper_algorithm():
    spec = build_spec(GOOD_SORT, seed=8, theme="terminal")
    note = spec["stats"]["note"]
    a, b = spec["run"]["tracks"]
    cheaper = a if a["result"]["comparisons"] <= b["result"]["comparisons"] else b
    assert note.startswith(cheaper["label"])
    assert "fewer" in note


def test_pathfind_note_leads_with_route_quality_not_expansions():
    """DFS expands fewer cells than BFS and still returns a worse route — the
    note must not crown it for that."""
    spec = build_spec({**GOOD_PATHFIND, "algos": ["bfs", "dfs"],
                       "params": {"rows": 17, "cols": 13, "braid": 0.3}},
                      seed=15880, theme="chalk")
    a, b = (t["result"] for t in spec["run"]["tracks"])
    note = spec["stats"]["note"]
    if a["path_len"] != b["path_len"]:
        better = "Breadth-first search" if a["path_len"] < b["path_len"] else "Depth-first search"
        assert note.startswith(better)
        assert "cells" in note
    else:
        assert "fewer" in note or "identical" in note


def test_note_is_empty_for_a_single_track():
    spec = build_spec(GOOD_NQUEENS, seed=2, theme="terminal")
    assert spec["stats"]["note"] == ""
    assert len(spec["stats"]["rows"]) == 1


def test_identical_work_is_called_out_as_a_tie():
    tracks = [{"label": "A", "big_o": "O(n)", "result": {"probes": 9, "found": 1}},
              {"label": "B", "big_o": "O(n)", "result": {"probes": 9, "found": 1}}]
    assert "identical work" in build_stats("search", tracks)["note"]


def test_absent_target_is_labelled_absent():
    spec = build_spec({**GOOD_SEARCH, "algos": ["binary", "linear"],
                       "params": {"n": 32, "present": False}}, seed=4, theme="synth")
    for row in spec["stats"]["rows"]:
        assert row["detail"] == "absent"
