"""Scene fixtures shared by the test modules.

Deliberately small (fast tapes) but covering every scene kind, both single and
compare tracks, and the weighted-grid branch.
"""

from __future__ import annotations

GOOD_SORT = {
    "title": "Quicksort vs Bubble sort",
    "scene": "sort",
    "algos": ["quick", "bubble"],
    "params": {"n": 16, "order": "shuffled"},
    "takeaway": "Same numbers, very different amount of work.",
    "cta": "follow for more",
}

GOOD_SORT_SINGLE = {
    "title": "Merge sort writes, never swaps",
    "scene": "sort",
    "algo": "merge",
    "params": {"n": 16},
    "takeaway": "Merge sort writes the merged run back into the array.",
}

GOOD_PATHFIND = {
    "title": "A* vs Dijkstra",
    "scene": "pathfind",
    "algos": ["astar", "dijkstra"],
    "params": {"rows": 11, "cols": 9, "braid": 0.3},
    "takeaway": "Same route, fewer expansions.",
}

GOOD_PATHFIND_WEIGHTED = {
    "title": "Cheapest, not shortest",
    "scene": "pathfind",
    "algo": "dijkstra",
    "params": {"rows": 11, "cols": 9, "weighted": True, "weight_range": [1, 9]},
    "takeaway": "Terrain cost changes the answer.",
}

GOOD_SEARCH = {
    "title": "Binary vs linear",
    "scene": "search",
    "algos": ["binary", "linear"],
    "params": {"n": 32, "present": True, "target_rank": 0.8},
    "takeaway": "Sorting buys you halving.",
}

GOOD_NQUEENS = {
    "title": "8 queens",
    "scene": "nqueens",
    "algo": "backtrack",
    "params": {"n": 6},
    "takeaway": "Place, fail fast, unwind.",
}

GOOD_TRAVERSE = {
    "title": "Queue or stack",
    "scene": "traverse",
    "algos": ["bfs", "dfs"],
    "params": {"nodes": 8, "extra_edges": 3},
    "takeaway": "One line apart.",
}

# One per scene kind — what the cross-cutting tests iterate.
EVERY_SCENE = [GOOD_SORT, GOOD_PATHFIND, GOOD_SEARCH, GOOD_NQUEENS, GOOD_TRAVERSE]

ALL_SCENES = EVERY_SCENE + [GOOD_SORT_SINGLE, GOOD_PATHFIND_WEIGHTED]
