"""algoreel CLI.

  algoreel scenes                                 list scenes + algorithms
  algoreel themes                                 list visual engines
  algoreel generate --scene scene.json            seeded reel → HTML (+spec.json)
  algoreel generate --scene s.json --algos quick,bubble --n 40 --theme synth
  algoreel demo                                   render every example scene
  algoreel record out/reel.html                   reel → MP4 (needs playwright)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from . import __version__
from .algos import ALGO_INFO, SINGLE_ALGO
from .render import write_reel
from .scene import load_scene
from .spec import build_spec, new_seed, spec_summary
from .themes import THEMES

PLAYWRIGHT_VENV = Path("/home/username/code_projects/repos/image_gen_v1/.venv/bin/python")
EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def _parse_seed(s):
    if s is None or s == "auto":
        return None
    return int(s, 0) & 0xFFFFFFFF


def _theme_arg(s):
    if s in (None, "auto"):
        return None
    if s not in THEMES:
        sys.exit(f"unknown theme {s!r} — have: {', '.join(THEMES)}")
    return s


def _apply_overrides(scene: dict, args) -> dict:
    """CLI knobs beat the file, so one scene JSON can drive a whole matrix."""
    scene = dict(scene)
    if getattr(args, "algo", None):
        scene.pop("algos", None)
        scene["algo"] = args.algo
    if getattr(args, "algos", None):
        parts = [a.strip() for a in args.algos.split(",") if a.strip()]
        if len(parts) != 2:
            sys.exit("--algos wants exactly two comma-separated algorithms "
                     "(compare mode races two on the same input)")
        if scene.get("scene") in SINGLE_ALGO:
            sys.exit(f"the {scene['scene']} scene has only one algorithm — "
                     "compare mode needs two")
        scene.pop("algo", None)
        scene["algos"] = parts
    if getattr(args, "n", None):
        params = dict(scene.get("params") or {})
        from .scene import SIZE_FIELD
        params[SIZE_FIELD[scene["scene"]]] = int(args.n)
        scene["params"] = params
    return scene


def _generate_one(scene_path, out_dir, seed=None, theme=None, name=None,
                  music=True, quiet=False, args=None):
    try:
        scene = load_scene(scene_path)
    except ValueError as e:
        sys.exit(f"✗ {e}")
    if args is not None:
        scene = _apply_overrides(scene, args)
    seed = new_seed() if seed is None else seed
    try:
        spec = build_spec(scene, seed=seed, theme=theme, music=music)
    except ValueError as e:
        sys.exit(f"✗ {e}")
    tracks = "-vs-".join(t["algo"] for t in spec["run"]["tracks"])
    name = name or f"{spec['scene']}-{tracks}-{spec['theme']}-{seed}"
    out = write_reel(spec, out_dir, name)
    if not quiet:
        print(f"✓ {out['html']}")
        print(f"  {spec_summary(spec)}")
        if spec["run"]["capped"]:
            print(f"  ! size shrunk {spec['run']['size_requested']} → {spec['run']['size']} "
                  f"to stay under {spec['run']['max_events']} events per track")
    return out, spec


def cmd_generate(args):
    out, _spec = _generate_one(args.scene, args.out, seed=_parse_seed(args.seed),
                               theme=_theme_arg(args.theme), name=args.name,
                               music=not args.no_music, args=args)
    print("  view:   open in a browser (tap to play)")
    print(f"  record: algoreel record {out['html']}")


def cmd_demo(args):
    scenes_dir = Path(args.scenes) if args.scenes else EXAMPLES_DIR
    scenes = sorted(scenes_dir.glob("*.json"))
    if not scenes:
        sys.exit(f"no example scenes in {scenes_dir}/")
    base = _parse_seed(args.seed)
    base = new_seed() if base is None else base
    themes = list(THEMES)
    for i, sp in enumerate(scenes):
        _generate_one(sp, args.out, seed=(base + i * 7919) & 0xFFFFFFFF,
                      theme=_theme_arg(args.theme) or themes[i % len(themes)],
                      music=not args.no_music)


def cmd_scenes(_args):
    for scene, table in ALGO_INFO.items():
        print(f"{scene}")
        for algo, info in table.items():
            extra = info.get("optimal") or info.get("best") or ""
            extra = f"  best {extra}" if info.get("best") else (f"  optimal: {extra}" if extra else "")
            print(f"  {algo:10s} {info['label']:24s} {info['big_o']:10s}{extra}")
            print(f"             {info['note']}")


def cmd_themes(_args):
    for name, th in THEMES.items():
        print(f"{name:10s} {th['label']:16s} — {th['tagline']}")


def _record(argv):
    try:
        import playwright  # noqa: F401
        from . import record
        record.main(argv)
        return
    except ImportError:
        pass
    if PLAYWRIGHT_VENV.exists():
        script = Path(__file__).parent / "record.py"
        r = subprocess.run([str(PLAYWRIGHT_VENV), str(script), *argv])
        if r.returncode != 0:
            sys.exit(r.returncode)
        return
    sys.exit("✗ playwright not available — install it, or run under a venv that has it")


def cmd_record(args):
    _record(args.rest)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="algoreel", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"algoreel {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="scene JSON → self-contained HTML reel")
    g.add_argument("--scene", required=True, help="scene JSON file")
    g.add_argument("--theme", default="auto", help=f"auto | {' | '.join(THEMES)}")
    g.add_argument("--seed", default="auto", help="'auto' or an integer (hex ok)")
    g.add_argument("--algo", help="override the scene's single algorithm")
    g.add_argument("--algos", help="override with two comma-separated algorithms (compare mode)")
    g.add_argument("--n", type=int, help="override the scene's size knob")
    g.add_argument("--no-music", action="store_true")
    g.add_argument("--out", default="out")
    g.add_argument("--name", help="output base name (default scene-algos-theme-seed)")
    g.set_defaults(fn=cmd_generate)

    d = sub.add_parser("demo", help="render every example scene")
    d.add_argument("--scenes", help=f"scenes dir (default {EXAMPLES_DIR})")
    d.add_argument("--theme", default="auto", help="force one theme (default: cycle)")
    d.add_argument("--seed", default="auto")
    d.add_argument("--no-music", action="store_true")
    d.add_argument("--out", default="out/demo")
    d.set_defaults(fn=cmd_demo)

    sub.add_parser("scenes", help="list scenes and their algorithms").set_defaults(fn=cmd_scenes)
    sub.add_parser("themes", help="list visual engines").set_defaults(fn=cmd_themes)

    rec = sub.add_parser("record", help="reel HTML → MP4 (see record.py --help)")
    rec.add_argument("rest", nargs=argparse.REMAINDER)
    rec.set_defaults(fn=cmd_record)

    args = ap.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
