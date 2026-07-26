"""The visual engines. A theme fixes the family (canvas background field, type
pair, music moods); the seed picks everything inside it — so one theme still
never renders the same reel twice.

Backgrounds stay quiet by design: the algorithm is the hero, and the role
colours (comparing / swapping / sorted / frontier / visited / path) have to read
against the field at every seed.
"""

from __future__ import annotations

THEMES: dict[str, dict] = {
    "terminal": {
        "label": "Terminal",
        "tagline": "phosphor black, monospace everything, scanline hum",
        "palette": {"recipe": "phosphor_dark", "bg_hue": (150, 210)},
        "fonts": [
            {"display": "JetBrains Mono", "body": "JetBrains Mono"},
            {"display": "Space Grotesk", "body": "JetBrains Mono"},
        ],
        "title_case": "upper",
        "bg": {"style": "grid", "scanlines": (0.035, 0.07), "grain": (0.04, 0.07),
               "vignette": 0.38, "glow": True},
        "music_moods": ["techy", "darksynth"],
    },
    "blueprint": {
        "label": "Blueprint",
        "tagline": "drafting indigo, cyan ink, fine construction grid",
        "palette": {"recipe": "blueprint_dark", "bg_hue": (206, 240)},
        "fonts": [
            {"display": "Space Grotesk", "body": "Inter"},
            {"display": "Space Grotesk", "body": "JetBrains Mono"},
        ],
        "title_case": "upper",
        "bg": {"style": "grid", "grain": (0.03, 0.06), "vignette": 0.30},
        "music_moods": ["spacey", "techy"],
    },
    "chalk": {
        "label": "Chalk Hall",
        "tagline": "warm lecture paper, graphite ink, dotted field",
        "palette": {"recipe": "chalk_light", "bg_hue": (32, 54)},
        "fonts": [
            {"display": "Fraunces", "body": "Inter"},
            {"display": "Playfair Display", "body": "Manrope"},
        ],
        "title_case": "normal",
        "bg": {"style": "dots", "grain": (0.07, 0.13), "vignette": 0.12},
        "music_moods": ["soft", "warm"],
    },
    "synth": {
        "label": "Synth Arcade",
        "tagline": "violet night, magenta/cyan pair, glowing cells",
        "palette": {"recipe": "synth_dark", "bg_hue": (262, 296)},
        "fonts": [
            {"display": "Manrope", "body": "Inter"},
            {"display": "Space Grotesk", "body": "Inter"},
        ],
        "title_case": "upper",
        "bg": {"style": "grid", "scanlines": (0.03, 0.06), "grain": (0.04, 0.08),
               "vignette": 0.42, "glow": True},
        "music_moods": ["darksynth", "playful"],
    },
}


def theme_names() -> list[str]:
    return list(THEMES)
