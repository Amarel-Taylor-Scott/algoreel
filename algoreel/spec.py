"""Scene + seed + theme → the full deterministic spec the JS engine replays.

The spec is the single source of truth: palette, fonts, timeline, the event
tapes (already produced by running the algorithms in Python), the keyframe
snapshots, the outro statistics and the music plan all live here. Same spec →
same video, frame for frame.

Timing model. The engine converts frame time to an event index with a single
scalar, `timing.rate` (events per second):

    idx = floor((t - intro) * rate)      phase = frac((t - intro) * rate)

so every track in a compare scene advances on the SAME clock. A cheap algorithm
therefore genuinely finishes earlier on screen than an expensive one — that
difference is the whole point of the format, and `tracks[i].end` records the
second it lands so the engine can stamp it.
"""

from __future__ import annotations

import os

from . import __version__
from .algos import ALGO_INFO, build_run
from .palette import build_palette
from .prng import Rng
from .scene import resolve_algos, resolve_params, validate_scene
from .themes import THEMES

DUR_MIN, DUR_MAX = 20.0, 50.0

# Nominal replay speed. A tape is stretched/squeezed into [RUN_MIN, RUN_MAX]
# seconds so a 20-event binary search still breathes and a 3000-event bubble
# sort still ends inside a scrollable reel.
RATE_TARGET = 62.0
RUN_MIN, RUN_MAX = 7.0, 26.0
# A short tape fills a too-short reel by playing SLOWER, not by holding a frozen
# final frame for ten seconds. Only past this does the hold absorb the rest.
RUN_STRETCH_MAX = 30.0

SCENE_KICKER = {
    "sort": "SORTING",
    "pathfind": "PATHFINDING",
    "search": "SEARCHING",
    "nqueens": "BACKTRACKING",
    "traverse": "GRAPH TRAVERSAL",
}

MUSIC_MOODS = {
    #            tempo               mode intervals                          density
    "ambient":   {"tempo": (64, 76),  "modes": [[0, 3, 5, 7, 10], [0, 2, 3, 5, 7, 9, 10]], "density": (0.25, 0.45)},
    "warm":      {"tempo": (72, 84),  "modes": [[0, 2, 4, 7, 9]],                          "density": (0.35, 0.55)},
    "soft":      {"tempo": (64, 76),  "modes": [[0, 2, 4, 7, 9], [0, 2, 4, 7, 11]],        "density": (0.25, 0.40)},
    "darksynth": {"tempo": (84, 98),  "modes": [[0, 2, 3, 5, 7, 8, 10]],                   "density": (0.45, 0.65)},
    "playful":   {"tempo": (90, 104), "modes": [[0, 2, 4, 7, 9]],                          "density": (0.50, 0.70)},
    "spacey":    {"tempo": (58, 70),  "modes": [[0, 2, 5, 7, 10]],                         "density": (0.15, 0.35)},
    "techy":     {"tempo": (80, 94),  "modes": [[0, 3, 5, 7, 10]],                         "density": (0.40, 0.60)},
}


def new_seed() -> int:
    return int.from_bytes(os.urandom(4), "big")


def _grp(n: float) -> str:
    """1234 -> '1,234' (the engine formats the same way)."""
    return f"{int(round(n)):,}"


# ---------------------------------------------------------------- statistics

# The headline number per scene: what the reel is actually arguing about.
PRIMARY = {
    "sort": ("comparisons", "compares"),
    "pathfind": ("visited", "cells visited"),
    "search": ("probes", "probes"),
    "nqueens": ("backtracks", "backtracks"),
    "traverse": ("pushes", "pushes"),
}


def _detail(kind: str, res: dict) -> str:
    if kind == "sort":
        return f"{_grp(res['swaps'])} swaps · {_grp(res['writes'])} writes"
    if kind == "pathfind":
        if not res.get("reached"):
            return "no route"
        cost = res.get("path_cost", 0)
        return f"path {res['path_len']} cells · cost {_grp(cost)}"
    if kind == "search":
        return "hit" if res.get("found", -1) >= 0 else "absent"
    if kind == "nqueens":
        return f"{_grp(res['placements'])} placements · {_grp(res['conflicts'])} rejected"
    if kind == "traverse":
        return f"{_grp(res['visited'])} nodes reached"
    return ""


def build_stats(kind: str, tracks: list[dict]) -> dict:
    """Outro rows: one per track, plus an honest comparison note.

    The note is only written when the numbers support it — never a claim the
    run did not produce.
    """
    key, unit = PRIMARY[kind]
    rows = []
    for i, tr in enumerate(tracks):
        res = tr["result"]
        rows.append({
            "label": tr["label"],
            "big_o": tr["big_o"],
            "value": _grp(res.get(key, 0)) + " " + unit,
            "detail": _detail(kind, res),
            "ci": i,
        })

    note = ""
    if len(tracks) == 2:
        ra, rb = tracks[0]["result"], tracks[1]["result"]
        # Pathfinding compares on route quality FIRST. Fewer expansions is not a
        # win if the route it found is longer, and saying so would mislead.
        if kind == "pathfind" and ra.get("path_len") != rb.get("path_len") \
                and ra.get("reached") and rb.get("reached"):
            better = 0 if ra["path_len"] < rb["path_len"] else 1
            worse = 1 - better
            note = (f"{tracks[better]['label']} came out at "
                    f"{tracks[better]['result']['path_len']} cells; "
                    f"{tracks[worse]['label']} took "
                    f"{tracks[worse]['result']['path_len']}")
        else:
            a, b = ra.get(key, 0), rb.get(key, 0)
            lo_i = 0 if a <= b else 1
            lo, hi = (a, b) if a <= b else (b, a)
            same_path = (kind != "pathfind"
                         or ra.get("path_len") == rb.get("path_len"))
            if lo > 0 and hi >= lo * 1.15:
                tail = " for the same route" if kind == "pathfind" and same_path else " on the same input"
                note = (f"{tracks[lo_i]['label']} used {hi / lo:.1f}× fewer "
                        f"{unit}{tail}")
            elif lo == hi:
                note = f"identical work: {_grp(lo)} {unit} each"
    return {"rows": rows, "note": note, "unit": unit}


# ---------------------------------------------------------------- timing

def plan_timing(n_events: int, rng: Rng) -> dict:
    run_dur = n_events / RATE_TARGET
    run_dur = max(RUN_MIN, min(RUN_MAX, run_dur))
    intro = round(rng.uniform(0.9, 1.2), 3)
    settle = round(rng.uniform(1.6, 2.2), 3)
    return {"intro": intro, "run_dur": round(run_dur, 3), "settle": settle}


def _clamp_timing(plan: dict, title_dur: float, outro_dur: float) -> dict:
    """Keep the whole reel inside [DUR_MIN, DUR_MAX] by moving the hold first
    (it costs nothing but a longer look at the final state) and only then the
    replay speed."""
    fixed = title_dur + outro_dur + plan["intro"]
    total = fixed + plan["run_dur"] + plan["settle"]
    if total < DUR_MIN:
        deficit = DUR_MIN - total
        stretch = min(deficit, max(0.0, RUN_STRETCH_MAX - plan["run_dur"]))
        plan["run_dur"] = round(plan["run_dur"] + stretch, 3)
        if deficit - stretch > 1e-9:
            plan["settle"] = round(plan["settle"] + deficit - stretch, 3)
    elif total > DUR_MAX:
        over = total - DUR_MAX
        shave = min(over, max(0.0, plan["settle"] - 1.2))
        plan["settle"] = round(plan["settle"] - shave, 3)
        over -= shave
        if over > 0:
            plan["run_dur"] = round(max(3.0, plan["run_dur"] - over), 3)
    plan["viz_dur"] = round(plan["intro"] + plan["run_dur"] + plan["settle"], 3)
    return plan


# ---------------------------------------------------------------- theme parts

def _music_params(theme: dict, rng: Rng) -> dict:
    mood = rng.choice(theme["music_moods"])
    m = MUSIC_MOODS[mood]
    return {
        "mood": mood,
        "root": rng.rand_int(43, 55),                      # MIDI: G2..G3 region
        "mode": rng.choice(m["modes"]),
        "tempo": rng.rand_int(*m["tempo"]),
        "density": round(rng.uniform(*m["density"]), 3),
        "seed": rng.rand_int(1, 2**31 - 1),
        "enabled": True,
    }


def _bg_params(theme: dict, rng: Rng) -> dict:
    src = theme["bg"]
    out = {"style": src["style"], "vignette": src.get("vignette", 0.3)}
    for key, val in src.items():
        if key in ("style", "vignette"):
            continue
        if isinstance(val, tuple):
            if all(isinstance(v, int) for v in val):
                out[key] = rng.rand_int(val[0], val[1])
            else:
                out[key] = round(rng.uniform(*val), 4)
        else:
            out[key] = val
    return out


# ---------------------------------------------------------------- build

def build_spec(scene: dict, seed: int | None = None, theme: str | None = None,
               music: bool = True) -> dict:
    errors = validate_scene(scene)
    if errors:
        raise ValueError("invalid scene:\n  " + "\n  ".join(errors))

    seed = new_seed() if seed is None else int(seed) & 0xFFFFFFFF
    rng = Rng(seed)

    theme_name = theme or rng.sub("theme").choice(list(THEMES))
    if theme_name not in THEMES:
        raise ValueError(f"unknown theme {theme_name!r} (have: {', '.join(THEMES)})")
    th = THEMES[theme_name]

    kind = scene["scene"]
    algo_list = resolve_algos(scene)
    run = build_run(kind, algo_list, resolve_params(scene), rng.sub("run"))

    r_time = rng.sub("timing")
    title_dur = round(2.8 + r_time.uniform(0.0, 0.4), 3)
    outro_dur = round(3.9 + r_time.uniform(0.0, 0.5), 3)
    plan = _clamp_timing(plan_timing(run["n_events"], r_time.sub("plan")),
                         title_dur, outro_dur)
    rate = run["n_events"] / plan["run_dur"] if plan["run_dur"] > 0 else 1.0

    for tr in run["tracks"]:
        tr["n"] = len(tr["events"])
        tr["end"] = round(tr["n"] / rate, 3)          # seconds into the replay
        tr["info"] = ALGO_INFO[kind][tr["algo"]].get("note", "")

    duration = round(title_dur + plan["viz_dur"] + outro_dur, 3)

    return {
        "algoreel": __version__,
        "seed": seed,
        "theme": theme_name,
        "scene": kind,
        "compare": len(run["tracks"]) > 1,
        "title": scene["title"],
        "takeaway": scene["takeaway"],
        "cta": scene.get("cta", "") or "",
        "kicker": (scene.get("kicker") or SCENE_KICKER[kind]),
        "source": scene.get("source", "") or "",
        "palette": build_palette(th["palette"], rng.sub("palette")),
        "fonts": {**rng.sub("fonts").choice(th["fonts"]), "title_case": th["title_case"]},
        "bg": _bg_params(th, rng.sub("bg")),
        "music": _music_params(th, rng.sub("music")) if music else {"enabled": False},
        "timeline": {"title_dur": title_dur, "viz_dur": plan["viz_dur"],
                     "outro_dur": outro_dur},
        "timing": {"intro": plan["intro"], "run_dur": plan["run_dur"],
                   "settle": plan["settle"], "rate": round(rate, 6)},
        "run": run,
        "stats": build_stats(kind, run["tracks"]),
        "duration": duration,
    }


def spec_summary(spec: dict) -> str:
    tracks = " vs ".join(t["label"] for t in spec["run"]["tracks"])
    return (f"scene={spec['scene']} [{tracks}] theme={spec['theme']} "
            f"seed={spec['seed']} n={spec['run']['size']} "
            f"events={spec['run']['n_events']} "
            f"rate={spec['timing']['rate']:.1f}/s duration={spec['duration']:.1f}s")
