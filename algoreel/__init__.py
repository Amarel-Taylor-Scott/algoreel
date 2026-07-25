"""algoreel — deterministic algorithm-visualization reels: HTML in the browser, MP4 for social.

One scene JSON + one seed = one unique reel. The algorithm itself runs in
**Python at generate time** and is recorded as an ordered list of events
(compare / swap / set / visit / relax / place / pop / …). The JS engine maps
frame time to an event index, reconstructs display state from the events up to
that index (starting from the nearest keyframe snapshot), and eases only the
*current* event by its phase — so motion stays a pure function of t, seeks are
exact and `?fixedstep=1` recording is deterministic.

Five scenes: sort (bubble/insertion/selection/quick/merge/heap), pathfind
(BFS/DFS/Dijkstra/A* on a seeded solvable maze), search (binary vs linear),
nqueens (backtracking) and traverse (graph BFS/DFS with a queue/stack sidebar).
Everything is drawn on a single canvas between a title card and a takeaway/CTA
outro, and the rendered HTML honors the web_animation recorder contract.
"""

__version__ = "0.1.0"
