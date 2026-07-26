"""CLI surface: overrides, reproducibility, and refusing bad input loudly."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from algoreel.cli import main
from tests.scenes import GOOD_SORT

EXAMPLES = Path(__file__).parent.parent / "examples"


def _scene_file(tmp_path, scene=None):
    p = tmp_path / "scene.json"
    p.write_text(json.dumps(scene or GOOD_SORT))
    return str(p)


def test_generate_writes_a_reel(tmp_path, capsys):
    main(["generate", "--scene", _scene_file(tmp_path), "--seed", "42",
          "--theme", "terminal", "--out", str(tmp_path / "out"), "--name", "myreel"])
    out = capsys.readouterr().out
    assert "myreel.html" in out and "seed=42" in out
    html = (tmp_path / "out" / "myreel.html").read_text()
    assert "window.SPEC" in html


def test_generate_names_the_file_after_the_race(tmp_path):
    main(["generate", "--scene", _scene_file(tmp_path), "--seed", "42",
          "--theme", "synth", "--out", str(tmp_path / "out")])
    names = [p.name for p in (tmp_path / "out").glob("*.html")]
    assert names == ["sort-quick-vs-bubble-synth-42.html"]


def test_algo_override_replaces_compare_mode(tmp_path):
    main(["generate", "--scene", _scene_file(tmp_path), "--seed", "1",
          "--algo", "heap", "--out", str(tmp_path / "out"), "--name", "r"])
    spec = json.loads((tmp_path / "out" / "r.spec.json").read_text())
    assert [t["algo"] for t in spec["run"]["tracks"]] == ["heap"]


def test_algos_override_sets_up_a_race(tmp_path):
    main(["generate", "--scene", _scene_file(tmp_path), "--seed", "1",
          "--algos", "merge,heap", "--out", str(tmp_path / "out"), "--name", "r"])
    spec = json.loads((tmp_path / "out" / "r.spec.json").read_text())
    assert [t["algo"] for t in spec["run"]["tracks"]] == ["merge", "heap"]


def test_n_override_changes_the_size(tmp_path):
    main(["generate", "--scene", _scene_file(tmp_path), "--seed", "1", "--n", "12",
          "--out", str(tmp_path / "out"), "--name", "r"])
    spec = json.loads((tmp_path / "out" / "r.spec.json").read_text())
    assert spec["run"]["size"] == 12
    assert len(spec["run"]["setup"]["values"]) == 12


@pytest.mark.parametrize("args,reason", [
    (["--theme", "nope"], "unknown theme"),
    (["--algos", "quick"], "exactly two"),
    (["--algo", "astar"], "not a sort algorithm"),
])
def test_bad_arguments_exit(tmp_path, args, reason):
    with pytest.raises(SystemExit):
        main(["generate", "--scene", _scene_file(tmp_path), *args,
              "--out", str(tmp_path / "out")])


def test_invalid_scene_file_exits(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"title": "x", "scene": "sort"}))
    with pytest.raises(SystemExit):
        main(["generate", "--scene", str(bad), "--out", str(tmp_path / "out")])


def test_demo_renders_every_example(tmp_path, capsys):
    main(["demo", "--seed", "7", "--out", str(tmp_path / "demo")])
    out = capsys.readouterr().out
    n = len(list(EXAMPLES.glob("*.json")))
    assert len(list((tmp_path / "demo").glob("*.html"))) == n >= 8
    assert len(list((tmp_path / "demo").glob("*.spec.json"))) == n
    assert out.count("✓") == n


def test_demo_is_seed_reproducible(tmp_path):
    main(["demo", "--seed", "7", "--out", str(tmp_path / "a")])
    main(["demo", "--seed", "7", "--out", str(tmp_path / "b")])
    a = sorted((tmp_path / "a").glob("*.html"))
    b = sorted((tmp_path / "b").glob("*.html"))
    assert [p.name for p in a] == [p.name for p in b]
    for pa, pb in zip(a, b):
        assert pa.read_text() == pb.read_text()


def test_scenes_and_themes_list_everything(capsys):
    main(["scenes"])
    out = capsys.readouterr().out
    for kind in ("sort", "pathfind", "search", "nqueens", "traverse"):
        assert kind in out
    assert "Quicksort" in out and "O(n log n)" in out

    main(["themes"])
    out = capsys.readouterr().out
    for theme in ("terminal", "blueprint", "chalk", "synth"):
        assert theme in out


def test_capped_size_is_reported(tmp_path, capsys):
    scene = {**GOOD_SORT, "algos": ["bubble", "selection"],
             "params": {"n": 64, "order": "reversed"}}
    main(["generate", "--scene", _scene_file(tmp_path, scene), "--seed", "1",
          "--out", str(tmp_path / "out"), "--name", "r"])
    spec = json.loads((tmp_path / "out" / "r.spec.json").read_text())
    if spec["run"]["capped"]:
        assert "size shrunk" in capsys.readouterr().out
