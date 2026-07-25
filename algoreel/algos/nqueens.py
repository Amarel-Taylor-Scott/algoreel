"""N-queens by backtracking, row by row.

The reel animates the search for the FIRST solution (placements, rejected
squares, backtracks). `solutions()` runs the same core without recording to
enumerate every solution — that is what pins the classic counts in the tests
(n=6 -> 4, n=8 -> 92).
"""

from __future__ import annotations

from .events import CONFLICT, FOUND, PLACE, REMOVE

# Known solution counts, n = 1..12 (the classic sequence, OEIS A000170).
KNOWN_COUNTS = {1: 1, 2: 0, 3: 0, 4: 2, 5: 10, 6: 4, 7: 40,
                8: 92, 9: 352, 10: 724, 11: 2680, 12: 14200}


def safe(queens: list[int], row: int, col: int) -> bool:
    for r in range(row):
        c = queens[r]
        if c == col or abs(c - col) == row - r:
            return False
    return True


def first_solution(n: int) -> dict:
    """Depth-first placement, recording every attempt. Stops at the first
    solution — the reel is about the search, not the census."""
    queens = [-1] * n
    ev: list[list[int]] = []
    stats = {"placements": 0, "conflicts": 0, "backtracks": 0}

    def go(row: int) -> bool:
        if row == n:
            ev.append([FOUND, 0])
            return True
        for col in range(n):
            if not safe(queens, row, col):
                ev.append([CONFLICT, row, col])
                stats["conflicts"] += 1
                continue
            queens[row] = col
            ev.append([PLACE, row, col])
            stats["placements"] += 1
            if go(row + 1):
                return True
            queens[row] = -1
            ev.append([REMOVE, row, col])
            stats["backtracks"] += 1
        return False

    solved = go(0)
    return {"events": ev, "solution": list(queens) if solved else [],
            "result": {**stats, "solved": bool(solved), "events": len(ev)}}


def solutions(n: int) -> list[list[int]]:
    """Every solution, as a list of row -> column assignments."""
    out: list[list[int]] = []
    queens = [-1] * n

    def go(row: int) -> None:
        if row == n:
            out.append(list(queens))
            return
        for col in range(n):
            if safe(queens, row, col):
                queens[row] = col
                go(row + 1)
                queens[row] = -1

    go(0)
    return out


def count_solutions(n: int) -> int:
    return len(solutions(n))


def is_valid(queens: list[int]) -> bool:
    """No two queens share a column or a diagonal (rows are unique by
    construction — one queen per row)."""
    n = len(queens)
    if any(c < 0 or c >= n for c in queens):
        return False
    for r in range(n):
        for r2 in range(r + 1, n):
            if queens[r] == queens[r2] or abs(queens[r] - queens[r2]) == r2 - r:
                return False
    return True


def run(n: int) -> dict:
    return first_solution(n)
