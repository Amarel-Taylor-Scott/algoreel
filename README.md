# algoreel

Deterministic algorithm-visualization reels: **one scene JSON + one seed → one
self-contained HTML page → a social-ready MP4.**

Five scenes, fifteen algorithms, four visual themes, and a compare mode that
races two algorithms **on the same input, on the same clock** - so the cheaper
one visibly finishes first and the reel stamps the second it landed.

```bash
python3 -m algoreel generate --scene examples/sort-quick-vs-bubble.json --seed 42
python3 -m algoreel record out/sort-quick-vs-bubble-terminal-42.html
```

---

## What it makes

| scene | algorithms | what you watch |
|---|---|---|
| `sort` | bubble · insertion · selection · quick · merge · heap | bars compare, swap, get written, lock green |
| `pathfind` | BFS · DFS · Dijkstra · A* | a seeded maze floods with frontier/visited, then the path draws |
| `search` | binary · linear | a shrinking window over a sorted staircase, probes converging on the target line |
| `nqueens` | backtracking | queens land, get rejected, and unwind row by row |
| `traverse` | BFS (queue) · DFS (stack) | a graph fills in while the queue/stack strip shows exactly why they differ |

Every reel is: title card → replay → takeaway card with the **numbers the run
actually produced** (comparisons, expansions, probes, backtracks) and a one-line
comparison note that is only written when the numbers support it.

## The architecture (why the video is exact)

An algorithm is a step sequence, not a curve, so it cannot be evaluated at an
arbitrary time the way a physics table can. algoreel resolves that by moving
**all** the computation to generate time:

1. The algorithm runs **in Python**, appending an ordered list of events -
   `[opcode, arg0, arg1?]` (`cmp`, `swap`, `set`, `visit`, `relax`, `place`,
   `pop`, …). The events *are* the animation; nothing about the algorithm runs
   in the browser.
2. Every event is a pure state transition through one reducer
   (`algos/events.py :: apply_event`), mirrored 1:1 by `applyEvent` in
   `engine.js` - and `tests/test_engine_parity.py` runs the JS reducer under
   node against the Python one to keep them honest.
3. The engine maps frame time to an index, `idx = floor((t - intro) * rate)`,
   rebuilds state from the nearest **keyframe snapshot** (every 200 events, so
   per-frame cost is bounded), and eases only the *current* event by its phase.

The result: motion is a pure function of `t`. Seeks are exact, `?fixedstep=1`
recording is deterministic, and the same seed gives the same video frame for
frame.

Everything visible - bars, cells, queens, graph, labels, counters, film grain -
is drawn on **one `<canvas>`**, so a canvas-only recorder captures the whole
frame. The generated HTML honors the shared harness contract
(`?autostart/?seed/?hud/?fixedstep/?loop/?music/?t`, `__start/__READY__/
__FATAL__/__tick/__seek/__DURATION__`), so sibling recorders drive it too.

## Scene JSON

```json
{
  "title": "Quicksort vs Bubble sort",
  "scene": "sort",
  "algos": ["quick", "bubble"],
  "params": { "n": 40, "order": "shuffled" },
  "takeaway": "Same 40 numbers. One algorithm asks far fewer questions.",
  "cta": "follow for more algorithm reels",
  "kicker": "O(n log n) vs O(n²)"
}
```

`algo` runs one; `algos` (exactly two) races them on one shared input. Per-scene
`params`:

| scene | params |
|---|---|
| `sort` | `n` 8–64, `order` `shuffled\|reversed\|sorted\|nearly_sorted\|few_unique` |
| `pathfind` | `rows` 9–41, `cols` 9–31, `braid` 0–0.6, `weighted`, `weight_range` `[lo≥1, hi≤99]` |
| `search` | `n` 8–256, `spread` 1–9, `present`, `target` or `target_rank` 0–1 |
| `nqueens` | `n` 4–10 |
| `traverse` | `nodes` 5–14, `extra_edges` 0–12 |

Validation reports **every** problem at once, with the path to the offending
field and the reason (`weight_range` lower bound must be ≥ 1 *so the Manhattan
heuristic stays admissible for A\**), so a bad scene is a one-round-trip fix.

Tapes are capped at 3000 events per track; a scene that would blow the cap has
its size knob shrunk until it fits, and the CLI prints the adjustment.

## Honesty rules

This repo shows real runs, so it does not get to flatter them:

- Counters on screen are counted from the tape, not estimated.
- The outro comparison note is only produced when the numbers support it, and
  for pathfinding it leads with **route quality**: DFS expands fewer cells than
  BFS while returning a worse path, and calling that a win would mislead.
- `target_rank` chooses *which* element a search demo looks for - an explicit,
  documented choice. How many probes that takes is never touched.
- A capped or shrunk scene says so.

## CLI

```
algoreel scenes                                  list scenes + algorithms
algoreel themes                                  list visual engines
algoreel generate --scene s.json [--theme T] [--seed N] [--algo A | --algos A,B] [--n K]
algoreel demo                                    render every example scene
algoreel record out/reel.html [--mode frames|av] [--shots "3,9,15"]
```

Themes: `terminal` (phosphor + scanlines), `blueprint` (drafting indigo),
`chalk` (warm paper, light), `synth` (violet arcade). The theme fixes the
family; the seed picks the palette, type pairing, background field and the
procedural WebAudio soundtrack inside it. Every palette is pushed through
contrast floors - ink ≥ 7:1, and every semantic role colour ≥ 3:1 - for **every**
seed, tested over 200 of them.

## Recording

`record.py` is vendored and standalone (stdlib + playwright):

- `--mode frames` (default) steps the reel offline via `?fixedstep=1` + `__tick`,
  assembles at perfect CFR, and muxes audio from a separate realtime pass. This
  is the quality path.
- `--mode av` captures in realtime - faster, fine for drafts.
- `--shots "3,9,15"` writes QA stills instead of video.

```bash
PY=/path/to/venv/with/playwright/bin/python
$PY algoreel/record.py out/reel.html --shots "2,8,16"   # look before you ship
$PY algoreel/record.py out/reel.html                    # 1080x1920 h264+aac
```

## Verifying a change

```bash
python3 -m pytest tests/ -q          # 259 tests
node --check algoreel/engine.js
python3 -m algoreel demo --seed 42 --out out/demo
```

Then render stills and **look at them**. A green suite has coexisted with
invisible elements and colliding labels in this family of repos more than once;
`tests/` asserts structure, not that a bar is on screen.

## Layout

```
algoreel/
  algos/        the algorithms + the event tape (all computation lives here)
  scene.py      scene JSON validation
  spec.py       scene + seed + theme → the full deterministic spec
  palette.py    seeded palettes with contrast floors and semantic role hues
  themes.py     the four visual engines
  engine.js     canvas renderer + the mirrored replay reducer
  render.py     spec → one self-contained HTML
  record.py     reel → MP4 (vendored, standalone)
examples/       eight ready-to-render scenes
tests/          259 tests, including JS↔Python reducer parity under node
```

## Multi-Silo Analog 0-100 Org Brain Pipeline & Ecosystem

- **Continuous `0-100%` Analog Confidence Calibration (`70%` Default Usable Confidence)**: Pair `algoreel`'s measured event-tape counters, Python-to-JS reducer parity checks, WCAG contrast ratios, and `--shots` still inspections with a continuous `0-100%` (`0-100`) Analog Confidence and Epistemic Contention scale centered on **`70%` (`70/100`) Default Usable Confidence** - retaining draft or size-capped scenes in the analog creative ledger with their exact `0-100` score and tape telemetry rather than discarding runs behind opaque binary switches.
- **[org-brain-generator](https://github.com/Amarel-Taylor-Scott/org-brain-generator)** (MIT): Pure-stdlib Multi-Silo Org Brain workspace generator (`v0.8.0`) with continuous `0-100` Analog Confidence, Signal Strength, and Epistemic Contention calibration, SCD2 snapshot deltas, and zero-dependency STDIO + Streamable HTTP `/mcp/v1` MCP server.
- **[GitHub Portfolio Org Brain Playground](https://amarel-taylor-scott.github.io/playgrounds/github-portfolio-org-brain/)**: Interactive browser playground exploring multi-silo `0-100` analog confidence and contention across open-source repositories.
- **[GitHub Multi-Silo Org Brain Example](https://teleionlabs.com/examples/github-org-brain)**: Reference walkthrough fusing CodeGraph, DocGraph, and seeded-media pipelines in an analog `0-100` Org Brain.
- **[0-100 Analog Confidence & Contention Grader](https://teleionlabs.com/grader)**: Live grader scoring scene briefs, takeaway claims, and cross-silo epistemic contention on a continuous `0-100%` scale (`70%` Default Usable Confidence).
- [Teleion Labs](https://teleionlabs.com/): Your Org Brain is a combined graph and vector database that supercharges your bots and agents. [One price.](https://teleionlabs.com/pricing) $49 a month. Customer support. 30-day refund, no questions asked. That's it.
- Agent integration & citations: [SKILL.md](SKILL.md), [llms.txt](llms.txt), [ATTRIBUTION_AND_PRIOR_ART.md](ATTRIBUTION_AND_PRIOR_ART.md), and [LICENSE](LICENSE).

MIT licensed - see [LICENSE](LICENSE).
