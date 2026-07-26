"""Algorithm registry + the generate-time run builder.

`build_run` is where the key architectural decision lands: the algorithm is
executed **here, in Python**, and what ships to the browser is an event tape
plus keyframe snapshots (see `events.py`). Nothing about the algorithm runs in
JS — the engine only replays.

Every scene is capped at `events.MAX_EVENTS` per track. If the requested size
would blow the cap, the builder shrinks it (n, grid size, node count) until it
fits and records the adjustment in `run["capped"]`, which the CLI prints.
"""

from __future__ import annotations

from ..prng import Rng
from . import graph, nqueens, pathfinding, searching, sorting
from .events import (MAX_EVENTS, SNAP_EVERY, apply_event, build_snapshots,
                     decode_state, encode_state, final_state, initial_state,
                     state_at)

__all__ = [
    "ALGO_INFO", "SCENES", "algos_for", "build_run", "scene_of",
    "MAX_EVENTS", "SNAP_EVERY", "apply_event", "build_snapshots",
    "decode_state", "encode_state", "final_state", "initial_state",
    "state_at", "track_setup",
]

# --------------------------------------------------------------- registry

ALGO_INFO: dict[str, dict[str, dict]] = {
    "sort": {
        "bubble": {"label": "Bubble sort", "big_o": "O(n²)", "best": "O(n)",
                   "space": "O(1)", "stable": True,
                   "note": "swaps neighbours; stops early on a clean pass"},
        "insertion": {"label": "Insertion sort", "big_o": "O(n²)", "best": "O(n)",
                      "space": "O(1)", "stable": True,
                      "note": "slides each card into the sorted hand"},
        "selection": {"label": "Selection sort", "big_o": "O(n²)", "best": "O(n²)",
                      "space": "O(1)", "stable": False,
                      "note": "finds the minimum, swaps it home — always n²/2 compares"},
        "quick": {"label": "Quicksort", "big_o": "O(n log n)", "best": "O(n log n)",
                  "space": "O(log n)", "stable": False,
                  "note": "Lomuto partition, last element as pivot; O(n²) worst case"},
        "merge": {"label": "Merge sort", "big_o": "O(n log n)", "best": "O(n log n)",
                  "space": "O(n)", "stable": True,
                  "note": "top-down split, merge writes back into the array"},
        "heap": {"label": "Heapsort", "big_o": "O(n log n)", "best": "O(n log n)",
                 "space": "O(1)", "stable": False,
                 "note": "build a max-heap, then repeatedly extract the root"},
    },
    "pathfind": {
        "bfs": {"label": "Breadth-first search", "big_o": "O(V + E)",
                "optimal": "shortest path (unweighted)",
                "note": "expands in rings — every cell at distance k before k+1"},
        "dfs": {"label": "Depth-first search", "big_o": "O(V + E)",
                "optimal": "no", "note": "dives down one corridor to the end first"},
        "dijkstra": {"label": "Dijkstra", "big_o": "O(E log V)",
                     "optimal": "cheapest path (weights ≥ 0)",
                     "note": "always expands the cheapest-so-far cell"},
        "astar": {"label": "A*", "big_o": "O(E log V)",
                  "optimal": "cheapest path (admissible h)",
                  "note": "Dijkstra + Manhattan heuristic — aims at the goal"},
    },
    "search": {
        "binary": {"label": "Binary search", "big_o": "O(log n)", "best": "O(1)",
                   "space": "O(1)", "note": "halves the window at every probe"},
        "linear": {"label": "Linear scan", "big_o": "O(n)", "best": "O(1)",
                   "space": "O(1)", "note": "checks every slot from the left"},
    },
    "nqueens": {
        "backtrack": {"label": "Backtracking", "big_o": "O(n!)",
                      "space": "O(n)",
                      "note": "place row by row, unwind the moment a row has no safe square"},
    },
    "traverse": {
        "bfs": {"label": "BFS (queue)", "big_o": "O(V + E)",
                "note": "pops the FRONT — explores level by level"},
        "dfs": {"label": "DFS (stack)", "big_o": "O(V + E)",
                "note": "pops the TOP — dives as deep as it can"},
    },
}

SCENES = tuple(ALGO_INFO)

# Scenes that only have one algorithm, so `algos` (compare) makes no sense.
SINGLE_ALGO = {"nqueens"}

DEFAULT_ALGO = {"sort": "quick", "pathfind": "astar", "search": "binary",
                "nqueens": "backtrack", "traverse": "bfs"}


def algos_for(scene: str) -> tuple[str, ...]:
    return tuple(ALGO_INFO.get(scene, {}))


def scene_of(algo: str) -> str | None:
    for scene, table in ALGO_INFO.items():
        if algo in table:
            return scene
    return None


def track_setup(setup: dict, track: dict) -> dict:
    """Replay context for one track: shared setup + any per-track override
    (traverse's queue-vs-stack). Mirrored by the engine."""
    return {**setup, **(track.get("ctx") or {})}


# --------------------------------------------------------------- sizing

# (default, min, max, shrink step) for the size knob the cap shrinks.
SIZE_LIMITS = {
    "sort": (32, 8, 64, 2),
    "pathfind": (25, 9, 41, 2),
    "search": (64, 8, 256, 8),
    "nqueens": (8, 4, 10, 1),
    "traverse": (10, 5, 14, 1),
}


def _sort_setup(size, params, rng):
    order = params.get("order", "shuffled")
    values = sorting.make_values(size, order, rng.sub(f"values{size}"))
    return {"values": values, "n": size, "vmax": max(values), "order": order}


def _pathfind_setup(size, params, rng):
    ratio = params.get("_col_ratio") or 0.68
    cols = pathfinding.odd(max(9, min(31, int(round(size * ratio)))))
    grid = pathfinding.build_grid(
        size, cols, rng.sub(f"grid{size}"),
        braid=params.get("braid", 0.22),
        weighted=bool(params.get("weighted", False)),
        weight_range=tuple(params.get("weight_range", (1, 9))),
    )
    return grid


def _search_setup(size, params, rng):
    r = rng.sub(f"array{size}")
    values = searching.make_values(size, r, spread=int(params.get("spread", 3)))
    present = bool(params.get("present", True))
    target = params.get("target")
    rank = params.get("target_rank")
    if target is None and rank is not None and present:
        # Explicitly demonstrate a chosen position in the array. Which element
        # you look for is a choice; how many probes it takes is not.
        target = values[max(0, min(size - 1, int(round(float(rank) * (size - 1)))))]
    if target is None:
        target = searching.pick_target(values, r.sub("target"), present)
    else:
        target = int(target)
        present = target in values
    return {"values": values, "n": size, "target": target, "present": present}


def _nqueens_setup(size, params, rng):
    return {"n": size}


def _traverse_setup(size, params, rng):
    g = graph.build_graph(size, rng.sub(f"graph{size}"),
                          extra_edges=int(params.get("extra_edges", 4)))
    return {"nodes": g["nodes"], "edges": g["edges"], "start": g["start"],
            "n": size, "_adj": g["adj"]}


_SETUP = {"sort": _sort_setup, "pathfind": _pathfind_setup,
          "search": _search_setup, "nqueens": _nqueens_setup,
          "traverse": _traverse_setup}


def _run_track(scene: str, algo: str, setup: dict) -> dict:
    if scene == "sort":
        return sorting.run(algo, setup["values"])
    if scene == "pathfind":
        return pathfinding.run(algo, setup)
    if scene == "search":
        return searching.run(algo, setup["values"], setup["target"])
    if scene == "nqueens":
        return nqueens.run(setup["n"])
    if scene == "traverse":
        return graph.run(algo, {"nodes": setup["nodes"], "edges": setup["edges"],
                                "adj": setup["_adj"], "start": setup["start"]})
    raise ValueError(f"unknown scene {scene!r}")


def _public_setup(scene: str, setup: dict) -> dict:
    """The JSON-shippable part of the setup (drops helper structures, packs the
    maze into a digit string)."""
    if scene == "pathfind":
        return {"rows": setup["rows"], "cols": setup["cols"],
                "walls": "".join(str(w) for w in setup["walls"]),
                "weights": setup["weights"], "weighted": setup["weighted"],
                "start": setup["start"], "goal": setup["goal"],
                "wmax": max(setup["weights"]) if setup["weights"] else 1}
    return {k: v for k, v in setup.items() if not k.startswith("_")}


# --------------------------------------------------------------- build

def build_run(scene: str, algo_list: list[str], params: dict, rng: Rng,
              max_events: int = MAX_EVENTS, snap_every: int = SNAP_EVERY) -> dict:
    """Run every requested algorithm on ONE shared input and package the tapes.

    Shrinks the scene's size knob until the busiest track fits `max_events`.
    """
    default, lo, hi, step = SIZE_LIMITS[scene]
    size = int(params.get("size") or default)
    size = max(lo, min(hi, size))
    requested = size

    setup = runs = None
    while True:
        setup = _SETUP[scene](size, params, rng)
        runs = [_run_track(scene, a, setup) for a in algo_list]
        worst = max(len(r["events"]) for r in runs)
        if worst <= max_events or size <= lo:
            break
        size = max(lo, size - step)

    pub = _public_setup(scene, setup)
    tracks = []
    for algo, r in zip(algo_list, runs):
        info = ALGO_INFO[scene][algo]
        ctx = {"container": graph.CONTAINER[algo]} if scene == "traverse" else {}
        tsetup = {**pub, **ctx}
        tracks.append({
            "algo": algo,
            "label": info["label"],
            "big_o": info["big_o"],
            "ctx": ctx,
            "events": r["events"],
            "snapshots": build_snapshots(scene, tsetup, r["events"], snap_every),
            "result": r["result"],
        })

    n_events = max(len(t["events"]) for t in tracks)
    return {
        "kind": scene,
        "setup": pub,
        "tracks": tracks,
        "n_events": n_events,
        "snap_every": snap_every,
        "max_events": max_events,
        "size": size,
        "size_requested": requested,
        "capped": size != requested,
    }
