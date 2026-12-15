"""
LucidPie — label layout for notebook drawings.

Textbook rules, for any drawing (starter set, AI strokes, traced image):
  * every label has a leader line to a point ON its part;
  * labels never overlap each other, never sit on the drawing's ink, never leave the frame;
  * leaders do not cross: labels sit in aligned columns beside the drawing, ordered by the height of
    what they point at (1-D packing keeps that order and the minimum spacing);
  * a side that runs out of room spills to the other side, then to rows above / below the drawing.

Coordinates are board units in the drawing's own box (0..W, 0..H); columns sit outside that box and the
frame returned includes them, so the whole figure can be scaled to fit the page as one piece.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

LABEL_SIZE = 4.3
CHAR_W = 5.0  # handwriting advance per character (x size): measured 4.1 avg, up to 5.9 for wide words
ASC, DESC = 8.1, 3.6
GAP = 26.0  # between the drawing's ink and a label column
LINE = (ASC + DESC) * LABEL_SIZE + 10  # vertical pitch of stacked labels


def text_w(text: str, size: float = LABEL_SIZE) -> float:
    return max(1, len(str(text))) * CHAR_W * size


def occupancy(payload: Dict[str, Any], W: float, H: float, cell: float = 6.0) -> List[List[bool]]:
    """Which cells of the drawing box hold ink or colour (so labels can stay off them)."""
    nx, ny = int(W / cell) + 1, int(H / cell) + 1
    grid = [[False] * nx for _ in range(ny)]
    norm = str(payload.get("coord_space") or "").startswith("normalized")
    sw = float(payload.get("width") or 100)
    sh = float(payload.get("height") or 100)
    fx = W / (100.0 if norm else sw)
    fy = H / (100.0 if norm else sh)
    for st in payload.get("strokes") or []:
        pts = st.get("pts") or []
        r = max(1, int(round((float(st.get("width") or 2.0) * 0.5 + 4) / cell)))
        for i in range(len(pts)):
            a = pts[i]
            b = pts[i + 1] if i + 1 < len(pts) else pts[i]
            ax, ay, bx, by = a[0] * fx, a[1] * fy, b[0] * fx, b[1] * fy
            n = max(1, int(math.hypot(bx - ax, by - ay) / cell))
            for k in range(n + 1):
                x = ax + (bx - ax) * k / n
                y = ay + (by - ay) * k / n
                cx, cy = int(x / cell), int(y / cell)
                for yy in range(max(0, cy - r), min(ny, cy + r + 1)):
                    row = grid[yy]
                    for xx in range(max(0, cx - r), min(nx, cx + r + 1)):
                        row[xx] = True
    return grid


def ink_extent(grid: List[List[bool]], cell: float, y0: float, y1: float) -> Optional[Tuple[float, float]]:
    """Leftmost / rightmost ink x within a horizontal band (None if the band is empty)."""
    lo, hi = None, None
    for yy in range(max(0, int(y0 / cell)), min(len(grid), int(y1 / cell) + 1)):
        row = grid[yy]
        for xx, v in enumerate(row):
            if v:
                lo = xx if lo is None else min(lo, xx)
                break
        for xx in range(len(row) - 1, -1, -1):
            if row[xx]:
                hi = xx if hi is None else max(hi, xx)
                break
    if lo is None:
        return None
    return (lo * cell, (hi + 1) * cell)


def _pack(wants: List[float], lo: float, hi: float, pitch: float) -> List[float]:
    """Place items in order as close as possible to their wanted y, at least `pitch` apart, inside
    [lo, hi] (pool-adjacent-violators style: merge clusters that collide and centre them)."""
    n = len(wants)
    if not n:
        return []
    blocks: List[List[Any]] = []  # [start_index, count, ideal_start]
    for i, w in enumerate(wants):
        blocks.append([i, 1, w])
        while len(blocks) > 1:
            a, b = blocks[-2], blocks[-1]
            if a[2] + a[1] * pitch <= b[2]:
                break
            cnt = a[1] + b[1]
            # best start for the merged block: mean of (want - offset)
            ideal = sum(wants[a[0] + k] - k * pitch for k in range(cnt)) / cnt
            blocks[-2:] = [[a[0], cnt, ideal]]
    ys = []
    for start, cnt, ideal in blocks:
        for k in range(cnt):
            ys.append(ideal + k * pitch)
    # keep inside [lo, hi]
    if ys[-1] > hi:
        shift = ys[-1] - hi
        ys = [y - shift for y in ys]
    if ys[0] < lo:
        shift = lo - ys[0]
        ys = [y + shift for y in ys]
    for i in range(1, n):
        ys[i] = max(ys[i], ys[i - 1] + pitch)
    return ys


def layout(labels: List[Dict[str, Any]], W: float, H: float, grid: List[List[bool]], cell: float = 6.0,
           reserve_w: float = 0.0) -> Tuple[Dict[str, Dict[str, Any]], Tuple[float, float, float, float]]:
    """labels: [{id, text, anchor:[x,y]}]. Returns ({id: {x, y, align, pointer}}, frame) in board units.
    frame = (x0, y0, x1, y1) enclosing the drawing box and every label (labels never leave it)."""
    if not labels:
        return {}, (0.0, 0.0, W, H)
    # where the ink actually is (the drawing may not fill its box exactly)
    rows = [i for i, r in enumerate(grid) if any(r)]
    top = rows[0] * cell if rows else 0.0
    bot = (rows[-1] + 1) * cell if rows else H
    ext = ink_extent(grid, cell, top, bot) or (0.0, W)
    mid = (ext[0] + ext[1]) / 2
    widest = max([text_w(l["text"]) for l in labels] + [reserve_w])
    cap = max(2, int((bot - top + LINE) / LINE) + 1)
    side = {"left": [], "right": []}
    for l in labels:
        side["left" if l["anchor"][0] < mid else "right"].append(l)
    # balance overfull sides: move the labels closest to the middle across
    for a, b in (("left", "right"), ("right", "left")):
        while len(side[a]) > cap and len(side[b]) < cap:
            side[a].sort(key=lambda l: abs(l["anchor"][0] - mid))
            side[b].append(side[a].pop(0))
    rows_out: Dict[str, List[Dict[str, Any]]] = {"top": [], "bottom": []}
    for a in ("left", "right"):
        while len(side[a]) > cap:  # still too many: the extreme-height ones go to a row
            side[a].sort(key=lambda l: l["anchor"][1])
            rows_out["top"].append(side[a].pop(0))
            if len(side[a]) > cap:
                rows_out["bottom"].append(side[a].pop())
    out: Dict[str, Dict[str, Any]] = {}
    xl = ext[0] - GAP
    xr = ext[1] + GAP
    for a, xs in (("left", xl), ("right", xr)):
        ls = sorted(side[a], key=lambda l: l["anchor"][1])
        wants = [l["anchor"][1] + ASC * LABEL_SIZE * 0.45 for l in ls]
        ys = _pack(wants, top + ASC * LABEL_SIZE, max(top + ASC * LABEL_SIZE, bot), LINE)
        for l, y in zip(ls, ys):
            out[l["id"]] = {"x": round(xs, 1), "y": round(y, 1), "align": "right" if a == "left" else "left",
                            "pointer": [round(l["anchor"][0], 1), round(l["anchor"][1], 1)]}
    for a, yrow in (("top", top - LINE * 0.6), ("bottom", bot + LINE)):
        ls = sorted(rows_out[a], key=lambda l: l["anchor"][0])
        x = ext[0]
        for l in ls:
            out[l["id"]] = {"x": round(x, 1), "y": round(yrow, 1), "align": "left",
                            "pointer": [round(l["anchor"][0], 1), round(l["anchor"][1], 1)]}
            x += text_w(l["text"]) + 30
    # frame: the drawing box plus the room every label (and any later, same-size label) needs
    x0 = min(0.0, xl - widest - 6)
    x1 = max(W, xr + widest + 6)
    ys_all = [o["y"] for o in out.values()]
    y0 = min([0.0, top - 4] + [y - ASC * LABEL_SIZE - 6 for y in ys_all])
    y1 = max([H, bot + 4] + [y + DESC * LABEL_SIZE + 6 for y in ys_all])
    return out, (x0, y0, x1, y1)


def add_labels(existing: Dict[str, Dict[str, Any]], new: List[Dict[str, Any]], frame: Tuple[float, float, float, float],
               ext: Tuple[float, float], top: float, bot: float, texts: Dict[str, str]) -> Dict[str, Dict[str, Any]]:
    """Add labels to a drawing whose frame is already fixed: same columns, re-packed with the labels
    already there kept in place (new ones fill the gaps nearest their anchors)."""
    out = dict(existing)
    mid = (ext[0] + ext[1]) / 2
    for l in new:
        a = "left" if l["anchor"][0] < mid else "right"
        col = [v for v in out.values() if v["align"] == ("right" if a == "left" else "left")]
        taken = sorted(v["y"] for v in col)
        want = l["anchor"][1] + ASC * LABEL_SIZE * 0.45
        lo, hi = top + ASC * LABEL_SIZE, max(top + ASC * LABEL_SIZE, bot)
        cands = [want] + [t + s * LINE for t in taken for s in (-1, 1)]
        cands = [c for c in cands if lo - LINE <= c <= hi + LINE and all(abs(c - t) >= LINE - 0.5 for t in taken)]
        if not cands:  # this side is full: try the other
            a = "right" if a == "left" else "left"
            col = [v for v in out.values() if v["align"] == ("right" if a == "left" else "left")]
            taken = sorted(v["y"] for v in col)
            cands = [want] + [t + s * LINE for t in taken for s in (-1, 1)]
            cands = [c for c in cands if lo - LINE <= c <= hi + LINE and all(abs(c - t) >= LINE - 0.5 for t in taken)]
        if not cands:
            continue
        y = min(cands, key=lambda c: abs(c - want))
        x = ext[0] - GAP if a == "left" else ext[1] + GAP
        out[l["id"]] = {"x": round(x, 1), "y": round(y, 1), "align": "right" if a == "left" else "left",
                        "pointer": [round(l["anchor"][0], 1), round(l["anchor"][1], 1)]}
    return out
