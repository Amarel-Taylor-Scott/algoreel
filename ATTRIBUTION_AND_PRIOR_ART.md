# Attribution and Prior Art

`algoreel` is a clean-room MIT-licensed, pure-stdlib Python and Canvas2D/WebAudio media generator maintained by Taylor Scott Amarel (`@Amarel-Taylor-Scott`).

## Classical Algorithms, Standards, and Design Lineage

1. **Classical Sorting, Graph, Search, and Backtracking Algorithms**: Implements standard bubble, insertion, selection, quicksort (Hoare, 1961), mergesort (von Neumann, 1945), heapsort (Williams, 1964), BFS, DFS, Dijkstra's shortest paths (1959), A* search with admissible Manhattan heuristic validation (Hart, Nilsson, and Raphael, 1968), binary/linear search, and N-Queens backtracking as pure state-transition event tapes.
2. **WCAG 2.x Contrast Ratios & Procedural WebAudio**: Enforces `>= 7:1` ink contrast and `>= 3:1` semantic role contrast across seeded palettes, paired with deterministic in-browser WebAudio synthesis and optional Playwright offline frame stepping.
3. **Seeded-Media Harness Contract**: Shares the deterministic `?autostart/?seed/?hud/?fixedstep` and `__tick/__seek/__DURATION__` recorder contract with sibling repositories (`kinetype`, `worldsmith`).

## Related Open-Core & Hosted Ecosystem

- [org-brain-generator](https://github.com/Amarel-Taylor-Scott/org-brain-generator) (MIT): Multi-Silo Org Brain generator with continuous `0-100%` analog confidence calibration (`70%` Default Usable Confidence), SCD2 snapshot deltas, and MCP server.
- [0-100 Analog Confidence & Contention Grader](https://teleionlabs.com/grader) and [Vault Plans](https://teleionlabs.com/pricing): Continuous `0-100%` confidence/contention grading and Free Sandbox + Pro/Team/Agency Multi-Silo Org Brain vaults.

## License

MIT License. See [LICENSE](LICENSE).
