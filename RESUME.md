# RESUME — algoreel — deterministic algorithm-visualization reels

**Status: incomplete. The Python computation core is built and verified; the
rendering half is not written.**

This repo was being built by a background agent that was terminated partway
through by an account **monthly spend limit**, not by any technical failure.
The work below is committed so it cannot be lost. Everything still needed is
listed, in order.

## What is here and verified

- `algos/` — **verified working.** `sorting.py` (bubble, insertion, selection,
  quick, merge, heap + `run`/`replay`), `pathfinding.py`, `searching.py`,
  `graph.py`, `nqueens.py`, `events.py` (the event-tape format).
- `scene.py`, `palette.py`, `prng.py`, `__main__.py`

### Verification actually run

**Event-replay fidelity: 960/960 runs.** Every algorithm x 40 seeds x 4 input
shapes (random, pre-sorted, reverse-sorted, all-duplicates): replaying the
recorded event tape reproduces a correctly sorted array. This is the critical
property — the events *are* the animation, so they must be faithful to the
algorithm.

## What is missing

- `engine.js` — the canvas renderer (the big one, ~900-1200 lines). Model it on
  `../datareel/datareel/engine.js`: same layout helpers, chrome, transitions.
- `template.html` — boot/HUD chrome. Copy `../datareel/datareel/template.html`
  nearly verbatim.
- `render.py` — spec → self-contained HTML. Copy `../datareel/datareel/render.py`
  and adapt; it MUST keep the `<` → `\u003c` escaping and the
  Google-Fonts-only external-URL rule.
- `cli.py` (+ `__main__.py` where absent) — mirror `../datareel/datareel/cli.py`.
- `tests/` — the correctness tests named in the brief, plus palette contrast
  floors (≥200 seeds), spec determinism, render escaping, PRNG parity.
- `examples/*.json`, `README.md`, `pyproject.toml` where absent.

## How to resume

Read `../datareel` first — it is the closest complete sibling and the intended
model for the missing files. The house architecture is: seeded stdlib-only
Python spec → one self-contained HTML that draws everything on a single
`<canvas>` → MP4 via the vendored `record.py`, all honoring the shared harness
contract (`?autostart/?seed/?hud/?fixedstep/?loop/?music/?t`,
`__start/__READY__/__FATAL__/__tick/__seek/__DURATION__`).

Because this domain is stateful, motion stays a pure function of `t` by
**precomputing in Python** and shipping the trajectory/event table in the spec;
the JS engine only indexes into it. Do not move integration or algorithm state
into JS — that breaks exact seeking and deterministic recording.

Before declaring any of this done, render stills with
`record.py --shots` and LOOK at them. A green test suite has already been shown
to coexist with invisible and colliding elements in this family of repos.
