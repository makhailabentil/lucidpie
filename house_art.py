"""
LucidPie / LucidNotes house art constants.

9. Original Field — fountain-pen observational ink on cream paper.
Balanced Field — Winsor & Newton midpoint watercolor (14–16 hues, 2 translucent glazes).
"""

from __future__ import annotations

# Cream paper — forced light inside boards so iPhone Safari dark mode never inverts contrast.
PAPER = "#FCFBF7"
INK = "#1E1B18"
CRIMSON = "#B0142C"

# Balanced Field sampled hues (hex without #) — midpoint richness.
BALANCED_FIELD_HEX = [
    "f6e6b8",  # warm wash / spotlight
    "fedc55",  # ochre / gold
    "b5ccf0",  # sky cobalt
    "f2ae6c",  # honey / skin warm
    "c0b6b4",  # soft grey
    "7d9fe9",  # bright cobalt
    "bd7744",  # terra
    "9c7a61",  # warm umber
    "7e7378",  # slate grey
    "4569ce",  # deep cobalt
    "4c6ba0",  # denim
    "48526a",  # charcoal blue
    "674c26",  # olive brown
    "483520",  # dark umber
    "19233e",  # near-black navy (wash, not ink)
    "1b1715",  # charcoal wash for hair / dark clothing
]

# Semantic tint aliases used by the live sketch engine.
TINT_ALIASES = {
    "pink": "f2ae6c",
    "blue": "7d9fe9",
    "green": "5d7e4f",
    "yellow": "fedc55",
    "purple": "4c6ba0",
    "orange": "bd7744",
    "teal": "4569ce",
    "ochre": "fedc55",
    "slate": "7e7378",
    "olive": "5d7e4f",
    "terra": "bd7744",
    "charcoal": "1b1715",
    "cobalt": "4569ce",
    "amber": "f2ae6c",
}

# Wash animation timing (seconds at 1x) — brisk diagonal painterly swipes.
WASH_PHASE_MIN_S = 3.5
WASH_PHASE_MAX_S = 4.5

# Thin-line vs broad-dark-fill separation (mirrors cm_plates.py).
THIN_LINE_MAX_PX = 5
NEAR_BLACK_LUMA = 34


def tint_to_rgb(name: str) -> tuple[int, int, int]:
    """Resolve a tint alias or hex string to an RGB triple."""
    key = (name or "").strip().lower().lstrip("#")
    hx = TINT_ALIASES.get(key, key if len(key) == 6 else "7d9fe9")
    try:
        return int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16)
    except ValueError:
        return 125, 159, 233
