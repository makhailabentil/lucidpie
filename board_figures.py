"""
LucidPie Live Tutor — figure compilers for the harder board pictures.

The model never places coordinates. It names the parts of a picture (a tree's edges, the
forces on a block, the components of a circuit, the parts of a cell); each compiler here
computes exact geometry and returns an engine "figure":

    {"type": "figure", "kind": <type>, "w": W, "h": H, "items": [...], "id": ..., "nodes": {...}}

Items are in figure-local board units (the board is 1200 wide; the engine centres and, if
needed, scales the figure to the margins). Item kinds the engine draws:

    line {a:[x,y], b:[x,y], color?, w?}      arrow {a, b, bend?, color?, head?}
    poly {pts, closed?, color?, tint?}       ellipse {x, y, rx, ry, color?, tint?}
    dot {x, y, r?, color?}                   label {text, x, y, size, align, maxW, color?}

Every label carries a reserved box (maxW and its size), and compilers keep those boxes apart,
so the engine's fit + no-overlap checks hold for every figure.
"""

from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

CHAR_W = 5.3  # rough handwriting advance per character, in units of label size
NOTE_DY = 3.6 * 4.3 + 8.1 * 4.3 + 8  # baseline gap from a label to the note under it
MIN_SIZE = 4.3  # every figure label is laid out at a size that stays readable on an iPhone board


def est_w(text: str, size: float) -> float:
    return max(1, len(str(text))) * CHAR_W * size


def L(text, x, y, size=4.0, align="center", maxW=None, color=None):
    size = max(size, MIN_SIZE)
    if maxW is not None:
        maxW = max(maxW, est_w(text, size) + 22)  # room for the words (wide letters too), never squeeze them
    it = {"t": "label", "text": str(text), "x": round(x, 1), "y": round(y, 1), "size": size, "align": align,
          "maxW": round(maxW if maxW else est_w(text, size) + 22, 1)}
    if color:
        it["color"] = color
    return it


def ln(a, b, color=None, w=None):
    it = {"t": "line", "a": [round(a[0], 1), round(a[1], 1)], "b": [round(b[0], 1), round(b[1], 1)]}
    if color:
        it["color"] = color
    if w:
        it["w"] = w
    return it


def arr(a, b, color=None, bend=0.0, head=12):
    it = {"t": "arrow", "a": [round(a[0], 1), round(a[1], 1)], "b": [round(b[0], 1), round(b[1], 1)], "bend": bend, "head": head}
    if color:
        it["color"] = color
    return it


def poly(pts, closed=False, color=None, tint=None):
    it = {"t": "poly", "pts": [[round(p[0], 1), round(p[1], 1)] for p in pts], "closed": closed}
    if color:
        it["color"] = color
    if tint:
        it["tint"] = tint
    return it


def edges(pts, closed=True, color=None):
    """Straight-edged shape as separate pen strokes, so corners stay sharp (no smoothing)."""
    out = [ln(pts[i], pts[(i + 1) % len(pts)], color) for i in range(len(pts) if closed else len(pts) - 1)]
    return out


def wash(pts, tint):
    return {"t": "poly", "pts": [[round(p[0], 1), round(p[1], 1)] for p in pts], "closed": True, "tint": tint, "stroke": False}


def ell(x, y, rx, ry=None, color=None, tint=None):
    it = {"t": "ellipse", "x": round(x, 1), "y": round(y, 1), "rx": round(rx, 1), "ry": round(ry if ry else rx, 1)}
    if color:
        it["color"] = color
    if tint:
        it["tint"] = tint
    return it


def dot(x, y, r=4, color=None):
    it = {"t": "dot", "x": round(x, 1), "y": round(y, 1), "r": r}
    if color:
        it["color"] = color
    return it


def figure(kind, w, h, items, **extra):
    out = {"type": "figure", "kind": kind, "w": round(w, 1), "h": round(h, 1), "items": items}
    out.update(extra)
    return out


def _clean(s: Any, n: int = 22) -> str:
    try:
        from lucidpie.board_contract import _short  # type: ignore
    except Exception:  # noqa: BLE001
        from board_contract import _short  # type: ignore
    return _short(s, n)


class FigureError(ValueError):
    pass


LEVEL_COLORS = ["blue", "teal", "purple", "green", "orange", "red"]

# ---------------------------------------------------------------------------
# network: columns of nodes joined left -> right (plexus, pathways, neural nets)
# ---------------------------------------------------------------------------


def network_layout(columns: List[Dict[str, Any]], edges: List[List[str]]):
    cols = []
    for ci, c in enumerate(columns[:6]):
        nodes = [_clean(n, 16) for n in (c.get("nodes") or []) if str(n or "").strip()][:7]
        if nodes:
            cols.append({"label": _clean(c.get("label"), 16), "nodes": nodes, "color": LEVEL_COLORS[ci % len(LEVEL_COLORS)]})
    if len(cols) < 2:
        raise FigureError("network needs 2+ columns with nodes")
    n = len(cols)
    W = 1000
    # Column labels are centred on their column: keep half a label width inside each edge.
    lab_w = min(230.0, W / n - 12)
    pad = max(est_w(x, MIN_SIZE) for x in cols[0]["nodes"] + [cols[0]["label"]]) / 2 + 10
    right = max(est_w(x, MIN_SIZE) for x in cols[-1]["nodes"]) + 30  # last column: labels right of the dots
    dx = (W - pad - right) / max(1, n - 1) if n > 1 else 0
    maxn = max(len(c["nodes"]) for c in cols)
    dy = 78
    H = 70 + dy * maxn + 30
    pos: Dict[str, Tuple[float, float, int]] = {}
    for ci, c in enumerate(cols):
        x = pad + ci * dx
        k = len(c["nodes"])
        top = 80 + (maxn - k) * dy / 2
        for ni, name in enumerate(c["nodes"]):
            key = name.lower()
            if key not in pos:
                pos[key] = (x, top + ni * dy + dy / 2, ci)
    links = []
    for e in edges[:40]:
        if not isinstance(e, (list, tuple)) or len(e) < 2:
            continue
        a, b = str(e[0]).strip().lower(), str(e[1]).strip().lower()
        a = next((k for k in pos if k == a or k.startswith(a)), None)
        b = next((k for k in pos if k == b or k.startswith(b)), None)
        if a and b and a != b:
            if pos[a][2] > pos[b][2]:
                a, b = b, a
            links.append((a, b))
    if not links:  # connect neighbours in order when no edges are given
        for ci in range(n - 1):
            for ni, name in enumerate(cols[ci + 1]["nodes"]):
                src = cols[ci]["nodes"][min(ni, len(cols[ci]["nodes"]) - 1)]
                links.append((src.lower(), name.lower()))
    return cols, pos, links, W, H, dx, pad


def compile_network(v: Dict[str, Any], drawn_cols: int = 0, prev_trace: Optional[List[str]] = None) -> Dict[str, Any]:
    cols, pos, links, W, H, dx, pad = network_layout(v.get("columns") or [], v.get("edges") or [])
    show = int(v.get("show_columns") or len(cols))
    show = max(1, min(len(cols), show))
    items: List[Dict[str, Any]] = []
    maxW = max(60, dx - 24)
    last = len(cols) - 1
    for ci in range(drawn_cols, show):
        c = cols[ci]
        x = pad + ci * dx
        items.append(L(c["label"], x, 40, 4.6, "center", None, c["color"]))
        for (a, b) in links:
            if pos[b][2] == ci and ci > 0:
                xa, ya, _ = pos[a]
                xb, yb, _ = pos[b]
                items.append(ln((xa + 7, ya), (xb - 7, yb), c["color"]))
        for name in c["nodes"]:
            x, y, _ = pos[name.lower()]
            items.append(dot(x, y, 5, c["color"]))
            if ci == last:
                items.append(L(name, x + 14, y + 14, 4.3, "left", None, c["color"]))
            else:
                items.append(L(name, x, y - 16, 4.3, "center", None, c["color"]))
    trace = [str(t).strip().lower() for t in (v.get("trace") or []) if str(t or "").strip()]
    tr_pts = []
    for t in trace:
        k = next((p for p in pos if p == t or p.startswith(t)), None)
        if k and pos[k][2] < show:
            tr_pts.append(pos[k][:2])
    if len(tr_pts) >= 2 and [p for p in trace] != (prev_trace or []):
        items.append(poly([(x, y + 1) for x, y in tr_pts], color="orange"))
        items.append(dot(tr_pts[-1][0], tr_pts[-1][1], 7, "orange"))
    return figure("network", W, H, items, nodes={k: [p[0], p[1]] for k, p in pos.items()}, shown=show, trace=trace)


# ---------------------------------------------------------------------------
# tree: hierarchy from parent -> child edges (BST, heap, decision / family tree)
# ---------------------------------------------------------------------------


def compile_tree(v: Dict[str, Any]) -> Dict[str, Any]:
    edges = []
    for e in (v.get("edges") or [])[:40]:
        if isinstance(e, dict):
            e = [e.get("parent"), e.get("child"), e.get("label", "")]
        if isinstance(e, (list, tuple)) and len(e) >= 2 and str(e[0]).strip() and str(e[1]).strip():
            edges.append((_clean(e[0], 12), _clean(e[1], 12), _clean(e[2], 10) if len(e) > 2 and e[2] else ""))
    root = _clean(v.get("root"), 12)
    children: Dict[str, List[Tuple[str, str]]] = {}
    parent: Dict[str, str] = {}
    for p, c, lab in edges:
        if c in parent or c == p:
            continue
        parent[c] = p
        children.setdefault(p, []).append((c, lab))
    if not root:
        roots = [p for p, _, _ in edges if p not in parent]
        if not roots:
            raise FigureError("tree has no root")
        root = roots[0]
    if not children.get(root):
        raise FigureError("tree needs edges from the root")
    depth: Dict[str, int] = {}
    order: List[str] = []

    def walk(n, d):
        if n in depth or d > 6:
            return
        depth[n] = d
        order.append(n)
        for c, _ in children.get(n, []):
            walk(c, d + 1)

    walk(root, 0)
    leaves = [n for n in order if not children.get(n)]
    slot = max(96, min(150, 1000 / max(1, len(leaves))))
    xs: Dict[str, float] = {}
    i = [0]

    def place(n):
        kids = [c for c, _ in children.get(n, []) if c in depth and depth[c] == depth[n] + 1]
        if not kids:
            xs[n] = 50 + i[0] * slot
            i[0] += 1
        else:
            for c in kids:
                place(c)
            xs[n] = sum(xs[c] for c in kids) / len(kids)

    place(root)
    levels = max(depth.values()) + 1
    W = max(xs.values()) + 50
    dyv = 108
    H = levels * dyv + 20
    items: List[Dict[str, Any]] = []
    r = 30
    for n in order:
        x, y = xs[n], 40 + depth[n] * dyv
        for c, lab in children.get(n, []):
            if c not in xs:
                continue
            cx, cy = xs[c], 40 + depth[c] * dyv
            d = math.hypot(cx - x, cy - y) or 1
            ux, uy = (cx - x) / d, (cy - y) / d
            items.append(ln((x + ux * r, y + uy * r * 0.86), (cx - ux * r, cy - uy * r * 0.86)))
            if lab:
                mx, my = (x + cx) / 2, (y + cy) / 2
                items.append(L(lab, mx + (-26 if cx < x else 26), my, 2.9, "center", 44, "orange"))
    for n in order:
        x, y = xs[n], 40 + depth[n] * dyv
        items.append(ell(x, y, r, r * 0.86))
        items.append(L(n, x, y + 7, 3.6, "center", 2 * r - 8))
    return figure("tree", W, H, items)


# ---------------------------------------------------------------------------
# geometry: triangle / right triangle / circle / rectangle / regular polygon
# ---------------------------------------------------------------------------


def _side_label(a, b, centroid, text, size=4.6, color=None):
    """A side's label just outside its edge, growing away from the shape so no letter sits on a line."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    ex, ey = b[0] - a[0], b[1] - a[1]
    nx, ny = -ey, ex
    if (mx - centroid[0]) * nx + (my - centroid[1]) * ny < 0:
        nx, ny = -nx, -ny
    d = math.hypot(nx, ny) or 1
    nx, ny = nx / d, ny / d
    ax, ay = mx + nx * 16, my + ny * 16
    align = "center" if abs(nx) < 0.45 else ("left" if nx > 0 else "right")
    base = ay - 3 if ny < -0.3 else ay + size * 7.4 if ny > 0.3 else ay + size * 3.6
    return L(text, ax, base, size, align, est_w(text, size) + 10, color)


def _outward_label(p, centroid, text, dist=30, size=4.0, color=None):
    dx, dy = p[0] - centroid[0], p[1] - centroid[1]
    d = math.hypot(dx, dy) or 1
    return L(text, p[0] + dx / d * dist, p[1] + dy / d * dist + size * 2.6, size, "center", est_w(text, size) + 10, color)


def _right_triangle_sides(sides: List[str]) -> List[str]:
    """[hypotenuse, vertical leg, bottom leg] for the drawing (side 0 is opposite the right angle). People list
    sides as "a = 3, b = 4, c = 5": the side named c / hyp (or with the biggest number) is the hypotenuse."""
    sides = [x for x in sides if x][:3]

    def num(x: str) -> float:
        m = re.findall(r"-?\d+(?:\.\d+)?", x)
        return float(m[-1]) if m else -1.0

    hyp = next((x for x in sides if re.match(r"^\s*(c\b|hyp)", x, re.I)), None)
    if hyp is None and len(sides) == 3 and all(num(x) >= 0 for x in sides):
        hyp = max(sides, key=num)
    if hyp is None:
        return (sides + ["", "", ""])[:3]  # nothing says which is the long side: keep the given order
    legs = [x for x in sides if x is not hyp]
    return [hyp] + (legs + ["", ""])[:2]


def compile_geometry(v: Dict[str, Any]) -> Dict[str, Any]:
    shape = str(v.get("shape") or "triangle").lower().replace(" ", "_")
    verts = [_clean(x, 6) for x in (v.get("vertices") or [])]
    sides = [_clean(x, 12) for x in (v.get("sides") or [])]
    angles = [_clean(x, 8) for x in (v.get("angles") or [])]
    items: List[Dict[str, Any]] = []
    if shape in ("triangle", "right_triangle"):
        if shape == "right_triangle":
            P = [(80, 360), (520, 360), (80, 80)]  # right angle at P[0]
        else:
            P = [(80, 360), (560, 360), (240, 80)]
        cen = (sum(p[0] for p in P) / 3, sum(p[1] for p in P) / 3)
        items.extend(edges(P))
        if shape == "right_triangle":
            s = 26
            items.append(poly([(P[0][0], P[0][1] - s), (P[0][0] + s, P[0][1] - s), (P[0][0] + s, P[0][1])], color="red"))
        for i, p in enumerate(P):
            if i < len(verts) and verts[i]:
                items.append(_outward_label(p, cen, verts[i], 36, 4.8))
        if shape == "right_triangle" and len([x for x in sides if x]) >= 2:
            sides = _right_triangle_sides(sides)
        # side i is opposite vertex i (a opposite A ...)
        for i in range(3):
            if i < len(sides) and sides[i]:
                a, b = P[(i + 1) % 3], P[(i + 2) % 3]
                items.append(_side_label(a, b, cen, sides[i], 4.6, "blue"))
        for i, p in enumerate(P):
            if i < len(angles) and angles[i] and not (shape == "right_triangle" and i == 0):
                a, b = P[(i + 1) % 3], P[(i + 2) % 3]
                a1 = math.atan2(a[1] - p[1], a[0] - p[0])
                a2 = math.atan2(b[1] - p[1], b[0] - p[0])
                if a2 - a1 > math.pi:
                    a2 -= 2 * math.pi
                if a1 - a2 > math.pi:
                    a1 -= 2 * math.pi
                arc = [(p[0] + 44 * math.cos(a1 + (a2 - a1) * t / 8), p[1] + 44 * math.sin(a1 + (a2 - a1) * t / 8)) for t in range(9)]
                items.append(poly(arc, color="purple"))
                mid = (a1 + a2) / 2
                items.append(L(angles[i], p[0] + 72 * math.cos(mid), p[1] + 72 * math.sin(mid) + 10, 3.4, "center", 70, "purple"))
        return figure("geometry", 640, 420, items)
    if shape == "circle":
        cx, cy, r = 240, 210, 160
        items.append(ell(cx, cy, r, r))
        items.append(dot(cx, cy, 4))
        items.append(ln((cx, cy), (cx + r, cy), "blue"))
        if sides and sides[0]:
            items.append(L(sides[0], cx + r / 2, cy - 12, 4.0, "center", r - 10, "blue"))
        if verts and verts[0]:
            items.append(L(verts[0], cx - 18, cy + 30, 3.6, "center", 40))
        if len(sides) > 1 and sides[1]:
            items.append(L(sides[1], cx, cy + r + 44, 3.8, "center", 2 * r, "purple"))
        return figure("geometry", 480, 470, items)
    if shape in ("rectangle", "square"):
        w, h = (300, 300) if shape == "square" else (440, 240)
        x0, y0 = 70, 60
        items.extend(edges([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]))
        if sides and sides[0]:
            items.append(L(sides[0], x0 + w / 2, y0 + h + 40, 4.0, "center", w, "blue"))
        if len(sides) > 1 and sides[1]:
            items.append(L(sides[1], x0 + w + 16, y0 + h / 2 + 10, 4.0, "left", 120, "blue"))
        for i, p in enumerate([(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]):
            if i < len(verts) and verts[i]:
                items.append(_outward_label(p, (x0 + w / 2, y0 + h / 2), verts[i], 30, 4.2))
        return figure("geometry", x0 + w + 140, y0 + h + 70, items)
    n = max(3, min(10, int(v.get("n_sides") or 6)))
    cx, cy, r = 230, 210, 170
    P = [(cx + r * math.sin(2 * math.pi * k / n), cy - r * math.cos(2 * math.pi * k / n)) for k in range(n)]
    items.extend(edges(P))
    for i, p in enumerate(P):
        if i < len(verts) and verts[i]:
            items.append(_outward_label(p, (cx, cy), verts[i], 30, 4.0))
    return figure("geometry", 460, 430, items)


# ---------------------------------------------------------------------------
# forces: free-body diagram, optional incline
# ---------------------------------------------------------------------------

FORCE_COLORS = ["red", "blue", "green", "purple", "orange", "teal"]


def _label_box(text, x, y, size, align):
    w = est_w(text, size)
    x0 = x - w / 2 if align == "center" else x if align == "left" else x - w
    return (x0 - 4, y - 7.4 * size, x0 + w + 4, y + 1.6 * size)


def _seg_hits_box(a, b, box):
    for k in range(41):
        t = k / 40
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        if box[0] <= x <= box[2] and box[1] <= y <= box[3]:
            return True
    return False


def free_spot(items, text, size, candidates):
    """The first (x, y, align) whose label box touches no line, arrow, outline or other label already drawn."""
    segs, boxes = [], []
    for it in items:
        if it.get("t") in ("line", "arrow"):
            segs.append((it["a"], it["b"]))
        elif it.get("t") == "poly":
            pts = it["pts"] + [it["pts"][0]]
            segs.extend(zip(pts, pts[1:]))
        elif it.get("t") == "label":
            boxes.append(_label_box(it["text"], it["x"], it["y"], it["size"], it.get("align", "center")))
    for (x, y, align) in candidates:
        b = _label_box(text, x, y, max(size, MIN_SIZE), align)
        if any(_seg_hits_box(a, c, b) for a, c in segs):
            continue
        if any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in boxes):
            continue
        return x, y, align
    return candidates[0]


def compile_forces(v: Dict[str, Any]) -> Dict[str, Any]:
    forces = []
    for f in (v.get("forces") or [])[:6]:
        if isinstance(f, dict) and str(f.get("label") or "").strip():
            ang = f.get("angle_deg")
            try:
                ang = float(ang)
            except (TypeError, ValueError):
                continue
            mag = f.get("size")
            try:
                mag = max(0.5, min(1.5, float(mag)))
            except (TypeError, ValueError):
                mag = 1.0
            forces.append((_clean(f.get("label"), 14), ang, mag))
    if not forces:
        raise FigureError("forces needs at least one force with an angle")
    incline = v.get("incline_deg")
    try:
        incline = float(incline) if incline not in (None, "", 0) else 0.0
    except (TypeError, ValueError):
        incline = 0.0
    incline = max(0.0, min(60.0, incline))
    items: List[Dict[str, Any]] = []
    cx, cy = 360, 230
    th = math.radians(incline)
    name0 = _clean(str(v.get("object") or "").partition(",")[0], 8)
    # roomy enough that the name sits clearly inside it, with air on every side (labels never go below the readable size)
    half = max(58, est_w(name0, MIN_SIZE) / 2 + 18) if name0 else 58
    # box (rotated with the incline)
    def rot(px, py):
        return (cx + px * math.cos(th) + py * math.sin(th), cy - px * math.sin(th) + py * math.cos(th))
    box = [rot(-half, -half), rot(half, -half), rot(half, half), rot(-half, half)]
    if incline:
        # the ramp: a right triangle whose slope the box sits on, angle marked at the foot
        foot = rot(-260, half + 2)
        top = rot(240, half + 2)
        corner = (top[0], foot[1])
        items.extend(edges([foot, top, corner]))
        items.append(wash([foot, top, corner], "ochre"))
        arc = [(foot[0] + 70 * math.cos(-th * t / 6), foot[1] + 70 * math.sin(-th * t / 6)) for t in range(7)]
        items.append(poly(arc, color="purple"))
        items.append(L(f"{incline:g}°", foot[0] - 14, foot[1] - 4, 3.6, "right", 70, "purple"))  # outside the corner, off every line
    else:
        items.append(ln((cx - 200, cy + half + 2), (cx + 200, cy + half + 2)))
    items.extend(edges(box))
    items.append(wash(box, "blue"))
    extra_items: List[str] = []
    if v.get("object"):
        # "cart, m = 5 kg": the name inside the box, the given values beside it (they never fit in the box)
        name, _, extra = str(v.get("object")).partition(",")
        items.append(L(_clean(name, 8), cx, cy + 12, MIN_SIZE, "center", 2 * half - 26))  # the box is sized around it
        if extra.strip():
            extra_items.append(_clean(extra.strip(), 16))
    used = []
    for i, (lab, ang, mag) in enumerate(forces):
        a = math.radians(ang)
        ux, uy = math.cos(a), -math.sin(a)
        start = (cx + ux * (half + 6), cy + uy * (half + 6))
        length = 70 + 70 * mag
        end = (start[0] + ux * length, start[1] + uy * length)
        col = FORCE_COLORS[i % len(FORCE_COLORS)]
        items.append(arr(start, end, col, 0, 14))
        # The label starts past the arrowhead and grows away from it, so it never covers the head.
        if abs(ux) >= 0.5:
            align = "left" if ux > 0 else "right"
            lx, ly = end[0] + ux * 14, end[1] + uy * 14 + 12
        else:
            align = "center"
            lx, ly = end[0], (end[1] - 14 if uy < 0 else end[1] + 40)
        # keep force labels apart
        for (ox, oy) in used:
            if abs(ox - lx) < 90 and abs(oy - ly) < 34:
                ly += 36 if uy >= 0 else -36
        used.append((lx, ly))
        items.append(L(lab, lx, ly, 4.0, align, est_w(lab, 4.0) + 10, col))
    for ex in extra_items:
        # the given values beside the object, in the first spot clear of every arrow, line and label
        tl, tr, bl, br = rot(-half, -half), rot(half, -half), rot(-half, half), rot(half, half)
        cands = [(tl[0] - 46, cy + 12, "right"), (tr[0] + 46, cy + 12, "left"), (tl[0] - 20, tl[1] - 20, "right"),
                 (tr[0] + 20, tr[1] - 20, "left"), (bl[0] - 20, bl[1] + 50, "right"), (br[0] + 20, br[1] + 50, "left"),
                 (cx - 150, cy - 110, "right"), (cx + 150, cy - 110, "left")]
        x, y, al = free_spot(items, ex, 3.8, cands)
        items.append(L(ex, x, y, 3.8, al, est_w(ex, 3.8) + 10, "purple"))
    xs = [p[0] for it in items for p in ([it["a"], it["b"]] if "a" in it else it.get("pts", [[it.get("x", 0), it.get("y", 0)]]))]
    ys = [p[1] for it in items for p in ([it["a"], it["b"]] if "a" in it else it.get("pts", [[it.get("x", 0), it.get("y", 0)]]))]
    shift_x, shift_y = 60 - min(xs + [60]), 50 - min(ys + [50])
    for it in items:
        for k in ("a", "b"):
            if k in it:
                it[k] = [it[k][0] + shift_x, it[k][1] + shift_y]
        if "pts" in it:
            it["pts"] = [[p[0] + shift_x, p[1] + shift_y] for p in it["pts"]]
        if "x" in it:
            it["x"] += shift_x
            it["y"] += shift_y
    return figure("forces", max(xs) + shift_x + 90, max(ys) + shift_y + 40, items)


# ---------------------------------------------------------------------------
# circuit: source + series components on a loop, optional parallel branch
# ---------------------------------------------------------------------------


def _symbol(kind: str, a, b, items, label: str):
    """Draw a component between points a and b on a horizontal or vertical wire."""
    horiz = abs(b[1] - a[1]) < 1
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    seg = 34

    def P(t, n=0.0):  # along / normal
        return (mx + t, my + n) if horiz else (mx + n, my + t)

    lo, hi = P(-seg), P(seg)
    items.append(ln(a, lo))
    items.append(ln(hi, b))
    k = kind.lower()
    if k == "resistor":
        pts = [P(-seg)] + [P(-seg + (2 * seg) * (i + 0.5) / 6, (-12 if i % 2 == 0 else 12)) for i in range(6)] + [P(seg)]
        items.append(poly(pts))
    elif k in ("bulb", "lamp"):
        items.append(ell(mx, my, 22, 22))
        items.append(ln(P(-15, -15), P(15, 15)))
        items.append(ln(P(-15, 15), P(15, -15)))
        items.append(ln(lo, P(-22)))
        items.append(ln(P(22), hi))
    elif k in ("battery", "cell", "source"):
        items.append(ln(lo, P(-6)))
        items.append(ln(P(6), hi))
        items.append(ln(P(-6, -26), P(-6, 26), w=2.8))
        items.append(ln(P(6, -14), P(6, 14), w=3.6))
    elif k == "capacitor":
        items.append(ln(lo, P(-7)))
        items.append(ln(P(7), hi))
        items.append(ln(P(-7, -22), P(-7, 22)))
        items.append(ln(P(7, -22), P(7, 22)))
    elif k == "switch":
        items.append(ln(lo, P(-seg + 4)))
        items.append(ln(P(-seg + 4), P(seg - 6, -22)))
        items.append(dot(*P(-seg + 4), r=3))
        items.append(dot(*P(seg - 4), r=3))
        items.append(ln(P(seg - 4), hi))
    elif k in ("ammeter", "voltmeter", "meter"):
        items.append(ell(mx, my, 22, 22))
        items.append(L("A" if k == "ammeter" else "V", mx, my + 9, 3.6, "center", 30))
        items.append(ln(lo, P(-22)))
        items.append(ln(P(22), hi))
    else:
        items.append(poly([P(-seg + 6, -14), P(seg - 6, -14), P(seg - 6, 14), P(-seg + 6, 14)], closed=True))
        items.append(ln(lo, P(-seg + 6)))
        items.append(ln(P(seg - 6), hi))
    if label:
        if horiz:
            items.append(L(label, mx, my - 36, 3.4, "center", 2 * seg + 50, "blue"))
        else:
            items.append(L(label, mx - 46, my + 8, 3.4, "right", 130, "blue"))


def compile_circuit(v: Dict[str, Any]) -> Dict[str, Any]:
    src = v.get("source") or {}
    series = [c for c in (v.get("series") or []) if isinstance(c, dict) and c.get("kind")][:4]
    parallel = [c for c in (v.get("parallel") or []) if isinstance(c, dict) and c.get("kind")][:3]
    if not series and not parallel:
        raise FigureError("circuit needs components")
    items: List[Dict[str, Any]] = []
    x0, y0 = 180, 70
    n_top = max(1, len(series))
    width = max(420, 170 * n_top)
    height = 260
    x1, y1 = x0 + width, y0 + height
    # left side: source
    _symbol("battery", (x0, y1), (x0, y0), items, _clean(src.get("label") or "", 12))
    # top: series components
    xs = [x0 + width * i / n_top for i in range(n_top + 1)]
    if series:
        for i, c in enumerate(series):
            _symbol(c["kind"], (xs[i], y0), (xs[i + 1], y0), items, _clean(c.get("label"), 12))
    else:
        items.append(ln((x0, y0), (x1, y0)))
    # right + bottom: wire, or parallel rungs between top-right and bottom
    if parallel:
        n = len(parallel)
        rung_x = [x1 - 150 * i for i in range(n)]
        left_end = rung_x[-1]
        items.append(ln((x1, y0), (x1, y0)))
        for i, c in enumerate(parallel):
            _symbol(c["kind"], (rung_x[i], y0 + 1 if i else y0), (rung_x[i], y1), items, _clean(c.get("label"), 12))
        items.append(ln((x0, y1), (x1, y1)))
        if n > 1:
            items.append(ln((left_end, y0), (x1, y0)))
    else:
        items.append(ln((x1, y0), (x1, y1)))
        items.append(ln((x1, y1), (x0, y1)))
    # current arrow
    if v.get("current_label"):
        items.append(arr((x1 + 40, y0 + 60), (x1 + 40, y1 - 60), "red", 0, 12))
        items.append(L(_clean(v.get("current_label"), 10), x1 + 64, (y0 + y1) / 2 + 10, 3.6, "left", 120, "red"))
    return figure("circuit", x1 + 190, y1 + 60, items)


# ---------------------------------------------------------------------------
# lewis structure: atoms, bonds, lone pairs (dots)
# ---------------------------------------------------------------------------

KNOWN_LEWIS = {
    "CO2": ([("O", -1.6, 0, 2), ("C", 0, 0, 0), ("O", 1.6, 0, 2)], [(0, 1, 2), (1, 2, 2)]),
    "H2O": ([("O", 0, 0, 2), ("H", -1.3, 0.9, 0), ("H", 1.3, 0.9, 0)], [(0, 1, 1), (0, 2, 1)]),
    "NH3": ([("N", 0, 0, 1), ("H", -1.3, 0.8, 0), ("H", 1.3, 0.8, 0), ("H", 0, 1.4, 0)], [(0, 1, 1), (0, 2, 1), (0, 3, 1)]),
    "CH4": ([("C", 0, 0, 0), ("H", 0, -1.4, 0), ("H", -1.4, 0, 0), ("H", 1.4, 0, 0), ("H", 0, 1.4, 0)], [(0, 1, 1), (0, 2, 1), (0, 3, 1), (0, 4, 1)]),
    "O2": ([("O", -0.8, 0, 2), ("O", 0.8, 0, 2)], [(0, 1, 2)]),
    "N2": ([("N", -0.8, 0, 1), ("N", 0.8, 0, 1)], [(0, 1, 3)]),
    "HCL": ([("H", -0.8, 0, 0), ("Cl", 0.8, 0, 3)], [(0, 1, 1)]),
    "HCN": ([("H", -1.6, 0, 0), ("C", 0, 0, 0), ("N", 1.6, 0, 1)], [(0, 1, 1), (1, 2, 3)]),
}


def compile_lewis(v: Dict[str, Any]) -> Dict[str, Any]:
    key = re.sub(r"[^A-Za-z0-9]", "", str(v.get("formula") or "")).upper()
    if key in KNOWN_LEWIS:
        atoms, bonds = KNOWN_LEWIS[key]
    else:
        atoms = []
        for a in (v.get("atoms") or [])[:8]:
            if isinstance(a, dict) and re.match(r"^[A-Z][a-z]?$", str(a.get("el") or "")):
                try:
                    atoms.append((a["el"], float(a.get("x") or 0), float(a.get("y") or 0), max(0, min(4, int(a.get("lone_pairs") or 0)))))
                except (TypeError, ValueError):
                    continue
        bonds = []
        for b in (v.get("bonds") or [])[:12]:
            if isinstance(b, dict):
                try:
                    i, j, o = int(b.get("a")), int(b.get("b")), max(1, min(3, int(b.get("order") or 1)))
                except (TypeError, ValueError):
                    continue
                if 0 <= i < len(atoms) and 0 <= j < len(atoms) and i != j:
                    bonds.append((i, j, o))
        if len(atoms) < 2 or not bonds:
            raise FigureError("lewis needs atoms and bonds")
    xs = [a[1] for a in atoms]
    ys = [a[2] for a in atoms]
    sc = 110
    ox, oy = 90 - min(xs) * sc, 90 - min(ys) * sc
    P = [(ox + a[1] * sc, oy + a[2] * sc) for a in atoms]
    items: List[Dict[str, Any]] = []
    R = 26
    for i, j, o in bonds:
        a, b = P[i], P[j]
        d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        ux, uy = (b[0] - a[0]) / d, (b[1] - a[1]) / d
        nx, ny = -uy, ux
        for off in ([-9, 0, 9] if o == 3 else [-6, 6] if o == 2 else [0]):
            items.append(ln((a[0] + ux * R + nx * off, a[1] + uy * R + ny * off), (b[0] - ux * R + nx * off, b[1] - uy * R + ny * off)))
    for idx, (el, _, _, lp) in enumerate(atoms):
        x, y = P[idx]
        items.append(L(el, x, y + 15, 6.0, "center", 60))
        if lp:
            # free directions: away from bonded neighbours
            used = []
            for i, j, _ in bonds:
                if idx in (i, j):
                    other = P[j if i == idx else i]
                    used.append(math.atan2(other[1] - y, other[0] - x))
            cands = [k * math.pi / 2 for k in range(4)] + [math.pi / 4 + k * math.pi / 2 for k in range(4)]
            chosen = []
            for _ in range(lp):  # greedy: each pair as far as possible from bonds and other pairs
                c = max(cands, key=lambda c: min([abs(math.atan2(math.sin(c - u), math.cos(c - u))) for u in used + chosen] or [math.pi]))
                chosen.append(c)
                cands = [x for x in cands if x != c]
            for c in chosen:
                cx, cy = x + math.cos(c) * 40, y + math.sin(c) * 40
                px, py = -math.sin(c) * 7, math.cos(c) * 7
                items.append(dot(cx + px, cy + py, 4, "red"))
                items.append(dot(cx - px, cy - py, 4, "red"))
    W = max(p[0] for p in P) + 90
    H = max(p[1] for p in P) + 90
    if v.get("formula"):
        items.append(L(_clean(v.get("formula"), 12), W / 2, H + 20, 3.8, "center", W, "purple"))
        H += 40
    return figure("lewis", W, H, items)


# ---------------------------------------------------------------------------
# illustration library: hand-authored notebook drawings with named anchor points
# ---------------------------------------------------------------------------


def _circle_pts(cx, cy, rx, ry, n=28, wob=0.0, ph=0.0):
    return [(cx + rx * (1 + wob * math.sin(5 * t + ph)) * math.cos(t), cy + ry * (1 + wob * math.sin(5 * t + ph)) * math.sin(t))
            for t in [2 * math.pi * k / n for k in range(n)]]


def _lib_neuron():
    it = [ell(150, 160, 56, 48, tint="pink"), ell(150, 160, 20, 17, tint="purple"), dot(150, 160, 5, "orange")]
    for a in (130, 165, 200, 235):
        t = math.radians(a)
        x0, y0 = 150 + 54 * math.cos(t), 160 - 46 * math.sin(t)
        x1, y1 = 150 + 112 * math.cos(t), 160 - 98 * math.sin(t)
        it.append(poly([(x0, y0), ((x0 + x1) / 2 + 6 * math.sin(t), (y0 + y1) / 2 + 6 * math.cos(t)), (x1, y1)]))
        for da in (-0.45, 0.45):
            it.append(ln((x1, y1), (x1 + 26 * math.cos(t + da), y1 - 26 * math.sin(t + da))))
    it.append(ln((206, 154), (560, 154)))
    it.append(ln((206, 168), (560, 168)))
    for k in range(4):
        x = 236 + k * 82
        it.append(poly([(x, 147), (x + 62, 147), (x + 62, 175), (x, 175)], closed=True, tint="yellow"))
    for a in (-35, 0, 35):
        t = math.radians(a)
        x1, y1 = 560 + 58 * math.cos(t), 161 - 58 * math.sin(t)
        it.append(ln((560, 161), (x1, y1)))
        it.append(ell(x1 + 7, y1, 8, 8, tint="orange"))
    anchors = {"soma": (150, 208), "cell body": (150, 208), "nucleus": (150, 160), "dendrite": (70, 70), "dendrites": (70, 70),
               "axon": (536, 161), "myelin": (267, 147), "myelin sheath": (267, 147), "node of ranvier": (332, 161),
               "axon terminal": (625, 161), "axon terminals": (625, 161), "synapse": (612, 120), "axon hillock": (214, 161)}
    return it, anchors, 700, 320


def _lib_animal_cell():
    it = [poly(_circle_pts(300, 190, 250, 160, wob=0.04, ph=1), closed=True, tint="pink"),
          ell(300, 180, 70, 58, tint="purple"), ell(290, 175, 20, 16, tint="slate")]
    for (x, y, rot) in ((150, 130, 0.3), (430, 250, 2.6), (170, 270, 1.2)):
        it.append(ell(x, y, 34, 16, tint="orange"))
        it.append(poly([(x - 24, y), (x - 12, y - 8), (x, y + 6), (x + 12, y - 8), (x + 24, y)]))
    for k in range(4):
        it.append(poly([(380 + k * 9, 90 + k * 14), (470 - k * 6, 110 + k * 14)]))
    for (x, y) in ((220, 90), (400, 170), (240, 300), (360, 310)):
        it.append(dot(x, y, 4))
    it.append(poly([(320, 280), (350, 265), (380, 285), (410, 268)]))
    anchors = {"cell membrane": (520, 230), "membrane": (520, 230), "plasma membrane": (520, 230), "nucleus": (300, 140),
               "nucleolus": (290, 175), "mitochondria": (150, 130), "mitochondrion": (150, 130), "cytoplasm": (220, 230),
               "golgi": (420, 120), "golgi apparatus": (420, 120), "ribosome": (220, 90), "ribosomes": (220, 90),
               "endoplasmic reticulum": (365, 275), "er": (365, 275)}
    return it, anchors, 600, 380


def _lib_plant_cell():
    it = [poly([(50, 40), (550, 40), (550, 340), (50, 340)], closed=True, tint="green"),
          poly([(64, 54), (536, 54), (536, 326), (64, 326)], closed=True),
          poly([(250, 90), (470, 90), (470, 290), (250, 290)], closed=True, tint="blue"),
          ell(150, 120, 48, 40, tint="purple"), ell(145, 115, 14, 12, tint="slate")]
    for (x, y) in ((130, 230), (190, 285), (110, 290)):
        it.append(ell(x, y, 30, 15, tint="olive"))
        it.append(ln((x - 18, y), (x + 18, y)))
    anchors = {"cell wall": (50, 190), "cell membrane": (64, 160), "membrane": (64, 160), "vacuole": (360, 190),
               "central vacuole": (360, 190), "nucleus": (150, 100), "chloroplast": (130, 230), "chloroplasts": (130, 230),
               "cytoplasm": (210, 180)}
    return it, anchors, 600, 380


def _lib_heart():
    it = [poly([(300, 330), (150, 210), (120, 120), (170, 60), (240, 70), (300, 120), (360, 70), (430, 60), (480, 120), (450, 210)], closed=True, tint="pink"),
          ln((300, 120), (300, 320)), ln((150, 180), (450, 180)),
          poly([(260, 70), (260, 10), (380, 10), (380, 50)]), poly([(200, 75), (200, 20)])]
    anchors = {"right atrium": (220, 130), "left atrium": (380, 130), "right ventricle": (230, 240), "left ventricle": (370, 240),
               "aorta": (330, 10), "vena cava": (200, 25), "superior vena cava": (200, 25), "septum": (300, 230),
               "pulmonary artery": (380, 40)}
    return it, anchors, 600, 360


def _lib_atom():
    it = [ell(250, 200, 34, 34, tint="orange")]
    for k, (x, y) in enumerate(((240, 190), (262, 196), (248, 212), (236, 204))):
        it.append(dot(x, y, 6, "red" if k % 2 == 0 else None))
    for r in (90, 150):
        it.append(ell(250, 200, r, r))
    for (x, y) in ((340, 200), (160, 200), (250, 50), (356, 300), (144, 100)):
        it.append(dot(x, y, 6, "blue"))
    anchors = {"nucleus": (250, 200), "proton": (240, 190), "protons": (240, 190), "neutron": (262, 196), "neutrons": (262, 196),
               "electron": (340, 200), "electrons": (340, 200), "shell": (250, 110), "electron shell": (250, 110), "orbit": (250, 110)}
    return it, anchors, 500, 400


def _lib_dna():
    it = []
    a = [(100 + 4 * k * 10, 140 + 70 * math.sin(k * 0.45)) for k in range(13)]
    b = [(100 + 4 * k * 10, 140 - 70 * math.sin(k * 0.45)) for k in range(13)]
    it.append(poly(a, color="blue"))
    it.append(poly(b, color="red"))
    for k in range(1, 12):
        if abs(a[k][1] - b[k][1]) > 18:
            it.append(ln((a[k][0], a[k][1]), (b[k][0], b[k][1]), "green" if k % 2 else "orange"))
    anchors = {"backbone": (100, 140), "sugar phosphate backbone": (180, 200), "base pair": (260, 140), "base pairs": (260, 140),
               "hydrogen bond": (300, 140), "double helix": (420, 80), "strand": (420, 80)}
    return it, anchors, 620, 290


ILLUSTRATIONS = {
    "neuron": _lib_neuron, "nerve cell": _lib_neuron,
    "animal cell": _lib_animal_cell, "cell": _lib_animal_cell, "eukaryotic cell": _lib_animal_cell,
    "plant cell": _lib_plant_cell,
    "heart": _lib_heart, "human heart": _lib_heart,
    "atom": _lib_atom, "bohr model": _lib_atom,
    "dna": _lib_dna, "double helix": _lib_dna,
}


def illustration_subject(text: str) -> Optional[str]:
    t = str(text or "").lower()
    for key in sorted(ILLUSTRATIONS, key=len, reverse=True):
        if re.search(rf"\b{re.escape(key)}\b", t):
            return key
    return None


def compile_illustration(v: Dict[str, Any]) -> Dict[str, Any]:
    subj = illustration_subject(v.get("subject"))
    if not subj:
        raise FigureError(f"no drawing for {v.get('subject')!r}")
    drawing, anchors, dw, dh = ILLUSTRATIONS[subj]()
    parts = []
    for p in (v.get("parts") or [])[:6]:
        lab = _clean(p.get("label") if isinstance(p, dict) else p, 18)
        if not lab:
            continue
        key = lab.lower().strip()
        anchor = anchors.get(key) or next((pt for k, pt in anchors.items() if k in key or key in k), None)
        if anchor:
            parts.append((lab, anchor, _clean(p.get("note"), 20) if isinstance(p, dict) else ""))
    if not parts:
        raise FigureError("illustration parts do not match the drawing")
    return _label_around(drawing, parts, dw, dh, "illustration", subject=subj)


def _label_around(drawing, parts, dw, dh, kind, **extra):
    """Drawing in the middle, its part labels around it with leader lines (rules, not freehand)."""
    wide = dw > 1.6 * dh
    items = []
    if wide:
        # Wide drawing: labels in a row above and a row below, ordered left -> right so the
        # leader lines never cross the drawing or each other.
        top_h, bot_h = 150, 150
        ox, oy = 20, top_h
        upper = sorted([p for p in parts if p[1][1] < dh / 2], key=lambda p: p[1][0])
        lower = sorted([p for p in parts if p[1][1] >= dh / 2], key=lambda p: p[1][0])
        W = dw + 40
        for row, group in (("top", upper), ("bot", lower)):
            n = len(group)
            slot = W / max(1, n)
            for i, (lab, (ax, ay), note) in enumerate(group):
                tx = slot * (i + 0.5)
                ty = 46 if row == "top" else oy + dh + 60
                items.append(L(lab, tx, ty, 3.6, "center", slot - 12, "purple"))
                if note:
                    items.append(L(note, tx, ty + NOTE_DY, 2.9, "center", slot - 12))
                ly = ty + 10 if row == "top" else ty - 8.1 * MIN_SIZE - 4
                if row == "top" and note:
                    ly = ty + NOTE_DY + 3.6 * MIN_SIZE + 6
                items.append(ln((tx, ly), (ax + ox, ay + oy)))
                items.append(dot(ax + ox, ay + oy, 3))
        H = oy + dh + bot_h + 10
        drawing_off = (ox, oy)
    else:
        colw = 200
        ox, oy = colw + 36, 30
        left = sorted([p for p in parts if p[1][0] < dw / 2], key=lambda p: p[1][1])
        right = sorted([p for p in parts if p[1][0] >= dw / 2], key=lambda p: p[1][1])
        H = dh + 60
        for side, group in (("L", left), ("R", right)):
            n = len(group)
            for i, (lab, (ax, ay), note) in enumerate(group):
                y = 60 + (H - 80) * (i + 0.5) / max(1, n)
                tx = colw - 10 if side == "L" else ox + dw + 30
                align = "right" if side == "L" else "left"
                items.append(L(lab, tx, y, 3.6, align, colw - 12, "purple"))
                if note:
                    items.append(L(note, tx, y + NOTE_DY, 2.9, align, colw - 12))
                ex = tx + 10 if side == "L" else tx - 10
                items.append(ln((ex, y - 12), (ax + ox, ay + oy)))
                items.append(dot(ax + ox, ay + oy, 3))
        W = ox + dw + colw + 30
        H = H + 20
        drawing_off = (ox, oy)
    for it in drawing:
        it = dict(it)
        for k in ("a", "b"):
            if k in it:
                it[k] = [it[k][0] + drawing_off[0], it[k][1] + drawing_off[1]]
        if "pts" in it:
            it["pts"] = [[p[0] + drawing_off[0], p[1] + drawing_off[1]] for p in it["pts"]]
        if "x" in it and it["t"] != "label":
            it["x"] += drawing_off[0]
            it["y"] += drawing_off[1]
        items.insert(0, it)
    return figure(kind, W, H, items, **extra)



# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# sketch: the demo image pipeline (cache -> generate -> trace -> notebook strokes)
# ---------------------------------------------------------------------------


def _sketch_service():
    try:
        from lucidpie import sketch_service as ss  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_service as ss  # type: ignore
    return ss


def resolve_sketch(subject: str, allow_generate: bool = True) -> Optional[Dict[str, Any]]:
    """A real notebook sketch for the subject, or None (never a generic placeholder)."""
    ss = _sketch_service()
    subject = str(subject or "").strip()[:120]
    if not subject:
        return None
    try:
        payload = ss.resolve_notebook_sketch(subject, allow_generate=allow_generate)
    except Exception:  # noqa: BLE001
        return None
    strokes = payload.get("strokes") if isinstance(payload, dict) else None
    if not strokes or len(strokes) < 5:
        return None
    source = str(payload.get("source") or "")

    keep = ("width", "height", "coord_space", "strokes", "style_version", "subject", "source", "provider")
    return {k: payload.get(k) for k in keep if payload.get(k) is not None}


def rasterize_sketch(payload: Dict[str, Any], size: int = 512) -> Optional[bytes]:
    """PNG of the traced strokes, so a vision model can point at the parts."""
    try:
        from io import BytesIO

        from PIL import Image, ImageDraw
    except Exception:  # noqa: BLE001
        return None
    w = float(payload.get("width") or 100)
    h = float(payload.get("height") or 100)
    norm = str(payload.get("coord_space") or "").startswith("normalized") or (w <= 100 and h <= 100)
    img = Image.new("RGB", (size, size), "white")
    d = ImageDraw.Draw(img)
    for st in payload.get("strokes") or []:
        pts = st.get("pts") or st.get("points") or []
        xy = [((p[0] / (100 if norm else w)) * size, (p[1] / (100 if norm else h)) * size) for p in pts if len(p) >= 2]
        if len(xy) >= 2:
            d.line(xy, fill="black", width=3)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def compile_sketch(v: Dict[str, Any], locate=None) -> Dict[str, Any]:
    subject = str(v.get("subject") or "").strip()
    payload = resolve_sketch(subject)
    if not payload:
        raise FigureError(f"no sketch available for {subject!r}")
    dw, dh = 560.0, 400.0
    drawing = [{"t": "sketch", "box": [0, 0, dw, dh], "payload": payload}]
    labels = []
    for p in (v.get("parts") or [])[:6]:
        lab = _clean(p.get("label") if isinstance(p, dict) else p, 18)
        if lab:
            labels.append((lab, _clean(p.get("note"), 20) if isinstance(p, dict) else ""))
    points: Dict[str, Tuple[float, float]] = {}
    if labels and locate is not None:
        try:
            points = locate(payload, [l for l, _ in labels]) or {}
        except Exception:  # noqa: BLE001
            points = {}
    parts = []
    for lab, note in labels:
        pt = points.get(lab.lower())
        if pt and 0 <= pt[0] <= 100 and 0 <= pt[1] <= 100:
            parts.append((lab, (pt[0] / 100 * dw, pt[1] / 100 * dh), note))
    if parts:
        return _label_around(drawing, parts, dw, dh, "sketch", subject=subject)
    # Positions unknown: the sketch plus a clean legend beside it (never guessed leader lines).
    items = list(drawing)
    y = 50
    for lab, note in labels:
        items.append(L(lab, dw + 40, y, 4.4, "left", 380, "purple"))
        if note:
            items.append(L(note, dw + 40, y + NOTE_DY, 4.3, "left", 380))
            y += NOTE_DY
        y += 70
    return figure("sketch", dw + (440 if labels else 20), max(dh, y) + 20, items, subject=subject)


def compile_balance(v: Dict[str, Any]) -> Dict[str, Any]:
    """A balance for a one-step or two-step equation ax + b = c: a bags marked x and a block of b on the left,
    a block of c on the right, level. The concrete picture a tutor sketches before the symbols."""
    try:
        a, b, c = int(v.get("a")), int(v.get("b") or 0), int(v.get("c"))
    except (TypeError, ValueError):
        raise FigureError("balance needs whole numbers a, b, c")
    var = _clean(v.get("var") or "x", 2) or "x"
    if not (1 <= a <= 5 and 0 <= b <= 99 and 1 <= c <= 999):
        raise FigureError("balance only for small positive numbers")
    items: List[Dict[str, Any]] = []
    bag, gap = 84, 12
    beam_y = bag + 36          # room above the blocks so they never crowd the page title
    H = beam_y + 50 + 4

    def block(x0, n, color, tint):
        w = max(96, 36 * len(str(n)) + 60)
        pts = [(x0, beam_y - 4), (x0 + w, beam_y - 4), (x0 + w, beam_y - 4 - bag), (x0, beam_y - 4 - bag)]
        items.extend(edges(pts, True, color))
        items.append(wash(pts, tint))  # outline first, then the pen colors it in
        items.append(L(str(n), x0 + w / 2, beam_y - 4 - bag / 2 + 11, 5.2, "center", w - 6, color))
        return w

    left_w = a * (bag + gap) + (max(96, 36 * len(str(b)) + 60) if b else 0)
    right_w = max(96, 36 * len(str(c)) + 60)
    half = max(left_w, right_w) + 60
    W = 2 * half + 40
    mid = W / 2
    items.append(ln((mid - half, beam_y), (mid + half, beam_y), None, 2.4))       # the beam, level
    items.extend(edges([(mid, beam_y), (mid + 32, beam_y + 50), (mid - 32, beam_y + 50)], True))  # the stand
    items.append(ln((mid - 64, beam_y + 50), (mid + 64, beam_y + 50)))
    x = mid - 30 - left_w
    for _ in range(a):
        pts = [(x, beam_y - 4), (x + bag, beam_y - 4), (x + bag, beam_y - 4 - bag), (x, beam_y - 4 - bag)]
        items.extend(edges(pts, True, "blue"))
        items.append(wash(pts, "blue"))
        items.append(L(var, x + bag / 2, beam_y - 4 - bag / 2 + 11, 5.2, "center", bag - 6, "blue"))
        x += bag + gap
    if b:
        block(x, b, "orange", "yellow")
    block(mid + 30 + (half - 30 - right_w) / 2, c, "orange", "yellow")
    return figure("balance", W, H, items, id="balance")


COMPILERS = {
    "network": compile_network,
    "tree": compile_tree,
    "geometry": compile_geometry,
    "forces": compile_forces,
    "circuit": compile_circuit,
    "lewis": compile_lewis,
    "illustration": compile_illustration,
    "sketch": compile_sketch,
    "balance": compile_balance,
}
