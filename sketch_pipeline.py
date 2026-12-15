"""
LucidPie Live Tutor — notebook drawings for ANY topic.

Order, for every picture the lesson needs:

1. Starter set (sketch_library): hand-coded drawings for the most common topics, matched by meaning
   (keywords / synonyms), instant.
2. Cache: every drawing that passed the gate before, keyed by a canonical subject (instant, free).
3. AI strokes: a separate structured call writes a NEW drawing in the starter set's own format. It plans
   first (each part's position and size on a 0-100 grid), then gives each part's outline and detail
   strokes; the hand-coded heart and volcano are its examples. The server renders it exactly like the
   starter set: ink outlines, then colored-pencil hatching clipped to each part, then a fine re-ink.
4. Quality gate on every AI drawing: fills the box, parts don't collide, recognisable (enough real parts,
   not one blob), not sparse, labels fit. Failures are repaired (rescale to fill, separate colliding
   parts, drop broken ones) and re-checked; if it still fails the model gets one retry with the gate's
   reasons.
5. Image path: subjects too complex for strokes (scenes, realistic anatomy), or a drawing that failed the
   gate twice, go to image generation + tracing (sketch_service). The traced result is gated too.
6. Nothing passed: None. The caller uses a clean structured diagram template, never a placeholder.

Everything that passes is cached, so the next student who asks gets it instantly and for free.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

try:  # package or flat layout
    from lucidpie import sketch_library as SL  # type: ignore
except Exception:  # noqa: BLE001
    import sketch_library as SL  # type: ignore

logger = logging.getLogger(__name__)

Pt = Tuple[float, float]
FILLS = ["none", "blue", "sky", "cobalt", "rose", "honey", "gold", "terra", "umber", "green", "leaf", "slate", "grey", "purple", "lilac", "wash"]
ARROW_COLORS = ["blue", "red", "green", "orange", "teal", "purple"]
ASPECTS = {"wide": (900.0, 540.0), "square": (680.0, 600.0), "tall": (560.0, 680.0)}
MAX_PARTS = 16
MAX_LABELS = 10
BOARD_AVAIL_W = 1040.0  # the board is 1200 units wide on every device; minus margins
BOARD_AVAIL_H = 560.0   # a page body below a heading
LABEL_SIZE = 4.3
CHAR_W = 5.0  # handwriting advance per character (x label size): measured 4.1 avg, up to 5.9 for wide words
LINE_H = (8.1 + 3.6) * LABEL_SIZE + 8  # vertical room one label needs

# ---------------------------------------------------------------------------
# Structured-output schema for one drawing


def _S() -> Dict[str, Any]:
    return {"type": "string"}


def _N() -> Dict[str, Any]:
    return {"type": "number"}


def _obj(props: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _arr(items: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "array", "items": items}


_POINT = _arr(_N())
DRAWING_SCHEMA = _obj({
    "subject": _S(),
    "too_complex": {"type": "boolean"},
    "aspect": {"type": "string", "enum": list(ASPECTS)},
    "parts": _arr(_obj({
        "id": _S(),
        "label": _S(),
        "x": _N(), "y": _N(), "w": _N(), "h": _N(),
        "outline": _arr(_POINT),
        "smooth": {"type": "boolean"},
        "fill": {"type": "string", "enum": FILLS},
        "details": _arr(_arr(_POINT)),
    })),
    "arrows": _arr(_obj({"from": _S(), "to": _S(), "label": _S(), "color": {"type": "string", "enum": ARROW_COLORS}})),
})


def response_format() -> Dict[str, Any]:
    return {"type": "json_schema", "json_schema": {"name": "board_drawing", "strict": True, "schema": DRAWING_SCHEMA}}


# ---------------------------------------------------------------------------
# Few-shot examples: the hand-coded heart and volcano, in the drawing schema
def _grid(pts: Sequence[Pt], W: float, H: float, n: int = 16) -> List[List[float]]:
    P = list(pts)
    if len(P) > 1 and P[0] == P[-1]:
        P = P[:-1]
    if len(P) > n:
        P = [P[int(i * len(P) / n)] for i in range(n)]
    return [[round(x * 100 / W, 1), round(y * 100 / H, 1)] for x, y in P]


def _ex_part(pid, label, pts, W, H, fill, smooth=True, details=()):
    g = _grid(pts, W, H)
    xs, ys = [p[0] for p in g], [p[1] for p in g]
    return {"id": pid, "label": label, "x": round(min(xs), 1), "y": round(min(ys), 1), "w": round(max(xs) - min(xs), 1),
            "h": round(max(ys) - min(ys), 1), "outline": g, "smooth": smooth, "fill": fill,
            "details": [_grid(d, W, H, 6) for d in details]}


def _fit_example(d: Dict[str, Any]) -> Dict[str, Any]:
    """Examples must pass the same gate: run them through repair (fills 6..94, keeps proportions)."""
    fixed, _ = repair(sanitize(d))
    for p in fixed["parts"]:
        xs, ys = [q[0] for q in p["outline"]], [q[1] for q in p["outline"]]
        p.update({"x": round(min(xs), 1), "y": round(min(ys), 1), "w": round(max(xs) - min(xs), 1), "h": round(max(ys) - min(ys), 1)})
        p["outline"] = [[round(x, 1), round(y, 1)] for x, y in p["outline"]]
        p["details"] = [[[round(x, 1), round(y, 1)] for x, y in s_] for s_ in p["details"]]
        p.pop("box", None)
    keys = ["id", "label", "x", "y", "w", "h", "outline", "smooth", "fill", "details"]
    fixed["parts"] = [{k: p[k] for k in keys} for p in fixed["parts"]]
    return fixed


def example_drawings() -> List[Dict[str, Any]]:
    return [_fit_example(d) for d in _raw_examples()]


def _raw_examples() -> List[Dict[str, Any]]:
    W, H = 720.0, 560.0
    heart = {
        "subject": "human heart", "too_complex": False, "aspect": "square",
        "parts": [
            _ex_part("heart_wall", "Heart muscle", SL.catmull([(240, 180), (218, 250), (216, 330), (262, 442), (440, 548), (556, 450), (612, 282), (596, 206), (552, 182), (412, 190)], closed=True), W, H, "none"),
            _ex_part("right_atrium", "Right atrium", SL.blob(300, 255, 58, 48), W, H, "blue"),
            _ex_part("right_ventricle", "Right ventricle", [(242, 320), (320, 312), (398, 322), (404, 400), (392, 478), (346, 492), (284, 446), (248, 388)], W, H, "blue"),
            _ex_part("left_atrium", "Left atrium", SL.blob(530, 250, 52, 42), W, H, "rose"),
            _ex_part("left_ventricle", "Left ventricle", [(432, 322), (505, 312), (584, 322), (582, 380), (548, 444), (478, 508), (442, 526), (424, 470), (420, 400)], W, H, "rose",
                     details=[[(414, 202), (420, 300), (416, 400), (432, 528)]]),
            _ex_part("aorta", "Aorta", SL.tube([(456, 300), (458, 200), (452, 132), (426, 94), (386, 82), (346, 94), (322, 126), (318, 182)], 38), W, H, "rose"),
            _ex_part("vena_cava", "Vena cava", SL.tube([(262, 70), (262, 214)], 38), W, H, "blue", smooth=False),
            _ex_part("pulmonary_artery", "Pulmonary artery", SL.tube([(372, 316), (382, 240), (404, 186), (470, 156), (560, 142), (650, 140)], 32), W, H, "blue"),
        ],
        "arrows": [{"from": "vena_cava", "to": "right_atrium", "label": "", "color": "blue"},
                   {"from": "left_ventricle", "to": "aorta", "label": "to the body", "color": "red"}],
    }
    W2, H2 = 900.0, 680.0
    volcano = {
        "subject": "volcano cross-section", "too_complex": False, "aspect": "square",
        "parts": [
            _ex_part("cone", "Layers of ash and lava", [(140, 430), (290, 310), (390, 215), (425, 166), (450, 182), (475, 166), (510, 215), (610, 310), (760, 430)], W2, H2, "terra",
                     details=[[(262, 334), (360, 326), (424, 306)], [(478, 306), (548, 326), (640, 334)]]),
            _ex_part("crust", "Crust", [(40, 430), (860, 430), (860, 548), (40, 548)], W2, H2, "umber", smooth=False),
            _ex_part("magma_chamber", "Magma chamber", SL.blob(450, 604, 170, 50), W2, H2, "rose"),
            _ex_part("main_vent", "Main vent", SL.tube([(450, 566), (448, 470), (452, 330), (450, 182)], 24), W2, H2, "rose"),
            _ex_part("ash_cloud", "Ash cloud", SL.blob(486, 80, 110, 46, (0.06, -0.04, 0.05, 0.0)), W2, H2, "slate"),
        ],
        "arrows": [{"from": "magma_chamber", "to": "main_vent", "label": "magma rises", "color": "red"}],
    }
    return [heart, volcano]


DRAWING_PROMPT = """You draw ONE notebook illustration for a live tutor's whiteboard. It is rendered as a hand-drawn
textbook diagram: black ink outlines, then colored-pencil fill inside each part, then labels with pointer lines
(the server places the labels; you never place text).

Coordinates: a 0-100 grid on both axes over the canvas (aspect "wide" 900x540, "square" 680x600, "tall" 560x680).
x grows right, y grows DOWN.

PLAN FIRST, THEN DRAW:
1. Choose the aspect that fits the subject's real shape.
2. List the parts a textbook would show (4-12 parts). For each, decide its box (x, y = top-left, w, h) so that:
   - together the parts fill the canvas (the drawing spans at least 85% of its long side and half of its short side);
   - parts that sit INSIDE another part (nucleus in a cell, chamber in a heart) have boxes inside their parent;
   - parts that sit SIDE BY SIDE do not overlap by more than a sliver;
   - the shape as a whole is the real object's silhouette (a kidney is bean-shaped, an eye is a sphere with a lens
     at the front, a nephron is a looped tube), not a generic oval with a cross.
3. Then draw each part:
   - outline: 8-20 points tracing its true shape, inside its box, in order around the edge (closed automatically).
     smooth=true for organic shapes (organs, cells, clouds), false for straight-edged ones (plates, wires, boxes).
     Tubes and vessels are long thin closed outlines that follow the tube's path.
   - fill: a pencil colour that matches textbook convention (oxygen-rich red = "rose", oxygen-poor = "blue",
     plants "leaf"/"green", rock "terra"/"umber", water "sky"/"blue", "none" for an outline-only part).
   - details: up to 4 short open strokes inside the part (folds, layers, striations, veins), each 2-6 points.
4. arrows: processes and flows between parts (blood flow, filtrate path, electron flow), from part id to part id,
   with a short label or "".
5. label: the textbook name, at most 24 characters.
6. too_complex=true ONLY for subjects that cannot be drawn as a diagram of outlined parts (a crowded historical
   scene, a photo-realistic landscape). Diagrams, organs, cycles, apparatus, maps and setups are never too complex.

Two examples of drawings at the required quality, in this exact format:
{examples}
"""


def drawing_messages(subject: str, question: str, feedback: Optional[List[str]] = None) -> List[Dict[str, str]]:
    ex = "\n".join(json.dumps(e, separators=(",", ":")) for e in example_drawings())
    msgs = [{"role": "system", "content": DRAWING_PROMPT.format(examples=ex)},
            {"role": "user", "content": f"Draw: {subject}\nThe student asked: {question}"}]
    if feedback:
        msgs.append({"role": "user", "content": "Your last drawing failed the quality check: " + "; ".join(feedback[:6]) +
                     ". Draw it again and fix exactly those problems."})
    return msgs


# ---------------------------------------------------------------------------
# Geometry utilities on the 0-100 grid
def _area(pts: Sequence[Sequence[float]]) -> float:
    a = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2


def _bbox(pts: Sequence[Sequence[float]]) -> Tuple[float, float, float, float]:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _inter(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h)


def _barea(b) -> float:
    return max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))


def _inside(p: Sequence[float], poly: Sequence[Sequence[float]]) -> bool:
    x, y = p
    c = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < (x1 - x0) * (y - y0) / ((y1 - y0) or 1e-9) + x0:
            c = not c
    return c


def _ellipse_like(pts: Sequence[Sequence[float]]) -> bool:
    """True when an outline is basically a plain ellipse (fills its bbox like an ellipse, convex, regular)."""
    b = _bbox(pts)
    ratio = _area(pts) / _barea(b)
    return 0.70 <= ratio <= 0.84 and len(pts) <= 24


def _clean_pt(p: Any) -> Optional[List[float]]:
    if isinstance(p, (list, tuple)) and len(p) >= 2:
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError):
            return None
        if math.isfinite(x) and math.isfinite(y):
            return [max(-2.0, min(102.0, x)), max(-2.0, min(102.0, y))]
    return None


def _short(s: Any, n: int = 24) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip().strip("*_~=")
    if len(t) > n:
        t = t[: n - 1].rsplit(" ", 1)[0].rstrip(",;:-") or t[:n]
    return t


# ---------------------------------------------------------------------------
# Sanitize -> repair -> gate
def sanitize(d: Any) -> Dict[str, Any]:
    """Coerce a model drawing into the schema, dropping anything unusable."""
    d = d if isinstance(d, dict) else {}
    parts = []
    seen = set()
    for raw in (d.get("parts") or [])[:MAX_PARTS * 2]:
        if not isinstance(raw, dict):
            continue
        pid = re.sub(r"[^a-z0-9_]+", "_", str(raw.get("id") or raw.get("label") or "").lower()).strip("_")[:32]
        if not pid or pid in seen:
            continue
        outline = [q for q in (_clean_pt(p) for p in (raw.get("outline") or [])[:40]) if q]
        if len(outline) >= 2 and outline[0] == outline[-1]:
            outline = outline[:-1]
        details = []
        for stroke in (raw.get("details") or [])[:6]:
            pts = [q for q in (_clean_pt(p) for p in (stroke or [])[:10]) if q]
            if len(pts) >= 2:
                details.append(pts)
        fill = raw.get("fill") if raw.get("fill") in FILLS else "none"
        seen.add(pid)
        parts.append({"id": pid, "label": _short(raw.get("label") or pid.replace("_", " ")), "outline": outline,
                      "smooth": bool(raw.get("smooth", True)), "fill": fill, "details": details,
                      "box": [float(raw.get("x") or 0), float(raw.get("y") or 0), float(raw.get("w") or 0), float(raw.get("h") or 0)]})
    ids = {p["id"] for p in parts}
    arrows = []
    for a in (d.get("arrows") or [])[:8]:
        if isinstance(a, dict):
            f = re.sub(r"[^a-z0-9_]+", "_", str(a.get("from") or "").lower()).strip("_")
            t = re.sub(r"[^a-z0-9_]+", "_", str(a.get("to") or "").lower()).strip("_")
            if f in ids and t in ids and f != t:
                arrows.append({"from": f, "to": t, "label": _short(a.get("label"), 18), "color": a.get("color") if a.get("color") in ARROW_COLORS else "red"})
    aspect = d.get("aspect") if d.get("aspect") in ASPECTS else "wide"
    return {"subject": _short(d.get("subject"), 60), "too_complex": bool(d.get("too_complex")), "aspect": aspect, "parts": parts, "arrows": arrows}


def _children(parts: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    """part id -> ids of parts that sit inside it (most of their box within its box)."""
    out: Dict[str, List[str]] = {p["id"]: [] for p in parts}
    for a in parts:
        ba = _bbox(a["outline"])
        for b in parts:
            if a is b:
                continue
            bb = _bbox(b["outline"])
            if _barea(bb) < _barea(ba) and _inter(ba, bb) >= 0.85 * _barea(bb):
                out[a["id"]].append(b["id"])
    return out


def repair(d: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str]]:
    """Deterministic fixes: drop broken parts, trust outlines over declared boxes, pull apart colliding
    siblings, then scale the whole drawing to fill the canvas (6..94)."""
    notes: List[str] = []
    parts = []
    for p in d["parts"]:
        if len(p["outline"]) < 3 or _area(p["outline"]) < 0.25:
            # A part drawn as a thin tube/line still counts if its box is long enough; else drop it.
            if len(p["outline"]) >= 2 and max(_bbox(p["outline"])[2] - _bbox(p["outline"])[0], _bbox(p["outline"])[3] - _bbox(p["outline"])[1]) > 8:
                pts = p["outline"]
                p = dict(p, outline=pts + [[x + 0.8, y + 0.8] for x, y in reversed(pts)])
            else:
                notes.append(f"dropped broken part {p['id']}")
                continue
        parts.append(p)
    d = dict(d, parts=parts)
    if not parts:
        return d, notes

    # Separate colliding siblings (neither inside the other): move the smaller one (and what sits inside it)
    # away from the larger along the line between their centres.
    kids = _children(parts)
    by_id = {p["id"]: p for p in parts}

    def move(pid: str, dx: float, dy: float, seen=None):
        seen = seen or set()
        if pid in seen:
            return
        seen.add(pid)
        q = by_id[pid]
        q["outline"] = [[x + dx, y + dy] for x, y in q["outline"]]
        q["details"] = [[[x + dx, y + dy] for x, y in s] for s in q["details"]]
        for c in kids.get(pid, []):
            move(c, dx, dy, seen)

    for _ in range(30):
        worst = None
        for i, a in enumerate(parts):
            for b in parts[i + 1:]:
                if b["id"] in kids[a["id"]] or a["id"] in kids[b["id"]]:
                    continue
                ba, bb = _bbox(a["outline"]), _bbox(b["outline"])
                ov = _inter(ba, bb) / min(_barea(ba), _barea(bb))
                if ov > 0.30 and (worst is None or ov > worst[0]):
                    worst = (ov, a, b)
        if not worst:
            break
        _, a, b = worst
        small, big = (a, b) if _barea(_bbox(a["outline"])) < _barea(_bbox(b["outline"])) else (b, a)
        bs, bg = _bbox(small["outline"]), _bbox(big["outline"])
        cx, cy = (bs[0] + bs[2]) / 2 - (bg[0] + bg[2]) / 2, (bs[1] + bs[3]) / 2 - (bg[1] + bg[3]) / 2
        l = math.hypot(cx, cy) or 1
        move(small["id"], cx / l * 3.0, cy / l * 3.0)
        notes.append(f"separated {small['id']} from {big['id']}")
    notes = list(dict.fromkeys(notes))

    # Pick the canvas whose shape fits the drawing (a tall organ on a tall canvas), keeping its proportions.
    allp = [q for p in parts for q in p["outline"]] + [q for p in parts for s in p["details"] for q in s]
    x0, y0, x1, y1 = _bbox(allp)
    W, H = ASPECTS[d["aspect"]]
    ratio = max(1e-6, (x1 - x0) * W) / max(1e-6, (y1 - y0) * H)
    best = min(ASPECTS, key=lambda a: abs(math.log(ratio) - math.log(ASPECTS[a][0] / ASPECTS[a][1])))
    if best != d["aspect"]:
        W2, H2 = ASPECTS[best]
        sx, sy = W / W2, H / H2
        for p in parts:
            p["outline"] = [[x * sx, y * sy] for x, y in p["outline"]]
            p["details"] = [[[x * sx, y * sy] for x, y in st] for st in p["details"]]
        d["aspect"] = best
        W, H = W2, H2
        notes.append(f"canvas {best}")
        allp = [q for p in parts for q in p["outline"]] + [q for p in parts for s in p["details"] for q in s]
        x0, y0, x1, y1 = _bbox(allp)
    # Fill the canvas: scale + centre the union of everything into 6..94 (keep proportions).
    span_x, span_y = max(1e-6, (x1 - x0) * W), max(1e-6, (y1 - y0) * H)
    k = min(88 * W / span_x, 88 * H / span_y)  # uniform scale in board units
    if abs(k - 1) > 0.03 or x0 < 4 or y0 < 4 or x1 > 96 or y1 > 96:
        cxg, cyg = (x0 + x1) / 2, (y0 + y1) / 2

        def T(p):
            return [round(50 + (p[0] - cxg) * k, 2), round(50 + (p[1] - cyg) * k, 2)]
        for p in parts:
            p["outline"] = [T(q) for q in p["outline"]]
            p["details"] = [[T(q) for q in s] for s in p["details"]]
        if k > 1.05:
            notes.append("scaled up to fill the box")
        elif k < 0.95:
            notes.append("scaled down to fit the box")
    return d, notes


def gate(d: Dict[str, Any]) -> Tuple[bool, List[str], Dict[str, Any]]:
    """Quality checks every drawing must pass before a student sees it."""
    reasons: List[str] = []
    parts = d.get("parts") or []
    m: Dict[str, Any] = {"parts": len(parts)}
    if len(parts) < 3:
        reasons.append(f"only {len(parts)} parts; draw at least 4 recognisable parts")
        return False, reasons, m
    allp = [q for p in parts for q in p["outline"]]
    x0, y0, x1, y1 = _bbox(allp)
    m["span"] = [round(x1 - x0, 1), round(y1 - y0, 1)]
    if max(x1 - x0, y1 - y0) < 80 or min(x1 - x0, y1 - y0) < 45:
        reasons.append("drawing does not fill the box (spread the parts over the whole canvas)")
    # collisions between siblings
    kids = _children(parts)
    hits = []
    for i, a in enumerate(parts):
        for b in parts[i + 1:]:
            if b["id"] in kids[a["id"]] or a["id"] in kids[b["id"]]:
                continue
            ba, bb = _bbox(a["outline"]), _bbox(b["outline"])
            if _inter(ba, bb) / min(_barea(ba), _barea(bb)) > 0.35:
                hits.append(f"{a['id']}/{b['id']}")
    m["collisions"] = hits
    if hits:
        reasons.append("parts collide: " + ", ".join(hits[:4]))
    # recognisable silhouette, not a generic blob
    areas = sorted((_area(p["outline"]) for p in parts), reverse=True)
    m["largest_pct"] = round(areas[0] / 100.0, 1)  # % of the 100x100 grid
    if areas[0] < 600:
        reasons.append("no major shape (the main part covers under 6% of the box)")
    shaped = [p for p in parts if len(p["outline"]) >= 8 and not _ellipse_like(p["outline"])]
    m["shaped_parts"] = len(shaped)
    if not shaped:
        reasons.append("every part is a plain oval or box; trace the real shapes")
    if len(parts) <= 3 and all(_ellipse_like(p["outline"]) or len(p["outline"]) <= 5 for p in parts):
        reasons.append("generic drawing (a few ovals); draw the real object")
    # not sparse
    filled = [p for p in parts if p["fill"] != "none"]
    m["filled"] = len(filled)
    pts_total = len(allp) + sum(len(s) for p in parts for s in p["details"])
    m["points"] = pts_total
    if len(parts) < 4 and sum(len(p["details"]) for p in parts) < 3:
        reasons.append("too sparse: fewer than 4 parts and almost no detail")
    if len(filled) < 2:
        reasons.append("fewer than 2 coloured parts")
    if pts_total < 36:
        reasons.append("too few points to look hand-drawn (trace outlines with 8-20 points)")
    # labels fit (the placer must be able to put every label beside the drawing without overlaps)
    W, H = ASPECTS[d.get("aspect") or "wide"]
    labels = [p for p in parts if p["label"]][:MAX_LABELS]
    per_side = int(H / LINE_H) + 2
    if len(labels) > 2 * per_side:
        reasons.append("too many labels for the space")
    m["labels"] = len(labels)
    return (not reasons), reasons, m


# ---------------------------------------------------------------------------
# Rendering (same look as the starter set) + automatic label placement
def anchor_of(outline: Sequence[Sequence[float]], holes: Sequence[Sequence[Sequence[float]]] = (), toward: Optional[float] = None) -> List[float]:
    """A point on the part's own visible area: inside its outline, outside the parts drawn inside it.
    With `toward` (an x), prefer the visible area on that side (labels point at the near edge)."""
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    c = [sum(xs) / len(xs), sum(ys) / len(ys)]
    if _inside(c, outline) and not any(_inside(c, h) for h in holes) and toward is None:
        return c
    b = _bbox(outline)
    cands = []
    for i in range(1, 16):
        for j in range(1, 16):
            q = [b[0] + (b[2] - b[0]) * i / 16, b[1] + (b[3] - b[1]) * j / 16]
            if _inside(q, outline) and not any(_inside(q, h) for h in holes):
                cands.append(q)
    if not cands:
        return c if _inside(c, outline) else [outline[0][0], outline[0][1]]
    cy = (b[1] + b[3]) / 2
    if toward is not None:
        return min(cands, key=lambda q: abs(q[0] - toward) + 0.6 * abs(q[1] - cy))
    return min(cands, key=lambda q: (q[0] - c[0]) ** 2 + (q[1] - c[1]) ** 2)


def place_labels(parts: List[Dict[str, Any]], W: float, H: float, draw_box: Tuple[float, float, float, float]) -> Dict[str, Dict[str, Any]]:
    """Textbook layout: labels in a column left or right of the drawing (nearest side), sorted by the
    height of what they point at, one label line apart, so pointer lines never cross much and no two
    labels touch. Board units."""
    dx0, dy0, dx1, dy1 = draw_box
    mid = (dx0 + dx1) / 2
    sides = {"left": [], "right": []}
    for p in parts:
        side = "left" if p["anchor"][0] < mid else "right"
        sides[side].append(p)
    cap = max(3, int((dy1 - dy0 + 2 * LINE_H) / LINE_H))
    # rebalance an overfull side
    for a, b in (("left", "right"), ("right", "left")):
        while len(sides[a]) > cap and len(sides[b]) < cap:
            sides[a].sort(key=lambda p: abs(p["anchor"][0] - mid))
            sides[b].append(sides[a].pop(0))
    out: Dict[str, Dict[str, Any]] = {}
    for side, ps in sides.items():
        ps.sort(key=lambda p: p["anchor"][1])
        n = len(ps)
        if not n:
            continue
        top = max(dy0 - LINE_H * 0.5, (dy0 + dy1) / 2 - (n - 1) * LINE_H / 2)
        ys = []
        for i, p in enumerate(ps):
            want = p["anchor"][1] + 4.3 * 3.5
            y = max(want, top + i * LINE_H if i == 0 else ys[-1] + LINE_H)
            ys.append(y)
        # pull the column back up if it ran past the bottom
        over = ys[-1] - (dy1 + LINE_H * 0.8)
        if over > 0:
            ys = [y - over for y in ys]
            for i in range(1, len(ys)):
                ys[i] = max(ys[i], ys[i - 1] + LINE_H)
        for p, y in zip(ps, ys):
            if side == "left":
                out[p["id"]] = {"x": round(dx0 - 26, 1), "y": round(y, 1), "align": "right"}
            else:
                out[p["id"]] = {"x": round(dx1 + 26, 1), "y": round(y, 1), "align": "left"}
    return out


def render(d: Dict[str, Any]) -> Dict[str, Any]:
    """An AI drawing -> notebook-sketch payload (strokes + named parts + flows), starter-set style."""
    W, H = ASPECTS[d["aspect"]]
    S = SL.Sketch(W, H)
    B = lambda p: (p[0] * W / 100.0, p[1] * H / 100.0)  # noqa: E731
    parts = d["parts"]
    kids = _children(parts)
    shapes: Dict[str, List[Pt]] = {}
    for p in parts:
        pts = [B(q) for q in p["outline"]]
        shapes[p["id"]] = SL.catmull(pts, closed=True) if p["smooth"] and len(pts) >= 3 else pts + [pts[0]]
    # ink: big parts first (outer before inner), then details
    order = sorted(parts, key=lambda p: -_area(p["outline"]))
    for p in order:
        S.ink(shapes[p["id"]], 2.7 if not any(p["id"] in v for v in kids.values()) else 2.3, smooth=False)
    for p in order:
        for s in p["details"]:
            S.ink(SL.catmull([B(q) for q in s]) if len(s) >= 3 else [B(q) for q in s], 1.8)
    # colour: each part minus the filled parts inside it
    for p in order:
        if p["fill"] == "none":
            continue
        holes = [shapes[c] for c in kids[p["id"]] if next((q for q in parts if q["id"] == c), {}).get("fill", "none") != "none"]
        size = math.sqrt(max(1.0, _area(p["outline"]) * W * H / 1e4))
        S.fill(shapes[p["id"]], SL.C.get(p["fill"], SL.C["wash"]), gap=5 if size < 60 else 7, holes=holes)
    # parts + labels
    bx = _bbox([q for p in parts for q in p["outline"]])
    draw_box = (bx[0] * W / 100, bx[1] * H / 100, bx[2] * W / 100, bx[3] * H / 100)
    lab_parts = []
    gmid = (bx[0] + bx[2]) / 2
    by_id = {q["id"]: q for q in parts}
    for p in sorted(parts, key=lambda p: -_area(p["outline"]))[:MAX_LABELS]:
        holes = [by_id[c]["outline"] for c in kids[p["id"]]]
        pb = _bbox(p["outline"])
        # Parts with others inside them are labelled at their near edge (the side their label goes).
        toward = (bx[0] if (pb[0] + pb[2]) / 2 <= gmid else bx[2]) if holes else None
        a = anchor_of(p["outline"], holes, toward)
        lab_parts.append({"id": p["id"], "label": p["label"], "anchor": [a[0] * W / 100, a[1] * H / 100]})
    pos = place_labels(lab_parts, W, H, draw_box)
    for lp in lab_parts:
        L = pos[lp["id"]]
        S.part(lp["id"], tuple(lp["anchor"]), lp["label"], L["x"], L["y"], L["align"])
    for a in d["arrows"]:
        pa = next(p for p in parts if p["id"] == a["from"])
        pb = next(p for p in parts if p["id"] == a["to"])
        A, Bp = anchor_of(pa["outline"]), anchor_of(pb["outline"])
        fid = f"{a['from']}_to_{a['to']}"
        mx, my = (A[0] + Bp[0]) / 2 * W / 100, (A[1] + Bp[1]) / 2 * H / 100
        S.flow(fid, [B(A), B(Bp)], a["color"], a["label"], mx + 14, my - 10, bend=0.15)
    payload = S.payload("ai:" + canonical_subject(d.get("subject") or ""), (d.get("subject") or "").capitalize())
    payload["source"] = "ai_strokes"
    return payload


# ---------------------------------------------------------------------------
# Canonical subject (cache key): meaning, not exact text
_STOP = set("""a an the of in on at to for from and or with how what why when where which who does do did is are was were be
explain describe draw sketch show me us diagram picture image label labeled labelled parts part structure structures work works
working function functions please can you could would teach tell about this that these those its it their there between into by
through human""".split())


def canonical_subject(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    keep = []
    for w in words:
        if w in _STOP or len(w) < 2:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss") and not w.endswith("is"):
            w = w[:-1]
        keep.append(w)
    return " ".join(sorted(dict.fromkeys(keep)))[:80] or "sketch"


def _cache_get(key: str) -> Optional[Dict[str, Any]]:
    try:
        from lucidpie import sketch_service as ss  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_service as ss  # type: ignore
    hit = ss.read_sketch_cache("drawing:" + key, style_version=SL.STYLE_VERSION)
    return hit if hit and hit.get("strokes") else None


def _cache_put(key: str, payload: Dict[str, Any]) -> None:
    try:
        from lucidpie import sketch_service as ss  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_service as ss  # type: ignore
    try:
        ss.write_sketch_cache("drawing:" + key, payload, style_version=SL.STYLE_VERSION)
    except Exception:  # noqa: BLE001
        logger.debug("drawing cache write failed", exc_info=True)


# ---------------------------------------------------------------------------
def generate(client: Any, model: str, subject: str, question: str, feedback: Optional[List[str]] = None) -> Optional[Dict[str, Any]]:
    """One structured drawing call. Returns the raw model drawing or None."""
    try:
        resp = client.chat.completions.create(model=model, messages=drawing_messages(subject, question, feedback),
                                              response_format=response_format(), temperature=0.4)
        return json.loads(resp.choices[0].message.content or "{}")
    except Exception:  # noqa: BLE001
        logger.warning("drawing call failed", exc_info=True)
        return None


def ai_drawing(client: Any, model: str, subject: str, question: str, report: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Generate -> sanitize -> repair -> gate, with one regenerate on failure. Returns a payload or None.
    The returned dict carries 'too_complex' when the model judged the subject a scene."""
    report = report if report is not None else {}
    feedback = None
    for attempt in range(2):
        raw = generate(client, model, subject, question, feedback)
        if raw is None:
            report.setdefault("attempts", []).append({"error": "no response"})
            continue
        d = sanitize(raw)
        if d["too_complex"] and attempt == 0:
            report["too_complex"] = True
            return None
        ok0, reasons0, _ = gate(d)
        d, notes = repair(d)
        ok, reasons, metrics = gate(d)
        report.setdefault("attempts", []).append({"ok": ok, "before_repair": reasons0, "repairs": notes, "reasons": reasons, "metrics": metrics})
        if ok:
            payload = render(d)
            payload["gate"] = metrics
            return payload
        feedback = reasons
    return None


def traced_ok(payload: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Gate for an image traced into strokes: enough line work, spread over the box."""
    ink = [s for s in payload.get("strokes") or [] if s.get("phase") == "ink"]
    reasons = []
    if len(ink) < 8:
        reasons.append("trace has under 8 ink strokes")
    pts = [p for s in ink for p in s.get("pts") or []]
    if pts:
        W = float(payload.get("width") or 100)
        H = float(payload.get("height") or 100)
        x0, y0, x1, y1 = _bbox(pts)
        if (x1 - x0) / W < 0.5 or (y1 - y0) / H < 0.4:
            reasons.append("trace covers too little of the image")
    else:
        reasons.append("trace is empty")
    return (not reasons), reasons


def _tracer():
    try:
        from lucidpie import sketch_trace as ST  # type: ignore
    except Exception:  # noqa: BLE001
        try:
            import sketch_trace as ST  # type: ignore
        except Exception:  # noqa: BLE001
            return None
    return ST if ST.available() else None


def _reference_photo(entities: Sequence[str]) -> Optional[bytes]:
    """Free Wikimedia Commons / Wikipedia photo of the first real person / landmark (likeness reference)."""
    if not entities:
        return None
    try:
        try:
            from lucidpie import illustration_service as IS  # type: ignore
            from lucidpie import sketch_service as ss  # type: ignore
        except Exception:  # noqa: BLE001
            import illustration_service as IS  # type: ignore
            import sketch_service as ss  # type: ignore
        ref = IS.lookup_wikimedia_reference(str(entities[0]))
        url = (ref or {}).get("thumburl") or (ref or {}).get("url")
        if not url:
            return None
        raw = ss._http_get_bytes(url, timeout=6.0)
        if not raw:
            return None
        from io import BytesIO

        from PIL import Image

        im = Image.open(BytesIO(raw)).convert("RGB")
        im.thumbnail((1024, 1024))
        out = BytesIO()
        im.save(out, "PNG")
        return out.getvalue()
    except Exception:  # noqa: BLE001
        logger.debug("reference photo lookup failed", exc_info=True)
        return None


def image_drawing(subject: str, report: Optional[Dict[str, Any]] = None, entities: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """Tier 2: locked-style image (with a reference photo for real people / landmarks) -> traced into ink +
    watercolor washes -> QA. A messy trace is regenerated once with a simpler prompt; still messy -> None
    (the caller falls back to a clean vector diagram). A student never sees a muddy image."""
    try:
        from lucidpie import sketch_service as ss  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_service as ss  # type: ignore
    report = report if report is not None else {}
    if not ss.image_gen_provider():
        report["image"] = "no image provider configured"
        return None
    ST = _tracer()
    ref = _reference_photo(entities) if entities else None
    report["reference"] = bool(ref)
    for attempt, simpler in enumerate((False, True)):
        img = ss.generate_notebook_sketch_image(subject, people=list(entities), reference=ref, simpler=simpler)
        if not img:
            report.setdefault("image_attempts", []).append("generation failed")
            continue
        ss.save_reference_image(canonical_subject(subject) + (":simple" if simpler else ""), img)
        if ST is not None:
            traced = ST.trace(img)
            ok, reasons = ST.qa(traced)
        else:  # no numpy/opencv: the old tracer, gated on coverage
            traced = ss.trace_image_to_strokes(img)
            traced.update({"coord_space": "pixel"})
            ok, reasons = traced_ok(traced)
        report.setdefault("image_attempts", []).append({"simpler": simpler, "ok": ok, "reasons": reasons,
                                                         "metrics": traced.get("metrics")})
        if ok:
            traced["strokes"] = ss.assign_stroke_timing(traced["strokes"])
            traced.update({"source": "generated", "provider": ss.image_gen_provider(), "subject": subject,
                           "parts": {}, "part_order": [], "flows": {}, "fixed": []})
            report["image"] = "ok"
            return traced
    report["image"] = "trace failed QA twice" if report.get("image_attempts") else "generation failed"
    return None


SCENE_HINT = re.compile(r"\b(scene|battle|assassination|signing|march|protest|landscape|portrait|street|city|village|ceremony|riot|"
                        r"revolution|war of|treaty of|landing|speech|meeting of)\b", re.I)


ORGANIC_HINT = re.compile(r"\b(anatomy|organ|heart|lung|kidney|nephron|liver|brain|eye|ear|skin|bone|skeleton|muscle|tooth|cell|"
                          r"neuron|plant|flower|leaf|tree|animal|insect|bird|fish|volcano|mountain|landscape|river|map|"
                          r"person|people|portrait|face|king|queen|president|scene|battle|city|building|landmark|statue)\b", re.I)


def resolve(subject: str, question: str = "", *, client: Any = None, model: str = "gpt-4o-mini",
            allow_ai: bool = True, allow_image: bool = True, report: Optional[Dict[str, Any]] = None,
            tier: Optional[str] = None, entities: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """The drawing for a subject, or None (caller uses a clean structured diagram). Order:

    cache (instant, free) ->
      tier 2 'illustration' (organic / recognisable: anatomy, people, scenes, maps, landscapes):
        generated image traced to ink + washes (QA, one simpler retry) -> procedural seed -> AI vector strokes
      tier 1 'diagram' (structural): AI vector strokes (gated) -> procedural seed
    -> None.
    """
    report = report if report is not None else {}
    t0 = time.time()
    topic = SL.match_topic(question) or SL.match_topic(subject)
    keys = [k for k in dict.fromkeys([canonical_subject(subject), canonical_subject(question)]) if k and k != "sketch"]
    if topic:
        keys = ["topic " + topic]  # every phrasing of a common topic shares one cached drawing
    for k in keys:
        hit = _cache_get(k)
        if hit:
            report["route"] = "cache"
            return hit
    if tier not in ("illustration", "diagram"):
        tier = "illustration" if (SCENE_HINT.search(subject or "") or SCENE_HINT.search(question or "") or entities
                                  or ORGANIC_HINT.search(subject or "") or ORGANIC_HINT.search(question or "")
                                  or (topic and not topic.startswith("lewis_"))) else "diagram"
    report["tier"] = tier
    payload = None
    simple_seed = bool(topic and topic.startswith("lewis_"))  # simple diagrams stay vector
    if tier == "illustration" and allow_image and not simple_seed:
        payload = image_drawing(subject or question, report, entities)
        if payload:
            report["route"] = "image"
    if payload is None and topic:
        report["route"] = "seed:" + topic
        report["seconds"] = round(time.time() - t0, 2)
        return SL.sketch_payload(topic)  # hand-coded seed: no image key, or the image failed QA
    if payload is None and allow_ai and client is not None and not SCENE_HINT.search(subject or ""):
        payload = ai_drawing(client, model, subject or question, question, report)
        if payload:
            report["route"] = "ai_strokes"
    report["seconds"] = round(time.time() - t0, 2)
    if payload:
        for k in keys:
            _cache_put(k, payload)
        return payload
    report["route"] = "template"
    return None


# ---------------------------------------------------------------------------
# Board figure: the notebook sketch once, then labels / flows / circles step by step (vector overlays)
def _norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _find_part(payload: Dict[str, Any], name: str) -> Optional[str]:
    """Match a lesson's part name to a drawing part (id or label, loose)."""
    n = _norm_name(name)
    if not n:
        return None
    parts = payload.get("parts") or {}
    for pid, p in parts.items():
        if n == _norm_name(pid) or n == _norm_name(p.get("label")):
            return pid
    for pid, p in parts.items():
        lab = _norm_name(p.get("label"))
        if lab and (n in lab or lab in n or n in _norm_name(pid)):
            return pid
    words = set(n.split())
    best, score = None, 0
    for pid, p in parts.items():
        w2 = set(_norm_name(p.get("label")).split()) | set(_norm_name(pid).split())
        sc = len(words & w2)
        if sc > score:
            best, score = pid, sc
    return best


def _find_flow(payload: Dict[str, Any], name: str) -> Optional[str]:
    n = _norm_name(name)
    for fid, f in (payload.get("flows") or {}).items():
        if n and (n == _norm_name(fid) or (f.get("label") and n == _norm_name(f["label"])) or n in _norm_name(fid)):
            return fid
    return None


def _label_item(text: str, x: float, y: float, align: str, pointer=None, color=None) -> Dict[str, Any]:
    it = {"t": "label", "text": text, "x": round(x, 1), "y": round(y, 1), "size": LABEL_SIZE, "align": align,
          "maxW": round(len(text) * 6.4 * LABEL_SIZE + 24, 1)}
    if pointer is not None:
        it["pointer"] = [round(pointer[0], 1), round(pointer[1], 1)]
    if color:
        it["color"] = color
    return it


def _lbox(it: Dict[str, Any]) -> Tuple[float, float, float, float]:
    w = len(it["text"]) * CHAR_W * it.get("size", LABEL_SIZE)
    x = it["x"]
    x0 = x if it["align"] == "left" else x - w if it["align"] == "right" else x - w / 2
    s = it.get("size", LABEL_SIZE)
    return (x0, it["y"] - 8.1 * s, x0 + w, it["y"] + 3.6 * s)


def _step_clear(it: Dict[str, Any], taken: List[Tuple]) -> None:
    """Step a label down/up a line at a time until it is clear of every label already on the drawing."""
    if _clear(_lbox(it), taken):
        return
    base = it["y"]
    for k in range(1, 11):
        it["y"] = base + ((k + 1) // 2) * LINE_H * (1 if k % 2 else -1)
        if _clear(_lbox(it), taken):
            return
    it["y"] = base


def _clear(box, taken, pad=6.0) -> bool:
    return all(box[2] + pad <= t[0] or t[2] + pad <= box[0] or box[3] + pad <= t[1] or t[3] + pad <= box[1] for t in taken)


def _layout_mod():
    try:
        from lucidpie import label_layout as LL  # type: ignore
    except Exception:  # noqa: BLE001
        import label_layout as LL  # type: ignore
    return LL


def figure_for(payload: Dict[str, Any], *, parts: Sequence[str] = (), flows: Sequence[str] = (), highlight: Sequence[str] = (),
               renames: Optional[Dict[str, str]] = None, state: Optional[Dict[str, Any]] = None, key: str = "") -> Dict[str, Any]:
    """Engine figure for a notebook sketch. First call: the drawing + its first labels (id = anchor); later
    calls with the same key: only the new labels / flows / circles (anchor + delta).

    Labels come from the layout engine (label_layout): aligned columns beside the drawing's real ink, leader
    lines to points on the parts, no overlaps, nothing outside the frame, never on top of the drawing. The
    layout for every part the drawing has is computed once, so the frame never moves between steps."""
    LL = _layout_mod()
    renames = renames or {}
    W = float(payload.get("w") or 0) or 760.0
    H = float(payload.get("h") or 0) or (760.0 * float(payload.get("height") or 1) / max(1.0, float(payload.get("width") or 1)))
    reg_all = state.setdefault("sketches", {}) if state is not None else {}
    key = key or str(payload.get("topic") or payload.get("subject") or "sketch")
    reg = reg_all.get(key)
    first = reg is None
    pdata = payload.get("parts") or {}
    fdata = payload.get("flows") or {}
    if first:
        reg = reg_all[key] = {"labels": [], "flows": [], "hl": []}
        # Labels stay at full readable size; the DRAWING is scaled so drawing + label columns fit the board
        # (the engine would otherwise shrink everything, labels included, and the readability floor would
        # then push them past the layout).
        k = 1.0
        for _ in range(4):
            Wk, Hk = W * k, H * k
            grid = LL.occupancy(payload, Wk, Hk)
            for f in payload.get("fixed") or []:  # text that is part of the drawing (atom symbols)
                fb = _lbox(dict(_label_item(f["text"], f["x"] * k, f["y"] * k, f.get("align") or "center"), size=max(LABEL_SIZE, f.get("size", LABEL_SIZE) * k)))
                LL.mark(grid, (max(0.0, fb[0]), max(0.0, fb[1]), min(Wk, fb[2]), min(Hk, fb[3])))
            items = [{"id": pid, "text": _short(renames.get(pid) or p.get("label") or pid, 26), "anchor": [p["anchor"][0] * k, p["anchor"][1] * k]}
                     for pid, p in pdata.items()]
            items += [{"id": "flow:" + fid, "text": f["label"], "anchor": [(f["a"][0] + f["b"][0]) / 2 * k, (f["a"][1] + f["b"][1]) / 2 * k]}
                      for fid, f in fdata.items() if f.get("label")]
            # Demo look first: labels in the free paper right around the drawing; whatever does not fit
            # near its part goes to aligned columns beside it.
            widest = max([LL.text_w(i["text"]) for i in items] + [0.0])
            mx = min(widest + 40, max(120.0, (BOARD_AVAIL_W - Wk) / 2))
            my = 70.0
            pos, unplaced, frame = LL.layout_near(items, Wk, Hk, grid, margin_x=mx, margin_y=my)
            if unplaced:
                rest = [i for i in items if i["id"] in unplaced]
                g2 = [row[:] for row in grid]
                for v in pos.values():  # placed labels are now obstacles for the columns too
                    b = _lbox(_label_item("x" * 1, v["x"], v["y"], v["align"]))
                pos2, frame2 = LL.layout(rest, Wk, Hk, g2)
                taken = [_lbox(_label_item(next(i["text"] for i in items if i["id"] == pid), v["x"], v["y"], v["align"])) for pid, v in pos.items()]
                for pid, v in pos2.items():
                    it = _label_item(next(i["text"] for i in items if i["id"] == pid), v["x"], v["y"], v["align"])
                    _step_clear(it, taken)
                    taken.append(_lbox(it))
                    pos[pid] = dict(v, y=it["y"])
                frame = (min(frame[0], frame2[0]), min(frame[1], frame2[1]), max(frame[2], frame2[2]), max(frame[3], frame2[3]))
            fw, fh = frame[2] - frame[0], frame[3] - frame[1]
            limit = min(BOARD_AVAIL_W / fw, BOARD_AVAIL_H / fh)
            if limit >= 0.995 or k < 0.35:
                break
            cols = fw - Wk  # room the labels take; only the drawing shrinks
            k = max(0.35, min(k * limit, (BOARD_AVAIL_W - cols) / W if BOARD_AVAIL_W > cols else k * limit))
        rows = [i for i, r in enumerate(grid) if any(r)]
        top = rows[0] * 6.0 if rows else 0.0
        bot = (rows[-1] + 1) * 6.0 if rows else Hk
        reg.update({"pos": pos, "frame": frame, "ext": LL.ink_extent(grid, 6.0, top, bot) or (0.0, Wk), "top": top, "bot": bot, "k": k})
    k = reg["k"]
    W, H = W * k, H * k
    pdata = {pid: dict(p, anchor=[p["anchor"][0] * k, p["anchor"][1] * k]) for pid, p in pdata.items()}
    fdata = {fid: dict(f, a=[f["a"][0] * k, f["a"][1] * k], b=[f["b"][0] * k, f["b"][1] * k]) for fid, f in fdata.items()}
    want = [pid for pid in (dict.fromkeys(_find_part(payload, n) for n in parts)) if pid] if parts else []
    if first and not want and not flows:
        want = list(payload.get("part_order") or [])[:4]
    # Parts that arrived after the first layout (e.g. located on a traced image later) join the columns.
    late = [pid for pid in want if pid in pdata and pid not in reg["pos"]]
    if late:
        reg["pos"] = LL.add_labels(reg["pos"], [{"id": pid, "text": pdata[pid].get("label") or pid, "anchor": pdata[pid]["anchor"]} for pid in late],
                                   reg["frame"], reg["ext"], reg["top"], reg["bot"], {})
    new_items: List[Dict[str, Any]] = []
    for pid in want:
        if pid in reg["labels"] or pid not in pdata or pid not in reg["pos"]:
            continue
        L = reg["pos"][pid]
        text = _short(renames.get(pid) or pdata[pid].get("label") or pid, 26)
        new_items.append(_label_item(text, L["x"], L["y"], L["align"], L["pointer"], "orange" if pid in highlight else None))
        reg["labels"].append(pid)
    for name in flows:
        fid = name if name in fdata else _find_flow(payload, name)
        if not fid or fid in reg["flows"]:
            continue
        f = fdata[fid]
        col = f.get("color") if f.get("color") in ARROW_COLORS else "red"
        new_items.append({"t": "arrow", "a": f["a"], "b": f["b"], "bend": f.get("bend", 0), "head": 13, "color": col})
        L = reg["pos"].get("flow:" + fid)
        if f.get("label") and L:
            new_items.append(_label_item(f["label"], L["x"], L["y"], L["align"], L["pointer"], col))
        reg["flows"].append(fid)
    for name in highlight:
        pid = _find_part(payload, name)
        if pid and pid in pdata and pid not in reg["hl"]:
            ax, ay = pdata[pid]["anchor"]
            new_items.append({"t": "ellipse", "x": ax, "y": ay, "rx": 34, "ry": 26, "color": "orange", "hand": True})
            reg["hl"].append(pid)
    # Text that is part of the drawing (atom symbols) scales with the drawing.
    fixed = [dict(_label_item(f["text"], f["x"] * k, f["y"] * k, f.get("align") or "center", None, f.get("color")),
                  size=max(LABEL_SIZE, f.get("size", LABEL_SIZE) * k), maxW=len(f["text"]) * 6.4 * f.get("size", LABEL_SIZE) + 24)
             for f in (payload.get("fixed") or [])]
    fx0, fy0, fx1, fy1 = reg["frame"]

    def shift(items):
        out = []
        for it in items:
            it = dict(it)
            if it["t"] in ("arrow", "line"):
                it["a"] = [it["a"][0] - fx0, it["a"][1] - fy0]
                it["b"] = [it["b"][0] - fx0, it["b"][1] - fy0]
            else:
                it["x"] = round(it["x"] - fx0, 1)
                it["y"] = round(it["y"] - fy0, 1)
                if it.get("pointer"):
                    it["pointer"] = [round(it["pointer"][0] - fx0, 1), round(it["pointer"][1] - fy0, 1)]
            out.append(it)
        return out

    sketch_item = {"t": "sketch", "box": [round(-fx0, 1), round(-fy0, 1), round(W, 1), round(H, 1)], "ref": "notebook_sketch", "key": key}
    anchor = "sketch:" + key
    fig = {"type": "figure", "kind": "notebook_sketch", "w": round(fx1 - fx0, 1), "h": round(fy1 - fy0, 1), "sketch_key": key}
    if first:
        fig["items"] = [sketch_item] + shift(fixed) + shift(new_items)
        fig["id"] = anchor
        reg["all"] = fig["items"]
        return fig
    reg["all"] = reg["all"] + shift(new_items)
    fig.update({"items": reg["all"], "anchor": anchor, "delta": shift(new_items), "full": reg["all"]})
    return fig


def locate_parts(payload: Dict[str, Any], names: Sequence[str], locate: Callable) -> Dict[str, Any]:
    """Traced images have no named parts: ask the vision locator where each one is, then lay the labels
    out beside the drawing like any other."""
    try:
        found = locate(payload, list(names)) or {}
    except Exception:  # noqa: BLE001
        found = {}
    if not found:
        return payload
    W = 760.0
    H = W * float(payload.get("height") or 1) / max(1.0, float(payload.get("width") or 1))
    lab_parts = []
    for n in names:
        xy = found.get(str(n).strip().lower())
        if xy:
            lab_parts.append({"id": re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_"), "label": n, "anchor": [xy[0] * W / 100, xy[1] * H / 100]})
    pos = place_labels(lab_parts, W, H, (0, 0, W, H))
    out = dict(payload)
    out["parts"] = {lp["id"]: {"anchor": lp["anchor"], "label": lp["label"], "lx": pos[lp["id"]]["x"], "ly": pos[lp["id"]]["y"],
                                "align": pos[lp["id"]]["align"], "box": None} for lp in lab_parts}
    out["part_order"] = [lp["id"] for lp in lab_parts]
    out["w"], out["h"] = W, H
    return out
