"""Scene validation: every problem reported at once, with a path to the field."""

from __future__ import annotations

import json

import pytest

from algoreel.scene import (SIZE_FIELD, load_scene, resolve_algos,
                            resolve_params, validate_scene)
from tests.scenes import ALL_SCENES, GOOD_SORT


@pytest.mark.parametrize("scene", ALL_SCENES, ids=lambda s: s["title"][:18])
def test_good_scenes_validate(scene):
    assert validate_scene(scene) == []


def test_missing_fields_are_all_reported_together():
    errs = validate_scene({})
    assert len(errs) >= 3
    joined = " ".join(errs)
    assert "title" in joined and "takeaway" in joined and "scene" in joined


def test_unknown_scene_kind():
    errs = validate_scene({**GOOD_SORT, "scene": "quantum"})
    assert any("quantum" in e for e in errs)


def test_algo_must_belong_to_the_scene():
    errs = validate_scene({**GOOD_SORT, "algos": None, "algo": "astar"})
    assert any("astar" in e and "sort" in e for e in errs)


def test_cannot_set_both_algo_and_algos():
    errs = validate_scene({**GOOD_SORT, "algo": "quick"})
    assert any("both" in e for e in errs)


def test_compare_needs_two_different_algorithms():
    assert any("twice" in e for e in validate_scene({**GOOD_SORT, "algos": ["quick", "quick"]}))
    assert any("exactly 2" in e or "exactly two" in e
               for e in validate_scene({**GOOD_SORT, "algos": ["quick"]}))


def test_single_algorithm_scene_rejects_compare():
    scene = {"title": "t", "scene": "nqueens", "takeaway": "x",
             "algos": ["backtrack", "backtrack"]}
    assert any("only one algorithm" in e for e in validate_scene(scene))


def test_size_bounds_are_reported_with_the_range():
    errs = validate_scene({**GOOD_SORT, "params": {"n": 900}})
    assert any("900" in e and "64" in e for e in errs)


def test_title_length_cap():
    errs = validate_scene({**GOOD_SORT, "title": "x" * 200})
    assert any("max" in e or "chars" in e for e in errs)


@pytest.mark.parametrize("bad,needle", [
    ({"weight_range": [0, 9]}, "admissible"),
    ({"weight_range": [-1, 9]}, "non-negative"),
    ({"weight_range": [9, 2]}, "inverted"),
    ({"braid": 0.95}, "0.0..0.6"),
])
def test_pathfind_param_guards(bad, needle):
    scene = {"title": "t", "scene": "pathfind", "takeaway": "x",
             "algo": "astar", "params": {"rows": 11, "cols": 9, **bad}}
    assert any(needle in e for e in validate_scene(scene)), validate_scene(scene)


def test_target_rank_guards():
    base = {"title": "t", "scene": "search", "takeaway": "x", "algo": "binary"}
    assert any("0.0..1.0" in e for e in validate_scene({**base, "params": {"target_rank": 3}}))
    assert any("pick one" in e
               for e in validate_scene({**base, "params": {"target_rank": 0.5, "target": 7}}))
    assert any("present" in e
               for e in validate_scene({**base, "params": {"target_rank": 0.5, "present": False}}))
    assert validate_scene({**base, "params": {"target_rank": 0.5}}) == []


def test_resolve_algos_defaults_per_scene():
    assert resolve_algos({"scene": "sort"}) == ["quick"]
    assert resolve_algos({"scene": "pathfind"}) == ["astar"]
    assert resolve_algos({"scene": "sort", "algo": "heap"}) == ["heap"]
    assert resolve_algos({"scene": "sort", "algos": ["heap", "merge"]}) == ["heap", "merge"]


def test_resolve_params_maps_the_size_knob():
    for scene_kind, field in SIZE_FIELD.items():
        out = resolve_params({"scene": scene_kind, "params": {field: 11}})
        assert out["size"] == 11


def test_load_scene_reports_the_file_name(tmp_path):
    p = tmp_path / "broken.json"
    p.write_text(json.dumps({"scene": "sort"}))
    with pytest.raises(ValueError) as e:
        load_scene(p)
    assert "broken.json" in str(e.value)


def test_every_shipped_example_validates():
    from pathlib import Path
    examples = sorted((Path(__file__).parent.parent / "examples").glob("*.json"))
    assert len(examples) >= 8
    for path in examples:
        scene = json.loads(path.read_text())
        assert validate_scene(scene) == [], f"{path.name}: {validate_scene(scene)}"
