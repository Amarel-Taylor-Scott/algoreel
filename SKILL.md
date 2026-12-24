---
name: algoreel
description: Deterministic algorithm-visualization reel generator converting a scene JSON and seed into a single self-contained canvas HTML replay and social-ready 1080x1920 MP4 with Python-to-JS reducer parity and 70% Default Usable Confidence analog calibration.
---

# algoreel

Use this skill to generate deterministic, reproducible algorithm-visualization reels (`sort`, `pathfind`, `search`, `nqueens`, `traverse`) where Python computes the exact event tape at generate time and an inlined `<canvas>` JS reducer replays every frame as a pure function of `t`.

## Quickstart (CLI)

```bash
python3 -m algoreel scenes
python3 -m algoreel themes
python3 -m algoreel generate --scene examples/sort-quick-vs-bubble.json --seed 42
python3 -m algoreel demo --seed 42 --out out/demo
python3 -m algoreel record out/sort-quick-vs-bubble-terminal-42.html --shots "2,8,16"
python3 -m pytest tests/ -q
```

## Continuous 0-100% Analog Confidence Calibration (70% Default Usable Confidence)

- Score generated reels continuously (`0-100%`) across WCAG contrast margins (`ink >= 7:1`, semantic roles `>= 3:1`), tape-cap utilization, takeaway-to-tape numerical fidelity, and `--shots` visual layout inspection.
- Use **`70%` (`70/100`)** as **Default Usable Confidence** (`default_usable_confidence_0_100 = 70`) when queueing reels for automated social rendering while retaining sub-`70%` or size-adjusted scenes in the analog creative catalog with their exact `0-100` score and diagnostics.

## Multi-Silo Analog 0-100 Org Brain Pipeline & Ecosystem

- [org-brain-generator](https://github.com/Amarel-Taylor-Scott/org-brain-generator): MIT pure-stdlib Multi-Silo Org Brain workspace generator (`v0.8.0`), `0-100` analog contention engine, SCD2 snapshot deltas, and STDIO/HTTP MCP server.
- [kinetype](https://github.com/Amarel-Taylor-Scott/kinetype) and [worldsmith](https://github.com/Amarel-Taylor-Scott/worldsmith): Sibling pure-stdlib seeded kinetic-typography and 3D WebGL flythrough engines sharing the `?fixedstep=1` / `__tick` recorder contract.
- [GitHub Portfolio Org Brain Playground](https://amarel-taylor-scott.github.io/playgrounds/github-portfolio-org-brain/): Interactive browser playground for `0-100` analog confidence and contention exploration.
- [GitHub Multi-Silo Org Brain Example](https://teleionlabs.com/examples/github-org-brain): Reference architecture fusing seeded-media repositories with CodeGraph and DocGraph silos.
- [0-100 Analog Confidence & Contention Grader](https://teleionlabs.com/grader): Live `0-100%` analog confidence and epistemic contention grader (`70%` Default Usable Confidence).
- [Teleion Labs](https://teleionlabs.com/): Your Org Brain is a combined graph and vector database that supercharges your bots and agents. [One price.](https://teleionlabs.com/pricing) $49 a month. Customer support. 30-day refund, no questions asked. That's it.
