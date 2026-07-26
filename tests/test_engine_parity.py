"""The engine's replay reducer must equal the Python one, event for event.

`engine.js` re-implements `algoreel/algos/events.py` (initialState / applyEvent /
decodeState) because the browser has to rebuild display state at an arbitrary
event index. Two implementations of one reducer is exactly the kind of pair that
drifts silently, so this test extracts the JS block, runs it under node against
the same tapes Python produced, and compares the states key for key.

It also drives the JS through the *snapshot* path the engine actually uses, so a
keyframe that decodes wrong cannot hide behind a full replay that decodes right.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from algoreel.algos import build_run, state_at
from algoreel.prng import Rng
from algoreel.scene import resolve_algos, resolve_params
from algoreel.spec import build_spec
from tests.scenes import EVERY_SCENE

ENGINE = __import__("pathlib").Path(__file__).parent.parent / "algoreel" / "engine.js"
START = "/* ================================================================ replay core"
END = "/* Tracks: one per algorithm racing on the shared input. */"

DRIVER = r"""
const input = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const out = [];
for (const job of input.jobs) {
  // Full replay from the initial state.
  let st = initialState(job.kind, job.setup);
  for (let i = 0; i < job.idx; i++) applyEvent(job.kind, st, job.events[i], job.setup);
  // Snapshot path: nearest keyframe, then a bounded number of events — this is
  // what the engine does every frame.
  let best = null;
  for (const sn of job.snapshots) if (sn.i <= job.idx && (best === null || sn.i > best.i)) best = sn;
  let st2 = best ? decodeState(job.kind, best.s) : initialState(job.kind, job.setup);
  for (let i = (best ? best.i : 0); i < job.idx; i++) applyEvent(job.kind, st2, job.events[i], job.setup);
  out.push({ full: st, snap: st2 });
}
console.log(JSON.stringify(out));
"""


def _extract_reducer() -> str:
    src = ENGINE.read_text(encoding="utf-8")
    a, b = src.index(START), src.index(END)
    block = src[a:b]
    for name in ("initialState", "applyEvent", "decodeState"):
        assert f"function {name}" in block, f"{name} moved out of the replay-core block"
    return block


def _norm(state: dict) -> dict:
    """JSON round-trip so a JS array and a Python list compare equal."""
    return json.loads(json.dumps(state, sort_keys=True))


def _jobs_for(scene: dict):
    kind = scene["scene"]
    run = build_run(kind, resolve_algos(scene), resolve_params(scene), Rng(4242))
    jobs, expect = [], []
    for tr in run["tracks"]:
        setup = {**run["setup"], **(tr["ctx"] or {})}
        n = len(tr["events"])
        # Boundaries, both sides of a keyframe, and a few interior points.
        idxs = sorted({0, 1, n, max(0, n - 1), n // 3, n // 2,
                       run["snap_every"], run["snap_every"] + 1,
                       min(n, run["snap_every"] * 2)})
        for idx in [i for i in idxs if 0 <= i <= n]:
            jobs.append({"kind": kind, "setup": setup, "events": tr["events"],
                         "snapshots": tr["snapshots"], "idx": idx})
            expect.append(state_at(kind, setup, tr["events"], idx, tr["snapshots"]))
    return jobs, expect


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
@pytest.mark.parametrize("scene", EVERY_SCENE, ids=lambda s: s["scene"])
def test_js_reducer_matches_python(scene, tmp_path):
    jobs, expect = _jobs_for(scene)
    payload = tmp_path / "jobs.json"
    payload.write_text(json.dumps({"jobs": jobs}))
    script = tmp_path / "run.js"
    script.write_text(_extract_reducer() + DRIVER)
    proc = subprocess.run(["node", str(script), str(payload)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    assert len(got) == len(expect)
    for g, want, job in zip(got, expect, jobs):
        assert _norm(g["full"]) == _norm(want), f"{job['kind']} full replay @ {job['idx']}"
        assert _norm(g["snap"]) == _norm(want), f"{job['kind']} snapshot replay @ {job['idx']}"


def test_opcode_numbers_agree():
    """The opcode integers ARE the wire format between the two files."""
    import re

    from algoreel.algos import events as ev
    js = {m.group(1): int(m.group(2))
          for m in re.finditer(r"\b([A-Z][A-Z_]+)\s*=\s*(\d+)", _extract_reducer())}
    assert len(js) >= len(ev.OP_NAMES), f"only found {sorted(js)}"
    for name, value in js.items():
        assert getattr(ev, name) == value, f"opcode {name}: py={getattr(ev, name)} js={value}"
    # every Python opcode is present in the JS reducer
    for value, name in ev.OP_NAMES.items():
        assert js.get(name.upper()) == value, f"engine.js is missing opcode {name}"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_engine_parses_under_node():
    proc = subprocess.run(["node", "--check", str(ENGINE)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_spec_ships_everything_the_engine_replays():
    for scene in EVERY_SCENE:
        spec = build_spec(scene, seed=11, theme="terminal")
        run = spec["run"]
        assert run["snap_every"] > 0
        for tr in run["tracks"]:
            assert tr["events"], "a track shipped no events"
            assert tr["snapshots"][0]["i"] == 0
            assert tr["n"] == len(tr["events"])
            # every snapshot index is a real event boundary
            for sn in tr["snapshots"]:
                assert 0 <= sn["i"] <= tr["n"]
