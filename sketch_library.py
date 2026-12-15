"""
LucidPie — hand-coded notebook sketches (the _proc_* starter set).

Each builder draws one textbook staple as saved stroke data in the notebook-sketch format that
playNotebookSketch replays: ink centerlines first, then colored-pencil hatching clipped to each
region. Geometry is authored in board units on a W x H canvas and normalized to 0-100 on export;
the payload carries the aspect so the board keeps the drawing's proportions.

Every builder also names its parts (an anchor point on the drawing + a default label position), so
the live tutor can label, point at and circle parts as vector overlays without moving a stroke.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

INK = "#1E1B18"
# Balanced Field washes (house_art) + a rose for oxygen-rich blood / magma.
C = {
    "blue": "#7d9fe9", "sky": "#b5ccf0", "cobalt": "#4569ce", "rose": "#d9665e", "honey": "#f2ae6c",
    "gold": "#fedc55", "terra": "#bd7744", "umber": "#9c7a61", "green": "#5d7e4f", "leaf": "#8fb36a",
    "slate": "#7e7378", "grey": "#c0b6b4", "purple": "#4c6ba0", "lilac": "#a99bd6", "wash": "#f6e6b8",
}
STYLE_VERSION = "notebook_v2"

Pt = Tuple[float, float]


# ---------------------------------------------------------------------------
# Geometry helpers (board units)
def catmull(pts: Sequence[Pt], closed: bool = False, per: int = 6) -> List[Pt]:
    """Smooth a few hand-placed control points into a pen path."""
    P = list(pts)
    if len(P) < 3:
        return P
    out: List[Pt] = []
    n = len(P)
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0 = P[(i - 1) % n] if closed else P[max(0, i - 1)]
        p1, p2 = P[i], P[(i + 1) % n]
        p3 = P[(i + 2) % n] if closed else P[min(n - 1, i + 2)]
        for k in range(per):
            t = k / per
            t2, t3 = t * t, t * t * t
            out.append((
                0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3),
                0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3),
            ))
    out.append(P[0] if closed else P[-1])
    return out


def ellipse(cx: float, cy: float, rx: float, ry: float, n: int = 28, rot: float = 0.0) -> List[Pt]:
    c, s = math.cos(rot), math.sin(rot)
    pts = []
    for i in range(n + 1):
        a = 2 * math.pi * i / n
        x, y = math.cos(a) * rx, math.sin(a) * ry
        pts.append((cx + x * c - y * s, cy + x * s + y * c))
    return pts


def blob(cx: float, cy: float, rx: float, ry: float, wob: Sequence[float] = (0.0,), n: int = 10, rot: float = 0.0) -> List[Pt]:
    """Organic closed outline (ellipse with a gentle hand wobble), already smoothed."""
    ctrl = []
    for i in range(n):
        a = rot + 2 * math.pi * i / n
        k = 1 + wob[i % len(wob)]
        ctrl.append((cx + math.cos(a) * rx * k, cy + math.sin(a) * ry * k))
    return catmull(ctrl, closed=True)


def tube(path: Sequence[Pt], width: float) -> List[Pt]:
    """Closed outline of a tube along a centre path (vessels, vents, rivers)."""
    path = catmull(path, per=5) if len(path) >= 3 else list(path)
    left, right = [], []
    for i, p in enumerate(path):
        q0, q1 = path[max(0, i - 1)], path[min(len(path) - 1, i + 1)]
        dx, dy = q1[0] - q0[0], q1[1] - q0[1]
        l = math.hypot(dx, dy) or 1
        nx, ny = -dy / l, dx / l
        left.append((p[0] + nx * width / 2, p[1] + ny * width / 2))
        right.append((p[0] - nx * width / 2, p[1] - ny * width / 2))
    return left + right[::-1] + [left[0]]


def densify(pts: Sequence[Pt], step: float = 14.0) -> List[Pt]:
    """Extra points along long straight runs so the pen's smoothing keeps corners sharp."""
    out: List[Pt] = []
    P = list(pts)
    for i, p in enumerate(P):
        out.append(p)
        if i + 1 < len(P):
            q = P[i + 1]
            d = math.hypot(q[0] - p[0], q[1] - p[1])
            n = int(d // step)
            for k in range(1, n):
                out.append((p[0] + (q[0] - p[0]) * k / n, p[1] + (q[1] - p[1]) * k / n))
    return out


def _scan(poly: Sequence[Pt], y: float) -> List[float]:
    xs = []
    n = len(poly)
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        if (y0 <= y < y1) or (y1 <= y < y0):
            xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
    return sorted(xs)


class Sketch:
    """Collects ink + colored-pencil strokes and named parts for one drawing."""

    def __init__(self, w: float, h: float):
        self.w, self.h = float(w), float(h)
        self.strokes: List[Dict[str, Any]] = []
        self.parts: Dict[str, Dict[str, Any]] = {}
        self.order: List[str] = []
        self.flows: Dict[str, Dict[str, Any]] = {}
        self.fixed: List[Dict[str, Any]] = []

    # -- ink
    def ink(self, pts: Sequence[Pt], width: float = 2.6, smooth: bool = False, closed: bool = False) -> None:
        p = catmull(pts, closed=closed) if smooth else densify(pts)
        if closed and p and p[0] != p[-1]:
            p = p + [p[0]]
        if len(p) >= 2:
            self.strokes.append({"phase": "ink", "color": INK, "width": width, "pts": p})

    def line(self, a: Pt, b: Pt, width: float = 2.4) -> None:
        self.ink([a, ((a[0] + b[0]) / 2 + 0.6, (a[1] + b[1]) / 2 - 0.6), b], width)

    def arrow(self, a: Pt, b: Pt, width: float = 2.4, head: float = 13.0, bend: float = 0.0, color: Optional[str] = None) -> None:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        dx, dy = b[0] - a[0], b[1] - a[1]
        l = math.hypot(dx, dy) or 1
        mid = (mx - dy / l * l * bend, my + dx / l * l * bend)
        path = catmull([a, mid, b]) if bend else [a, b]
        ang = math.atan2(b[1] - path[-2][1], b[0] - path[-2][0])
        s = {"phase": "ink", "color": color or INK, "width": width}
        self.strokes.append(dict(s, pts=path))
        for da in (2.6, -2.6):
            self.strokes.append(dict(s, pts=[(b[0] + math.cos(ang + da) * head, b[1] + math.sin(ang + da) * head), b]))

    # -- colored pencil
    def fill(self, poly: Sequence[Pt], color: str, gap: float = 7.0, angle: float = -32.0, width: Optional[float] = None,
             holes: Sequence[Sequence[Pt]] = ()) -> None:
        """Colored-pencil hatching clipped to a closed region (minus any holes): back-and-forth strokes."""
        if len(poly) < 3:
            return
        th = math.radians(angle)
        c, s = math.cos(th), math.sin(th)
        rot = [(x * c + y * s, -x * s + y * c) for x, y in poly]  # rotate so hatching runs horizontally
        rholes = [[(x * c + y * s, -x * s + y * c) for x, y in h] for h in holes]
        ys = [p[1] for p in rot]
        w = width or gap * 1.25
        m = w * 0.5 + 1.5  # keep the pencil's edge inside the ink line
        y = min(ys) + m
        segs = []
        while y < max(ys) - m * 0.6:
            xs = sorted(_scan(rot, y) + [v for h in rholes for v in _scan(h, y)])
            for i in range(0, len(xs) - 1, 2):
                if xs[i + 1] - xs[i] > 2 * m + 2:
                    segs.append((xs[i] + m, xs[i + 1] - m, y))
            y += gap
        back = lambda x, yy: (x * c - yy * s, x * s + yy * c)  # noqa: E731
        # Join neighbouring rows into one zig-zag pencil stroke only where the row ends line up
        # (a join across a concave notch would colour outside the shape).
        run: List[Pt] = []
        flip = False
        prev = None
        for x0, x1, yy in segs:
            if prev:
                end_prev = prev[0] if flip else prev[1]
                start = x0 if not flip else x1
                if abs(yy - prev[2]) > gap * 1.5 or abs(start - end_prev) > gap * 2.2 or len(run) > 40:
                    self.strokes.append({"phase": "color", "color": color, "width": w, "pts": run})
                    run = []
                    flip = False
            a, b = (back(x0, yy), back(x1, yy)) if not flip else (back(x1, yy), back(x0, yy))
            run += [a, b]
            flip = not flip
            prev = (x0, x1, yy)
        if len(run) >= 2:
            self.strokes.append({"phase": "color", "color": color, "width": w, "pts": run})

    def region(self, outline: Sequence[Pt], color: Optional[str], width: float = 2.6, gap: float = 7.0, angle: float = -32.0) -> None:
        """An inked outline with pencil colour inside it."""
        self.ink(outline, width)
        if color:
            self.fill(outline, color, gap, angle)

    # -- parts (for labels / pointers / highlights)
    def part(self, pid: str, anchor: Pt, label: str, lx: float, ly: float, align: str = "left",
             box: Optional[Tuple[float, float, float, float]] = None) -> None:
        self.parts[pid] = {"anchor": [round(anchor[0], 1), round(anchor[1], 1)], "label": label,
                           "lx": round(lx, 1), "ly": round(ly, 1), "align": align,
                           "box": [round(v, 1) for v in box] if box else None}
        self.order.append(pid)

    def flow(self, fid: str, path: Sequence[Pt], color: str = "blue", label: str = "", lx: float = 0, ly: float = 0,
             align: str = "left", bend: float = 0.0) -> None:
        """A named arrow the lesson can draw on top (blood flow, evaporation...). Vector overlay, not baked in."""
        self.flows[fid] = {"a": [round(path[0][0], 1), round(path[0][1], 1)], "b": [round(path[-1][0], 1), round(path[-1][1], 1)],
                           "bend": bend, "color": color, "label": label, "lx": round(lx, 1), "ly": round(ly, 1), "align": align}

    def always(self, text: str, x: float, y: float, size: float = 4.3, align: str = "center", color: Optional[str] = None) -> None:
        """Text that is part of the drawing itself (atom symbols), written with the sketch."""
        self.fixed.append({"text": text, "x": round(x, 1), "y": round(y, 1), "size": size, "align": align, **({"color": color} if color else {})})

    def payload(self, topic: str, title: str) -> Dict[str, Any]:
        sx, sy = 100.0 / self.w, 100.0 / self.h
        # A quick fine re-ink of every outline after the colour, so pencil never greys out the line work.
        edges = [dict(st, phase="edge", width=max(1.4, st["width"] * 0.62)) for st in self.strokes
                 if st["phase"] == "ink" and len(st["pts"]) > 3]
        strokes = []
        rank = {"ink": 0, "color": 1, "edge": 2}
        for st in sorted(self.strokes, key=lambda t: rank.get(t["phase"], 0)) + edges:
            strokes.append(dict(st, pts=[[round(x * sx, 2), round(y * sy, 2)] for x, y in st["pts"]]))
        return {"topic": topic, "title": title, "w": self.w, "h": self.h, "aspect": round(self.w / self.h, 4),
                "coord_space": "normalized_0_100", "width": 100, "height": 100, "strokes": strokes,
                "parts": self.parts, "part_order": self.order, "flows": self.flows, "fixed": self.fixed, "source": "procedural", "provider": None,
                "style_version": STYLE_VERSION}


# ---------------------------------------------------------------------------
# The starter set
def _proc_heart() -> Sketch:
    S = Sketch(720, 560)
    body = catmull([(250, 195), (228, 250), (222, 320), (232, 382), (270, 442), (340, 502), (440, 542), (500, 506), (552, 446),
                    (594, 362), (604, 282), (588, 222), (552, 194), (482, 190), (412, 200), (332, 188)], closed=True)
    vena = tube([(262, 70), (262, 214)], 38)
    aorta = tube([(456, 300), (458, 200), (452, 132), (426, 94), (386, 82), (346, 94), (322, 126), (318, 182)], 38)
    branches = [tube([(360, 88), (352, 40)], 15), tube([(392, 82), (394, 34)], 15), tube([(424, 92), (436, 46)], 15)]
    pulm = tube([(372, 316), (382, 240), (404, 186), (470, 156), (560, 142), (650, 140)], 32)
    veins = [tube([(690, 228), (582, 236)], 20), tube([(692, 278), (582, 270)], 20)]
    ra = blob(300, 255, 58, 48, (0.0, 0.05, -0.03, 0.04, 0.0, -0.04))
    la = blob(530, 250, 52, 42, (0.03, -0.02, 0.04, 0.0, -0.03))
    rv = catmull([(242, 320), (320, 312), (398, 322), (404, 400), (392, 478), (346, 492), (284, 446), (248, 388)], closed=True)
    lv = catmull([(432, 322), (505, 312), (584, 322), (582, 380), (548, 444), (478, 508), (442, 526), (424, 470), (420, 400)], closed=True)
    # ink: outline, vessels, chambers, septum, valves
    S.ink(body, 2.8)
    for t in [vena, aorta] + branches + [pulm] + veins:
        S.ink(t, 2.4)
    for t in (ra, la, rv, lv):
        S.ink(t, 2.5)
    S.ink(catmull([(414, 202), (420, 300), (416, 400), (432, 528)]), 2.5)
    for v in ([(272, 300), (286, 318), (300, 304)], [(318, 304), (332, 318), (346, 300)], [(494, 290), (508, 312), (522, 294)], [(538, 294), (552, 312), (566, 290)]):
        S.ink(v, 2.2)
    # pencil: oxygen-poor blue on the right side, oxygen-rich rose on the left, a warm wash on the muscle
    for t in (vena, pulm, ra, rv):
        S.fill(t, C["blue"])
    for t in [aorta] + branches + veins + [la, lv]:
        S.fill(t, C["rose"])
    S.part("right_atrium", (262, 258), "Right atrium", 214, 268, "right")
    S.part("right_ventricle", (290, 410), "Right ventricle", 222, 440, "right")
    S.part("left_atrium", (562, 266), "Left atrium", 712, 342)
    S.part("left_ventricle", (548, 420), "Left ventricle", 650, 470)
    S.part("septum", (426, 486), "Septum", 470, 596)
    S.part("valves", (552, 306), "Valves", 682, 404)
    S.part("vena_cava", (244, 132), "Vena cava", 222, 136, "right")
    S.part("aorta", (336, 100), "Aorta", 300, 52, "right")
    S.part("pulmonary_artery", (640, 141), "Pulmonary artery", 664, 112)
    S.part("pulmonary_veins", (692, 230), "Pulmonary veins", 716, 206)
    S.flow("body_to_heart", [(262, 96), (290, 226)], "blue")
    S.flow("atrium_to_ventricle_right", [(300, 272), (314, 384)], "blue")
    S.flow("to_lungs", [(350, 432), (378, 254)], "blue", bend=-0.2)
    S.flow("from_lungs", [(672, 254), (592, 254)], "red")
    S.flow("atrium_to_ventricle_left", [(530, 272), (516, 400)], "red")
    S.flow("to_body", [(492, 470), (460, 218)], "red", bend=0.15)
    return S


def _proc_volcano() -> Sketch:
    S = Sketch(900, 680)
    g = 430
    cone = catmull([(140, g), (290, 310), (390, 215), (425, 166), (450, 182), (475, 166), (510, 215), (610, 310), (760, g)])
    cone_poly = cone + [(140, g)]
    crust = [(40, g), (860, g), (860, 548), (40, 548), (40, g)]
    chamber = blob(450, 604, 170, 50, (0.02, -0.03, 0.05, 0.0, -0.02, 0.04))
    vent = tube([(450, 566), (448, 470), (452, 330), (450, 182)], 24)
    side = tube([(452, 332), (512, 296), (560, 264)], 14)
    lava = [catmull([(425, 168), (400, 205), (372, 240), (350, 270), (364, 274), (388, 242), (414, 208), (438, 174)], closed=True),
            catmull([(475, 168), (500, 205), (520, 242), (508, 246), (488, 210), (464, 174)], closed=True),
            catmull([(560, 264), (590, 292), (614, 322), (600, 326), (576, 298), (550, 272)], closed=True)]
    ash = [blob(420, 96, 46, 30, (0.06, -0.04, 0.05)), blob(486, 72, 56, 36, (-0.03, 0.06, 0.0, 0.04)), blob(554, 100, 42, 28, (0.05, 0.0, -0.05))]
    S.ink(cone_poly, 2.8)
    S.ink([(40, g), (140, g)], 2.6)
    S.ink([(760, g), (860, g)], 2.6)
    for st in ([(262, 334), (360, 326), (424, 306)], [(478, 306), (548, 326), (640, 334)], [(206, 384), (330, 376), (428, 358)], [(474, 358), (580, 376), (700, 384)]):
        S.ink(catmull(st), 2.0)
    S.ink(crust[1:], 2.4)
    S.ink(catmull([(40, 490), (300, 486), (600, 494), (860, 488)]), 2.0)
    S.ink(chamber, 2.6)
    S.ink(vent, 2.4)
    S.ink(side, 2.2)
    for l in lava:
        S.ink(l, 2.0)
    for a in ash:
        S.ink(a, 2.4)
    for x, y in ((404, 140), (494, 128), (530, 146), (458, 120), (380, 128)):
        S.ink([(x, y), (x + 2, y + 1)], 4.0)
    S.fill(cone_poly, C["terra"], holes=[vent, side])
    S.fill(crust, C["umber"], gap=8, holes=[vent])
    for t in [chamber, vent, side] + lava:
        S.fill(t, C["rose"])
    for a in ash:
        S.fill(a, C["slate"])
    S.part("crater", (450, 182), "Crater", 396, 160, "right")
    S.part("main_vent", (446, 300), "Main vent", 250, 296, "right")
    S.part("side_vent", (540, 276), "Side vent", 664, 256)
    S.part("lava", (368, 250), "Lava", 332, 250, "right")
    S.part("ash_cloud", (590, 100), "Ash cloud", 640, 82)
    S.part("layers", (584, 352), "Layers of ash and lava", 660, 372)
    S.part("crust", (120, 470), "Crust", 60, 520)
    S.part("magma_chamber", (604, 618), "Magma chamber", 650, 660)
    S.flow("magma_rises", [(488, 560), (488, 340)], "red", "magma rises", 520, 470)
    S.flow("eruption", [(452, 160), (470, 60)], "red", "", 0, 0, bend=0.1)
    return S


def _proc_neuron() -> Sketch:
    # The neuron demo's own geometry (0-100 in a 920 x 360 box), as hand-coded strokes.
    S = Sketch(920, 380)
    X = lambda v: v * 9.2  # noqa: E731
    Y = lambda v: v * 3.6 + 10  # noqa: E731
    P = lambda pts: [(X(a), Y(b)) for a, b in pts]  # noqa: E731
    soma = catmull(P([[13, 50], [15, 40], [21, 34], [28, 40], [30, 50], [28, 60], [21, 66], [15, 60]]), closed=True)
    nucleus = ellipse(X(21.5), Y(50), 50, 32)
    nucleolus = ellipse(X(22.5), Y(49), 7, 7)
    dend = [[[14, 42], [9, 36], [5, 28], [3, 20]], [[5, 28], [2.5, 26], [1, 23]], [[3, 20], [2, 15], [1.5, 11]], [[14, 58], [9, 64], [5, 72], [3, 82]],
            [[5, 72], [2.5, 74], [1, 77]], [[3, 82], [2.2, 87], [1.8, 92]], [[18, 36], [15, 28], [12, 20], [11, 12]], [[15, 28], [11, 26], [9, 22]],
            [[18, 64], [15, 72], [12, 80], [11, 88]], [[15, 72], [11, 73], [9, 77]]]
    sheaths = [catmull(P([[a, 50], [a + 0.95, 45.6], [a + 5.3, 44.8], [a + 9.6, 45.6], [a + 10.6, 50], [a + 9.6, 54.4], [a + 5.3, 55.2], [a + 0.95, 54.4]]), closed=True)
               for a in (35.7, 48.7, 61.7)]
    terms = [P([[75, 50], [79, 48], [83, 42], [86, 37.5]]), P([[75, 50], [80, 50], [85, 50], [88, 50]]), P([[75, 50], [79, 52], [83, 58], [86, 62.5]])]
    knobs = [ellipse(X(x), Y(y), 8, 8) for x, y in ((87.4, 36), (90, 50), (87.4, 64))]
    S.ink(soma, 2.8)
    S.ink(nucleus, 2.5)
    S.ink(nucleolus, 2.2)
    for d in dend:
        S.ink(catmull(P(d)), 2.4)
    S.ink(catmull(P([[28.5, 44], [31, 47], [34, 48.5]])), 2.4)
    S.ink(catmull(P([[28.5, 56], [31, 53], [34, 51.5]])), 2.4)
    for a, b in ((34, 35.8), (46.2, 48.8), (59.2, 61.8), (72.2, 75)):
        S.ink(P([[a, 48.5], [b, 48.5]]), 2.4)
        S.ink(P([[a, 51.5], [b, 51.5]]), 2.4)
    for sh in sheaths:
        S.ink(sh, 2.5)
    for t in terms:
        S.ink(catmull(t), 2.4)
    for k in knobs:
        S.ink(k, 2.2)
    S.fill(soma, C["honey"], holes=[nucleus])
    S.fill(nucleus, C["purple"], holes=[nucleolus])
    S.fill(nucleolus, C["terra"], gap=5)
    for sh in sheaths:
        S.fill(sh, C["gold"])
    for k in knobs:
        S.fill(k, C["green"], gap=5)
    S.part("dendrites", (X(3.2), Y(19)), "Dendrites", X(1), Y(5.5))
    S.part("nucleus", (X(21.5), Y(41.5)), "Nucleus", X(17), Y(16))
    S.part("soma", (X(24), Y(63)), "Cell body (soma)", X(15), Y(93))
    S.part("axon", (X(35), Y(51.5)), "Axon", X(31), Y(76))
    S.part("node_of_ranvier", (X(47.5), Y(48.5)), "Node of Ranvier", X(33), Y(27))
    S.part("myelin_sheath", (X(68), Y(45)), "Myelin sheath", X(62), Y(14))
    S.part("axon_terminals", (X(87.5), Y(66.5)), "Axon terminals", X(72), Y(86))
    S.flow("signal", [(X(42), Y(61)), (X(75), Y(61))], "red", "signal", X(48), Y(72))
    S.flow("signal_in", [(X(0.5), Y(50)), (X(12.5), Y(50))], "red")
    return S


def _organelles_mito(S: Sketch, cx: float, cy: float, rx: float, ry: float, rot: float) -> List[Pt]:
    out = ellipse(cx, cy, rx, ry, 24, rot)
    S.ink(out, 2.3)
    c, s = math.cos(rot), math.sin(rot)
    zig = []
    for i in range(9):
        t = -0.8 + 1.6 * i / 8
        x, y = t * rx, (0.55 if i % 2 else -0.55) * ry
        zig.append((cx + x * c - y * s, cy + x * s + y * c))
    S.ink(zig, 1.8)
    return out


def _proc_animal_cell() -> Sketch:
    S = Sketch(780, 540)
    mem = blob(390, 270, 330, 220, (0.0, 0.03, -0.02, 0.04, -0.03, 0.02, 0.03, -0.02), n=14)
    nuc = blob(330, 260, 100, 84, (0.02, -0.03, 0.03, 0.0))
    nucleolus = ellipse(350, 248, 30, 26)
    m1 = (_organelles_mito, (540, 170, 50, 22, -0.4))
    S.ink(mem, 3.0)
    S.ink(nuc, 2.6)
    S.ink(nucleolus, 2.2)
    mitos = [_organelles_mito(S, 548, 168, 50, 22, -0.4), _organelles_mito(S, 200, 400, 46, 20, 0.5)]
    er = []
    for k in range(4):
        r = 120 + k * 16
        er.append([(330 + math.cos(math.radians(a)) * r, 260 + math.sin(math.radians(a)) * r * 0.85 + (6 if (a // 12) % 2 else -6) * 0.6)
                   for a in range(-60, 61, 12)])
    for e in er:
        S.ink(catmull(e), 2.0)
    golgi = []
    for k in range(4):
        golgi.append(catmull([(560 + k * 13, 300), (590 + k * 13, 340), (585 + k * 13, 390)]))
    for g_ in golgi:
        S.ink(g_, 2.6)
    lyso = [ellipse(640, 200, 18, 18), ellipse(470, 430, 16, 16)]
    vac = ellipse(250, 140, 34, 26)
    for l in lyso:
        S.ink(l, 2.2)
    S.ink(vac, 2.2)
    ribos = [(470, 120), (500, 240), (520, 300), (430, 380), (300, 420), (180, 250), (230, 180), (610, 420), (660, 300), (150, 330)]
    for x, y in ribos:
        S.ink([(x, y), (x + 2, y + 1)], 5.0)
    S.fill(mem, C["wash"], gap=9, holes=[nuc] + mitos + lyso + [vac])
    S.fill(nuc, C["lilac"], holes=[nucleolus])
    S.fill(nucleolus, C["purple"], gap=5)
    for m in mitos:
        S.fill(m, C["terra"], gap=5)
    for l in lyso:
        S.fill(l, C["gold"], gap=5)
    S.fill(vac, C["sky"], gap=5)
    for g_ in golgi:
        pass
    S.part("cell_membrane", (712, 300), "Cell membrane", 752, 330)
    S.part("nucleus", (330, 196), "Nucleus", 330, 26, "center")
    S.part("nucleolus", (350, 248), "Nucleolus", 40, 300, "right")
    S.part("mitochondrion", (575, 158), "Mitochondrion", 752, 96)
    S.part("endoplasmic_reticulum", (440, 330), "Endoplasmic reticulum", 440, 540, "center")
    S.part("golgi", (600, 350), "Golgi apparatus", 752, 420)
    S.part("ribosomes", (500, 240), "Ribosomes", 752, 250)
    S.part("lysosome", (640, 200), "Lysosome", 752, 176)
    S.part("cytoplasm", (180, 250), "Cytoplasm", 40, 220, "right")
    S.part("vacuole", (250, 140), "Vacuole", 40, 140, "right")
    return S


def _proc_plant_cell() -> Sketch:
    S = Sketch(760, 560)
    wall = catmull([(80, 70), (380, 56), (690, 74), (704, 280), (688, 490), (380, 504), (74, 488), (62, 280)], closed=True)
    memb = catmull([(100, 90), (380, 78), (670, 94), (682, 280), (668, 470), (380, 484), (94, 468), (84, 280)], closed=True)
    vac = blob(420, 300, 190, 140, (0.02, -0.03, 0.04, 0.0, -0.02))
    nuc = blob(180, 170, 62, 52, (0.03, -0.02, 0.0))
    nucleolus = ellipse(190, 164, 18, 16)
    chlor = [(150, 380, -0.3), (240, 450, 0.1), (620, 150, 0.4), (630, 400, -0.5), (300, 120, 0.0), (520, 460, 0.2)]
    S.ink(wall, 3.0)
    S.ink(memb, 2.4)
    S.ink(vac, 2.6)
    S.ink(nuc, 2.6)
    S.ink(nucleolus, 2.0)
    cps = []
    for cx, cy, rot in chlor:
        e = ellipse(cx, cy, 40, 20, 24, rot)
        S.ink(e, 2.3)
        c, s = math.cos(rot), math.sin(rot)
        for k in (-18, -6, 6, 18):
            a = (cx + k * c - (-8) * s, cy + k * s + (-8) * c)
            b = (cx + k * c - 8 * s, cy + k * s + 8 * c)
            S.ink([a, b], 1.8)
        cps.append(e)
    mito = _organelles_mito(S, 140, 280, 36, 16, 1.2)
    S.fill(wall, C["green"], gap=7, holes=[memb])
    S.fill(memb, C["wash"], gap=9, holes=[vac, nuc, mito] + cps)
    S.fill(vac, C["sky"])
    S.fill(nuc, C["lilac"], holes=[nucleolus])
    S.fill(nucleolus, C["purple"], gap=5)
    for e in cps:
        S.fill(e, C["leaf"], gap=5)
    S.fill(mito, C["terra"], gap=5)
    S.part("cell_wall", (696, 200), "Cell wall", 724, 170)
    S.part("cell_membrane", (672, 330), "Cell membrane", 724, 340)
    S.part("vacuole", (470, 300), "Central vacuole", 724, 520)
    S.part("nucleus", (180, 140), "Nucleus", 40, 30)
    S.part("chloroplast", (620, 150), "Chloroplast", 724, 90)
    S.part("mitochondrion", (140, 280), "Mitochondrion", 40, 290, "right")
    S.part("cytoplasm", (300, 440), "Cytoplasm", 40, 540)
    return S


def _proc_atom() -> Sketch:
    S = Sketch(640, 560)
    cx, cy = 320, 280
    nucl = [(0, 0, "p"), (26, 4, "n"), (-24, 8, "p"), (6, 26, "n"), (-6, -26, "n"), (20, -20, "p"), (-20, -18, "n"), (-16, 28, "p"), (24, 26, "p"), (0, 4, "n")]
    shells = [ellipse(cx, cy, 120, 120, 40), ellipse(cx, cy, 210, 210, 56)]
    for sh in shells:
        S.ink(sh, 2.2)
    balls = []
    for dx, dy, kind in nucl:
        e = ellipse(cx + dx, cy + dy, 17, 17, 18)
        S.ink(e, 2.2)
        balls.append((e, kind, cx + dx, cy + dy))
    for e, kind, x, y in balls:
        if kind == "p":
            S.ink([(x - 7, y), (x + 7, y)], 2.0)
            S.ink([(x, y - 7), (x, y + 7)], 2.0)
    els = []
    for r, n, off in ((120, 2, 90), (210, 8, 22.5)):
        for k in range(n):
            a = math.radians(off + 360 * k / n)
            x, y = cx + math.cos(a) * r, cy + math.sin(a) * r
            e = ellipse(x, y, 12, 12, 16)
            S.ink(e, 2.0)
            S.ink([(x - 5, y), (x + 5, y)], 1.8)
            els.append(e)
    for e, kind, x, y in balls:
        S.fill(e, C["rose"] if kind == "p" else C["grey"], gap=5)
    for e in els:
        S.fill(e, C["blue"], gap=5)
    S.part("nucleus", (cx + 30, cy - 34), "Nucleus", 548, 80)
    S.part("proton", (cx - 24, cy + 8), "Proton (+)", 96, 250, "right")
    S.part("neutron", (cx + 26, cy + 4), "Neutron", 548, 290)
    S.part("electron", (cx + 210 * math.cos(math.radians(22.5)), cy + 210 * math.sin(math.radians(22.5))), "Electron (−)", 560, 420)
    S.part("electron_shell", (cx - 120 * 0.7, cy + 120 * 0.7), "Electron shell", 96, 470, "right")
    return S


def _proc_dna() -> Sketch:
    S = Sketch(860, 330)
    x0, x1, cy, amp = 60, 800, 165, 100
    per = 300.0
    def strand(ph):
        return [(x, cy + amp * math.sin(2 * math.pi * (x - x0) / per + ph)) for x in range(x0, x1 + 1, 10)]
    a, b = strand(0.0), strand(math.pi)
    ta, tb = tube(a, 18), tube(b, 18)
    pairs = [("A", "T"), ("G", "C"), ("T", "A"), ("C", "G")]
    cols = {"A": C["gold"], "T": C["rose"], "G": C["green"], "C": C["blue"]}
    rungs = []
    k = 0
    for x in range(x0 + 22, x1 - 10, 30):
        ya = cy + amp * math.sin(2 * math.pi * (x - x0) / per)
        yb = cy - (ya - cy)
        if abs(ya - yb) < 44:
            continue
        top, bot = min(ya, yb) + 9, max(ya, yb) - 9
        mid = (top + bot) / 2
        p = pairs[k % 4]
        k += 1
        r1 = [(x - 6, top), (x + 6, top), (x + 6, mid - 2), (x - 6, mid - 2), (x - 6, top)]
        r2 = [(x - 6, mid + 2), (x + 6, mid + 2), (x + 6, bot), (x - 6, bot), (x - 6, mid + 2)]
        S.ink(r1, 1.9)
        S.ink(r2, 1.9)
        rungs.append((r1, cols[p[0]], x, mid))
        rungs.append((r2, cols[p[1]], x, mid))
    # back strand first, front strand over it
    S.ink(tb, 2.4)
    S.ink(ta, 2.4)
    S.fill(tb, C["cobalt"], gap=6)
    S.fill(ta, C["purple"], gap=6)
    for r, col, x, mid in rungs:
        S.fill(r, col, gap=4, width=5)
    S.part("backbone", (x0 + per * 0.25, cy - amp), "Sugar-phosphate backbone", 140, 20)
    first = rungs[0] if rungs else ((0,), None, 300, cy)
    S.part("base_pair", (rungs[4][2], rungs[4][3]) if len(rungs) > 4 else (300, cy), "Base pair", 320, 340)
    S.part("a_t", (rungs[0][2], rungs[0][3] - 20) if rungs else (300, cy), "A pairs with T", 40, 340)
    S.part("g_c", (rungs[2][2], rungs[2][3] - 20) if len(rungs) > 2 else (300, cy), "G pairs with C", 600, 340)
    S.part("double_helix", (x1 - 40, cy + amp * math.sin(2 * math.pi * (x1 - 40 - x0) / per)), "Double helix", 830, 170)
    return S


def _proc_water_cycle() -> Sketch:
    S = Sketch(960, 600)
    sun = ellipse(90, 90, 48, 48)
    S.ink(sun, 2.6)
    for k in range(10):
        a = 2 * math.pi * k / 10
        S.ink([(90 + math.cos(a) * 60, 90 + math.sin(a) * 60), (90 + math.cos(a) * 80, 90 + math.sin(a) * 80)], 2.2)
    clouds = [blob(540, 110, 66, 38, (0.05, -0.04, 0.06, 0.0)), blob(620, 94, 76, 46, (-0.03, 0.05, 0.0, 0.04)), blob(700, 116, 56, 34, (0.04, 0.0, -0.05))]
    for c_ in clouds:
        S.ink(c_, 2.5)
    for x in range(600, 720, 24):
        S.ink([(x, 168), (x - 10, 204)], 2.0)
        S.ink([(x - 14, 218), (x - 24, 254)], 2.0)
    mountain = [(620, 470), (740, 300), (790, 350), (850, 240), (950, 470)]
    snow = [(820, 280), (850, 240), (876, 270), (858, 280), (840, 272), (820, 280)]
    S.ink(mountain, 2.8)
    S.ink(snow, 2.0)
    sea = [(20, 470), (20, 560), (560, 560), (560, 470)]
    S.ink(catmull([(20, 470), (110, 462), (200, 474), (290, 462), (380, 474), (470, 462), (560, 470)]), 2.4)
    S.ink([(20, 560), (950, 560)], 2.4)
    ground = [(560, 470), (950, 470), (950, 560), (560, 560)]
    river = tube([(780, 340), (720, 420), (650, 462), (580, 480)], 18)
    S.ink(river, 2.2)
    crown = blob(430, 372, 40, 46, (0.05, -0.04, 0.03))
    S.ink([(430, 470), (430, 412)], 3.0)
    S.ink(crown, 2.4)
    S.fill(sun, C["gold"])
    for c_ in clouds:
        S.fill(c_, C["grey"], gap=8)
    S.fill(mountain + [(620, 470)], C["umber"], holes=[snow])
    S.fill(sea + [(20, 470)], C["blue"])
    S.fill(ground + [(560, 470)], C["green"], gap=9, holes=[river])
    S.fill(river, C["sky"], gap=5)
    S.fill(crown, C["leaf"], gap=6)
    S.part("sun", (128, 112), "Sun", 182, 70)
    S.part("cloud", (560, 112), "Cloud", 460, 50, "right")
    S.part("condensation", (700, 100), "Condensation", 780, 70)
    S.part("mountain", (900, 380), "Mountain", 966, 330)
    S.part("ocean", (150, 520), "Ocean", 150, 606, "center")
    S.part("river", (700, 430), "River", 800, 606)
    S.flow("evaporation", [(250, 452), (500, 160)], "blue", "Evaporation", 250, 360, "right", bend=0.1)
    S.flow("transpiration", [(440, 324), (540, 170)], "green", "Transpiration", 470, 290)
    S.flow("precipitation", [(760, 160), (760, 250)], "blue", "Precipitation", 780, 214)
    S.flow("collection", [(690, 440), (590, 494)], "blue", "Collection", 560, 606, "center")
    return S


def _proc_solar_system() -> Sketch:
    S = Sketch(980, 420)
    sun_c = (100, 210)
    sun = ellipse(sun_c[0], sun_c[1], 88, 88)
    S.ink(sun, 2.8)
    planets = [("mercury", "Mercury", 225, 7, C["slate"]), ("venus", "Venus", 280, 12, C["honey"]), ("earth", "Earth", 340, 13, C["blue"]),
               ("mars", "Mars", 395, 10, C["terra"]), ("jupiter", "Jupiter", 510, 42, C["honey"]), ("saturn", "Saturn", 650, 32, C["gold"]),
               ("uranus", "Uranus", 780, 20, C["sky"]), ("neptune", "Neptune", 890, 19, C["cobalt"])]
    shapes = []
    for i, (pid, name, x, r, col) in enumerate(planets):
        d = x - sun_c[0]
        half = 40.0 / d  # a short piece of each orbit, the same length for every planet
        arc_pts = [(sun_c[0] + d * math.cos(half * k / 6), sun_c[1] + d * math.sin(half * k / 6)) for k in range(-6, 7)]
        S.ink(arc_pts, 1.4)
        e = ellipse(x, 210, r, r, 24)
        S.ink(e, 2.4)
        shapes.append((pid, name, x, r, col, e))
    sat = next(s for s in shapes if s[0] == "saturn")
    ring = ellipse(sat[2], 210, 58, 14, 30, -0.25)
    S.ink(ring, 2.2)
    jup = next(s for s in shapes if s[0] == "jupiter")
    for dy in (-16, 0, 14):
        half = math.sqrt(max(0, 42 ** 2 - dy ** 2))
        S.ink([(jup[2] - half + 4, 210 + dy), (jup[2] + half - 4, 210 + dy + 2)], 1.6)
    for k in range(14):
        a = math.radians(-12 + k * 1.8)
        d = 448 - sun_c[0] + (k % 3) * 8
        S.ink([(sun_c[0] + d * math.cos(a), sun_c[1] + d * math.sin(a)), (sun_c[0] + d * math.cos(a) + 2, sun_c[1] + d * math.sin(a) + 1)], 3.6)
    S.fill(sun, C["gold"])
    for pid, name, x, r, col, e in shapes:
        S.fill(e, col, gap=5 if r < 20 else 7)
    S.part("sun", (130, 150), "Sun", 60, 70)
    rows = {0: 110, 1: 330, 2: 64, 3: 376}  # inner planets are close: four rows, outer ones alternate
    for i, (pid, name, x, r, col, e) in enumerate(shapes):
        up = i % 2 == 0
        y = rows[i] if i < 4 else (120 if up else 320)
        S.part(pid, (x, 210 - r if y < 210 else 210 + r), name, x, y, "center")
    S.part("asteroid_belt", (448, 232), "Asteroid belt", 470, 420, "center")
    return S


def _lewis(formula: str) -> Sketch:
    """Lewis dot structures for the common teaching molecules: atoms as written symbols, electrons as dots,
    shared pairs inside a soft wash."""
    S = Sketch(640, 380)
    mols = {
        "H2O": {"atoms": [("O", 320, 200), ("H", 180, 280), ("H", 460, 280)], "bonds": [(0, 1), (0, 2)], "lone": {0: [(-90,), (-150,)]}},
        "CO2": {"atoms": [("O", 140, 200), ("C", 320, 200), ("O", 500, 200)], "bonds": [(1, 0, 2), (1, 2, 2)], "lone": {0: [(180,), (90,)], 2: [(0,), (90,)]}},
        "CH4": {"atoms": [("C", 320, 200), ("H", 320, 70), ("H", 320, 330), ("H", 170, 200), ("H", 470, 200)], "bonds": [(0, 1), (0, 2), (0, 3), (0, 4)], "lone": {}},
        "NH3": {"atoms": [("N", 320, 170), ("H", 180, 260), ("H", 460, 260), ("H", 320, 320)], "bonds": [(0, 1), (0, 2), (0, 3)], "lone": {0: [(-90,)]}},
    }
    m = mols[formula]
    atoms = m["atoms"]
    for el, x, y in atoms:
        S.always(el, x, y + 22, size=9.0)
    for b in m["bonds"]:
        i, j = b[0], b[1]
        order = b[2] if len(b) > 2 else 1
        (ea, xa, ya), (eb, xb, yb) = atoms[i], atoms[j]
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        dx, dy = xb - xa, yb - ya
        l = math.hypot(dx, dy)
        ux, uy = dx / l, dy / l
        nx, ny = -uy, ux
        # shared pair(s): a soft wash ellipse + the electron dots between the symbols
        wash = ellipse(mx, my, l * 0.22, 20 * order, 24, math.atan2(dy, dx))
        S.ink(wash, 1.6)
        S.fill(wash, C["gold"] if order == 1 else C["honey"], gap=5)
        for o in range(order):
            off = (o - (order - 1) / 2) * 16
            for s_ in (-7, 7):
                x, y = mx + ux * s_ + nx * off, my + uy * s_ + ny * off
                S.ink([(x, y), (x + 1.5, y + 0.8)], 6.0)
    for i, pairs in m["lone"].items():
        el, x, y = atoms[i]
        for (ang,) in pairs:
            a = math.radians(ang)
            cx, cy = x + math.cos(a) * 46, y + math.sin(a) * 46
            px, py = -math.sin(a) * 8, math.cos(a) * 8
            for sgn in (-1, 1):
                S.ink([(cx + px * sgn, cy + py * sgn), (cx + px * sgn + 1.5, cy + py * sgn + 0.8)], 6.0)
    el0, x0, y0 = atoms[0]
    S.part("shared_pair", ((atoms[0][1] + atoms[1][1]) / 2, (atoms[0][2] + atoms[1][2]) / 2 + 20), "Shared pair (bond)", 40, 370)
    if m["lone"]:
        i = next(iter(m["lone"]))
        a = math.radians(m["lone"][i][0][0])
        S.part("lone_pair", (atoms[i][1] + math.cos(a) * 46, atoms[i][2] + math.sin(a) * 46), "Lone pair", 470, 60)
    S.part("central_atom", (x0 + 30, y0 - 30), f"{el0}: central atom", 40, 60)
    return S


def _proc_lungs() -> Sketch:
    S = Sketch(760, 600)
    trachea = tube([(380, 30), (380, 210)], 40)
    bl = tube([(380, 205), (330, 250), (280, 280)], 26)
    br = tube([(380, 205), (430, 250), (480, 280)], 26)
    left = catmull([(300, 150), (240, 170), (170, 260), (130, 380), (140, 480), (210, 520), (300, 500), (340, 440), (344, 300), (330, 200)], closed=True)
    right = catmull([(460, 150), (520, 170), (590, 260), (630, 380), (620, 480), (550, 520), (460, 500), (420, 440), (416, 300), (430, 200)], closed=True)
    diaphragm = catmull([(90, 560), (200, 520), (380, 500), (560, 520), (670, 560)])
    S.ink(left, 2.8)
    S.ink(right, 2.8)
    S.ink(trachea, 2.4)
    for y in range(50, 200, 22):
        S.ink(catmull([(362, y), (380, y + 5), (398, y)]), 1.6)
    S.ink(bl, 2.2)
    S.ink(br, 2.2)
    for side in (-1, 1):
        base = (380 + side * 100, 280)
        for k, (dx, dy) in enumerate(((-40, 60), (10, 90), (50, 50), (-70, 140), (0, 170))):
            tip = (base[0] + side * dx, base[1] + dy)
            S.ink(catmull([base, ((base[0] + tip[0]) / 2 + side * 6, (base[1] + tip[1]) / 2), tip]), 1.8)
    S.ink(diaphragm, 3.0)
    # alveoli inset
    inset = ellipse(660, 120, 80, 80)
    S.ink(inset, 2.0)
    grapes = [ellipse(660 + dx, 120 + dy, 18, 18, 16) for dx, dy in ((-30, -20), (0, -34), (30, -18), (-36, 14), (0, 0), (34, 16), (-14, 36), (20, 40))]
    for g_ in grapes:
        S.ink(g_, 1.8)
    S.ink([(560, 230), (600, 175)], 1.4)
    S.fill(left, C["honey"], gap=8)
    S.fill(right, C["honey"], gap=8)
    S.fill(trachea, C["sky"], gap=6)
    S.fill(bl, C["sky"], gap=5)
    S.fill(br, C["sky"], gap=5)
    for g_ in grapes:
        S.fill(g_, C["rose"], gap=5)
    S.fill(diaphragm + [(670, 600), (90, 600)], C["terra"], gap=8)
    S.part("trachea", (362, 110), "Trachea", 330, 80, "right")
    S.part("bronchi", (330, 250), "Bronchi", 210, 200, "right")
    S.part("bronchioles", (200, 400), "Bronchioles", 40, 420)
    S.part("left_lung", (500, 380), "Left lung", 650, 300)
    S.part("right_lung", (250, 330), "Right lung", 40, 300)
    S.part("alveoli", (690, 160), "Alveoli", 620, 240)
    S.part("diaphragm", (560, 520), "Diaphragm", 600, 600)
    S.flow("air_in", [(420, 30), (420, 190)], "blue", "air in", 440, 110)
    S.flow("oxygen_to_blood", [(640, 110), (690, 160)], "red", "O_2 to blood", 680, 40)
    return S


def _proc_mitosis() -> Sketch:
    S = Sketch(1040, 340)
    names = [("interphase", "Interphase"), ("prophase", "Prophase"), ("metaphase", "Metaphase"), ("anaphase", "Anaphase"), ("telophase", "Telophase")]
    xs = [105, 310, 515, 720, 925]
    cy = 160
    def X_(x, y, col, ang=0.0, sz=16):
        c, s = math.cos(ang), math.sin(ang)
        for a in ((-1, -1), (1, -1)):
            p0 = (x + (a[0] * sz) * c - (a[1] * sz) * s, y + (a[0] * sz) * s + (a[1] * sz) * c)
            p1 = (x - (a[0] * sz) * c + (a[1] * sz) * s, y - (a[0] * sz) * s - (a[1] * sz) * c)
            S.ink([p0, p1], 4.0)
            S.strokes.append({"phase": "color", "color": col, "width": 6.0, "pts": [p0, p1]})
    def V(x, y, col, up):
        d = -1 if up else 1
        S.ink([(x - 12, y - d * 14), (x, y), (x + 12, y - d * 14)], 4.0)
        S.strokes.append({"phase": "color", "color": col, "width": 6.0, "pts": [(x - 12, y - d * 14), (x, y), (x + 12, y - d * 14)]})
    cells = []
    # interphase
    c0 = blob(xs[0], cy, 86, 80, (0.02, -0.02, 0.03))
    n0 = blob(xs[0], cy, 42, 38, (0.0, 0.03))
    S.ink(c0, 2.6); S.ink(n0, 2.2)
    for k in range(3):
        S.ink(catmull([(xs[0] - 26, cy - 14 + k * 12), (xs[0] - 8, cy - 22 + k * 14), (xs[0] + 10, cy - 8 + k * 10), (xs[0] + 24, cy - 18 + k * 14)]), 2.0)
    cells.append(c0)
    # prophase
    c1 = blob(xs[1], cy, 86, 80, (0.02, -0.02, 0.03))
    S.ink(c1, 2.6)
    S.ink(ellipse(xs[1], cy, 48, 44), 1.4)
    X_(xs[1] - 18, cy - 12, C["rose"], 0.3); X_(xs[1] + 18, cy + 14, C["blue"], -0.4)
    cells.append(c1)
    # metaphase
    c2 = blob(xs[2], cy, 86, 80, (0.02, -0.02, 0.03))
    S.ink(c2, 2.6)
    for dy in (-30, 0, 30):
        S.ink([(xs[2] - 70, cy), (xs[2] - 6, cy + dy)], 1.3); S.ink([(xs[2] + 70, cy), (xs[2] + 6, cy + dy)], 1.3)
    X_(xs[2], cy - 26, C["rose"], 0.0, 13); X_(xs[2], cy + 26, C["blue"], 0.0, 13)
    S.ink([(xs[2], cy - 64), (xs[2], cy + 64)], 1.2)
    cells.append(c2)
    # anaphase (slightly long cell)
    c3 = blob(xs[3], cy, 96, 74, (0.02, -0.02, 0.03))
    S.ink(c3, 2.6)
    for sx in (-1, 1):
        S.ink([(xs[3] + sx * 80, cy), (xs[3] + sx * 34, cy - 20)], 1.3)
        S.ink([(xs[3] + sx * 80, cy), (xs[3] + sx * 34, cy + 20)], 1.3)
    V(xs[3] - 34, cy - 20, C["rose"], False); V(xs[3] - 34, cy + 20, C["blue"], False)
    V(xs[3] + 34, cy - 20, C["rose"], False); V(xs[3] + 34, cy + 20, C["blue"], False)
    cells.append(c3)
    # telophase: pinched in the middle, two nuclei
    c4 = catmull([(xs[4] - 92, cy), (xs[4] - 70, cy - 64), (xs[4] - 20, cy - 66), (xs[4], cy - 34), (xs[4] + 20, cy - 66), (xs[4] + 70, cy - 64),
                  (xs[4] + 92, cy), (xs[4] + 70, cy + 64), (xs[4] + 20, cy + 66), (xs[4], cy + 34), (xs[4] - 20, cy + 66), (xs[4] - 70, cy + 64)], closed=True)
    S.ink(c4, 2.6)
    na, nb = ellipse(xs[4] - 46, cy, 26, 26), ellipse(xs[4] + 46, cy, 26, 26)
    S.ink(na, 2.0); S.ink(nb, 2.0)
    cells.append(c4)
    holes = {0: [n0]}
    for i, c_ in enumerate(cells):
        S.fill(c_, C["wash"] if i else C["wash"], gap=9, holes=holes.get(i, []))
    S.fill(n0, C["lilac"], gap=6)
    S.fill(na, C["lilac"], gap=6); S.fill(nb, C["lilac"], gap=6)
    for i, ((pid, name), x) in enumerate(zip(names, xs)):
        S.part(pid, (x, cy + 76 if i % 2 == 0 else cy - 76), name, x, 300 if i % 2 == 0 else 40, "center")
    for i in range(4):
        S.flow(f"step_{i + 1}", [(xs[i] + 92, cy), (xs[i + 1] - 92, cy)], "orange")
    return S


def _proc_photosynthesis() -> Sketch:
    S = Sketch(940, 600)
    leaf = catmull([(260, 330), (360, 200), (520, 150), (700, 170), (800, 240), (700, 330), (540, 400), (380, 410)], closed=True)
    stem = tube([(262, 332), (220, 420), (200, 560)], 14)
    S.ink(leaf, 2.8)
    S.ink(catmull([(262, 330), (420, 290), (600, 240), (790, 240)]), 2.2)
    for x0, y0, x1, y1 in ((380, 300, 430, 210), (480, 274, 540, 170), (580, 248, 650, 175), (420, 290, 470, 385), (520, 262, 590, 370), (640, 236, 700, 320)):
        S.ink(catmull([(x0, y0), ((x0 + x1) / 2 + 6, (y0 + y1) / 2), (x1, y1)]), 1.6)
    S.ink(stem, 2.4)
    sun = ellipse(110, 100, 56, 56)
    S.ink(sun, 2.6)
    for k in range(10):
        a = 2 * math.pi * k / 10
        S.ink([(110 + math.cos(a) * 70, 100 + math.sin(a) * 70), (110 + math.cos(a) * 92, 100 + math.sin(a) * 92)], 2.2)
    chl = ellipse(560, 330, 32, 16, 24, -0.3)
    S.ink(chl, 2.0)
    S.fill(leaf, C["leaf"], gap=7, holes=[chl])
    S.fill(chl, C["green"], gap=4)
    S.fill(stem, C["green"], gap=5)
    S.fill(sun, C["gold"])
    S.part("leaf", (720, 280), "Leaf", 820, 330)
    S.part("chloroplast", (560, 330), "Chloroplast", 700, 470)
    S.part("sun", (150, 130), "Sun", 200, 60)
    S.part("stem", (214, 470), "Stem", 140, 500, "right")
    S.flow("sunlight", [(190, 160), (380, 250)], "orange", "light energy", 200, 236, "right")
    S.flow("carbon_dioxide_in", [(40, 360), (250, 340)], "teal", "CO_2 in", 40, 330)
    S.flow("water_in", [(240, 560), (250, 360)], "blue", "H_2O from roots", 280, 560)
    S.flow("oxygen_out", [(760, 300), (900, 380)], "teal", "O_2 out", 820, 440)
    S.flow("glucose_made", [(560, 360), (560, 440)], "orange", "glucose (sugar)", 580, 430)
    return S


# ---------------------------------------------------------------------------
# Topics: keywords / synonyms map a student's question to a drawing (no exact-text lookup).
TOPICS: Dict[str, Dict[str, Any]] = {
    "heart": {"title": "The heart", "build": _proc_heart,
              "keywords": ["heart", "hearts", "cardiac", "atrium", "atria", "ventricle", "ventricles", "aorta", "vena cava", "heartbeat",
                           "heart beat", "blood flow", "blood move", "blood moves", "blood travel", "blood travels", "blood pumped", "pumps blood",
                           "circulatory system", "circulation", "heart valves", "septum"]},
    "volcano": {"title": "Volcano", "build": _proc_volcano,
                "keywords": ["volcano", "volcanoes", "volcanic", "magma", "lava", "eruption", "eruptions", "erupt", "erupts", "magma chamber", "crater"]},
    "neuron": {"title": "Neuron", "build": _proc_neuron,
               "keywords": ["neuron", "neurons", "nerve cell", "nerve cells", "axon", "axons", "dendrite", "dendrites", "myelin", "action potential",
                            "nerve impulse", "nerve signal", "nerve signals", "soma", "node of ranvier", "neurone"]},
    "plant_cell": {"title": "Plant cell", "build": _proc_plant_cell,
                   "keywords": ["plant cell", "plant cells", "cell wall", "chloroplast", "chloroplasts", "central vacuole"],
                   "not_if": ["animal cell", "animal cells"]},
    "animal_cell": {"title": "Animal cell", "build": _proc_animal_cell,
                    "keywords": ["animal cell", "animal cells", "cell organelles", "organelles", "organelle", "parts of a cell", "parts of the cell",
                                 "cell structure", "mitochondria", "mitochondrion", "golgi", "endoplasmic reticulum", "lysosome", "cell membrane",
                                 "human cell", "eukaryotic cell"],
                    "not_if": ["plant cell", "plant cells"]},
    "atom": {"title": "The atom", "build": _proc_atom,
             "keywords": ["atom", "atoms", "atomic structure", "proton", "protons", "neutron", "neutrons", "electron shell", "electron shells",
                          "bohr model", "nucleus of an atom", "subatomic"]},
    "dna": {"title": "DNA", "build": _proc_dna,
            "keywords": ["dna", "double helix", "base pair", "base pairs", "nucleotide", "nucleotides", "base pairing", "genetic code"]},
    "water_cycle": {"title": "The water cycle", "build": _proc_water_cycle,
                    "keywords": ["water cycle", "hydrologic cycle", "hydrological cycle", "evaporation", "condensation", "precipitation", "transpiration",
                                 "where does rain come from", "how does rain form", "how rain forms", "rain form"]},
    "solar_system": {"title": "The solar system", "build": _proc_solar_system,
                     "keywords": ["solar system", "planets", "order of the planets", "the planets", "planet order", "asteroid belt", "inner planets",
                                  "outer planets", "gas giants"]},
    "lewis_h2o": {"title": "Lewis structure: H₂O", "build": lambda: _lewis("H2O"),
                  "keywords": ["lewis h2o", "lewis structure of water", "lewis structure for water", "lewis dot structure of water", "lewis water",
                               "water lewis", "h2o lewis", "lewis structure", "lewis structures", "lewis dot", "electron dot", "dot structure"],
                  "not_if": ["co2", "carbon dioxide", "ch4", "methane", "nh3", "ammonia", "nacl", "o2", "n2", "hcl", "so2", "no2", "c2h", "ccl4", "pcl", "bf3", "sf6", "hcn"]},
    "lewis_co2": {"title": "Lewis structure: CO₂", "build": lambda: _lewis("CO2"),
                  "keywords": ["lewis co2", "co2 lewis", "lewis structure of co2", "lewis structure of carbon dioxide", "carbon dioxide lewis", "lewis carbon dioxide"]},
    "lewis_ch4": {"title": "Lewis structure: CH₄", "build": lambda: _lewis("CH4"),
                  "keywords": ["lewis ch4", "ch4 lewis", "lewis structure of ch4", "lewis structure of methane", "methane lewis", "lewis methane"]},
    "lewis_nh3": {"title": "Lewis structure: NH₃", "build": lambda: _lewis("NH3"),
                  "keywords": ["lewis nh3", "nh3 lewis", "lewis structure of nh3", "lewis structure of ammonia", "ammonia lewis", "lewis ammonia"]},
    "lungs": {"title": "The lungs", "build": _proc_lungs,
              "keywords": ["lung", "lungs", "respiratory system", "breathing", "breathe", "we breathe", "alveoli", "alveolus", "bronchi", "bronchus",
                           "bronchioles", "trachea", "windpipe", "diaphragm", "gas exchange"]},
    "mitosis": {"title": "Mitosis", "build": _proc_mitosis,
                "keywords": ["mitosis", "cell division", "cells divide", "cell divides", "prophase", "metaphase", "anaphase", "telophase", "cytokinesis",
                             "phases of mitosis", "stages of mitosis"],
                "not_if": ["meiosis"]},
    "photosynthesis": {"title": "Photosynthesis", "build": _proc_photosynthesis,
                       "keywords": ["photosynthesis", "photosynthesize", "photosynthesise", "plants make food", "plants make their food",
                                    "how do plants make", "how plants make", "light reactions", "calvin cycle", "chlorophyll"]},
}


def _norm(text: str) -> str:
    t = (text or "").lower()
    t = t.replace("₂", "2").replace("₃", "3").replace("₄", "4").replace("’", "'")
    return " " + re.sub(r"[^a-z0-9]+", " ", t).strip() + " "


LEWIS_CUE = re.compile(r"\b(lewis|dot structure|dot diagram|electron dot|dot and cross)\b")
LEWIS_MOLS = [("lewis_h2o", r"\b(h2o|water)\b"), ("lewis_co2", r"\b(co2|carbon dioxide)\b"),
              ("lewis_ch4", r"\b(ch4|methane)\b"), ("lewis_nh3", r"\b(nh3|ammonia)\b")]
FORMULA = re.compile(r"\b(?:[A-Z][a-z]?\d*){2,}\b")


def _lewis_topic(raw: str, q: str) -> Optional[str]:
    """Lewis requests: the drawing for the named molecule; a molecule we have not drawn -> None
    (the lewis template builds it); no molecule named -> water, the classic first example."""
    for key, rx in LEWIS_MOLS:
        if re.search(rx, q):
            return key
    if FORMULA.search(raw or "") or re.search(r"\b(nacl|hcl|o2|n2|so2|no2|bf3|ccl4|pcl5|sf6|hcn|c2h\w*|ozone|ethene|ethane)\b", q):
        return None
    return "lewis_h2o"


def match_topic(text: str) -> Optional[str]:
    """Map a question (or a model's subject) to a starter-set drawing by keywords / synonyms.

    Whole-word, case- and punctuation-insensitive; the longest matching phrase wins, so 'plant cell'
    beats 'cell membrane' and 'lewis structure of co2' beats 'lewis structure'. Returns None when
    nothing fits (the lesson then uses a structured diagram template, never a placeholder)."""
    q = _norm(text)
    if LEWIS_CUE.search(q):
        return _lewis_topic(text, q)
    best, score = None, 0
    for key, spec in TOPICS.items():
        if key.startswith("lewis_"):
            continue
        if any(f" {_norm(n).strip()} " in q for n in spec.get("not_if", [])):
            continue
        for kw in spec["keywords"]:
            k = " " + _norm(kw).strip() + " "
            if k in q and len(k) > score:
                best, score = key, len(k)
    return best


_CACHE: Dict[str, Dict[str, Any]] = {}


def sketch_payload(topic: str) -> Optional[Dict[str, Any]]:
    """The saved stroke payload for a topic (built once per process)."""
    spec = TOPICS.get(topic)
    if not spec:
        return None
    if topic not in _CACHE:
        _CACHE[topic] = spec["build"]().payload(topic, spec["title"])
    return _CACHE[topic]
