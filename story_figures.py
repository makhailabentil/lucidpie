"""Story pictures: the fun, colourful versions of plain lists, tables and cycles.

Every lesson, whatever the subject, gets a picture that is built piece by piece as the tutor talks (like the
balance in an algebra lesson): each card, stage, column or link is a "unit" the pen draws when its words are
said. Pictures are made of simple shapes, colour washes and small hand-drawn icons, all drawn by code (free,
no AI image).

Styles
    cards    a collection of things to know (the Bill of Rights, types of rock), with "collected" dots
    loop     a cycle drawn as a loop of stages with icons (water cycle, cell cycle, rock cycle)
    versus   two or three things side by side, a coloured badge per side (mitosis vs meiosis)
    chain    one thing leads to the next, cause to effect (causes of a war, how a bill becomes law)
    machine  what goes in, what happens, what comes out (photosynthesis, digestion, a function)

upgrade(visual, question) turns a plain visual (table, steps, cycle, labelled diagram) into one of these, so
every lesson is handled even when the lesson writer picks a plain picture.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:  # package or flat import
    from lucidpie.board_figures import L, MIN_SIZE, est_w, figure, ln, arr, ell, dot, edges, wash  # type: ignore
except Exception:  # noqa: BLE001
    from board_figures import L, MIN_SIZE, est_w, figure, ln, arr, ell, dot, edges, wash  # type: ignore

W = 1000  # every story picture is laid out 1000 wide; the board scales it to the page
TINTS = ["blue", "yellow", "pink", "green", "rose", "teal", "orange", "purple"]
INKS = {"blue": "blue", "yellow": "orange", "pink": "red", "green": "green", "rose": "red", "teal": "teal",
        "orange": "orange", "purple": "purple"}


class StoryError(ValueError):
    pass


# ---------------------------------------------------------------- small shapes
def IL(text: Any, x: float, y: float, size: float, align: str, maxW: float, color: Optional[str] = None) -> Dict[str, Any]:
    """A label that sits inside a shape: on a phone it gets smaller rather than run over the shape's lines."""
    it = L(text, x, y, size, align, maxW, color)
    it["maxW"] = round(max(24.0, maxW), 1)
    it["inside"] = True
    return it


def _gw(lines: Sequence[str], w: float) -> List[float]:
    """Room for each line of one name, in proportion to its length, so when a small screen makes them shrink, all
    the lines shrink together (not just the longest)."""
    return [w for _ in lines]  # the board sizes the lines of one name together


def unit(k: int) -> Dict[str, Any]:
    return {"t": "unit", "u": k}


def curve(pts: Sequence[Tuple[float, float]], closed: bool = False, tint: Optional[str] = None,
          color: Optional[str] = None) -> Dict[str, Any]:
    it: Dict[str, Any] = {"t": "curve", "pts": [[round(x, 1), round(y, 1)] for x, y in pts], "closed": closed}
    if tint:
        it["tint"] = tint
    if color:
        it["color"] = color
    return it


def rounded(x0: float, y0: float, x1: float, y1: float, r: float = 18) -> List[Tuple[float, float]]:
    pts: List[Tuple[float, float]] = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(4):
            a = math.radians(a0 + k * 30)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def tw(text: str, size: float) -> float:
    """How wide handwriting really is on the board, phone included (measured: ~4.6 units per letter per size;
    the figure helper's estimate is for layout boxes and runs ~40% narrow)."""
    return len(str(text or "")) * 4.6 * max(size, MIN_SIZE)


def wrap(text: str, size: float, width: float, lines: int = 2) -> List[str]:
    """Split text into at most `lines` balanced lines that fit `width` at `size` where they can (the split that
    keeps the widest line narrowest: "No unreasonable / searches", never "No / unreasonable searches")."""
    words = str(text or "").split()
    if not words:
        return []
    if tw(" ".join(words), size) <= width or lines < 2 or len(words) == 1:
        return [" ".join(words)]
    best: Optional[Tuple[float, List[str]]] = None
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        parts = [a, b]
        if lines > 2 and tw(b, size) > width:
            parts = [a] + wrap(b, size, width, lines - 1)
        w = max(tw(x, size) for x in parts)
        if best is None or w < best[0]:
            best = (w, parts)
    return best[1] if best else [" ".join(words)]


def _clip(s: Any, n: int) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).strip().strip("*_")
    return s if len(s) <= n else s[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- icons (drawn in a 64 x 64 box at x, y)
def _ic(x: float, y: float, s: float):
    return lambda px, py: (x + px * s, y + py * s)


def icon_items(name: str, x: float, y: float, size: float = 64, tint: str = "yellow") -> List[Dict[str, Any]]:
    """A small hand-drawn icon ("" draws nothing; unknown names get a star)."""
    if not name:
        return []
    s = size / 64.0
    P = _ic(x, y, s)
    c = lambda pts, closed=True, t=None: curve([P(*p) for p in pts], closed, t)  # noqa: E731
    E = lambda cx, cy, rx, ry=None, t=None: ell(*P(cx, cy), rx * s, (ry or rx) * s, tint=t)  # noqa: E731
    Ln = lambda a, b: ln(P(*a), P(*b))  # noqa: E731
    out: List[Dict[str, Any]] = []
    if name == "sun":
        out.append(E(32, 32, 14, t="yellow"))
        for k in range(8):
            a = k * math.pi / 4
            out.append(Ln((32 + 20 * math.cos(a), 32 + 20 * math.sin(a)), (32 + 29 * math.cos(a), 32 + 29 * math.sin(a))))
    elif name == "cloud":
        out.append(c([(10, 44), (8, 34), (16, 27), (24, 28), (28, 18), (40, 15), (49, 22), (52, 29), (59, 32), (58, 43)], True, "blue"))
    elif name == "rain":
        out.append(c([(12, 30), (12, 22), (20, 17), (28, 18), (33, 10), (45, 10), (51, 18), (57, 22), (56, 31)], True, "blue"))
        for dx in (18, 32, 46):
            out.append(Ln((dx, 40), (dx - 4, 50)))
            out.append(Ln((dx + 2, 52), (dx - 1, 59)))
    elif name == "drop":
        out.append(c([(32, 6), (44, 26), (48, 38), (44, 50), (32, 57), (20, 50), (16, 38), (20, 26)], True, "blue"))
    elif name == "wave":
        out.append(c([(4, 40), (14, 32), (24, 40), (34, 32), (44, 40), (54, 32), (62, 38), (62, 58), (4, 58)], True, "blue"))
    elif name == "mountain":
        out.append(c([(4, 56), (24, 16), (34, 32), (42, 22), (60, 56)], True, "green"))
        out.append(c([(19, 26), (24, 16), (29, 26), (24, 24)], True, "slate"))
    elif name == "snow":
        for k in range(3):
            a = k * math.pi / 3
            out.append(Ln((32 - 24 * math.cos(a), 32 - 24 * math.sin(a)), (32 + 24 * math.cos(a), 32 + 24 * math.sin(a))))
        out.append(E(32, 32, 5, t="blue"))
    elif name == "leaf":
        out.append(c([(10, 54), (14, 28), (30, 12), (56, 8), (52, 34), (38, 50)], True, "green"))
        out.append(Ln((10, 54), (44, 20)))
    elif name == "flame":
        out.append(c([(32, 4), (46, 24), (50, 40), (44, 54), (32, 60), (20, 54), (14, 40), (20, 30), (26, 36), (28, 20)], True, "orange"))
    elif name == "wind":
        out.append(c([(6, 24), (40, 24), (48, 18), (44, 10), (36, 14)], False))
        out.append(c([(6, 38), (52, 38), (60, 44), (54, 52), (46, 48)], False))
    elif name == "globe":
        out.append(E(32, 32, 26, t="blue"))
        out.append(c([(18, 18), (28, 22), (26, 32), (18, 36), (14, 28)], True, "green"))
        out.append(c([(38, 34), (48, 30), (52, 40), (42, 48)], True, "green"))
    elif name == "heart":
        out.append(c([(32, 56), (10, 34), (8, 20), (18, 10), (32, 18), (46, 10), (56, 20), (54, 34)], True, "rose"))
    elif name == "cell":
        out.append(E(32, 32, 27, 22, t="pink"))
        out.append(E(36, 30, 9, t="purple"))
    elif name == "atom":
        out.append(E(32, 32, 26, 9))
        out.append(curve([P(32 + 26 * math.cos(a) * math.cos(1.05) - 9 * math.sin(a) * math.sin(1.05),
                            32 + 26 * math.cos(a) * math.sin(1.05) + 9 * math.sin(a) * math.cos(1.05))
                          for a in [k * math.pi / 8 for k in range(17)]], False))
        out.append(E(32, 32, 5, t="rose"))
    elif name == "gear":
        pts = []
        for k in range(16):
            r = 27 if k % 2 == 0 else 20
            a = k * math.pi / 8
            pts.append((32 + r * math.cos(a), 32 + r * math.sin(a)))
        out.append(c(pts, True, "slate"))
        out.append(E(32, 32, 8))
    elif name == "bolt":
        out.append(c([(36, 4), (14, 36), (30, 36), (24, 60), (50, 24), (34, 24)], True, "yellow"))
    elif name == "scale":
        out.append(Ln((32, 8), (32, 54)))
        out.append(Ln((10, 16), (54, 16)))
        out.append(Ln((18, 56), (46, 56)))
        out.append(c([(4, 34), (10, 16), (16, 34)], False))
        out.append(c([(48, 34), (54, 16), (60, 34)], False))
        out.append(c([(4, 34), (16, 34), (10, 40)], True, "yellow"))
        out.append(c([(48, 34), (60, 34), (54, 40)], True, "yellow"))
    elif name == "scroll":
        out.append(c([(14, 10), (50, 10), (50, 54), (14, 54)], True, "yellow"))
        for yy in (22, 30, 38):
            out.append(Ln((20, yy), (44, yy)))
    elif name == "gavel":
        out.append(c([(14, 14), (34, 6), (40, 18), (20, 26)], True, "orange"))
        out.append(Ln((30, 18), (54, 52)))
        out.append(Ln((8, 58), (40, 58)))
    elif name == "shield":
        out.append(c([(32, 4), (54, 12), (52, 36), (32, 60), (12, 36), (10, 12)], True, "blue"))
        out.append(c([(22, 32), (30, 40), (44, 22)], False))
    elif name == "speech":
        out.append(c([(6, 10), (58, 10), (58, 42), (26, 42), (14, 56), (16, 42), (6, 42)], True, "yellow"))
    elif name == "person":
        out.append(E(32, 16, 10, t="pink"))
        out.append(c([(12, 60), (16, 36), (32, 30), (48, 36), (52, 60)], True, "blue"))
    elif name == "people":
        out.append(E(22, 18, 8, t="pink"))
        out.append(E(44, 18, 8, t="yellow"))
        out.append(c([(6, 58), (10, 36), (22, 30), (34, 36), (36, 58)], True, "blue"))
        out.append(c([(30, 58), (32, 36), (44, 30), (56, 36), (60, 58)], True, "green"))
    elif name == "house":
        out.append(c([(8, 30), (32, 8), (56, 30)], False))
        out.append(c([(14, 28), (50, 28), (50, 58), (14, 58)], True, "orange"))
        out.append(c([(28, 58), (28, 42), (38, 42), (38, 58)], True, "yellow"))
    elif name == "book":
        out.append(c([(6, 14), (30, 18), (30, 58), (6, 54)], True, "blue"))
        out.append(c([(34, 18), (58, 14), (58, 54), (34, 58)], True, "blue"))
    elif name == "bulb":
        out.append(c([(32, 4), (48, 14), (50, 28), (42, 40), (40, 48), (24, 48), (22, 40), (14, 28), (16, 14)], True, "yellow"))
        out.append(Ln((26, 54), (38, 54)))
        out.append(Ln((28, 60), (36, 60)))
    elif name == "coin":
        out.append(E(32, 32, 24, t="yellow"))
        out.append(c([(40, 22), (34, 19), (27, 20), (24, 25), (27, 30), (32, 32), (38, 35), (40, 40), (36, 45), (29, 45), (23, 42)], False, None))
        out.append(Ln((32, 14), (32, 50)))
    elif name == "chart":
        out.append(Ln((8, 8), (8, 56)))
        out.append(Ln((8, 56), (58, 56)))
        for i, hgt in enumerate((14, 26, 38)):
            x0 = 16 + i * 14
            out.append(c([(x0, 56), (x0, 56 - hgt), (x0 + 10, 56 - hgt), (x0 + 10, 56)], True, ["green", "yellow", "rose"][i]))
    elif name == "clock":
        out.append(E(32, 32, 26, t="yellow"))
        out.append(Ln((32, 32), (32, 14)))
        out.append(Ln((32, 32), (46, 38)))
    elif name == "flag":
        out.append(Ln((12, 6), (12, 60)))
        out.append(c([(12, 8), (54, 12), (46, 22), (54, 32), (12, 30)], True, "rose"))
    elif name == "sword":
        out.append(Ln((10, 54), (50, 10)))
        out.append(Ln((14, 40), (24, 50)))
        out.append(c([(46, 8), (56, 4), (52, 14)], True, "slate"))
    elif name == "crown":
        out.append(c([(6, 50), (10, 16), (22, 34), (32, 10), (42, 34), (54, 16), (58, 50)], True, "yellow"))
    elif name == "lock":
        out.append(c([(18, 28), (18, 18), (24, 8), (40, 8), (46, 18), (46, 28)], False))
        out.append(c([(10, 28), (54, 28), (54, 58), (10, 58)], True, "yellow"))
    elif name == "search":
        out.append(E(26, 26, 18, t="blue"))
        out.append(Ln((40, 40), (58, 58)))
    elif name == "factory":
        out.append(c([(6, 58), (6, 30), (22, 40), (22, 30), (38, 40), (38, 14), (50, 14), (50, 58)], True, "slate"))
    elif name == "apple":
        out.append(c([(32, 16), (46, 12), (56, 24), (54, 44), (42, 58), (32, 54), (22, 58), (10, 44), (8, 24), (18, 12)], True, "rose"))
        out.append(Ln((32, 16), (36, 4)))
    elif name == "eye":
        out.append(c([(4, 32), (18, 18), (32, 14), (46, 18), (60, 32), (46, 46), (32, 50), (18, 46)], True, "blue"))
        out.append(E(32, 32, 8, t="slate"))
    elif name == "check":
        out.append(E(32, 32, 26, t="green"))
        out.append(c([(18, 32), (28, 42), (46, 22)], False))
    elif name == "cross":
        out.append(E(32, 32, 26, t="rose"))
        out.append(Ln((20, 20), (44, 44)))
        out.append(Ln((44, 20), (20, 44)))
    elif name == "up":
        out.append(c([(32, 6), (54, 30), (40, 30), (40, 58), (24, 58), (24, 30), (10, 30)], True, "orange"))
    elif name == "down":
        out.append(c([(32, 58), (54, 34), (40, 34), (40, 6), (24, 6), (24, 34), (10, 34)], True, "blue"))
    elif name == "bubbles":
        out.append(E(22, 40, 14, t="blue"))
        out.append(E(42, 22, 11, t="teal"))
        out.append(E(46, 48, 8, t="blue"))
    elif name == "key":
        out.append(E(18, 32, 12, t="yellow"))
        out.append(Ln((30, 32), (58, 32)))
        out.append(Ln((50, 32), (50, 42)))
        out.append(Ln((56, 32), (56, 40)))
    elif name == "dna":
        pts1 = [P(18 + 14 * math.sin(k / 4), 4 + k * 3.5) for k in range(17)]
        pts2 = [P(46 - 14 * math.sin(k / 4), 4 + k * 3.5) for k in range(17)]
        out.append(curve(pts1, False))
        out.append(curve(pts2, False))
        for k in (2, 6, 10, 14):
            out.append(ln(pts1[k], pts2[k]))
    elif name == "bank":  # a bank: roof, columns, step
        out.append(c([(6, 22), (32, 6), (58, 22)], True, tint if tint != "yellow" else "orange"))
        for cx in (14, 26, 38, 50):
            out.append(Ln((cx, 26), (cx, 50)))
        out.append(c([(4, 52), (60, 52), (60, 58), (4, 58)], True, None))
    elif name == "shop":  # a shop front with a striped awning and a door
        out.append(c([(8, 26), (56, 26), (56, 58), (8, 58)], True, None))
        out.append(c([(4, 12), (60, 12), (60, 26), (4, 26)], True, "rose"))
        for ax in (18, 32, 46):
            out.append(Ln((ax, 12), (ax, 26)))
        out.append(c([(26, 40), (38, 40), (38, 58), (26, 58)], True, "blue"))
    elif name == "briefcase":  # work, a job
        out.append(c([(6, 22), (58, 22), (58, 54), (6, 54)], True, "orange"))
        out.append(c([(24, 22), (24, 14), (40, 14), (40, 22)], False, None))
        out.append(Ln((6, 36), (58, 36)))
    elif name == "crash":  # a line going up, then plunging
        out.append(Ln((6, 6), (6, 58)))
        out.append(Ln((6, 58), (60, 58)))
        out.append(c([(10, 40), (20, 30), (28, 34), (38, 16), (44, 48)], False, None))
        out.append(c([(38, 46), (44, 50), (48, 42)], False, None))
    elif name == "cart":  # spending, buying
        out.append(c([(4, 12), (14, 12), (20, 44), (52, 44), (58, 20), (16, 20)], False, None))
        out.append(E(24, 52, 5, t="slate"))
        out.append(E(48, 52, 5, t="slate"))
    elif name == "spark":  # a little twinkle (nothing else fits, but every box gets a picture)
        out.append(c([(32, 6), (37, 27), (58, 32), (37, 37), (32, 58), (27, 37), (6, 32), (27, 27)], True, tint if tint != "yellow" else "orange"))
    else:  # star
        pts = []
        for k in range(10):
            r = 28 if k % 2 == 0 else 12
            a = -math.pi / 2 + k * math.pi / 5
            pts.append((32 + r * math.cos(a), 33 + r * math.sin(a)))
        out.append(c(pts, True, tint or "yellow"))
    return out


# keyword -> icon. The first matching word in the item (then the lesson question) picks the icon.
_ICON_WORDS: List[Tuple[str, str]] = [
    (r"crash|collaps|plung|recession|slump|bank run|panic selling|stock market", "crash"),
    (r"speedy|prompt|quick|fast|delay", "clock"),
    (r"committee|panel|council|board\b|delegat", "people"),
    (r"review|check|examin|inspect|audit", "search"),
    (r"chamber|senate|congress|capitol|legislat|parliament|house of", "bank"),
    (r"banks?\b|banking|loans?\b|deposit|savings|credit|debt|lend", "bank"),
    (r"business|shops?\b|store|compan|firms?\b|retail|closure|closing|bankrupt", "shop"),
    (r"jobs?\b|unemploy|employ|workers?\b|workforce|labou?r\b|career|hiring|layoff|occupation", "briefcase"),
    (r"spend|buy|consum|purchas|shopping|goods|customer", "cart"),
    (r"evaporat|heat|warm|hot|temperature|fire|burn|combust|flame|exotherm", "flame"),
    (r"sun|solar|light energy|sunlight|daylight", "sun"),
    (r"condens|cloud|vapou?r|fog", "cloud"),
    (r"precipitat|rain|storm|hail", "rain"),
    (r"snow|ice|freez|cold|glacier", "snow"),
    (r"collect|ocean|sea\b|seas\b|lake|river|runoff|wave|tide|groundwater", "wave"),
    (r"water|drop|liquid|h2o|transpir|infiltrat", "drop"),
    (r"mountain|rock|erosion|volcano|magma|sediment|crust|plate", "mountain"),
    (r"wind|air\b|breath|atmosphere|pressure", "wind"),
    (r"leaf|plant|tree|chlorophyll|photosynth|seed|flower|root|crop", "leaf"),
    (r"earth|world|global|planet|continent|country|geograph|trade", "globe"),
    (r"heart|blood|love|pump|pulse", "heart"),
    (r"dna|gene|chromosom|helix|replicat|heredit|allele", "dna"),
    (r"cell|mitosis|meiosis|nucleus|organelle|bacteri|tissue", "cell"),
    (r"co2|o2\b|oxygen|carbon dioxide|hydrogen|nitrogen|gas|bubble", "bubbles"),
    (r"atom|electron|proton|neutron|ions?\b|molecul|element|isotope|bond", "atom"),
    (r"energy|electric|current|volt|power|charge|bolt|lightning|atp", "bolt"),
    (r"machine|engine|process|system|function|mechan|enzyme|gear|step", "gear"),
    (r"speech|speak|religion|press|express|petition|assembl|debate|argument|opinion|voice", "speech"),
    (r"jury|juries|civil|peers", "people"),
    (r"cruel|punish|prison|jail|bail|cage|captiv|slave", "lock"),
    (r"states?\b|reserved|federal", "flag"),
    (r"quarter|house|home|property|land|shelter", "house"),
    (r"arms|weapon|war|battle|army|militia|soldier|fight|conflict|military|massacre|siege|invasion|attack|lexington|concord|yorktown", "sword"),
    (r"protest|boycott|party|riot|rally|strike|march|revolt|rebellion|uprising", "people"),
    (r"acts?\b|treaty|decree|proclamation|repeal", "scroll"),
    (r"search|seizure|privacy|warrant|investigat", "search"),
    (r"trial|court|jury|judge|crime|criminal|justice|law|legal|due process|punish", "gavel"),
    (r"fair\b|equal|justice|rights\b|vote", "scale"),
    (r"protect|defen|secur|safe|immun|shield", "shield"),
    (r"constitution|document|treaty|bill|amendment|charter|declaration|letter|essay|text|write|writing", "scroll"),
    (r"state|federal|nation|government|congress|president|power|country|independen|revolution", "flag"),
    (r"king|queen|crown|monarch|empire|royal|tax|colon", "crown"),
    (r"people|citizen|population|society|community|group|family|individual", "people"),
    (r"person|human|body|you\b|someone|character|author|reader", "person"),
    (r"book|learn|read|study|story|novel|poem|grammar|verb|noun|word|language|sentence", "book"),
    (r"idea|think|brain|mind|theory|hypothes|insight|creat", "bulb"),
    (r"money|price|cost|profit|income|tax|market|econom|demand|supply|wage|bank|interest|budget", "coin"),
    (r"graph|chart|data|statistic|growth|increase|rate|percent|trend", "chart"),
    (r"time|clock|year|age|era|century|period|history|date", "clock"),
    (r"factory|industr|manufactur|produc|pollut", "factory"),
    (r"food|eat|digest|nutri|sugar|glucose|apple|meal|stomach", "apple"),
    (r"see|eye|vision|observ|look", "eye"),
    (r"rise|increase|up\b|grow|more|higher", "up"),
    (r"fall|decrease|down\b|drop|less|lower|decline", "down"),
]


def pick_icon(text: str, used: Optional[set] = None) -> str:
    """An icon for an item: words are matched from their start ("religion" is not an "ion")."""
    t = str(text or "").lower()
    res = [(re.compile(r"\b(?:" + pat + ")"), name) for pat, name in _ICON_WORDS]
    for rx, name in res:
        if rx.search(t) and (used is None or name not in used):
            return name
    for rx, name in res:
        if rx.search(t):
            return name
    return ""  # nothing fits: no icon (a random star or bulb is noise)


# ---------------------------------------------------------------- styles
def cards_layout(items: Sequence[Dict[str, Any]]) -> Tuple[int, int]:
    """(columns, cards per picture): three across when every note fits two lines that narrow, else two; never
    more than two rows (a taller picture is shrunk to fit the page and its print can't shrink with it)."""
    cw3 = (W - 2 * 26) / 3
    if len(items) in (2, 4):
        return 2, 4
    def title_fits(t: str) -> bool:
        t = _clip(t, 28)
        if len(t) <= 4:
            return True  # a number or short code, written big
        return all(tw(x, MIN_SIZE) <= cw3 - 104 for x in wrap(t, MIN_SIZE, cw3 - 104, 2))
    # (a shared first word, "Amendment 1..6", moves to the picture's title: only what differs is in the card)
    names = [str(i.get("title") or "").strip() for i in items]
    if len({x.split(" ", 1)[0].lower() for x in names}) == 1 and all(" " in x for x in names):
        names = [x.split(" ", 1)[1] for x in names]
    fits3 = all(len(wrap(_clip(i.get("note") or "", 64), MIN_SIZE, cw3 - 28, 2)) <= 2
                and all(tw(x, MIN_SIZE) <= cw3 - 22 for x in wrap(_clip(i.get("note") or "", 64), MIN_SIZE, cw3 - 28, 2))
                for i in items) and all(title_fits(t) for t in names)
    cols = 3 if fits3 else 2
    return cols, 2 * cols


def cards(items: Sequence[Dict[str, Any]], *, start: int = 0, total: Optional[int] = None,
          title: str = "", cols: Optional[int] = None) -> Dict[str, Any]:
    """A collection to know, as cards: a coloured header with an icon and a name, a short note under it. A row of
    "collected" dots on top fills in as each card is drawn (with a star when the set is complete)."""
    items = [i for i in items if str(i.get("title") or "").strip()][:6]
    if len(items) < 2 and not (total and total > 1):
        raise StoryError("cards need at least 2 items")
    n = len(items)
    if not n:
        raise StoryError("no cards")
    total = max(total or n, start + n)
    # "Amendment 1 ... Amendment 6": the shared word titles the picture; each card keeps what differs, big.
    names = [str(i["title"]).strip() for i in items]
    firsts = {x.split(" ", 1)[0].lower() for x in names}
    if not title and len(firsts) == 1 and all(" " in x for x in names) and all(len(x.split(" ", 1)[1]) <= 12 for x in names):
        title = names[0].split(" ", 1)[0] + ("s" if not names[0].split(" ", 1)[0].endswith("s") else "")
        items = [dict(i, title=x.split(" ", 1)[1]) for i, x in zip(items, names)]
    if cols is None:
        cols = cards_layout(items)[0]
    if math.ceil(n / max(1, cols)) > 2:
        cols = 3  # never three rows: a taller picture gets shrunk and its print can't shrink with it
    cols = min(cols, max(2, n)) if n > 1 else 1
    gap = 26
    cw = (W - gap * (cols - 1)) / cols if cols > 1 else W * 0.5
    head, body = 96, 128
    ch = head + body
    top = 62
    rows = math.ceil(n / cols)
    H = top + rows * ch + (rows - 1) * gap + 8
    out: List[Dict[str, Any]] = []
    # one row on top: the set's name on the left, "collected" dots on the right (all of the set, the ones in
    # earlier pictures already full)
    dr = 13
    dgap = min(42, (W * (0.55 if title else 0.9)) / max(1, total))
    dx1 = W - 30 - 40
    dx0 = dx1 - (total - 1) * dgap if title else W / 2 - (total - 1) * dgap / 2
    dy = 26
    if title:
        out.append(L(_clip(title, 26), 0, dy + 14, 5.4, "left", W * 0.4, "purple"))
    for k in range(total):
        out.append(ell(dx0 + k * dgap, dy, dr, tint=("green" if k < start else None)))
    x_off = 0 if cols > 1 else (W - cw) / 2
    used: set = set()
    boxes: List[List[float]] = []
    for k, it in enumerate(items):
        r, c = divmod(k, cols)
        x0 = x_off + c * (cw + gap)
        y0 = top + r * (ch + gap)
        tint = TINTS[(start + k) % len(TINTS)]
        out.append(unit(k))
        out.extend(edges([(x0, y0), (x0 + cw, y0), (x0 + cw, y0 + ch), (x0, y0 + ch)], True))
        out.append(wash([(x0 + 4, y0 + 4), (x0 + cw - 4, y0 + 4), (x0 + cw - 4, y0 + head), (x0 + 4, y0 + head)], tint))
        out.append(ln((x0, y0 + head), (x0 + cw, y0 + head)))
        name = str(it.get("icon") or pick_icon(f"{it.get('title')} {it.get('note', '')}", used)) or "spark"
        used.add(name)
        out.extend(icon_items(name, x0 + 12, y0 + 12, 72, tint))
        tt = _clip(it["title"], 28)
        room = cw - (104 if name else 28)
        tx = x0 + (94 + (cw - 100) / 2 if name else cw / 2)
        ts = 6.4 if len(tt) <= 4 else (5.0 if tw(tt, 5.0) <= 2 * room else MIN_SIZE)
        tl = wrap(tt, ts, room, 2) if ts < 6 else [tt]
        for j, t in enumerate(tl):
            out.append(IL(t, tx, y0 + (head / 2 + (20 if ts > 6 else 14) if len(tl) == 1 else 40 + j * 42), ts, "center", _gw(tl, room)[j]))
        note = _clip(it.get("note") or "", 64)
        if note:
            nl = wrap(note, MIN_SIZE, cw - 28, 2)
            for j, t in enumerate(nl):
                yy = y0 + head + (body / 2 + 14 if len(nl) == 1 else 46 + j * 46)
                out.append(IL(t, x0 + cw / 2, yy, MIN_SIZE, "center", _gw(nl, cw - 24)[j]))
        out.append(ell(dx0 + (start + k) * dgap, dy, dr, tint="green"))  # collected
        boxes.append([x0, y0, x0 + cw, y0 + ch])
    if start + n >= total and total >= 3:
        out.extend(icon_items("star", dx0 + (total - 1) * dgap + 20, dy - 22, 44, "yellow"))
    fig = figure("cards", W, H, out)
    fig["unit_keys"] = [f"{i['title']} {i.get('note', '')}" for i in items]
    fig["boxes"] = boxes
    return fig


def loop(stages: Sequence[Dict[str, Any]], *, title: str = "") -> Dict[str, Any]:
    """A cycle as a loop: each stage a coloured circle with an icon and its name, arrows carrying on to the next,
    drawn stage by stage, and the last arrow closing the loop back to the start."""
    stages = [s for s in stages if str(s.get("name") or "").strip()][:6]
    n = len(stages)
    if n < 3:
        raise StoryError("a loop needs 3+ stages")
    H = 520
    cx, cy, rx, ry = W / 2, H / 2 + 6, 400, 150
    R = 62
    off = -math.pi / 2 + (math.pi / n if n % 2 == 0 else 0)  # no stage sits level with the centre: names go above/below
    pos = [(cx + rx * math.cos(off + k * 2 * math.pi / n), cy + ry * math.sin(off + k * 2 * math.pi / n)) for k in range(n)]
    out: List[Dict[str, Any]] = []
    if title:
        out.append(L(_clip(title, 26), cx, cy + 12, 5.2, "center", 300, "purple"))
    used: set = set()

    def link(a: int, b: int) -> Dict[str, Any]:
        (x0, y0), (x1, y1) = pos[a], pos[b]
        d = math.hypot(x1 - x0, y1 - y0) or 1
        ux, uy = (x1 - x0) / d, (y1 - y0) / d
        return arr((x0 + ux * (R + 12), y0 + uy * (R + 12)), (x1 - ux * (R + 14), y1 - uy * (R + 14)), "blue", bend=0.18, head=16)

    for k, s in enumerate(stages):
        out.append(unit(k))
        if k:
            out.append(link(k - 1, k))
        x, y = pos[k]
        tint = TINTS[k % len(TINTS)]
        out.append(ell(x, y, R, tint=tint))
        name = str(s.get("icon") or pick_icon(f"{s.get('name')} {s.get('note', '')}", used))
        if not name and any(pick_icon(f"{o.get('name')} {o.get('note', '')}") for o in stages):
            name = "spark"  # the other stages have pictures: this one gets one too
        used.add(name)
        if name:
            out.extend(icon_items(name, x - 39, y - 39, 78, tint))
        else:
            out.append(IL(str(k + 1), x, y + 22, 6.4, "center", 80))
        # the name sits outside the loop, away from the arrows: above the top stage, below the bottom one,
        # beside the ones on the left and right
        out.append(L(_clip(s["name"], 22), x, (y - R - 18) if y < cy - 1 else (y + R + 48), 5.2, "center", 380, INKS.get(tint)))
    out.append(link(n - 1, 0))  # round again
    fig = figure("loop", W, H, out)
    fig["unit_keys"] = [str(s["name"]) for s in stages]
    fig["boxes"] = [[x - R, y - R, x + R, y + R] for x, y in pos]
    return fig


def versus(columns: Sequence[str], rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Two or three things side by side: a coloured badge with an icon for each, then each point compared row by
    row (a tick or cross for yes/no answers)."""
    cols = [_clip(c, 22) for c in columns if str(c or "").strip()][:3]
    rows = [r for r in rows if any(str(v).strip() for v in (r.get("values") or []))][:6]
    if len(cols) < 2 or not rows:
        raise StoryError("versus needs 2-3 sides and some rows")
    nc = len(cols)
    has_label = any(str(r.get("label") or "").strip() for r in rows)
    lw = 290 if has_label else 0
    cw = (W - lw - 16 * (nc - 1)) / nc
    bh = 92

    def row_lines(r: Dict[str, Any]) -> int:
        vals = [str(v) for v in (r.get("values") or [])]
        n_ = [len(wrap(_clip(v, 48), 5.2 if len(v.strip()) <= 6 else 4.4, cw - 24, 2)) for v in vals] or [1]
        if has_label:
            n_.append(len(wrap(_clip(r.get("label") or "", 34), MIN_SIZE, lw - 20, 2)))
        return max(n_)
    rhs = [76 if row_lines(r) <= 1 else 132 for r in rows]
    H = bh + 18 + sum(rhs) + 10
    out: List[Dict[str, Any]] = []
    used: set = set()
    for j, c in enumerate(cols):
        x0 = lw + j * (cw + 16)
        tint = ["blue", "rose", "green"][j]
        shape = rounded(x0, 0, x0 + cw, bh, 26)
        out.append(curve(shape, True, tint))
        name = pick_icon(c, used)
        used.add(name)
        out.extend(icon_items(name, x0 + 14, 14, 62, tint))
        cx_ = x0 + (86 + (cw - 96) / 2 if name else cw / 2)
        out.append(IL(c, cx_, bh / 2 + 12, 5.0, "center", cw - (96 if name else 24)))
    y = bh + 18
    out.insert(0, unit(0))
    boxes: List[List[float]] = [[lw, 0, W, bh]]
    for i, r in enumerate(rows):
        rh = rhs[i]
        boxes.append([0, y - 4, W, y + rh - 6])
        out.append(unit(i + 1))
        if has_label:
            ll = wrap(_clip(r.get("label") or "", 34), MIN_SIZE, lw - 20, 2)
            for k, t in enumerate(ll):
                out.append(L(t, 0, y + (rh / 2 + 10 if len(ll) == 1 else 44 + k * 52), MIN_SIZE, "left", lw - 14, "purple"))
        for j in range(nc):
            vals = list(r.get("values") or [])
            v = str(vals[j]) if j < len(vals) else ""
            x0 = lw + j * (cw + 16)
            low = v.strip().lower()
            if low in ("yes", "y", "true", "✓", "✔", "x̶"):
                out.extend(icon_items("check", x0 + cw / 2 - 22, y + rh / 2 - 22, 44))
            elif low in ("no", "n", "false", "✗", "✘", "none"):
                out.extend(icon_items("cross", x0 + cw / 2 - 22, y + rh / 2 - 22, 44))
            elif v.strip():
                vs = 5.2 if len(v.strip()) <= 6 else 4.4
                lines = wrap(_clip(v, 48), vs, cw - 24, 2)
                for k, t in enumerate(lines):
                    out.append(IL(t, x0 + cw / 2, y + (rh / 2 + 12 if len(lines) == 1 else 44 + k * 52), vs, "center", _gw(lines, cw - 12)[k],
                                 ["blue", "red", "green"][j]))
        y += rh
        if i < len(rows) - 1:
            out.append({"t": "dashed", "a": [10, y - 2], "b": [W - 10, y - 2]})
    fig = figure("versus", W, H, out)
    fig["boxes"] = boxes
    fig["unit_keys"] = [" ".join(cols)] + [str(r.get("label") or " ".join(map(str, r.get("values") or []))) for r in rows]
    return fig


def chain(items: Sequence[Dict[str, Any]], *, start: int = 0) -> Dict[str, Any]:
    """One thing leads to the next: numbered, tinted dominoes with an icon, linked by arrows, two or three to a row
    and snaking back (left to right, then the next row)."""
    items = [i for i in items if str(i.get("title") or "").strip()][:6]
    n = len(items)
    if n < 2:
        raise StoryError("a chain needs 2+ links")
    per = 3 if n in (3, 5, 6) else 2
    gap_x, gap_y = 70, 56
    bw = (W - gap_x * (per - 1)) / per
    bh = 176
    rows = math.ceil(n / per)
    H = rows * bh + (rows - 1) * gap_y + 10
    out: List[Dict[str, Any]] = []
    used: set = set()
    boxes = []
    for k, it in enumerate(items):
        r, c = divmod(k, per)
        if r % 2:
            c = per - 1 - c
        x0 = c * (bw + gap_x)
        y0 = r * (bh + gap_y)
        boxes.append((x0, y0))
        out.append(unit(k))
        if k:
            px, py = boxes[k - 1]
            if r == (k - 1) // per and x0 > px:
                out.append(arr((px + bw + 8, py + bh / 2), (x0 - 8, y0 + bh / 2), "orange", 0, 16))
            elif r == (k - 1) // per:
                out.append(arr((px - 8, py + bh / 2), (x0 + bw + 8, y0 + bh / 2), "orange", 0, 16))
            else:
                out.append(arr((px + bw / 2, py + bh + 6), (x0 + bw / 2, y0 - 6), "orange", 0, 16))
        tint = TINTS[(start + k) % len(TINTS)]
        tilt = 5 if k % 2 else -5
        shape = [(x0 + tilt, y0), (x0 + bw + tilt, y0 + 3), (x0 + bw - tilt, y0 + bh), (x0 - tilt, y0 + bh - 3)]
        out.extend(edges(shape, True))
        out.append(wash(shape, tint))
        out.append(ell(x0 + 34, y0 + 34, 24, tint="yellow" if tint != "yellow" else "orange"))
        out.append(IL(str(start + k + 1), x0 + 34, y0 + 49, 4.8, "center", 40))
        name = str(it.get("icon") or pick_icon(f"{it.get('title')} {it.get('note', '')}", used)) or "spark"
        used.add(name)
        out.extend(icon_items(name, x0 + bw - 70, y0 + 8, 54, tint))
        tl = wrap(_clip(it["title"], 44), 4.6, bw - 56, 2)
        for j, t in enumerate(tl):
            out.append(IL(t, x0 + bw / 2, y0 + (116 if len(tl) == 1 else 104 + j * 42), 4.6, "center", _gw(tl, bw - 44)[j]))
    fig = figure("chain", W, H, out)
    fig["unit_keys"] = [str(i["title"]) for i in items]
    fig["boxes"] = [[x0, y0, x0 + bw, y0 + bh] for x0, y0 in boxes]
    return fig


def machine(inputs: Sequence[str], name: str, outputs: Sequence[str]) -> Dict[str, Any]:
    """What goes in, what happens, what comes out: inputs on the left with arrows into a big rounded box with a
    gear, outputs leaving on the right. Drawn in, then the box, then out."""
    ins = [_clip(i, 22) for i in inputs if str(i or "").strip()][:4]
    outs = [_clip(o, 22) for o in outputs if str(o or "").strip()][:4]
    if not ins or not outs or not str(name or "").strip():
        raise StoryError("a machine needs inputs, a name and outputs")
    rowh = 86
    H = max(260, rowh * max(len(ins), len(outs)) + 40)
    bx0, bx1 = 320, 680
    out: List[Dict[str, Any]] = []
    keys: List[str] = []
    used: set = set()
    mboxes: List[List[float]] = []

    def side(labels: List[str], left: bool, k0: int) -> int:
        k = k0
        n = len(labels)
        for i, t in enumerate(labels):
            y = H / 2 + (i - (n - 1) / 2) * rowh
            out.append(unit(k))
            nm = pick_icon(t, used)
            used.add(nm)
            if left:
                out.extend(icon_items(nm, 0, y - 28, 56, TINTS[i % 8]))
                out.append(IL(t, 66 if nm else 10, y + 10, MIN_SIZE, "left", 176 if nm else 226))
                out.append(arr((252, y), (bx0 - 10, H / 2 + (y - H / 2) * 0.4), "blue", 0, 14))
            else:
                out.append(arr((bx1 + 10, H / 2 + (y - H / 2) * 0.4), (748, y), "green", 0, 14))
                out.extend(icon_items(nm, W - 56, y - 28, 56, TINTS[(i + 3) % 8]))
                out.append(IL(t, W - 66 if nm else W - 10, y + 10, MIN_SIZE, "right", 176 if nm else 226))
            keys.append(t)
            mboxes.append([0, y - 34, 250, y + 34] if left else [W - 250, y - 34, W, y + 34])
            k += 1
        return k

    k = side(ins, True, 0)
    out.append(unit(k))
    shape = rounded(bx0, H / 2 - 110, bx1, H / 2 + 110, 34)
    out.append(curve(shape, True, "yellow"))
    out.extend(icon_items("gear", (bx0 + bx1) / 2 - 36, H / 2 - 96, 72, "slate"))
    nl = wrap(_clip(name, 40), 4.6, bx1 - bx0 - 40, 2)
    for j, t in enumerate(nl):
        out.append(IL(t, (bx0 + bx1) / 2, H / 2 + (40 if len(nl) == 1 else 20 + j * 46), 4.6, "center", _gw(nl, bx1 - bx0 - 40)[j]))
    keys.append(str(name))
    mboxes.append([bx0, H / 2 - 110, bx1, H / 2 + 110])
    side(outs, False, k + 1)
    fig = figure("machine", W, H, out)
    fig["unit_keys"] = keys
    fig["boxes"] = mboxes
    fig["n_in"] = len(ins)
    return fig


def _year(when: Any) -> Optional[float]:
    t = str(when or "")
    m = re.search(r"(\d{1,4})", t)
    if not m:
        return None
    y = float(m.group(1))
    return -y if re.search(r"\b(BCE?|B\.C\.)", t, re.I) else y


def in_time_order(evs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Earliest on the left. Only reordered when every date has a year in it (a list of stages keeps its order)."""
    ys = [_year(e.get("when")) for e in evs]
    if any(y is None for y in ys):
        return evs
    return [e for _, _, e in sorted(zip(ys, range(len(evs)), evs), key=lambda z: (z[0], z[1]))]


def timeline(events: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Events in time order on a line: a coloured pin with an icon for each, pinned one by one as the tutor
    gets to them. Labels take turns above and below the line so each has room for its words."""
    evs = [e for e in events if isinstance(e, dict) and str(e.get("label") or "").strip()][:6]
    n = len(evs)
    if n < 2:
        raise StoryError("a timeline needs 2+ events")
    evs = in_time_order(evs)
    alt = n >= 4
    lw = min(300.0, (W - 40) / (n / 2 if alt else n) - 16)  # room for each label
    edge = min(lw / 2, (W - 40) / (2 * n)) + 10
    xs = [edge + (W - 2 * edge) * (k / (n - 1)) for k in range(n)]
    ly = 250 if alt else 150
    H = ly + 190
    out: List[Dict[str, Any]] = [arr((4, ly), (W - 4, ly), None, 0, 16)]
    used: set = set()
    boxes = []
    for k, e in enumerate(evs):
        x = xs[k]
        tint = TINTS[k % len(TINTS)]
        up = alt and k % 2 == 1
        out.append(unit(k))
        out.append(ell(x, ly, 26, tint=tint))
        name = pick_icon(str(e.get("label")), used)
        if name:
            used.add(name)
            out.extend(icon_items(name, x - 20, ly - 20, 40, tint))
        lines = wrap(_clip(e.get("label"), 40), MIN_SIZE, lw - 10, 2)
        when = _clip(e.get("when") or "", 12)
        ink = INKS.get(tint) or "red"
        if up:
            out.append(ln((x, ly - 28), (x, ly - 40)))
            top = ly - 60 - 46 * len(lines)
            out.append(IL(when, x, top - 8, 5.0, "center", lw, ink))
            for j, t in enumerate(lines):
                out.append(IL(t, x, top + 44 + j * 46, MIN_SIZE, "center", _gw(lines, lw)[j]))
            boxes.append([x - lw / 2, top - 50, x + lw / 2, ly + 30])
        else:
            out.append(IL(when, x, ly - 46, 5.0, "center", lw, ink))
            for j, t in enumerate(lines):
                out.append(IL(t, x, ly + 74 + j * 46, MIN_SIZE, "center", _gw(lines, lw)[j]))
            boxes.append([x - lw / 2, ly - 90, x + lw / 2, ly + 74 + 46 * len(lines)])
    fig = figure("timeline_story", W, H, out)
    fig["unit_keys"] = [f"{e.get('when', '')} {e.get('label')}" for e in evs]
    fig["boxes"] = boxes
    return fig


def norm_key(k: str) -> str:
    return " ".join(w for w in _tok(k) if w not in _STOP)


def highlight(fig: Dict[str, Any], units: Sequence[int], *, start_unit: int = 0) -> List[Dict[str, Any]]:
    """A teacher circling parts of a picture already on the board: an orange loop round each named part, each
    one waiting for its words."""
    out: List[Dict[str, Any]] = []
    boxes = fig.get("boxes") or []
    for j, u in enumerate(units):
        if u >= len(boxes):
            continue
        x0, y0, x1, y1 = boxes[u]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (x1 - x0) / 2 + 16, (y1 - y0) / 2 + 14
        pts = [(cx + rx * math.cos(a), cy + ry * math.sin(a)) for a in [math.pi * 2 * t / 28 - 0.4 for t in range(31)]]
        out.append(unit(start_unit + j))
        out.append(curve(pts, False, None, "orange"))
    return out


# ---------------------------------------------------------------- plain visual -> story picture
def card_items(visual: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    """The things in a plain visual that make a set of cards (a two-column table, a crowded labelled diagram),
    or None."""
    t = visual.get("type") if isinstance(visual, dict) else None
    if t == "labeled_diagram":
        # a structure with a few named parts keeps its labelled drawing; a big set (10 amendments) becomes cards
        parts = [p for p in (visual.get("parts") or []) if isinstance(p, dict) and p.get("label")]
        return [{"title": str(p.get("label")), "note": str(p.get("note") or "")} for p in parts] if len(parts) >= 7 else None
    if t == "table":
        headers = [str(h) for h in (visual.get("headers") or [])]
        rows = [[str(c) for c in r] for r in (visual.get("rows") or []) if isinstance(r, list) and r]
        if headers:
            rows = [r[: len(headers)] for r in rows]  # a stray extra cell is dropped, as the board does
        if len(rows) < 2 or max(len(r) for r in rows) != 2:
            return None
        if _mathy(rows):
            return None  # a table of numbers (x and y values) stays a table
        if two_sides(headers, rows):
            return None
        h0 = headers[0].strip() if headers else ""

        def title(x: str) -> str:
            # a bare number or letter names nothing on its own: it takes the column's name ("1" -> "Amendment 1")
            return f"{h0} {x}" if h0 and re.fullmatch(r"[0-9IVXivx]{1,4}|[A-Za-z]", x.strip()) else x
        return [{"title": title(r[0]), "note": r[1] if len(r) > 1 else ""} for r in rows]
    return None


def _mathy(rows: Sequence[Sequence[str]]) -> bool:
    """Mostly numbers and symbols (a table of values, a worked list): maths keeps its own worked style."""
    cells = [str(c) for r in rows for c in r if str(c).strip()] if rows and isinstance(rows[0], (list, tuple)) else [str(c) for c in rows]
    if not cells:
        return False
    m = sum(1 for c in cells if re.fullmatch(r"[\s\d.,+\-×*/÷=^()xyzπ√%<>≤≥½¼¾⅓]+", c))
    return m / len(cells) > 0.6


_DESC_HEAD = re.compile(r"(?i)^(what|means?|meaning|description|definition|role|function|does|protects?|example|"
                        r"purpose|job|use|used for|notes?|detail|key idea|why|effect|result|guarantees?)\b")


def two_sides(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> bool:
    """A two-column table whose columns are two parallel sides (Do / Avoid, Pros / Cons, Before / After) rather
    than a name and what it is."""
    if len(headers) != 2 or not all(str(h).strip() for h in headers):
        return False
    if _DESC_HEAD.match(str(headers[1]).strip()):
        return False
    a = sum(len(str(r[0])) for r in rows) / len(rows)
    b = sum(len(str(r[1])) for r in rows if len(r) > 1) / len(rows)
    return 0.6 <= (b + 1) / (a + 1) <= 1.6


def chunks(n: int, per: int) -> List[Tuple[int, int]]:
    """Even groups of at most `per` (10 by 4 -> 4, 3, 3; never a lonely last card)."""
    k = max(1, math.ceil(n / per))
    base, extra = divmod(n, k)
    out, i = [], 0
    for g in range(k):
        m = base + (1 if g < extra else 0)
        out.append((i, i + m))
        i += m
    return out

_CAUSAL = re.compile(r"\b(cause|led to|leads to|because|result|so that|then|trigger|effect|which|after)\b", re.I)


def upgrade(visual: Dict[str, Any], question: str = "", *, start: int = 0, total: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """A story picture for a plain visual, or None when the plain one should stay (graphs, maths, real drawings)."""
    if not isinstance(visual, dict):
        return None
    t = visual.get("type")
    try:
        if t == "cycle":
            if _mathy([str(s) for s in (visual.get("stages") or [])]):
                return None
            names = [str(s).strip() for s in (visual.get("stages") or []) if str(s).strip()]
            if len(names) > 3 and names[-1].lower() == names[0].lower():
                names = names[:-1]  # "... collection, evaporation": the loop closes by itself
            stages = []
            for nm in names:
                m = re.match(r"^(.*?)\s*\((.*)\)\s*$", nm)  # "Collection (runoff, lakes)": name + aside
                stages.append({"name": m.group(1), "note": m.group(2)} if m and m.group(1) else {"name": nm})
            return loop(stages, title=str(visual.get("title") or visual.get("center") or ""))
        if t == "timeline":
            evs = [e for e in (visual.get("events") or []) if isinstance(e, dict)]
            return timeline(evs) if len(evs) >= 2 else None
        if t == "steps":
            raw = [str(s).strip() for s in (visual.get("items") or []) if str(s).strip()]
            # "IN: sunlight, water" / "Photosynthesis" / "OUT: glucose, oxygen": a machine
            if len(raw) == 3 and re.match(r"(?i)in(puts?)?\s*[:\-]", raw[0]) and re.match(r"(?i)out(puts?)?\s*[:\-]", raw[2]):
                split = lambda x: [p.strip() for p in re.split(r",|\band\b|\+", re.sub(r"(?i)^(in|out)(puts?)?\s*[:\-]\s*", "", x)) if p.strip()]  # noqa: E731
                return machine(split(raw[0]), raw[1], split(raw[2]))
            if _mathy(raw):
                return None
            items = [{"title": x} for x in raw]
            return chain(items) if len(items) >= 2 else None
        if t == "labeled_diagram":
            items = card_items(visual)  # a big set only; a structure with a few parts keeps its labelled drawing
            return cards(items[:6], start=start, total=total) if items else None
        if t == "table":
            headers = [str(h) for h in (visual.get("headers") or [])]
            rows = [[str(c) for c in r] for r in (visual.get("rows") or []) if isinstance(r, list) and r]
            if headers:
                rows = [r[: len(headers)] for r in rows]
            if not rows:
                return None
            ncol = max(len(r) for r in rows)
            if _mathy(rows):
                return None
            if ncol == 2 and two_sides(headers, rows) and len(rows) <= 6:
                return versus(headers, [{"label": "", "values": r} for r in rows])
            if ncol == 2 and len(rows) >= 2:
                # a list of things and what each one is (amendments, terms, types): cards. A bare number or letter
                # names nothing on its own: it takes the column's name ("1" under "Amendment" -> "Amendment 1").
                h0 = headers[0].strip() if headers else ""
                def title(x: str) -> str:
                    return f"{h0} {x}" if h0 and re.fullmatch(r"[0-9IVXivx]{1,4}|[A-Za-z]", x.strip()) else x
                return cards([{"title": title(r[0]), "note": r[1] if len(r) > 1 else ""} for r in rows], start=start, total=total)
            if 3 <= ncol <= 4 and len(headers) == ncol and len(rows) <= 6:
                # features down the side, 2-3 things across: one against the other
                return versus(headers[1:], [{"label": r[0], "values": r[1:]} for r in rows])
            return None
    except StoryError:
        return None
    return None


# ---------------------------------------------------------------- the pen waits for each part's words
_STOP = set("the a an and or of to in on for is are was were be it its this that with as by at from".split())


def _tok(s: str) -> List[str]:
    return re.findall(r"[a-z]+|\d+", str(s or "").lower())


def unit_cues(fig: Dict[str, Any], narration: str) -> None:
    """Each part of the picture waits for the narration word that names it (in order; a part never said just
    follows the one before)."""
    keys = fig.get("unit_keys") or []
    words = _tok(narration)
    if not keys or len(words) < 4:
        return
    cues: Dict[str, int] = {}
    last = 0
    for u, key in enumerate(keys):
        kw = [w for w in _tok(key) if w not in _STOP and (len(w) >= 3 or w.isdigit())]
        if not kw:
            continue
        hit = None
        for j in range(last, len(words)):
            if words[j] in kw:
                win = words[j: j + len(kw) + 4]
                need = 1 if len(kw) <= 2 else 2
                if sum(1 for k in kw if k in win) >= need:
                    hit = j
                    break
        if hit is None:
            continue
        last = hit
        if hit >= 2:
            cues[str(u)] = hit
    if cues:
        fig["unit_cues"] = cues
        fig["cue_of"] = len(words)


def tour(fig: Dict[str, Any]) -> str:
    """What a teacher says while pointing round a story picture, for a step whose words never name its parts
    (so each part still appears as it is said). Empty for sets too long to read out."""
    keys = [re.sub(r"\s+", " ", str(k)).strip() for k in (fig.get("unit_keys") or [])]
    kind = fig.get("kind")
    if not keys:
        return ""
    low = lambda x: x[:1].lower() + x[1:] if x and not x[:2].isupper() else x  # noqa: E731
    if kind == "loop":
        return "Round it goes: " + ", ".join(low(k) for k in keys) + f", and back to {low(keys[0])}."
    if kind == "chain" and len(keys) <= 6:
        return "Step by step: " + ", then ".join(low(k) for k in keys) + "."
    if kind == "machine":
        n_in = fig.get("n_in") or 0
        ins, name, outs = keys[:n_in], keys[n_in] if n_in < len(keys) else "", keys[n_in + 1:]
        if ins and outs and name:
            def join(xs):
                return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]
            return f"In go {join([low(x) for x in ins])}; {low(name)} turns them into {join([low(x) for x in outs])}."
    if kind == "versus":
        return ""
    if kind == "cards" and len(keys) <= 4 and all(len(k) <= 40 for k in keys):
        return "Here they are: " + "; ".join(keys) + "."
    return ""


def named_units(keys: Sequence[str], narration: str) -> List[int]:
    """The parts a step's words name (anywhere in the sentence), in the order they are said."""
    words = _tok(narration)
    found = []
    for u, key in enumerate(keys):
        kw = [w for w in _tok(key) if w not in _STOP and (len(w) >= 3 or w.isdigit())]
        if not kw:
            continue
        pos = [words.index(k) for k in kw if k in words]
        if pos and len(pos) >= min(len(kw), 2):
            found.append((min(pos), u))
    return [u for _, u in sorted(found)]
