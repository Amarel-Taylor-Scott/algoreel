"""The event tape: how a Python algorithm run becomes animatable motion.

An algorithm is a *step sequence*, not a closed-form curve, so it cannot be
evaluated at an arbitrary t the way a physics table can. algoreel resolves that
the same way a physics table does — precompute in Python, ship a table:

1. The algorithm runs **in Python at generate time** and appends an ordered
   list of EVENTS: ``[opcode, arg0, arg1?]``. Nothing else about the run is
   shipped; the events ARE the animation.
2. Every event is a pure state transition. ``apply_event`` is the single
   reducer, mirrored 1:1 by ``applyEvent`` in ``engine.js``.
3. The engine maps frame time to an event index ``i = floor(t * rate)`` and
   reconstructs the display state from events ``[0, i)``, then eases the
   *current* event ``events[i]`` by its phase ``frac(t * rate)``. Motion is
   therefore a pure function of t: seeks are exact, ``?fixedstep=1`` is
   deterministic and the JS holds no incremental state a seek could desync.
4. Reconstructing from scratch is O(events) per frame. For long runs the spec
   also ships **keyframe snapshots** every ``SNAP_EVERY`` events, so the engine
   starts from the nearest snapshot and replays a bounded number of events
   (<= SNAP_EVERY). ``state_at`` implements exactly that; the snapshot path is
   pinned by tests to agree with a full replay for every index.

Opcodes are small integers so the embedded JSON stays lean (``[0,4,7]``).
``OP_NAMES`` ships in the spec purely so a human reading the JSON can decode it.
"""

from __future__ import annotations

# Keyframe every this many events. Bounded replay cost per frame.
SNAP_EVERY = 200

# Hard cap on events per track. Scene builders shrink n until they fit and
# report the adjustment (spec["run"]["capped"]).
MAX_EVENTS = 3000

# --------------------------------------------------------------- opcodes
CMP = 0        # sort: compare a[i] vs a[j]      · search: probe outcome (i, dir)
SWAP = 1       # sort: swap a[i], a[j]
SET = 2        # sort: a[i] = v
DONE = 3       # sort: index i is in its final place
PIVOT = 4      # sort: index i is the pivot
RANGE = 5      # sort/search: active window [lo, hi]
PROBE = 6      # search: probe index i
FRONTIER = 7   # pathfind: cell enters the open set
VISIT = 8      # pathfind/traverse: cell/node expanded
RELAX = 9      # pathfind: dist to cell improved to d
PATH = 10      # pathfind: cell belongs to the final path
FOUND = 11     # goal/target reached at cell/index
PLACE = 12     # nqueens: queen placed at (r, c)
REMOVE = 13    # nqueens: queen removed from (r, c) — a backtrack
CONFLICT = 14  # nqueens: (r, c) rejected, attacked
PUSH = 15      # traverse: node pushed onto the queue/stack
POP = 16       # traverse: node popped
EDGE = 17      # traverse: tree edge u -> v taken
MISS = 18      # search: target is absent

OP_NAMES = {
    CMP: "cmp", SWAP: "swap", SET: "set", DONE: "done", PIVOT: "pivot",
    RANGE: "range", PROBE: "probe", FRONTIER: "frontier", VISIT: "visit",
    RELAX: "relax", PATH: "path", FOUND: "found", PLACE: "place",
    REMOVE: "remove", CONFLICT: "conflict", PUSH: "push", POP: "pop",
    EDGE: "edge", MISS: "miss",
}

KINDS = ("sort", "pathfind", "search", "nqueens", "traverse")


def _arg(ev, i, default=0):
    return ev[i] if len(ev) > i else default


# --------------------------------------------------------------- initial state

def initial_state(kind: str, setup: dict) -> dict:
    """The display state before event 0. Mirrored by engine.js initialState()."""
    if kind == "sort":
        n = len(setup["values"])
        return {"a": list(setup["values"]), "done": [0] * n,
                "cmps": 0, "swaps": 0, "writes": 0,
                "lo": 0, "hi": n - 1, "pivot": -1}
    if kind == "pathfind":
        cells = setup["rows"] * setup["cols"]
        return {"st": [0] * cells, "visited": 0, "frontier": 0, "relax": 0,
                "pathlen": 0, "cur": setup["start"], "found": -1}
    if kind == "search":
        n = len(setup["values"])
        return {"lo": 0, "hi": n - 1, "probes": 0, "probe": -1,
                "dir": 0, "found": -1, "miss": 0}
    if kind == "nqueens":
        n = setup["n"]
        return {"q": [-1] * n, "placed": 0, "conflicts": 0, "backtracks": 0,
                "solved": 0, "cur": -1}
    if kind == "traverse":
        n = len(setup["nodes"])
        return {"st": [0] * n, "cont": [], "visited": 0, "edges": [], "cur": -1}
    raise ValueError(f"unknown run kind {kind!r}")


# --------------------------------------------------------------- reducer

def apply_event(kind: str, st: dict, ev, setup: dict) -> None:
    """Apply one event in place. THE reducer — engine.js applyEvent mirrors it
    opcode for opcode. Keep the two in lockstep."""
    op = ev[0]
    a = _arg(ev, 1)
    b = _arg(ev, 2)

    if kind == "sort":
        if op == CMP:
            st["cmps"] += 1
        elif op == SWAP:
            arr = st["a"]
            arr[a], arr[b] = arr[b], arr[a]
            st["swaps"] += 1
        elif op == SET:
            st["a"][a] = b
            st["writes"] += 1
        elif op == DONE:
            st["done"][a] = 1
        elif op == PIVOT:
            st["pivot"] = a
        elif op == RANGE:
            st["lo"], st["hi"] = a, b
        return

    if kind == "pathfind":
        stt = st["st"]
        if op == FRONTIER:
            if stt[a] == 0:
                stt[a] = 1
                st["frontier"] += 1
        elif op == VISIT:
            if stt[a] == 1:
                st["frontier"] -= 1
            stt[a] = 2
            st["visited"] += 1
            st["cur"] = a
        elif op == RELAX:
            st["relax"] += 1
        elif op == PATH:
            stt[a] = 3
            st["pathlen"] += 1
        elif op == FOUND:
            st["found"] = a
        return

    if kind == "search":
        if op == RANGE:
            st["lo"], st["hi"] = a, b
        elif op == PROBE:
            st["probe"] = a
            st["probes"] += 1
        elif op == CMP:
            st["probe"] = a
            st["dir"] = b
        elif op == FOUND:
            st["found"] = a
        elif op == MISS:
            st["miss"] = 1
        return

    if kind == "nqueens":
        n = setup["n"]
        if op == PLACE:
            st["q"][a] = b
            st["placed"] += 1
            st["cur"] = a * n + b
        elif op == REMOVE:
            st["q"][a] = -1
            st["backtracks"] += 1
            st["cur"] = a * n + b
        elif op == CONFLICT:
            st["conflicts"] += 1
            st["cur"] = a * n + b
        elif op == FOUND:
            st["solved"] = 1
        return

    if kind == "traverse":
        if op == PUSH:
            st["cont"].append(a)
            if st["st"][a] == 0:
                st["st"][a] = 1
        elif op == POP:
            cont = st["cont"]
            if cont:
                if setup.get("container") == "stack":
                    cont.pop()
                else:
                    cont.pop(0)
            st["cur"] = a
        elif op == VISIT:
            st["st"][a] = 2
            st["visited"] += 1
            st["cur"] = a
        elif op == EDGE:
            st["edges"].append([a, b])
        return

    raise ValueError(f"unknown run kind {kind!r}")


# --------------------------------------------------------------- snapshots

def encode_state(kind: str, st: dict) -> dict:
    """Compact, JSON-friendly snapshot payload (mirrored by decodeState in JS)."""
    if kind == "sort":
        return {"a": list(st["a"]), "d": "".join(str(x) for x in st["done"]),
                "c": [st["cmps"], st["swaps"], st["writes"]],
                "r": [st["lo"], st["hi"]], "p": st["pivot"]}
    if kind == "pathfind":
        return {"s": "".join(str(x) for x in st["st"]),
                "c": [st["visited"], st["frontier"], st["relax"], st["pathlen"]],
                "u": st["cur"], "f": st["found"]}
    if kind == "search":
        return {"r": [st["lo"], st["hi"]], "c": [st["probes"], st["probe"], st["dir"]],
                "f": st["found"], "m": st["miss"]}
    if kind == "nqueens":
        return {"q": list(st["q"]),
                "c": [st["placed"], st["conflicts"], st["backtracks"]],
                "s": st["solved"], "u": st["cur"]}
    if kind == "traverse":
        return {"s": "".join(str(x) for x in st["st"]), "q": list(st["cont"]),
                "v": st["visited"], "e": [list(e) for e in st["edges"]],
                "u": st["cur"]}
    raise ValueError(f"unknown run kind {kind!r}")


def decode_state(kind: str, enc: dict) -> dict:
    if kind == "sort":
        return {"a": list(enc["a"]), "done": [int(c) for c in enc["d"]],
                "cmps": enc["c"][0], "swaps": enc["c"][1], "writes": enc["c"][2],
                "lo": enc["r"][0], "hi": enc["r"][1], "pivot": enc["p"]}
    if kind == "pathfind":
        return {"st": [int(c) for c in enc["s"]], "visited": enc["c"][0],
                "frontier": enc["c"][1], "relax": enc["c"][2], "pathlen": enc["c"][3],
                "cur": enc["u"], "found": enc["f"]}
    if kind == "search":
        return {"lo": enc["r"][0], "hi": enc["r"][1], "probes": enc["c"][0],
                "probe": enc["c"][1], "dir": enc["c"][2],
                "found": enc["f"], "miss": enc["m"]}
    if kind == "nqueens":
        return {"q": list(enc["q"]), "placed": enc["c"][0], "conflicts": enc["c"][1],
                "backtracks": enc["c"][2], "solved": enc["s"], "cur": enc["u"]}
    if kind == "traverse":
        return {"st": [int(c) for c in enc["s"]], "cont": list(enc["q"]),
                "visited": enc["v"], "edges": [list(e) for e in enc["e"]],
                "cur": enc["u"]}
    raise ValueError(f"unknown run kind {kind!r}")


def build_snapshots(kind: str, setup: dict, events: list,
                    every: int = SNAP_EVERY) -> list[dict]:
    """Keyframes at 0, every, 2*every, … — state AFTER events[:i]."""
    st = initial_state(kind, setup)
    snaps = [{"i": 0, "s": encode_state(kind, st)}]
    for i, ev in enumerate(events):
        apply_event(kind, st, ev, setup)
        if (i + 1) % every == 0:
            snaps.append({"i": i + 1, "s": encode_state(kind, st)})
    return snaps


def state_at(kind: str, setup: dict, events: list, idx: int,
             snapshots: list[dict] | None = None) -> dict:
    """Display state after applying events[:idx].

    With snapshots this replays at most `SNAP_EVERY` events; without them it
    replays from event 0. Both paths must agree — tests/test_events.py pins it.
    """
    idx = max(0, min(int(idx), len(events)))
    start = 0
    if snapshots:
        best = None
        for sn in snapshots:
            if sn["i"] <= idx and (best is None or sn["i"] > best["i"]):
                best = sn
        if best is not None:
            st = decode_state(kind, best["s"])
            start = best["i"]
        else:
            st = initial_state(kind, setup)
    else:
        st = initial_state(kind, setup)
    for i in range(start, idx):
        apply_event(kind, st, events[i], setup)
    return st


def final_state(kind: str, setup: dict, events: list) -> dict:
    return state_at(kind, setup, events, len(events))
