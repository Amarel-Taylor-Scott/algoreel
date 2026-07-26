"""Correctness of the algorithms AND of their tapes.

The tape is the animation, so a tape that does not reproduce the algorithm's own
answer is a lie on screen even if the algorithm is right. Every check here
replays the events independently of the shared reducer.
"""

from __future__ import annotations

import pytest

from algoreel.algos import ALGO_INFO, build_run, final_state
from algoreel.algos import events as E
from algoreel.algos import graph, nqueens, pathfinding, searching, sorting
from algoreel.prng import Rng

SORTS = list(ALGO_INFO["sort"])
ORDERS = list(sorting.ORDERS)


@pytest.mark.parametrize("algo", SORTS)
@pytest.mark.parametrize("order", ORDERS)
def test_sort_tape_reproduces_a_sorted_array(algo, order):
    for seed in (1, 7, 99):
        values = sorting.make_values(24, order, Rng(seed))
        run = sorting.run(algo, values)
        assert run["final"] == sorted(values)
        # Independent replay: only SWAP/SET may move data.
        assert sorting.replay(values, run["events"]) == sorted(values)


@pytest.mark.parametrize("algo", SORTS)
def test_sort_counters_match_the_tape(algo):
    values = sorting.make_values(20, "shuffled", Rng(5))
    run = sorting.run(algo, values)
    ev = run["events"]
    assert run["result"]["comparisons"] == sum(1 for e in ev if e[0] == E.CMP)
    assert run["result"]["swaps"] == sum(1 for e in ev if e[0] == E.SWAP)
    assert run["result"]["writes"] == sum(1 for e in ev if e[0] == E.SET)


def test_sorted_input_is_the_best_case_for_the_adaptive_sorts():
    n = 32
    presorted = sorting.make_values(n, "sorted", Rng(3))
    shuffled = sorting.make_values(n, "shuffled", Rng(3))
    for algo in ("bubble", "insertion"):
        a = sorting.run(algo, presorted)["result"]["comparisons"]
        b = sorting.run(algo, shuffled)["result"]["comparisons"]
        assert a < b, f"{algo} should do less work on sorted input"
    # Selection sort is famously NOT adaptive — same compares either way.
    a = sorting.run("selection", presorted)["result"]["comparisons"]
    b = sorting.run("selection", shuffled)["result"]["comparisons"]
    assert a == b


@pytest.mark.parametrize("algo", list(ALGO_INFO["pathfind"]))
def test_pathfind_returns_a_walkable_connected_path(algo):
    for seed in (2, 21, 210):
        grid = pathfinding.build_grid(15, 11, Rng(seed), braid=0.3)
        assert pathfinding.is_solvable(grid)
        run = pathfinding.run(algo, grid)
        path = run["path"]
        assert path and path[0] == grid["start"] and path[-1] == grid["goal"]
        cols, walls = grid["cols"], grid["walls"]
        for cell in path:
            assert walls[cell] == 0, "path walks through a wall"
        for a, b in zip(path, path[1:]):
            assert pathfinding.manhattan(a, b, cols) == 1, "path teleports"
        assert run["result"]["path_len"] == len(path)


def test_bfs_path_is_shortest_and_astar_matches_dijkstra():
    for seed in (4, 44, 444):
        grid = pathfinding.build_grid(17, 13, Rng(seed), braid=0.35)
        dist = pathfinding.bfs_distances(grid)
        bfs = pathfinding.run("bfs", grid)
        assert bfs["result"]["path_len"] - 1 == dist[grid["goal"]]
        # Same optimum, and A* never expands more than Dijkstra with an
        # admissible+consistent heuristic on this grid.
        a = pathfinding.run("astar", grid)["result"]
        d = pathfinding.run("dijkstra", grid)["result"]
        assert a["path_cost"] == d["path_cost"]
        assert a["visited"] <= d["visited"]


def test_weighted_dijkstra_beats_or_matches_bfs_on_cost():
    for seed in (6, 66):
        grid = pathfinding.build_grid(17, 13, Rng(seed), braid=0.35,
                                      weighted=True, weight_range=(1, 9))
        d = pathfinding.run("dijkstra", grid)["result"]
        b = pathfinding.run("bfs", grid)["result"]
        assert d["path_cost"] <= b["path_cost"]


@pytest.mark.parametrize("algo", list(ALGO_INFO["search"]))
@pytest.mark.parametrize("present", [True, False])
def test_search_finds_exactly_what_is_there(algo, present):
    for seed in (8, 88):
        r = Rng(seed)
        values = searching.make_values(40, r, spread=3)
        target = searching.pick_target(values, r.sub("t"), present)
        run = searching.run(algo, values, target)
        idx = run["index"]
        if present:
            assert idx >= 0 and values[idx] == target
        else:
            assert idx == -1
            assert run["events"][-1][0] == E.MISS


def test_binary_search_probe_count_is_logarithmic():
    import math
    n = 256
    r = Rng(9)
    values = searching.make_values(n, r, spread=2)
    worst = max(searching.run("binary", values, v)["result"]["probes"] for v in values)
    # Halving a window of n takes at most floor(log2(n)) + 1 probes.
    assert worst <= math.floor(math.log2(n)) + 1
    assert max(searching.run("linear", values, v)["result"]["probes"] for v in values) == n


@pytest.mark.parametrize("n", [4, 5, 6, 7, 8])
def test_nqueens_solution_is_valid(n):
    run = nqueens.run(n)
    assert run["result"]["solved"]
    assert nqueens.is_valid(run["solution"])
    assert len(run["solution"]) == n
    assert len(set(run["solution"])) == n


def test_nqueens_counts_are_the_known_ones():
    assert [nqueens.count_solutions(n) for n in range(4, 9)] == [2, 10, 4, 40, 92]


@pytest.mark.parametrize("algo", list(ALGO_INFO["traverse"]))
def test_traversal_reaches_every_node_once(algo):
    for seed in (10, 100):
        g = graph.build_graph(11, Rng(seed), extra_edges=4)
        run = graph.run(algo, g)
        order = run["order"]
        assert sorted(order) == list(range(11))
        assert order[0] == g["start"]


def test_bfs_visits_in_nondecreasing_hop_distance():
    g = graph.build_graph(12, Rng(12), extra_edges=4)
    order = graph.run("bfs", g)["order"]
    dist = {g["start"]: 0}
    frontier = [g["start"]]
    while frontier:
        nxt = []
        for u in frontier:
            for v in g["adj"][u]:
                if v not in dist:
                    dist[v] = dist[u] + 1
                    nxt.append(v)
        frontier = nxt
    seen = [dist[n] for n in order]
    assert seen == sorted(seen), "BFS visited a far node before a near one"


def test_build_run_shrinks_until_the_tape_fits():
    run = build_run("sort", ["bubble"], {"size": 64}, Rng(3), max_events=400)
    assert run["n_events"] <= 400
    assert run["capped"] and run["size"] < run["size_requested"]


def test_build_run_shares_one_input_across_tracks():
    run = build_run("sort", ["quick", "bubble"], {"size": 20}, Rng(3))
    starts = []
    for tr in run["tracks"]:
        st = final_state("sort", run["setup"], [])
        starts.append(st["a"])
    assert starts[0] == starts[1], "compare mode must race on identical input"
    for tr in run["tracks"]:
        final = final_state("sort", run["setup"], tr["events"])
        assert final["a"] == sorted(run["setup"]["values"])
