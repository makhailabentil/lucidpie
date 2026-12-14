"""
LucidPie hybrid notebook-sketch pipeline.

draw_notebook_sketch:
  1) Check persistent cache (subject + style version)
  2) Optionally generate a locked-style sketch image (OpenAI / Gemini / xAI)
  3) Trace into strictly sequential stroke JSON (ink outlines → color hatch sweeps)
  4) Persist traced strokes for $0 instant reloads

Clients render strokes with pure <canvas> 2D — never getImageData / Image(data:).
Graceful fallback: procedural seed strokes when no image-gen key is configured.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

# Locked house style — must match the LucidPie notebook reference aesthetic.
STYLE_VERSION = "notebook_v1"
PAPER_HEX = "#FCFBF7"
INK_HEX = "#1E1B18"
NEAR_BLACK_LUMA = 34
THIN_LINE_MAX_PX = 5

NOTEBOOK_SKETCH_PROMPT_TEMPLATE = """Draw a simple educational notebook sketch of: {subject}

LOCKED STYLE (non-negotiable — match LucidPie teacher notebook aesthetic):
- Medium: dark charcoal / black fineliner ink outlines FIRST, then light colored-pencil or watercolor SPOT fills only.
- Complexity: one step up from stick figures — a real teacher's quick notebook / whiteboard sketch, NOT a polished textbook plate, NOT 3D shading, NOT photorealism.
- Background: plain warm cream paper {paper} only. No shadows under the page, no photo texture, no UI chrome.
- Outlines: thin, slightly irregular hand-drawn strokes. Do not over-detail.
- Color: sparse functional washes (earth tones, greens, reds/blues for blood flow callouts). Leaves unfilled cream where a teacher would leave blank paper.
- No text labels, no arrows, no captions in the image (labels are drawn later as vector overlays).
- Single centered subject, clear silhouette, high ink contrast against cream.
- Square-ish composition suitable for a classroom whiteboard inset.

Subject: {subject}
"""

DRAW_MODES = frozenset({"draw_vector", "draw_notebook_sketch"})
DEFAULT_DRAW_MODE = "draw_vector"

# Prefer persistent Render disk (`data/`) over ephemeral /tmp.
_DATA_DIR = Path(__file__).resolve().parent / "data"
_CACHE_DIR = Path(
    os.getenv("LUCIDPIE_SKETCH_CACHE_DIR")
    or str(_DATA_DIR / "sketch_cache")
)


def _ensure_cache_dir() -> Path:
    try:
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        logger.debug("sketch cache mkdir failed", exc_info=True)
    return _CACHE_DIR


def normalize_sketch_subject(subject: str) -> str:
    """Normalize subject text for cache keys and prompts."""
    q = re.sub(r"\s+", " ", (subject or "").strip().lower())
    q = re.sub(r"[^\w\s\-+/&:.]", "", q)
    return q[:160]


def subject_cache_key(subject: str, style_version: str = STYLE_VERSION) -> str:
    norm = normalize_sketch_subject(subject)
    digest = hashlib.sha256(f"{style_version}|{norm}".encode("utf-8")).hexdigest()[:24]
    return f"{style_version}_{digest}"


def locked_notebook_prompt(subject: str) -> str:
    return NOTEBOOK_SKETCH_PROMPT_TEMPLATE.format(
        subject=(subject or "educational diagram").strip()[:200],
        paper=PAPER_HEX,
    )


def normalize_draw_mode(value: Any) -> str:
    """Return draw_vector (default) or draw_notebook_sketch."""
    if value is None:
        return DEFAULT_DRAW_MODE
    raw = str(value).strip().lower().replace("-", "_")
    aliases = {
        "draw_vector": "draw_vector",
        "vector": "draw_vector",
        "drawvector": "draw_vector",
        "tier1": "draw_vector",
        "draw_notebook_sketch": "draw_notebook_sketch",
        "notebook_sketch": "draw_notebook_sketch",
        "notebook": "draw_notebook_sketch",
        "sketch": "draw_notebook_sketch",
        "drawnotebooksketch": "draw_notebook_sketch",
        "tier2": "draw_notebook_sketch",
        "organic": "draw_notebook_sketch",
    }
    return aliases.get(raw, DEFAULT_DRAW_MODE)


def choose_draw_mode_for_topic(question: str, explicit: Any = None) -> str:
    """Heuristic routing when the model omits draw mode."""
    if explicit is not None and str(explicit).strip():
        return normalize_draw_mode(explicit)
    q = (question or "").lower()
    sketch_cues = (
        "cell",
        "neuron",
        "heart",
        "organ",
        "volcano",
        "subduction",
        "earthquake",
        "history",
        "assassination",
        "sarajevo",
        "battle",
        "scene from",
        "literary",
        "character in",
        "organism",
        "anatomy",
        "plant vs",
        "animal cell",
        "draw a",
        "sketch a",
        "illustrate",
    )
    vector_cues = (
        "derive",
        "equation",
        "prove",
        "big-o",
        "complexity",
        "circuit",
        "free-body",
        "free body",
        "graph of",
        "plot",
        "tree diagram",
        "binary search",
        "merge sort",
        "quadratic",
        "integral",
        "matrix",
        "truth table",
    )
    # Curated progressive vector demos (neuron / Lewis / etc.) must NOT route to
    # one-shot notebook procedural sketches — that is why live looked worse than demos.
    demo_vector_cues = (
        "neuron",
        "axon",
        "dendrite",
        "myelin",
        "action potential",
        "soma",
        "lewis",
        "h2o",
        "h₂o",
        "water molecule",
        "valence electron",
        "octet",
        "covalent",
        "dot diagram",
        "electron dot",
        "qubit",
        "qubits",
        "superposition",
        "classical bit",
    )
    if any(c in q for c in demo_vector_cues):
        return "draw_vector"
    if any(c in q for c in vector_cues) and not any(c in q for c in sketch_cues):
        return "draw_vector"
    if any(c in q for c in sketch_cues):
        return "draw_notebook_sketch"
    return DEFAULT_DRAW_MODE


# ---------------------------------------------------------------------------
# Persistent cache
# ---------------------------------------------------------------------------

def _cache_path(key: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]", "_", key)[:80]
    return _ensure_cache_dir() / f"{safe}.json"


def read_sketch_cache(subject: str, style_version: str = STYLE_VERSION) -> Optional[Dict[str, Any]]:
    key = subject_cache_key(subject, style_version)
    path = _cache_path(key)
    try:
        if not path.is_file():
            return None
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or not isinstance(data.get("strokes"), list):
            return None
        out = dict(data)
        out["cached"] = True
        out["cache_key"] = key
        out["cache_hit"] = True
        return out
    except Exception:  # noqa: BLE001
        logger.debug("sketch cache read failed", exc_info=True)
        return None


def write_sketch_cache(subject: str, payload: Dict[str, Any], style_version: str = STYLE_VERSION) -> str:
    key = subject_cache_key(subject, style_version)
    path = _cache_path(key)
    try:
        body = dict(payload)
        body["style_version"] = style_version
        body["subject"] = normalize_sketch_subject(subject) or payload.get("subject") or subject
        body["subject_raw"] = (subject or "").strip()[:200]
        body["cache_key"] = key
        body["saved_at"] = time.time()
        body.pop("cached", None)
        body.pop("cache_hit", None)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(body, fh, ensure_ascii=False, separators=(",", ":"))
        return key
    except Exception:  # noqa: BLE001
        logger.debug("sketch cache write failed", exc_info=True)
        return key


# ---------------------------------------------------------------------------
# Image generation providers (optional)
# ---------------------------------------------------------------------------

def image_gen_provider() -> Optional[str]:
    """Return configured provider id, or None when generation is unavailable."""
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    if os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return "gemini"
    if os.getenv("XAI_API_KEY"):
        return "xai"
    return None


def generate_notebook_sketch_image(subject: str) -> Optional[bytes]:
    """
    Call the first available image API. Returns PNG/JPEG bytes or None.
    Never raises to callers — tutoring must continue without images.
    """
    provider = image_gen_provider()
    if not provider:
        return None
    prompt = locked_notebook_prompt(subject)
    try:
        if provider == "openai":
            return _generate_openai_image(prompt)
        if provider == "gemini":
            return _generate_gemini_image(prompt)
        if provider == "xai":
            return _generate_xai_image(prompt)
    except Exception:  # noqa: BLE001
        logger.exception("notebook sketch image generation failed (%s)", provider)
    return None


def _generate_openai_image(prompt: str) -> Optional[bytes]:
    from openai import OpenAI

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    model = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1")
    # Prefer images API; fall back to older shape if needed.
    try:
        result = client.images.generate(
            model=model,
            prompt=prompt,
            size=os.getenv("OPENAI_IMAGE_SIZE", "1024x1024"),
            n=1,
        )
    except Exception:
        result = client.images.generate(
            prompt=prompt,
            size="1024x1024",
            n=1,
            response_format="b64_json",
        )
    data = (result.data or [None])[0]
    if data is None:
        return None
    b64 = getattr(data, "b64_json", None)
    if b64:
        import base64

        return base64.b64decode(b64)
    url = getattr(data, "url", None)
    if url:
        return _http_get_bytes(url)
    return None


def _generate_gemini_image(prompt: str) -> Optional[bytes]:
    """Best-effort Gemini image call; returns None if SDK/API shape differs."""
    import base64

    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    model = os.getenv("GEMINI_IMAGE_MODEL", "gemini-2.0-flash-preview-image-generation")
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={key}"
    )
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
    }
    raw = _http_post_json(url, body)
    if not raw:
        return None
    for cand in raw.get("candidates") or []:
        parts = ((cand.get("content") or {}).get("parts")) or []
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data") or {}
            data = inline.get("data")
            if data:
                return base64.b64decode(data)
    return None


def _generate_xai_image(prompt: str) -> Optional[bytes]:
    """Best-effort xAI image generation via OpenAI-compatible endpoint."""
    import base64

    key = os.getenv("XAI_API_KEY")
    base = os.getenv("XAI_API_BASE", "https://api.x.ai/v1")
    url = f"{base.rstrip('/')}/images/generations"
    body = {
        "model": os.getenv("XAI_IMAGE_MODEL", "grok-2-image"),
        "prompt": prompt,
        "n": 1,
        "response_format": "b64_json",
    }
    raw = _http_post_json(url, body, headers={"Authorization": f"Bearer {key}"})
    if not raw:
        return None
    data = (raw.get("data") or [None])[0] or {}
    b64 = data.get("b64_json")
    if b64:
        return base64.b64decode(b64)
    if data.get("url"):
        return _http_get_bytes(data["url"])
    return None


def _http_get_bytes(url: str, timeout: float = 30.0) -> Optional[bytes]:
    try:
        import httpx

        with httpx.Client(timeout=timeout) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                return resp.content
    except Exception:  # noqa: BLE001
        try:
            from urllib.request import Request, urlopen

            req = Request(url, headers={"User-Agent": "LucidPieSketch/1.0"})
            with urlopen(req, timeout=timeout) as resp:  # noqa: S310
                return resp.read()
        except Exception:  # noqa: BLE001
            logger.debug("sketch image download failed", exc_info=True)
    return None


def _http_post_json(
    url: str,
    body: Dict[str, Any],
    headers: Optional[Dict[str, str]] = None,
    timeout: float = 60.0,
) -> Optional[Dict[str, Any]]:
    hdrs = {"Content-Type": "application/json", "User-Agent": "LucidPieSketch/1.0"}
    if headers:
        hdrs.update(headers)
    try:
        import httpx

        with httpx.Client(timeout=timeout) as client:
            resp = client.post(url, json=body, headers=hdrs)
            if resp.status_code >= 400:
                return None
            data = resp.json()
            return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        try:
            from urllib.request import Request, urlopen

            req = Request(
                url,
                data=json.dumps(body).encode("utf-8"),
                headers=hdrs,
                method="POST",
            )
            with urlopen(req, timeout=timeout) as resp:  # noqa: S310
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            logger.debug("sketch HTTP POST failed", exc_info=True)
            return None


# ---------------------------------------------------------------------------
# Stroke-order tracer (Pillow + pure Python)
# ---------------------------------------------------------------------------

Point = Tuple[float, float]


def _luma(r: int, g: int, b: int) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _is_paper(r: int, g: int, b: int) -> bool:
    # Cream paper neighborhood around #FCFBF7
    return r >= 235 and g >= 230 and b >= 220 and abs(r - g) < 25 and abs(g - b) < 30


def _is_ink(r: int, g: int, b: int) -> bool:
    if _is_paper(r, g, b):
        return False
    return _luma(r, g, b) <= NEAR_BLACK_LUMA + 28 and max(r, g, b) < 90


def _is_color_fill(r: int, g: int, b: int) -> bool:
    if _is_paper(r, g, b) or _is_ink(r, g, b):
        return False
    # Chromatic / mid-tone fills (colored pencil washes)
    mx, mn = max(r, g, b), min(r, g, b)
    return (mx - mn) >= 18 or (40 <= _luma(r, g, b) <= 210)


def _zhang_suen_thin(mask: List[List[int]]) -> List[List[int]]:
    """Binary thinning → single-pixel skeleton. mask values 0/1."""
    h = len(mask)
    w = len(mask[0]) if h else 0
    img = [row[:] for row in mask]

    def neighbors(y: int, x: int) -> List[int]:
        # p2..p9 clockwise from north
        pts = [
            (y - 1, x),
            (y - 1, x + 1),
            (y, x + 1),
            (y + 1, x + 1),
            (y + 1, x),
            (y + 1, x - 1),
            (y, x - 1),
            (y - 1, x - 1),
        ]
        out = []
        for yy, xx in pts:
            if 0 <= yy < h and 0 <= xx < w:
                out.append(img[yy][xx])
            else:
                out.append(0)
        return out

    changed = True
    guard = 0
    while changed and guard < 64:
        guard += 1
        changed = False
        for step in (0, 1):
            to_remove: List[Tuple[int, int]] = []
            for y in range(1, h - 1):
                for x in range(1, w - 1):
                    if img[y][x] != 1:
                        continue
                    p = neighbors(y, x)
                    bp = sum(p)
                    if bp < 2 or bp > 6:
                        continue
                    transitions = sum(
                        (p[i] == 0 and p[(i + 1) % 8] == 1) for i in range(8)
                    )
                    if transitions != 1:
                        continue
                    if step == 0:
                        if p[0] * p[2] * p[4] != 0:
                            continue
                        if p[2] * p[4] * p[6] != 0:
                            continue
                    else:
                        if p[0] * p[2] * p[6] != 0:
                            continue
                        if p[0] * p[4] * p[6] != 0:
                            continue
                    to_remove.append((y, x))
            if to_remove:
                changed = True
                for y, x in to_remove:
                    img[y][x] = 0
    return img


def _polyline_from_skeleton(skel: List[List[int]], max_strokes: int = 48) -> List[List[Point]]:
    h = len(skel)
    w = len(skel[0]) if h else 0
    visited = [[False] * w for _ in range(h)]
    strokes: List[List[Point]] = []

    def degree(y: int, x: int) -> int:
        d = 0
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w and skel[yy][xx]:
                    d += 1
        return d

    def neighbors(y: int, x: int) -> List[Tuple[int, int]]:
        out = []
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                yy, xx = y + dy, x + dx
                if 0 <= yy < h and 0 <= xx < w and skel[yy][xx] and not visited[yy][xx]:
                    out.append((yy, xx))
        return out

    endpoints = []
    junctions = []
    for y in range(h):
        for x in range(w):
            if not skel[y][x]:
                continue
            deg = degree(y, x)
            if deg == 1:
                endpoints.append((y, x))
            elif deg >= 3:
                junctions.append((y, x))

    starts = endpoints + junctions
    if not starts:
        # Isolated loops — pick any remaining pixels
        for y in range(h):
            for x in range(w):
                if skel[y][x]:
                    starts.append((y, x))
                    break
            if starts:
                break

    for sy, sx in starts:
        if visited[sy][sx] or not skel[sy][sx]:
            continue
        path: List[Point] = []
        y, x = sy, sx
        while True:
            visited[y][x] = True
            path.append((float(x), float(y)))
            nxt = neighbors(y, x)
            if not nxt:
                break
            # Prefer continuing straight-ish
            if len(nxt) > 1 and len(path) >= 2:
                px, py = path[-2]
                vx, vy = x - px, y - py

                def score(n: Tuple[int, int]) -> float:
                    return -((n[1] - x) * vx + (n[0] - y) * vy)

                nxt.sort(key=score)
            y, x = nxt[0]
            if len(path) > 4000:
                break
        if len(path) >= 4:
            strokes.append(_simplify_polyline(path, 1.4))
        if len(strokes) >= max_strokes:
            break

    # Sweep leftovers into short strokes
    for y in range(h):
        if len(strokes) >= max_strokes:
            break
        for x in range(w):
            if len(strokes) >= max_strokes:
                break
            if skel[y][x] and not visited[y][x]:
                path = []
                cy, cx = y, x
                while True:
                    visited[cy][cx] = True
                    path.append((float(cx), float(cy)))
                    nxt = neighbors(cy, cx)
                    if not nxt:
                        break
                    cy, cx = nxt[0]
                    if len(path) > 800:
                        break
                if len(path) >= 4:
                    strokes.append(_simplify_polyline(path, 1.4))
    return strokes


def _simplify_polyline(pts: Sequence[Point], tol: float) -> List[Point]:
    """Ramer–Douglas–Peucker-ish single-pass decimation."""
    if len(pts) < 3:
        return list(pts)
    out = [pts[0]]
    for i in range(1, len(pts) - 1):
        ax, ay = out[-1]
        bx, by = pts[i]
        if (bx - ax) * (bx - ax) + (by - ay) * (by - ay) >= tol * tol:
            out.append(pts[i])
    out.append(pts[-1])
    return out


def _connected_components(mask: List[List[int]], max_components: int = 12) -> List[Dict[str, Any]]:
    h = len(mask)
    w = len(mask[0]) if h else 0
    seen = [[False] * w for _ in range(h)]
    comps: List[Dict[str, Any]] = []
    for y in range(h):
        for x in range(w):
            if not mask[y][x] or seen[y][x]:
                continue
            stack = [(y, x)]
            seen[y][x] = True
            pixels: List[Tuple[int, int]] = []
            rs = gs = bs = 0
            minx = maxx = x
            miny = maxy = y
            while stack:
                cy, cx = stack.pop()
                pixels.append((cy, cx))
                minx = min(minx, cx)
                maxx = max(maxx, cx)
                miny = min(miny, cy)
                maxy = max(maxy, cy)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        yy, xx = cy + dy, cx + dx
                        if 0 <= yy < h and 0 <= xx < w and mask[yy][xx] and not seen[yy][xx]:
                            seen[yy][xx] = True
                            stack.append((yy, xx))
            if len(pixels) < 18:
                continue
            # Sample average color from original later — store coords only here
            comps.append(
                {
                    "pixels": pixels,
                    "bbox": (minx, miny, maxx, maxy),
                    "area": len(pixels),
                }
            )
            if len(comps) >= max_components:
                return comps
    comps.sort(key=lambda c: c["area"], reverse=True)
    return comps


def _hatch_sweeps_for_region(
    pixels: Sequence[Tuple[int, int]],
    bbox: Tuple[int, int, int, int],
    color: Tuple[int, int, int],
    angle_deg: float = 42.0,
) -> List[Dict[str, Any]]:
    """Back-and-forth diagonal colored-pencil hatch paths inside a region."""
    import math

    minx, miny, maxx, maxy = bbox
    bw = max(1, maxx - minx + 1)
    bh = max(1, maxy - miny + 1)
    pix_set = set(pixels)
    th = math.radians(angle_deg)
    ux, uy = math.cos(th), math.sin(th)
    nx, ny = -uy, ux
    # Project pixels onto normal axis to find sweep lanes
    projections = [cy * ny + cx * nx for cy, cx in pixels]
    if not projections:
        return []
    pmin, pmax = min(projections), max(projections)
    spacing = max(2.5, min(bw, bh) / 14.0)
    strokes: List[Dict[str, Any]] = []
    lane = 0
    p = pmin
    while p <= pmax + 1e-6:
        # Collect region pixels near this lane
        band = [
            (cx, cy)
            for cy, cx in pixels
            if abs(cy * ny + cx * nx - p) <= spacing * 0.55
        ]
        if len(band) >= 3:
            # Sort along sweep direction; alternate direction
            band.sort(key=lambda pt: pt[0] * ux + pt[1] * uy)
            if lane % 2 == 1:
                band.reverse()
            # Resample to fewer points along the band
            step = max(1, len(band) // 18)
            pts = [(float(band[i][0]), float(band[i][1])) for i in range(0, len(band), step)]
            if len(pts) >= 2:
                # Slight bow for pencil texture
                mid = pts[len(pts) // 2]
                bow = (
                    mid[0] + nx * spacing * 0.35 * (1 if lane % 2 == 0 else -1),
                    mid[1] + ny * spacing * 0.35 * (1 if lane % 2 == 0 else -1),
                )
                if len(pts) >= 3:
                    pts = pts[: len(pts) // 2] + [bow] + pts[len(pts) // 2 :]
                strokes.append(
                    {
                        "phase": "color",
                        "color": f"#{color[0]:02x}{color[1]:02x}{color[2]:02x}",
                        "width": max(4.0, spacing * 1.35),
                        "pts": pts,
                    }
                )
        lane += 1
        p += spacing
        if lane > 40:
            break
    _ = pix_set  # region membership already enforced via `pixels`
    return strokes


def trace_image_to_strokes(
    image_bytes: bytes,
    *,
    max_ink: int = 40,
    max_color: int = 36,
) -> Dict[str, Any]:
    """
    Convert a notebook sketch image into compact sequential stroke JSON.

    Stage 1: dark ink outlines → ordered center-line polylines
    Stage 2: chromatic fills → diagonal colored-pencil hatch sweeps

    Timing is left to the client; strokes are already in draw order
    (all ink, then all color) with no overlapping phases.
    """
    from PIL import Image

    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    # Downscale for tractable tracing
    max_side = 360
    w0, h0 = im.size
    scale = min(1.0, max_side / float(max(w0, h0)))
    if scale < 1.0:
        im = im.resize((max(32, int(w0 * scale)), max(32, int(h0 * scale))), Image.BILINEAR)
    w, h = im.size
    px = im.load()

    ink_mask = [[0] * w for _ in range(h)]
    color_mask = [[0] * w for _ in range(h)]
    color_rgb = [[(0, 0, 0)] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if _is_ink(r, g, b):
                ink_mask[y][x] = 1
            elif _is_color_fill(r, g, b):
                color_mask[y][x] = 1
                color_rgb[y][x] = (r, g, b)

    skel = _zhang_suen_thin(ink_mask)
    ink_polylines = _polyline_from_skeleton(skel, max_strokes=max_ink)

    strokes: List[Dict[str, Any]] = []
    for poly in ink_polylines:
        if len(poly) < 2:
            continue
        strokes.append(
            {
                "phase": "ink",
                "color": INK_HEX,
                "width": 2.35,
                "pts": [[round(p[0], 2), round(p[1], 2)] for p in poly],
            }
        )

    comps = _connected_components(color_mask, max_components=10)
    color_count = 0
    for comp in comps:
        if color_count >= max_color:
            break
        # Average color
        rs = gs = bs = 0
        for cy, cx in comp["pixels"][:: max(1, len(comp["pixels"]) // 40)]:
            r, g, b = color_rgb[cy][cx]
            rs += r
            gs += g
            bs += b
        n = max(1, len(comp["pixels"][:: max(1, len(comp["pixels"]) // 40)]))
        avg = (rs // n, gs // n, bs // n)
        hatches = _hatch_sweeps_for_region(comp["pixels"], comp["bbox"], avg)
        for hs in hatches:
            if color_count >= max_color:
                break
            hs["pts"] = [[round(p[0], 2), round(p[1], 2)] for p in hs["pts"]]
            strokes.append(hs)
            color_count += 1

    # Validate ink-before-color invariant
    strokes = _enforce_stroke_order(strokes)
    return {
        "width": w,
        "height": h,
        "style_version": STYLE_VERSION,
        "strokes": strokes,
        "stroke_count": len(strokes),
        "ink_count": sum(1 for s in strokes if s.get("phase") == "ink"),
        "color_count": sum(1 for s in strokes if s.get("phase") == "color"),
    }


def _enforce_stroke_order(strokes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ink = [s for s in strokes if s.get("phase") != "color"]
    color = [s for s in strokes if s.get("phase") == "color"]
    for s in ink:
        s["phase"] = "ink"
    return ink + color


def validate_stroke_payload(payload: Dict[str, Any]) -> List[str]:
    """Return list of invariant violations (empty = ok)."""
    errors: List[str] = []
    strokes = payload.get("strokes")
    if not isinstance(strokes, list) or not strokes:
        return ["strokes missing"]
    seen_color = False
    prev_end = None
    for i, st in enumerate(strokes):
        if not isinstance(st, dict):
            errors.append(f"stroke[{i}] not object")
            continue
        phase = st.get("phase")
        if phase not in ("ink", "color"):
            errors.append(f"stroke[{i}] bad phase")
        if phase == "color":
            seen_color = True
        elif seen_color and phase == "ink":
            errors.append("ink stroke after color (order violation)")
        pts = st.get("pts")
        if not isinstance(pts, list) or len(pts) < 2:
            errors.append(f"stroke[{i}] needs >=2 pts")
            continue
        for j, p in enumerate(pts):
            if not (isinstance(p, (list, tuple)) and len(p) >= 2):
                errors.append(f"stroke[{i}].pts[{j}] invalid")
                continue
            try:
                float(p[0])
                float(p[1])
            except (TypeError, ValueError):
                errors.append(f"stroke[{i}].pts[{j}] non-numeric")
        # Timing fields if present must be sequential & non-overlapping
        if "t0" in st and "t1" in st:
            try:
                t0, t1 = float(st["t0"]), float(st["t1"])
                if t1 <= t0:
                    errors.append(f"stroke[{i}] t1<=t0")
                if prev_end is not None and t0 < prev_end - 1e-6:
                    errors.append(f"stroke[{i}] overlaps previous timing")
                prev_end = t1
            except (TypeError, ValueError):
                errors.append(f"stroke[{i}] bad timing")
    return errors


def assign_stroke_timing(
    strokes: List[Dict[str, Any]],
    *,
    ink_speed: float = 420.0,
    color_speed: float = 520.0,
    gap: float = 0.045,
) -> List[Dict[str, Any]]:
    """Attach strictly sequential non-overlapping t0/t1 for client playback."""
    t = 0.08
    out: List[Dict[str, Any]] = []
    for st in strokes:
        pts = st.get("pts") or []
        length = 0.0
        for i in range(1, len(pts)):
            dx = float(pts[i][0]) - float(pts[i - 1][0])
            dy = float(pts[i][1]) - float(pts[i - 1][1])
            length += (dx * dx + dy * dy) ** 0.5
        speed = color_speed if st.get("phase") == "color" else ink_speed
        dur = max(0.08, length / speed)
        item = dict(st)
        item["t0"] = round(t, 4)
        item["t1"] = round(t + dur, 4)
        t = item["t1"] + gap
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# Procedural seed sketches (offline / no API key)
# ---------------------------------------------------------------------------

def _N(pts: Sequence[Sequence[float]], w: float = 100, h: float = 100) -> List[List[float]]:
    """Pass through already-normalized 0–100 points."""
    return [[float(p[0]), float(p[1])] for p in pts]


def procedural_sketch_for_subject(subject: str) -> Dict[str, Any]:
    """
    Cheap fineliner+wash stroke packs for textbook staples.
    Coordinates are normalized 0–100 (client maps into board box).
    """
    key = normalize_sketch_subject(subject)
    builder = _match_procedural(key)
    strokes = builder()
    strokes = assign_stroke_timing(_enforce_stroke_order(strokes))
    return {
        "subject": key,
        "style_version": STYLE_VERSION,
        "width": 100,
        "height": 100,
        "coord_space": "normalized_0_100",
        "strokes": strokes,
        "stroke_count": len(strokes),
        "ink_count": sum(1 for s in strokes if s.get("phase") == "ink"),
        "color_count": sum(1 for s in strokes if s.get("phase") == "color"),
        "source": "procedural",
        "provider": None,
    }


def _match_procedural(key: str):
    if any(k in key for k in ("plant", "animal cell", "cell comparison", "cells")):
        return _proc_cells
    if any(k in key for k in ("heart", "cardiac", "blood flow")):
        return _proc_heart
    if any(k in key for k in ("volcano", "subduction", "trench", "magma", "tectonic")):
        return _proc_volcano
    if any(k in key for k in ("sarajevo", "1914", "franz", "archduke", "assassination")):
        return _proc_sarajevo
    if "neuron" in key:
        return _proc_neuron
    return _proc_generic


def _ink(pts, width: float = 2.4) -> Dict[str, Any]:
    return {"phase": "ink", "color": INK_HEX, "width": width, "pts": _N(pts)}


def _color(pts, hex_color: str, width: float = 7.0) -> Dict[str, Any]:
    return {"phase": "color", "color": hex_color, "width": width, "pts": _N(pts)}


def _hatch_box(x0, y0, x1, y1, hex_color: str, n: int = 5) -> List[Dict[str, Any]]:
    strokes = []
    for i in range(n):
        t = (i + 0.5) / n
        # diagonal back-and-forth
        if i % 2 == 0:
            a = [x0 + (x1 - x0) * 0.05, y0 + (y1 - y0) * t]
            b = [x0 + (x1 - x0) * 0.95, y0 + (y1 - y0) * (t + 0.08)]
        else:
            a = [x0 + (x1 - x0) * 0.95, y0 + (y1 - y0) * t]
            b = [x0 + (x1 - x0) * 0.05, y0 + (y1 - y0) * (t + 0.08)]
        mid = [(a[0] + b[0]) / 2 + 1.2, (a[1] + b[1]) / 2 - 0.8]
        strokes.append(_color([a, mid, b], hex_color, width=max(5.5, (y1 - y0) / n * 1.1)))
    return strokes


def _proc_cells() -> List[Dict[str, Any]]:
    # Plant (left hex) + animal (right blob)
    plant = [
        [12, 30], [28, 22], [44, 30], [44, 62], [28, 70], [12, 62], [12, 30],
    ]
    animal = [
        [58, 38], [68, 28], [82, 30], [90, 42], [88, 58], [78, 68], [64, 66], [56, 54], [58, 38],
    ]
    strokes = [
        _ink(plant, 2.8),
        _ink([[14, 32], [42, 32], [42, 60], [14, 60], [14, 32]], 2.0),  # inner wall
        _ink(animal, 2.6),
        _ink([[24, 42], [24, 42.2]], 2.2),  # nucleus plant placeholder via tiny + ellipse ring
        _ink(_ellipse_pts(24, 48, 5, 7), 2.2),
        _ink(_ellipse_pts(28, 40, 3.5, 2.2), 2.0),  # chloroplast
        _ink(_ellipse_pts(34, 55, 3.2, 2.0), 2.0),
        _ink(_ellipse_pts(72, 46, 5, 6.5), 2.2),  # animal nucleus
        _ink(_ellipse_pts(80, 52, 3, 1.8), 2.0),  # mitochondria
    ]
    strokes += _hatch_box(16, 34, 40, 58, "#b5ccf0", 4)  # vacuole wash
    strokes += _hatch_box(25, 38, 31, 43, "#5d7e4f", 2)
    strokes += _hatch_box(31, 53, 37, 57, "#5d7e4f", 2)
    strokes += _hatch_box(68, 41, 76, 51, "#4c6ba0", 3)
    strokes += _hatch_box(77, 50, 83, 54, "#bd7744", 2)
    return strokes


def _proc_heart() -> List[Dict[str, Any]]:
    outline = [
        [50, 18], [68, 22], [82, 38], [80, 58], [62, 78], [50, 88],
        [38, 78], [20, 58], [18, 38], [32, 22], [50, 18],
    ]
    strokes = [
        _ink(outline, 2.7),
        _ink([[50, 22], [50, 82]], 2.2),
        _ink([[28, 40], [48, 40], [48, 55], [28, 55], [28, 40]], 2.0),
        _ink([[52, 40], [72, 40], [72, 55], [52, 55], [52, 40]], 2.0),
        _ink([[30, 58], [48, 58], [48, 74], [34, 74], [30, 58]], 2.0),
        _ink([[52, 58], [70, 58], [68, 74], [52, 74], [52, 58]], 2.0),
    ]
    strokes += _hatch_box(22, 36, 48, 74, "#7d9fe9", 5)  # right (viewer) blue
    strokes += _hatch_box(52, 36, 78, 74, "#f2ae6c", 5)  # left red-ish
    return strokes


def _proc_volcano() -> List[Dict[str, Any]]:
    strokes = [
        _ink([[8, 42], [55, 42]], 2.2),  # ocean plate top
        _ink([[8, 42], [40, 78], [55, 78], [55, 42]], 2.4),
        _ink([[55, 40], [92, 40], [92, 78], [55, 78]], 2.3),  # continental
        _ink([[62, 40], [72, 18], [82, 40]], 2.6),  # cone
        _ink([[70, 18], [68, 8], [74, 10], [72, 18]], 2.0),  # plume
        _ink([[10, 36], [18, 34], [28, 36], [38, 34], [48, 36]], 2.0),  # waves
        _ink([[48, 70], [62, 48], [70, 28]], 2.2),  # magma path
    ]
    strokes += _hatch_box(10, 44, 52, 76, "#7e7378", 4)
    strokes += _hatch_box(58, 42, 90, 76, "#bd7744", 4)
    strokes += _hatch_box(66, 20, 78, 38, "#fedc55", 3)
    strokes += _hatch_box(67, 8, 75, 16, "#7e7378", 2)
    return strokes


def _proc_sarajevo() -> List[Dict[str, Any]]:
    strokes = [
        _ink([[12, 70], [88, 70]], 2.2),  # street
        _ink([[58, 40], [58, 70], [88, 70], [88, 40], [58, 40]], 2.4),  # cafe
        _ink([[62, 40], [62, 28], [84, 28], [84, 40]], 2.2),
        # car
        _ink([[18, 62], [42, 62], [44, 54], [16, 54], [18, 62]], 2.3),
        _ink(_ellipse_pts(22, 62, 3, 3), 2.0),
        _ink(_ellipse_pts(38, 62, 3, 3), 2.0),
        # stick figures
        _ink([[24, 50], [24, 54]], 2.0),
        _ink([[24, 48], [24, 48.2]], 2.4),
        _ink([[34, 50], [34, 54]], 2.0),
        _ink([[34, 48], [34, 48.2]], 2.4),
        _ink([[64, 58], [64, 70]], 2.0),
        _ink([[64, 56], [64, 56.2]], 2.4),
        _ink([[72, 52], [72, 70]], 2.0),
        _ink([[72, 50], [72, 50.2]], 2.4),
    ]
    strokes += _hatch_box(60, 42, 86, 68, "#c0b6b4", 3)
    return strokes


def _proc_neuron() -> List[Dict[str, Any]]:
    strokes = [
        _ink(_ellipse_pts(28, 50, 12, 14), 2.5),
        _ink(_ellipse_pts(28, 50, 4, 5), 2.2),
        _ink([[16, 42], [8, 30], [4, 22]], 2.1),
        _ink([[16, 58], [8, 70], [4, 78]], 2.1),
        _ink([[40, 50], [70, 50], [88, 48]], 2.4),
        _ink([[70, 46], [70, 54], [78, 54], [78, 46], [70, 46]], 2.0),
    ]
    strokes += _hatch_box(20, 42, 36, 58, "#f2ae6c", 3)
    strokes += _hatch_box(68, 46, 78, 54, "#fedc55", 2)
    return strokes


def _proc_generic() -> List[Dict[str, Any]]:
    strokes = [
        _ink(_ellipse_pts(50, 48, 28, 22), 2.5),
        _ink([[30, 48], [70, 48]], 2.2),
        _ink([[50, 30], [50, 66]], 2.2),
    ]
    strokes += _hatch_box(35, 38, 65, 58, "#7d9fe9", 4)
    return strokes


def _ellipse_pts(cx: float, cy: float, rx: float, ry: float, n: int = 24) -> List[List[float]]:
    import math

    pts = []
    for i in range(n + 1):
        a = (i / n) * math.tau
        pts.append([cx + math.cos(a) * rx, cy + math.sin(a) * ry])
    return pts


# ---------------------------------------------------------------------------
# Public resolve API
# ---------------------------------------------------------------------------

def seed_reference_sketches() -> int:
    """Ensure the 4 locked visual-reference subjects exist in cache."""
    subjects = [
        "plant vs animal cell comparison notebook sketch",
        "human heart blood flow chambers notebook sketch",
        "subduction zone volcano cross section notebook sketch",
        "sarajevo 1914 archduke assassination history scene notebook sketch",
    ]
    n = 0
    for subj in subjects:
        if read_sketch_cache(subj):
            continue
        payload = procedural_sketch_for_subject(subj)
        write_sketch_cache(subj, payload)
        n += 1
    return n


def resolve_notebook_sketch(
    subject: str,
    *,
    force_refresh: bool = False,
    allow_generate: bool = True,
) -> Dict[str, Any]:
    """
    Cache-first notebook sketch resolution.

    Returns stroke JSON always (procedural fallback if generation unavailable).
    """
    subject = (subject or "").strip() or "educational notebook sketch"
    if not force_refresh:
        hit = read_sketch_cache(subject)
        if hit:
            # Ensure timing present
            if hit.get("strokes") and "t0" not in (hit["strokes"][0] or {}):
                hit["strokes"] = assign_stroke_timing(hit["strokes"])
            hit["cache_hit"] = True
            hit.setdefault("source", "cache")
            return hit

    generated = None
    provider = image_gen_provider() if allow_generate else None
    if provider:
        img = generate_notebook_sketch_image(subject)
        if img:
            try:
                traced = trace_image_to_strokes(img)
                traced["strokes"] = assign_stroke_timing(traced["strokes"])
                traced["subject"] = normalize_sketch_subject(subject)
                traced["subject_raw"] = subject[:200]
                traced["coord_space"] = "pixel"
                traced["source"] = "generated"
                traced["provider"] = provider
                traced["style_version"] = STYLE_VERSION
                write_sketch_cache(subject, traced)
                traced["cached"] = False
                traced["cache_hit"] = False
                traced["cache_key"] = subject_cache_key(subject)
                return traced
            except Exception:  # noqa: BLE001
                logger.exception("trace failed; falling back to procedural")

    payload = procedural_sketch_for_subject(subject)
    write_sketch_cache(subject, payload)
    payload["cache_hit"] = False
    payload["cache_key"] = subject_cache_key(subject)
    if provider is None:
        payload["illustration_status"] = "fallback_procedural_no_image_key"
    else:
        payload["illustration_status"] = "fallback_procedural_after_generate_fail"
    return payload


def enrich_step_with_notebook_sketch(step: Dict[str, Any], question: str = "") -> Dict[str, Any]:
    """
    Attach notebook sketch strokes when draw mode requests it.
    Cache hits are inline; misses still get procedural/generated strokes without crashing.
    """
    out = dict(step)
    mode = normalize_draw_mode(out.get("draw") or out.get("draw_mode"))
    out["draw"] = mode
    if mode != "draw_notebook_sketch":
        return out
    subject = (
        out.get("sketch_subject")
        or out.get("notebook_subject")
        or out.get("reference_query")
        or question
        or "notebook sketch"
    )
    subject = str(subject).strip()[:200]
    out["sketch_subject"] = subject
    try:
        sketch = resolve_notebook_sketch(subject, allow_generate=True)
        # Keep payload compact for SSE — drop raw pixel arrays if somehow present
        slim = {
            "style_version": sketch.get("style_version", STYLE_VERSION),
            "subject": sketch.get("subject"),
            "coord_space": sketch.get("coord_space", "normalized_0_100"),
            "width": sketch.get("width"),
            "height": sketch.get("height"),
            "strokes": sketch.get("strokes") or [],
            "cache_key": sketch.get("cache_key"),
            "cache_hit": bool(sketch.get("cache_hit")),
            "source": sketch.get("source"),
            "provider": sketch.get("provider"),
            "box": out.get("sketch_box") or [100, 80, 1000, 520],
        }
        out["notebook_sketch"] = slim
        out["sketch_status"] = "ready"
        out["tier"] = 2
    except Exception:  # noqa: BLE001
        logger.exception("notebook sketch enrich failed")
        out["sketch_status"] = "fallback_vector"
        out["draw"] = "draw_vector"
    return out


# Seed reference cache at import time (best-effort; never block import on disk errors).
try:
    seed_reference_sketches()
except Exception:  # noqa: BLE001
    pass
