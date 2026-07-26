"""Scene model: the input JSON for one algorithm reel, validated thoroughly.

A *scene* is {"title", "scene", "takeaway"} plus either "algo" (one run) or
"algos" (exactly two, raced side by side on the SAME input), an optional "cta"
and a per-scene "params" object:

  sort       {"n": 8..64, "order": shuffled|reversed|sorted|nearly_sorted|few_unique}
  pathfind   {"rows": 9..41, "cols": 9..31, "braid": 0..0.6, "weighted": bool,
              "weight_range": [lo, hi]}      weights must be >= 1 (Dijkstra needs
                                             non-negative; the Manhattan heuristic
                                             needs >= 1 to stay admissible)
  search     {"n": 8..256, "target": int|null, "target_rank": 0..1|null,
              "present": bool, "spread": 1..9}      target_rank picks WHICH
                                                    element to look for by
                                                    position (0 = first, 1 =
                                                    last); the probe counts on
                                                    screen are still whatever
                                                    the algorithms really do
  nqueens    {"n": 4..10}
  traverse   {"nodes": 5..14, "extra_edges": 0..12}

Validation returns EVERY problem it finds (not just the first) with a path to
the offending field, so a bad scene is a one-round-trip fix.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from .algos import ALGO_INFO, SCENES, SINGLE_ALGO, SIZE_LIMITS, algos_for
from .algos.sorting import ORDERS

MAX_TITLE = 90
MAX_TRACKS = 2

# field name that carries the size knob, per scene
SIZE_FIELD = {"sort": "n", "pathfind": "rows", "search": "n",
              "nqueens": "n", "traverse": "nodes"}


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _int_field(params: dict, key: str, lo: int, hi: int, where: str,
               errors: list[str]) -> None:
    if key not in params or params[key] is None:
        return
    v = params[key]
    if not _int(v):
        errors.append(f"{where}.{key} must be an integer (got {v!r})")
    elif not lo <= v <= hi:
        errors.append(f"{where}.{key} is {v} — must be {lo}..{hi}")


def _bool_field(params: dict, key: str, where: str, errors: list[str]) -> None:
    if key in params and params[key] is not None and not isinstance(params[key], bool):
        errors.append(f"{where}.{key} must be true/false (got {params[key]!r})")


def _validate_sort(p: dict, errors: list[str]) -> None:
    lo, hi = SIZE_LIMITS["sort"][1], SIZE_LIMITS["sort"][2]
    _int_field(p, "n", lo, hi, "params", errors)
    order = p.get("order")
    if order is not None and order not in ORDERS:
        errors.append(f"params.order {order!r} not one of {list(ORDERS)}")


def _validate_pathfind(p: dict, errors: list[str]) -> None:
    _int_field(p, "rows", 9, 41, "params", errors)
    _int_field(p, "cols", 9, 31, "params", errors)
    braid = p.get("braid")
    if braid is not None:
        if not _num(braid):
            errors.append(f"params.braid must be a number (got {braid!r})")
        elif not 0.0 <= braid <= 0.6:
            errors.append(f"params.braid is {braid} — must be 0.0..0.6 "
                          "(it only removes walls, so the maze stays solvable)")
    _bool_field(p, "weighted", "params", errors)
    wr = p.get("weight_range")
    if wr is not None:
        if not isinstance(wr, (list, tuple)) or len(wr) != 2 or not all(_int(x) for x in wr):
            errors.append(f"params.weight_range must be [lo, hi] integers (got {wr!r})")
        else:
            lo_w, hi_w = wr
            if lo_w < 0 or hi_w < 0:
                errors.append(f"params.weight_range {list(wr)} has a negative weight — "
                              "Dijkstra requires non-negative edge weights")
            elif lo_w < 1:
                errors.append(f"params.weight_range lower bound is {lo_w} — must be >= 1 so "
                              "the Manhattan heuristic stays admissible for A*")
            elif hi_w < lo_w:
                errors.append(f"params.weight_range {list(wr)} is inverted (lo > hi)")
            elif hi_w > 99:
                errors.append(f"params.weight_range upper bound is {hi_w} — 99 max")


def _validate_search(p: dict, errors: list[str]) -> None:
    _int_field(p, "n", 8, 256, "params", errors)
    _int_field(p, "spread", 1, 9, "params", errors)
    _bool_field(p, "present", "params", errors)
    if p.get("target") is not None and not _int(p["target"]):
        errors.append(f"params.target must be an integer or null (got {p['target']!r})")
    tr = p.get("target_rank")
    if tr is not None:
        if not _num(tr):
            errors.append(f"params.target_rank must be a number 0..1 (got {tr!r})")
        elif not 0.0 <= tr <= 1.0:
            errors.append(f"params.target_rank is {tr} — must be 0.0..1.0")
        elif p.get("target") is not None:
            errors.append("params has both target and target_rank — pick one")
        elif p.get("present") is False:
            errors.append("params.target_rank selects a value that IS in the array, "
                          "so it cannot be combined with present: false")


def _validate_nqueens(p: dict, errors: list[str]) -> None:
    _int_field(p, "n", 4, 10, "params", errors)


def _validate_traverse(p: dict, errors: list[str]) -> None:
    _int_field(p, "nodes", 5, 14, "params", errors)
    _int_field(p, "extra_edges", 0, 12, "params", errors)


_PARAM_VALIDATORS = {
    "sort": _validate_sort,
    "pathfind": _validate_pathfind,
    "search": _validate_search,
    "nqueens": _validate_nqueens,
    "traverse": _validate_traverse,
}


def validate_scene(scene: dict) -> list[str]:
    if not isinstance(scene, dict):
        return ["scene must be a JSON object"]
    errors: list[str] = []

    title = scene.get("title")
    if not isinstance(title, str) or not title.strip():
        errors.append("scene.title must be a non-empty string")
    elif len(title) > MAX_TITLE:
        errors.append(f"scene.title is {len(title)} chars — {MAX_TITLE} max fits the card")

    kind = scene.get("scene")
    if kind not in SCENES:
        errors.append(f"scene.scene {kind!r} not one of {list(SCENES)}")

    if not isinstance(scene.get("takeaway"), str) or not scene.get("takeaway", "").strip():
        errors.append("scene.takeaway must be a non-empty string (the outro card line)")
    for f in ("cta", "kicker"):
        if f in scene and scene[f] is not None and not isinstance(scene[f], str):
            errors.append(f"scene.{f} must be a string")

    has_algo = "algo" in scene and scene["algo"] is not None
    has_algos = "algos" in scene and scene["algos"] is not None
    if has_algo and has_algos:
        errors.append("scene has both 'algo' and 'algos' — pick one "
                      "('algos' is the side-by-side compare mode)")
    known = algos_for(kind) if kind in SCENES else ()
    if has_algo:
        a = scene["algo"]
        if not isinstance(a, str):
            errors.append(f"scene.algo must be a string (got {a!r})")
        elif known and a not in known:
            errors.append(f"scene.algo {a!r} is not a {kind} algorithm — have: {', '.join(known)}")
    if has_algos:
        lst = scene["algos"]
        if kind in SINGLE_ALGO:
            errors.append(f"scene.algos: the {kind} scene has only one algorithm "
                          f"({', '.join(known)}) — compare mode needs two")
        elif not isinstance(lst, list) or len(lst) != MAX_TRACKS:
            errors.append(f"scene.algos must be a list of exactly {MAX_TRACKS} algorithm names "
                          "(the compare mode races two on the same input)")
        else:
            for i, a in enumerate(lst):
                if not isinstance(a, str):
                    errors.append(f"scene.algos[{i}] must be a string (got {a!r})")
                elif known and a not in known:
                    errors.append(f"scene.algos[{i}] {a!r} is not a {kind} algorithm — "
                                  f"have: {', '.join(known)}")
            if len(set(lst)) == 1:
                errors.append("scene.algos lists the same algorithm twice — "
                              "compare mode needs two different ones")

    params = scene.get("params")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        errors.append("scene.params must be an object")
    elif kind in _PARAM_VALIDATORS:
        _PARAM_VALIDATORS[kind](params, errors)
    return errors


def resolve_algos(scene: dict) -> list[str]:
    """The tracks this scene runs, defaulted per scene kind."""
    from .algos import DEFAULT_ALGO
    if scene.get("algos"):
        return list(scene["algos"])
    if scene.get("algo"):
        return [scene["algo"]]
    return [DEFAULT_ALGO[scene["scene"]]]


def resolve_params(scene: dict) -> dict:
    """Scene params -> the internal shape build_run wants (a single `size` knob
    plus scene extras)."""
    kind = scene["scene"]
    p = dict(scene.get("params") or {})
    size_field = SIZE_FIELD[kind]
    out = dict(p)
    if p.get(size_field) is not None:
        out["size"] = int(p[size_field])
    if kind == "pathfind":
        rows = int(p.get("rows") or SIZE_LIMITS["pathfind"][0])
        cols = p.get("cols")
        out["_col_ratio"] = (int(cols) / rows) if cols else 0.68
        if p.get("weight_range"):
            out["weight_range"] = tuple(p["weight_range"])
    return out


def load_scene(path: str | Path) -> dict:
    path = Path(path)
    scene = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_scene(scene)
    if errors:
        raise ValueError(f"invalid scene {path.name}:\n  " + "\n  ".join(errors))
    return scene
