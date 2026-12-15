"""
LucidPie — trace a generated notebook-style reference image into pen strokes (v2).

Input: the image from generate_notebook_sketch_image (locked style: dark fineliner outlines on cream
paper, light colored-pencil / watercolor spot fills). Output: the notebook-sketch payload that
playNotebookSketch replays, so Graham's pen draws it:

  1. ink   — centre-lines of the outlines, traced as junction-aware polylines with their own line
             weight, ordered for short pen travel;
  2. color — layered colored-pencil hatching inside each coloured region: a first pass at one angle,
             a lighter second pass across it, inset so the pencil stays inside the lines; colours are
             snapped to the house Balanced Field palette;
  3. edge  — a quick fine re-ink of the main outlines so colour never greys out the line work.

The drawing is cropped to its own content, so it fills whatever panel it is placed in.
Needs numpy + opencv (opencv-python-headless) + scikit-image; callers fall back to the old tracer
when they are missing.
"""

from __future__ import annotations

import io
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    import cv2  # type: ignore
except Exception:  # noqa: BLE001
    cv2 = None  # type: ignore

INK_HEX = "#1E1B18"
# House palette: house_art.BALANCED_FIELD_HEX (Balanced Field). Traced colours snap to it.
try:
    from lucidpie.house_art import BALANCED_FIELD_HEX  # type: ignore
except Exception:  # noqa: BLE001
    from house_art import BALANCED_FIELD_HEX  # type: ignore
PALETTE = {"#" + h: (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)) for h in BALANCED_FIELD_HEX}
CHARCOAL = "#1b1715"  # broad near-black fills (hair, dark clothing) stay in the paint layer
ROSE = "#d9665e"  # light wash of house_art.CRIMSON, only for strongly red regions (blood, lava)
DARKS = {"#1b1715", "#19233e"}
INDIGO = "#19233e"
MAX_SIDE = 1024
PAPER_RGB = (252, 251, 247)


def available() -> bool:
    if cv2 is None:
        return False
    try:
        import skimage.morphology  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def _snap(rgb: Sequence[float], allow_dark: bool = True) -> str:
    r, g, b = rgb
    best, bd = "#" + BALANCED_FIELD_HEX[2], 1e18
    mx, mn = max(rgb), min(rgb)
    if r > 150 and r - g > 80 and abs(g - b) < 45 and (mx - mn) / max(1.0, mx) > 0.35:
        return ROSE  # clearly red: the palette has no red, terra would lose the meaning
    for hexc, (R, G, B) in PALETTE.items():
        if not allow_dark and hexc in DARKS:
            continue
        # perceptual-ish weights
        d = 2 * (r - R) ** 2 + 4 * (g - G) ** 2 + 3 * (b - B) ** 2
        if d < bd:
            best, bd = hexc, d
    return best


# ---------------------------------------------------------------------------
# Masks
def _masks(img: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(thin ink lines, broad near-black fills, colour, paper rgb) for an RGB uint8 image.

    Only THIN dark lines (<= 5 px wide) are ink. Broad dark regions (black hair, dark clothing) are paint:
    their outer contour is inked, their body becomes a charcoal / indigo wash. (Treating every dark pixel
    as ink erased black hair and left hollow spiky outlines.)"""
    h, w = img.shape[:2]
    border = np.concatenate([img[:6].reshape(-1, 3), img[-6:].reshape(-1, 3), img[:, :6].reshape(-1, 3), img[:, -6:].reshape(-1, 3)])
    paper = np.median(border, axis=0)
    hsv = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY).astype(np.int16)
    pl = float(np.dot(paper, [0.299, 0.587, 0.114]))
    # Hysteresis: confident dark pixels, plus the anti-aliased fringe right next to them.
    strong = ((gray < min(92, pl * 0.42)) | ((gray < min(118, pl * 0.5)) & (hsv[..., 1] < 50))).astype(np.uint8)
    weak = ((gray < min(185, pl * 0.78)) & (hsv[..., 1] < 95)).astype(np.uint8)
    dark = (strong | (weak & cv2.dilate(strong, np.ones((5, 5), np.uint8)))).astype(np.uint8)
    # Broad = parts of the dark mask wider than a pen line (> 5 px): the distance to the nearest paper
    # pixel exceeds half that width at their core; grow the core back to the region's own edge.
    dist = cv2.distanceTransform(dark, cv2.DIST_L2, 5)
    half = max(3.05, 0.003 * max(h, w))  # a 5 px line peaks at distance 3 from paper
    core = (dist > half).astype(np.uint8)
    r = int(math.ceil(half)) + 1
    broad = (cv2.dilate(core, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * r + 1, 2 * r + 1))) & dark).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(broad, 8)
    keepb = np.zeros(n, bool)
    keepb[1:] = st[1:, cv2.CC_STAT_AREA] >= max(60, h * w // 6000)
    broad = keepb[lab].astype(np.uint8)
    thin = (dark & (1 - cv2.dilate(broad, np.ones((3, 3), np.uint8)))).astype(np.uint8)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(thin, 8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= max(10, h * w // 40000)
    for j in range(1, n):  # frames / page edges are not the drawing
        x, y, bw, bh = stats[j, 0], stats[j, 1], stats[j, 2], stats[j, 3]
        if x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1 or bw >= 0.94 * w or bh >= 0.94 * h:
            keep[j] = False
    thin = keep[lab].astype(np.uint8)
    dist_paper = np.sqrt(((img.astype(np.int32) - paper.astype(np.int32)) ** 2).sum(axis=2))
    near = cv2.dilate(dark, np.ones((3, 3), np.uint8))
    chroma = (hsv[..., 1] > 30) & (dist_paper > 24)
    greys = (dist_paper > 34) & (gray > 70)
    color = ((chroma | greys) & (near == 0)).astype(np.uint8)
    color = cv2.morphologyEx(color, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    color = cv2.morphologyEx(color, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats(color, 8)
    keep2 = np.zeros(n2, bool)
    keep2[1:] = st2[1:, cv2.CC_STAT_AREA] >= max(40, h * w // 8000)
    for j in range(1, n2):  # page tone / vignette at the edges is paper, not paint
        x, y, bw, bh = st2[j, 0], st2[j, 1], st2[j, 2], st2[j, 3]
        if x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1:
            keep2[j] = False
    color = keep2[lab2].astype(np.uint8)
    return thin, broad, color, paper


# ---------------------------------------------------------------------------
# Ink: skeleton -> polylines
_NB = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _skeleton_paths(skel: np.ndarray, min_len: int = 3) -> List[List[Tuple[int, int]]]:
    """Split a 1-px skeleton into simple paths between endpoints / junctions (and closed loops)."""
    H, W = skel.shape
    on = skel.astype(bool)
    pad = np.pad(on, 1)
    deg = np.zeros_like(on, dtype=np.int8)
    for dy, dx in _NB:
        deg += pad[1 + dy:H + 1 + dy, 1 + dx:W + 1 + dx]
    deg = deg * on
    junction = on & (deg >= 3)
    visited = np.zeros_like(on)
    paths: List[List[Tuple[int, int]]] = []

    def nbrs(y, x):
        for dy, dx in _NB:
            yy, xx = y + dy, x + dx
            if 0 <= yy < H and 0 <= xx < W and on[yy, xx]:
                yield yy, xx

    def walk(y, x, prev=None):
        path = [(y, x)]
        visited[y, x] = True
        while True:
            nxt = None
            for yy, xx in nbrs(y, x):
                if (yy, xx) == prev:
                    continue
                if junction[yy, xx]:
                    if (yy, xx) != path[0] or len(path) > 2:
                        path.append((yy, xx))
                    return path
                if not visited[yy, xx]:
                    nxt = (yy, xx)
                    break
            if nxt is None:
                return path
            prev = (y, x)
            y, x = nxt
            visited[y, x] = True
            path.append((y, x))

    # paths that start at endpoints or next to junctions
    starts = list(zip(*np.nonzero(on & (deg == 1))))
    for jy, jx in zip(*np.nonzero(junction)):
        for yy, xx in nbrs(jy, jx):
            if not junction[yy, xx]:
                starts.append((yy, xx, jy, jx))
    for st in starts:
        if len(st) == 2:
            y, x = st
            if visited[y, x]:
                continue
            p = walk(y, x)
        else:
            y, x, jy, jx = st
            if visited[y, x]:
                continue
            p = [(jy, jx)] + walk(y, x, prev=(jy, jx))
        if len(p) >= min_len:
            paths.append(p)
    # closed loops (no endpoints / junctions)
    for y, x in zip(*np.nonzero(on & ~visited & ~junction)):
        if visited[y, x]:
            continue
        p = walk(y, x)
        if len(p) >= min_len:
            p.append(p[0])
            paths.append(p)
    return paths


def _simplify(pts: List[Tuple[float, float]], eps: float) -> List[Tuple[float, float]]:
    if len(pts) < 3:
        return pts
    arr = np.array(pts, dtype=np.float32).reshape(-1, 1, 2)
    closed = pts[0] == pts[-1]
    out = cv2.approxPolyDP(arr, eps, closed).reshape(-1, 2).tolist()
    if closed and out and out[0] != out[-1]:
        out.append(out[0])
    return [(float(a), float(b)) for a, b in out]


def _order(paths: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Greedy nearest-next ordering (reversing a path when its far end is closer): short pen travel."""
    if not paths:
        return paths
    left = paths[:]
    # start top-left
    left.sort(key=lambda p: p["pts"][0][1] * 0.6 + p["pts"][0][0] * 0.4)
    out = [left.pop(0)]
    while left:
        ex, ey = out[-1]["pts"][-1]
        best_i, best_d, rev = 0, 1e18, False
        for i, p in enumerate(left):
            sx, sy = p["pts"][0]
            tx, ty = p["pts"][-1]
            d0 = (sx - ex) ** 2 + (sy - ey) ** 2
            d1 = (tx - ex) ** 2 + (ty - ey) ** 2
            if d0 < best_d:
                best_i, best_d, rev = i, d0, False
            if d1 < best_d:
                best_i, best_d, rev = i, d1, True
        p = left.pop(best_i)
        if rev:
            p = dict(p, pts=p["pts"][::-1])
        out.append(p)
    return out


def _ink_strokes(ink: np.ndarray, max_strokes: int) -> List[Dict[str, Any]]:
    from skimage.morphology import skeletonize

    # Close pin-holes and hairline gaps first so outlines trace as continuous strokes.
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    skel = skeletonize(ink.astype(bool))
    dist = cv2.distanceTransform(ink, cv2.DIST_L2, 3)
    raw = _skeleton_paths(skel)
    strokes = []
    for p in raw:
        pts = [(float(x), float(y)) for y, x in p]
        widths = [float(dist[y, x]) * 2.0 for y, x in p]
        w = float(np.median(widths)) if widths else 2.0
        sp = _simplify(pts, 0.9)
        if len(sp) < 2:
            continue
        length = sum(math.dist(sp[i], sp[i + 1]) for i in range(len(sp) - 1))
        strokes.append({"pts": sp, "w": w, "len": length})
    # longest strokes win when capped (they carry the silhouette)
    strokes.sort(key=lambda s: -s["len"])
    strokes = strokes[:max_strokes]
    return _order(strokes)


# ---------------------------------------------------------------------------
# Colour: palette regions -> layered pencil hatching
def _regions(img: np.ndarray, color: np.ndarray, max_colors: int = 6) -> List[Tuple[str, np.ndarray]]:
    ys, xs = np.nonzero(color)
    if len(ys) < 50:
        return []
    px = img[ys, xs].astype(np.float32)
    k = int(min(max_colors, max(1, len(px) // 400)))
    sample = px[:: max(1, len(px) // 6000)]
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
    _, _, centers = cv2.kmeans(sample, k, None, crit, 3, cv2.KMEANS_PP_CENTERS)
    d = ((px[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
    lab = d.argmin(axis=1)
    by_hex: Dict[str, np.ndarray] = {}
    paper = np.array(PAPER_RGB, np.float32)
    for ci, c in enumerate(centers):
        # The image shows pigment already thinned by cream paper; the board lays our pencil over cream
        # again. Recover the pigment (inverse of the pencil's ~0.55 coverage) before matching the palette.
        pig = np.clip(paper + (c - paper) / 0.62, 0, 255)
        hexc = _snap(pig)  # (grouping only; each region gets its own colour in _wash_regions)
        m = by_hex.setdefault(hexc, np.zeros(color.shape, np.uint8))
        sel = lab == ci
        m[ys[sel], xs[sel]] = 1
    out = []
    H, W = color.shape
    for hexc, m in by_hex.items():
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        if m.sum() > H * W * 0.002:
            out.append((hexc, m))
    out.sort(key=lambda t: -int(t[1].sum()))
    return out


def _polys(mask: np.ndarray, min_area: float, eps: float) -> List[List[Tuple[float, float]]]:
    """Outer outlines of a mask's regions (holes are painted over by the smaller regions inside)."""
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = []
    for c in cnts:
        if cv2.contourArea(c) < min_area:
            continue
        ap = cv2.approxPolyDP(c, eps, True).reshape(-1, 2)
        if len(ap) >= 3:
            out.append([(float(x), float(y)) for x, y in ap])
    return out


def _wash_regions(img: np.ndarray, color: np.ndarray, broad: np.ndarray) -> List[Dict[str, Any]]:
    """Watercolor wash regions (largest first, so smaller washes glaze on top), snapped to the palette.
    Broad dark fills join as charcoal (warm) or indigo (cool) washes."""
    H, W = color.shape
    min_area = max(60.0, H * W / 5000.0)
    eps = max(1.2, 0.0025 * max(H, W))
    regs: List[Dict[str, Any]] = []
    paper = np.array(PAPER_RGB, np.float32)
    for _, m in _regions(img, color):
        for poly in _polys(m, min_area, eps):
            # The region's own colour: median of its interior (away from ink fringes), un-blended from the
            # cream paper, then snapped. Near-black washes only for regions that really are dark.
            pm = np.zeros(color.shape, np.uint8)
            cv2.fillPoly(pm, [np.array(poly, np.int32)], 1)
            inner = cv2.erode(pm, np.ones((5, 5), np.uint8)) & color
            px = img[inner.astype(bool)] if inner.sum() >= 12 else img[(pm & color).astype(bool)]
            if len(px) < 6:
                continue
            med = np.median(px.astype(np.float32), axis=0)
            pig = np.clip(paper + (med - paper) / 0.66, 0, 255)
            luma = float(np.dot(med, [0.299, 0.587, 0.114]))
            regs.append({"color": _snap(pig, allow_dark=luma < 70), "pts": poly, "area": abs(cv2.contourArea(np.array(poly, np.float32)))})
    if broad.any():
        n, lab, _, _ = cv2.connectedComponentsWithStats(broad, 8)
        for j in range(1, n):
            m = (lab == j).astype(np.uint8)
            mean = img[m.astype(bool)].mean(axis=0)
            cool = mean[2] > mean[0] + 6
            for poly in _polys(m, min_area, eps):
                regs.append({"color": INDIGO if cool else CHARCOAL, "pts": poly, "area": abs(cv2.contourArea(np.array(poly, np.float32)))})
    regs.sort(key=lambda r: -r["area"])
    return regs[:40]


def _contour_strokes(broad: np.ndarray) -> List[Dict[str, Any]]:
    """Ink only the OUTER contour of broad dark regions (never skeletonize a filled shape)."""
    out = []
    H, W = broad.shape
    for poly in _polys(broad, max(60.0, H * W / 6000.0), max(1.0, 0.0018 * max(H, W))):
        pts = poly + [poly[0]]
        length = sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        out.append({"pts": pts, "w": 3.0, "len": length})
    return out


def qa(payload: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Is this trace clean enough to show? (messy = too many strokes, fragmented lines, broken silhouette)."""
    reasons = []
    ink = [s_ for s_ in payload.get("strokes") or [] if s_.get("phase") == "ink"]
    washes = [s_ for s_ in payload.get("strokes") or [] if s_.get("phase") == "wash"]
    m = payload.get("metrics") or {}
    if len(ink) < 8:
        reasons.append("almost no line work")
    if len(ink) > 450:
        reasons.append(f"too many ink strokes ({len(ink)})")
    if m.get("fragmented", 0) > 0.6 and len(ink) > 120:
        reasons.append("lines are fragmented (mostly tiny pieces)")
    if m.get("silhouette", 1.0) < 0.35:
        reasons.append("broken silhouette (no continuous outline around the subject)")
    if m.get("coverage", 1.0) < 0.12:
        reasons.append("subject too small or faint")
    if not washes:
        reasons.append("no colour")
    return (not reasons), reasons


# ---------------------------------------------------------------------------
def trace(image_bytes: bytes, *, max_ink: int = 420, board_w: float = 760.0) -> Dict[str, Any]:
    """Reference image -> notebook-sketch payload (normalized 0-100 over the cropped drawing):
    ink strokes first (pen, with nib weight), then watercolor wash regions (two glazes on the board)."""
    from PIL import Image

    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    sc = min(1.0, MAX_SIDE / float(max(im.size)))
    if sc < 1.0:
        im = im.resize((int(im.size[0] * sc), int(im.size[1] * sc)), Image.LANCZOS)
    img = np.asarray(im)
    thin, broad, color, _ = _masks(img)
    content = (thin | broad | color).astype(np.uint8)
    ys, xs = np.nonzero(content)
    if len(ys) == 0:
        return {"strokes": [], "width": 100, "height": 100, "coord_space": "normalized_0_100", "source": "generated",
                "metrics": {"coverage": 0.0}}
    mg = int(0.02 * max(img.shape[:2]))
    y0, y1 = max(0, ys.min() - mg), min(img.shape[0], ys.max() + mg + 1)
    x0, x1 = max(0, xs.min() - mg), min(img.shape[1], xs.max() + mg + 1)
    img, thin, broad, color = img[y0:y1, x0:x1], thin[y0:y1, x0:x1], broad[y0:y1, x0:x1], color[y0:y1, x0:x1]
    H, W = thin.shape
    unit = board_w / W
    inks = _ink_strokes(thin, max_ink) + _contour_strokes(broad)
    inks = _order(inks)
    washes = _wash_regions(img, color, broad)
    nx = lambda x: round(x * 100.0 / W, 2)  # noqa: E731
    ny = lambda y: round(y * 100.0 / H, 2)  # noqa: E731
    strokes: List[Dict[str, Any]] = []
    for s_ in inks:
        strokes.append({"phase": "ink", "color": INK_HEX, "width": round(max(1.3, min(3.6, s_["w"] * unit * 0.9)), 2),
                        "pts": [[nx(x), ny(y)] for x, y in s_["pts"]]})
    for r in washes:
        strokes.append({"phase": "wash", "color": r["color"], "pts": [[nx(x), ny(y)] for x, y in r["pts"]]})
    # QA metrics
    lens = [s_["len"] for s_ in inks]
    total = sum(lens) or 1.0
    cnts, _ = cv2.findContours(content[y0:y1, x0:x1] if False else (thin | broad | color).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    big = max((cv2.contourArea(c) for c in cnts), default=0.0)
    outline = cv2.dilate(thin | broad, np.ones((3, 3), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(outline, 8)
    largest_ink = max((st[j, cv2.CC_STAT_AREA] for j in range(1, n)), default=0)
    metrics = {
        "fragmented": round(sum(l for l in lens if l < 10) / total, 3),
        "silhouette": round(float(largest_ink) / max(1.0, float(outline.sum())), 3),
        "coverage": round(big / float(H * W), 3),
    }
    return {
        "width": 100, "height": 100, "coord_space": "normalized_0_100",
        "w": round(board_w, 1), "h": round(board_w * H / W, 1), "aspect": round(W / H, 4),
        "strokes": strokes, "stroke_count": len(strokes), "ink_count": len(inks), "wash_count": len(washes),
        "source": "generated", "tracer": "v3", "crop": [int(x0), int(y0), int(x1), int(y1)], "metrics": metrics,
    }
