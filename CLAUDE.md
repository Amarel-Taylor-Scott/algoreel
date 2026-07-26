# CLAUDE.md — agent notes for algoreel

Purpose: seeded algorithm-visualization reels (sort / pathfind / search /
nqueens / traverse, single or two-track compare) → one self-contained HTML each
→ social MP4 via the bundled recorder. Sibling of `../datareel`, `../slidesmith`,
`../physicsreel` and `../web_animation` (same harness contract and recording
technique — their CLAUDE.md war stories all apply here).

## Hard conventions

- **No algorithm runs in JS.** Python executes it at generate time and ships an
  event tape + keyframe snapshots. The engine only replays. Moving any
  algorithm state into JS breaks exact seeking and deterministic recording.
- `algos/events.py :: apply_event` and `engine.js :: applyEvent` are ONE reducer
  written twice. Change one, change the other, and
  `tests/test_engine_parity.py` will catch you if you don't — it extracts the JS
  block between the `replay core` banner and the `Tracks:` comment and runs it
  under node. Don't move those markers casually.
- Opcode integers are the wire format (`[0,4,7]`). Never renumber them.
- **Everything visible is drawn on the single `<canvas>`** — bars, cells,
  queens, graph, text, grain. DOM is only boot/HUD chrome, which `?hud=0` hides
  and canvas capture never sees.
- All motion is a **pure function of t**. `idx = floor((t - intro) * rate)`,
  phase = the fraction; only the current event is eased. No dt-integration.
- All tracks share ONE `timing.rate`, so a cheap algorithm finishes earlier on
  screen. That difference is the format — don't "fix" it by giving each track
  its own clock.
- Spec is built in Python with sub-seeded streams (`rng.sub("label")`) so adding
  a sampled parameter never reshuffles existing choices. JS derives per-frame
  detail with the same mulberry32 (bit-parity tested).
- Palettes keep their floors (`tests/test_palette.py`, 200 seeds/theme): ink
  ≥ 6.5:1, dim ≥ 3.4:1 and dimmer than ink, accents and every semantic role
  ≥ 2.6:1. Role hues are anchored — sorted/path green, swap/conflict red,
  probe/cursor amber — a viewer reads state without a legend.
- `render.py` escapes every `<` in the spec JSON as backslash-u003c. The only
  allowed external URL in output HTML is fonts.googleapis.com
  (`tests/test_render.py`).
- Duration is data-derived but clamped to 20–50 s. A short tape fills the
  minimum by playing **slower** (`RUN_STRETCH_MAX`), not by holding a frozen
  final frame — that lesson came from a first cut with 7 s of motion and 12 s of
  still.
- Python is stdlib-only. Only `record.py` needs playwright, imported lazily; it
  must keep working as a standalone script. Vendored from slidesmith — prefer
  porting fixes over diverging.

## Honesty rules (this repo shows real runs)

- Counters come from the tape. The outro note is written only when the numbers
  support it, and for `pathfind` it leads with route quality — DFS expands fewer
  cells than BFS while returning a worse path, and crowning it for that would
  mislead. `tests/test_spec.py` pins this.
- `params.target_rank` chooses WHICH element a search demo looks for. That is a
  documented choice; the probe counts are never touched.
- A scene whose tape exceeded the cap reports `run["capped"]` and the CLI prints
  the shrink.

## Environment facts (this host)

- Playwright lives in `/home/username/code_projects/repos/image_gen_v1/.venv` and
  drives system `google-chrome`. Playwright's bundled ffmpeg is WEBM-ONLY; the
  full build is `~/.local/share/aidr-tools/ffmpeg` — `record.py`
  capability-probes and picks it automatically.
- One Chrome at a time — host RAM is tight. QA stills and recording are serial.
- Masters go through `--mode frames`; realtime `--mode av` judders under load.
- This repo only WRITES files. Never wire posting in here.

## Verifying work (always, before declaring a change done)

```bash
python3 -m pytest tests/ -q
node --check algoreel/engine.js
python3 -m algoreel demo --seed 42 --out out/demo
PY=/home/username/code_projects/repos/image_gen_v1/.venv/bin/python
$PY algoreel/record.py out/demo/sort-quick-vs-bubble-synth-55475.html --shots "7,14,26"
```

Then LOOK at the shots (Read tool) — console clean ≠ looks right. Check per
scene: sort (the bracket band under the bars must not touch the counter strip),
pathfind (corridors lighter than walls, goal ring visible), search (target line
and label clear of the axis; the window band only when it is a real sub-window),
traverse (the popping end is the LEFTMOST chip in both queue and stack),
nqueens (checker visible, queens not clipped).

## Performance conventions (added after profiling at 1080x1920)

Frames-mode recording is CFR by construction, so these are about the browser
experience AND about how long a batch takes to render. Measured mid-scene, per
frame, at 1080x1920:

- **Never put `shadowBlur` on a long path.** Canvas rasterises and blurs the
  whole path: a 900-point curve cost ~70 ms a frame. Glow by stroking the same
  path twice, wide and faint (3.2x width at 0.10 alpha, 1.9x at 0.16), then the
  crisp line. Dots glow with two concentric low-alpha circles. Text may still
  use it — small area, cards only.
- **Post-processing is baked, not rebuilt.** Grain was ~60 tiled `drawImage`
  calls in `overlay` mode every frame and the vignette a fresh full-frame
  gradient: 30-55 ms a frame together. Both are static, so `initPost` bakes
  them into device-resolution layers (grain gets a 256px margin so the
  per-frame offset still animates it) and `drawPost` blits at most twice.
- **`renderSection` draws straight to the stage when alpha >= 0.999.** The
  offscreen layer only earns its full-frame clear + composite during the two
  crossfades.
- **Batch draws by colour.** One path per state/colour instead of one per
  element: maze cells (850 rounded rects -> ~5 fills), random-walk tracks (140
  strokes -> 4), Galton pegs (105 arcs -> 1). Same picture.
- **Cache what is finished.** Curves that will not change again (earlier Taylor
  partial sums) go into an offscreen canvas keyed by step index.
- Anything driven by `Math.floor` of a slow quantity must interpolate the
  remainder, or it steps: streamline particle heads held ~5 frames each at 60
  fps before the fix.

`tests/test_engine_parity.py` guards the first two statically. Re-measure with
`tools/bench_tick.py REEL N WxH` — and note this host often sits at load
80+, so take the minimum of several runs, not one sample.
