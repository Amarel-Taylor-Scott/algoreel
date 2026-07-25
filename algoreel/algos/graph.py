"""Small seeded node-link graph + BFS / DFS traversal with a visible container.

The whole point of this scene is the sidebar: BFS pops the FRONT of a queue,
DFS pops the TOP of a stack, and the same graph explores in a completely
different order. The container contents are reconstructed from PUSH/POP events
by the shared reducer (`setup["container"]` decides which end POP takes), so
the sidebar is never a separate piece of state that a seek could desync.
"""

from __future__ import annotations

import math

from ..prng import Rng
from .events import EDGE, POP, PUSH, VISIT

ALGOS = ("bfs", "dfs")
CONTAINER = {"bfs": "queue", "dfs": "stack"}


def build_graph(n: int, rng: Rng, extra_edges: int = 4) -> dict:
    """A connected graph: a random spanning tree first (so traversal always
    reaches everything), then a few extra chords for interesting structure.
    Node positions are a jittered ring — the layout is part of the spec so the
    engine never has to compute one."""
    nodes = []
    for i in range(n):
        ang = -math.pi / 2 + 2 * math.pi * i / n
        rad = 0.36 + 0.06 * (rng.random() - 0.5) * 2
        nodes.append({"x": round(0.5 + rad * math.cos(ang), 4),
                      "y": round(0.5 + rad * math.sin(ang) * 1.05, 4)})

    edges: list[list[int]] = []
    seen = set()

    def add(u: int, v: int) -> bool:
        key = (min(u, v), max(u, v))
        if u == v or key in seen:
            return False
        seen.add(key)
        edges.append([key[0], key[1]])
        return True

    order = rng.shuffled(range(n))
    for k in range(1, n):
        parent = order[rng.rand_int(0, k - 1)]
        add(parent, order[k])
    tries = 0
    added = 0
    while added < extra_edges and tries < extra_edges * 20:
        tries += 1
        u, v = rng.rand_int(0, n - 1), rng.rand_int(0, n - 1)
        if add(u, v):
            added += 1

    adj: list[list[int]] = [[] for _ in range(n)]
    for u, v in edges:
        adj[u].append(v)
        adj[v].append(u)
    for lst in adj:
        lst.sort()
    return {"nodes": nodes, "edges": edges, "adj": adj, "start": 0}


def bfs(graph: dict) -> dict:
    adj, start = graph["adj"], graph["start"]
    ev: list[list[int]] = [[PUSH, start]]
    seen = {start}
    queue = [start]
    head = 0
    order: list[int] = []
    while head < len(queue):
        cur = queue[head]
        head += 1
        ev.append([POP, cur])
        ev.append([VISIT, cur])
        order.append(cur)
        for n in adj[cur]:
            if n not in seen:
                seen.add(n)
                queue.append(n)
                ev.append([EDGE, cur, n])
                ev.append([PUSH, n])
    return {"events": ev, "order": order,
            "result": {"visited": len(order), "pushes": len(seen),
                       "events": len(ev)}}


def dfs(graph: dict) -> dict:
    adj, start = graph["adj"], graph["start"]
    ev: list[list[int]] = [[PUSH, start]]
    stack = [start]
    parent = {start: -1}
    visited: set[int] = set()
    order: list[int] = []
    pushes = 1
    while stack:
        cur = stack.pop()
        ev.append([POP, cur])
        if cur in visited:
            continue
        visited.add(cur)
        order.append(cur)
        if parent.get(cur, -1) >= 0:
            ev.append([EDGE, parent[cur], cur])
        ev.append([VISIT, cur])
        for n in reversed(adj[cur]):
            if n not in visited:
                parent[n] = cur
                stack.append(n)
                pushes += 1
                ev.append([PUSH, n])
    return {"events": ev, "order": order,
            "result": {"visited": len(order), "pushes": pushes,
                       "events": len(ev)}}


RUNNERS = {"bfs": bfs, "dfs": dfs}


def run(algo: str, graph: dict) -> dict:
    if algo not in RUNNERS:
        raise ValueError(f"unknown traversal algorithm {algo!r}")
    return RUNNERS[algo](graph)
