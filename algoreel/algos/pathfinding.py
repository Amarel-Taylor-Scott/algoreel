"""Grid pathfinding: seeded solvable mazes + BFS / DFS / Dijkstra / A*.

Maze generation is a randomized-DFS ("recursive backtracker") carve on an
odd-sized grid, which produces a *perfect* maze — every room reachable from
every other. Braiding then only ever REMOVES walls, so solvability is preserved
by construction (and tested across many seeds).

Weights (Dijkstra / weighted A*) are integers >= 1 on open cells and are the
cost of *entering* that cell. With every step costing at least 1, the Manhattan
heuristic is admissible and consistent, so A* returns an optimal path — pinned
by a test that compares A*'s path cost against Dijkstra's on the same grid.
"""

from __future__ import annotations

import heapq

from ..prng import Rng
from .events import FOUND, FRONTIER, PATH, RELAX, VISIT

ALGOS = ("bfs", "dfs", "dijkstra", "astar")

# up, right, down, left — fixed order keeps every run deterministic
DIRS = ((-1, 0), (0, 1), (1, 0), (0, -1))


def odd(v: int) -> int:
    return v if v % 2 == 1 else v + 1


# --------------------------------------------------------------- maze

def carve_maze(rows: int, cols: int, rng: Rng, braid: float = 0.0) -> list[int]:
    """1 = wall, 0 = open. rows/cols must be odd and >= 5."""
    rows, cols = odd(rows), odd(cols)
    walls = [1] * (rows * cols)

    def idx(r, c):
        return r * cols + c

    stack = [(1, 1)]
    walls[idx(1, 1)] = 0
    while stack:
        r, c = stack[-1]
        nbrs = []
        for dr, dc in DIRS:
            nr, nc = r + dr * 2, c + dc * 2
            if 1 <= nr < rows - 1 and 1 <= nc < cols - 1 and walls[idx(nr, nc)] == 1:
                nbrs.append((nr, nc, r + dr, c + dc))
        if not nbrs:
            stack.pop()
            continue
        nr, nc, wr, wc = nbrs[rng.rand_int(0, len(nbrs) - 1)]
        walls[idx(wr, wc)] = 0
        walls[idx(nr, nc)] = 0
        stack.append((nr, nc))

    # Braid: knock out interior walls that join two corridors. Only removes
    # walls, so the maze stays connected — it just gains alternate routes.
    if braid > 0:
        for r in range(1, rows - 1):
            for c in range(1, cols - 1):
                if walls[idx(r, c)] != 1:
                    continue
                openn = sum(1 for dr, dc in DIRS if walls[idx(r + dr, c + dc)] == 0)
                if openn >= 2 and rng.random() < braid:
                    walls[idx(r, c)] = 0
    return walls


def make_weights(walls: list[int], rows: int, cols: int, rng: Rng,
                 lo: int, hi: int) -> list[int]:
    """Terrain cost of entering each open cell (walls get 0, never entered)."""
    out = []
    for i in range(rows * cols):
        out.append(0 if walls[i] else rng.rand_int(lo, hi))
    return out


def build_grid(rows: int, cols: int, seed_rng: Rng, braid: float = 0.22,
               weighted: bool = False, weight_range=(1, 9)) -> dict:
    rows, cols = odd(max(5, rows)), odd(max(5, cols))
    walls = carve_maze(rows, cols, seed_rng.sub("maze"), braid)
    start = 1 * cols + 1
    goal = (rows - 2) * cols + (cols - 2)
    walls[start] = 0
    walls[goal] = 0
    weights = (make_weights(walls, rows, cols, seed_rng.sub("weights"),
                            weight_range[0], weight_range[1])
               if weighted else None)
    return {"rows": rows, "cols": cols, "walls": walls, "weights": weights,
            "start": start, "goal": goal, "weighted": bool(weighted)}


def neighbors(cell: int, rows: int, cols: int, walls: list[int]):
    r, c = divmod(cell, cols)
    for dr, dc in DIRS:
        nr, nc = r + dr, c + dc
        if 0 <= nr < rows and 0 <= nc < cols:
            n = nr * cols + nc
            if not walls[n]:
                yield n


def manhattan(a: int, b: int, cols: int) -> int:
    ar, ac = divmod(a, cols)
    br, bc = divmod(b, cols)
    return abs(ar - br) + abs(ac - bc)


# --------------------------------------------------------------- reference

def bfs_distances(grid: dict) -> dict[int, int]:
    """Plain BFS distances from start — the independent reference the tests
    check the recorded BFS run against."""
    rows, cols, walls = grid["rows"], grid["cols"], grid["walls"]
    dist = {grid["start"]: 0}
    queue = [grid["start"]]
    head = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        for n in neighbors(cur, rows, cols, walls):
            if n not in dist:
                dist[n] = dist[cur] + 1
                queue.append(n)
    return dist


def is_solvable(grid: dict) -> bool:
    return grid["goal"] in bfs_distances(grid)


# --------------------------------------------------------------- searches

def _retrace(prev: dict, start: int, goal: int) -> list[int]:
    path = [goal]
    while path[-1] != start:
        path.append(prev[path[-1]])
    path.reverse()
    return path


def _emit_path(ev: list, path: list[int], grid: dict) -> tuple[int, int]:
    cost = 0
    weights = grid["weights"]
    for i, cell in enumerate(path):
        ev.append([PATH, cell])
        if i:
            cost += weights[cell] if weights else 1
    return len(path), cost


def _finish(ev: list, prev: dict, grid: dict, visited: int, relaxed: int,
            reached: bool) -> dict:
    if not reached:
        return {"events": ev, "path": [], "result": {
            "visited": visited, "relaxed": relaxed, "path_len": 0,
            "path_cost": 0, "reached": False, "events": len(ev)}}
    ev.append([FOUND, grid["goal"]])
    path = _retrace(prev, grid["start"], grid["goal"])
    plen, cost = _emit_path(ev, path, grid)
    return {"events": ev, "path": path, "result": {
        "visited": visited, "relaxed": relaxed, "path_len": plen,
        "path_cost": cost, "reached": True, "events": len(ev)}}


def bfs(grid: dict) -> dict:
    rows, cols, walls = grid["rows"], grid["cols"], grid["walls"]
    start, goal = grid["start"], grid["goal"]
    ev: list[list[int]] = [[FRONTIER, start]]
    prev: dict[int, int] = {}
    seen = {start}
    queue = [start]
    head = 0
    visited = 0
    while head < len(queue):
        cur = queue[head]
        head += 1
        ev.append([VISIT, cur])
        visited += 1
        if cur == goal:
            return _finish(ev, prev, grid, visited, 0, True)
        for n in neighbors(cur, rows, cols, walls):
            if n not in seen:
                seen.add(n)
                prev[n] = cur
                queue.append(n)
                ev.append([FRONTIER, n])
    return _finish(ev, prev, grid, visited, 0, False)


def dfs(grid: dict) -> dict:
    rows, cols, walls = grid["rows"], grid["cols"], grid["walls"]
    start, goal = grid["start"], grid["goal"]
    ev: list[list[int]] = [[FRONTIER, start]]
    prev: dict[int, int] = {}
    seen = {start}
    stack = [start]
    visited = 0
    while stack:
        cur = stack.pop()
        ev.append([VISIT, cur])
        visited += 1
        if cur == goal:
            return _finish(ev, prev, grid, visited, 0, True)
        for n in reversed(list(neighbors(cur, rows, cols, walls))):
            if n not in seen:
                seen.add(n)
                prev[n] = cur
                stack.append(n)
                ev.append([FRONTIER, n])
    return _finish(ev, prev, grid, visited, 0, False)


def _best_first(grid: dict, use_heuristic: bool) -> dict:
    """Dijkstra (h = 0) and A* (h = Manhattan) share one implementation — the
    only difference is the priority key, which is the honest way to show it."""
    rows, cols, walls = grid["rows"], grid["cols"], grid["walls"]
    weights = grid["weights"]
    start, goal = grid["start"], grid["goal"]
    ev: list[list[int]] = [[FRONTIER, start]]
    prev: dict[int, int] = {}
    g = {start: 0}
    closed: set[int] = set()
    relaxed = 0
    visited = 0
    h0 = manhattan(start, goal, cols) if use_heuristic else 0
    heap = [(h0, 0, start)]
    while heap:
        _f, gc, cur = heapq.heappop(heap)
        if cur in closed:
            continue
        closed.add(cur)
        ev.append([VISIT, cur])
        visited += 1
        if cur == goal:
            return _finish(ev, prev, grid, visited, relaxed, True)
        for n in neighbors(cur, rows, cols, walls):
            if n in closed:
                continue
            step = weights[n] if weights else 1
            ng = gc + step
            if n not in g or ng < g[n]:
                first = n not in g
                g[n] = ng
                prev[n] = cur
                relaxed += 1
                h = manhattan(n, goal, cols) if use_heuristic else 0
                heapq.heappush(heap, (ng + h, ng, n))
                ev.append([FRONTIER, n] if first else [RELAX, n, ng])
    return _finish(ev, prev, grid, visited, relaxed, False)


def dijkstra(grid: dict) -> dict:
    return _best_first(grid, use_heuristic=False)


def astar(grid: dict) -> dict:
    return _best_first(grid, use_heuristic=True)


RUNNERS = {"bfs": bfs, "dfs": dfs, "dijkstra": dijkstra, "astar": astar}


def run(algo: str, grid: dict) -> dict:
    if algo not in RUNNERS:
        raise ValueError(f"unknown pathfinding algorithm {algo!r}")
    return RUNNERS[algo](grid)
