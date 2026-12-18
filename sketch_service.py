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

# House style. The base prompt is MaKhaila's, word for word; the style lock after it decides the look.
# Several candidate locks are kept so the look can be compared on /live-tutor/style-lab and switched there
# without a deploy; the choice is stored on the persistent disk (data/style_choice.json).
PAPER_HEX = "#FCFBF7"
INK_HEX = "#1E1B18"
NEAR_BLACK_LUMA = 34
THIN_LINE_MAX_PX = 5

NOTEBOOK_SKETCH_PROMPT_TEMPLATE = (
    "Detailed educational illustration of {subject}, drawn by a skilled teacher in a notebook: confident black "
    "fine-liner ink outlines with varied line weight and cross-hatching, rich colored-pencil and watercolor fills "
    "with visible pencil texture, accurate textbook-level anatomy/structure, warm cream paper background #FCFBF7, "
    "clean white space around the subject. NO text, NO letters, NO labels, NO arrows, NO captions anywhere in the image."
    "{style}{people}{simpler}"
)

_ON_PAPER = (
    " It is drawn straight onto the notebook page: one single drawing, centered, filling about two thirds of the "
    "canvas, on plain flat cream paper with nothing behind it (no sky, no landscape, no scene, no background wash, "
    "no border, no frame, no panels, no collage). NOT photorealistic, NOT a digital painting, NOT a 3D render, no "
    "smooth gradients, no airbrushing, no glossy highlights. Absolutely no arrows, numbers, letters or words."
)

STYLE_CANDIDATES: Dict[str, Dict[str, str]] = {
    "notebook": {
        "name": "Notebook study sketch",
        "blurb": "Bold black pen, simple shapes, quick colored pencil with paper showing.",
        "lock": (
            " Style (this overrides anything above): a teacher's hand-drawn study sketch, drawn live in a notebook "
            "with a black felt-tip pen and a few colored pencils to explain the lesson. Bold, confident, slightly "
            "imperfect black felt-tip outlines around every part (thicker outer outline, thinner inner lines), "
            "simple flat shapes, and black diagonal hatching for shadow and for cut surfaces. Color is colored "
            "pencil only, NOT watercolor: visible diagonal pencil strokes, applied quickly and a little unevenly so "
            "paper texture and some white show through. Show the key structures clearly and simply, like a clear "
            "study diagram with about 6 to 10 parts, flat 2D or a simple cutaway cross-section."
        ) + _ON_PAPER,
    },
    "marker": {
        "name": "Bold marker diagram",
        "blurb": "Thick black marker, flat bright fills, very clean (like the cell demo).",
        "lock": (
            " Style (this overrides anything above): a clean hand-drawn notebook diagram made with a thick black "
            "marker and colored markers. Thick, even, hand-drawn black marker outlines on every shape, simple "
            "rounded flat shapes, few details. Each part is filled with one flat, bright marker color laid down in "
            "loose strokes that do not quite reach the outline, with small white gaps; a lighter tint inside big "
            "shapes. No watercolor, no shading except a little black hatching. Only the main parts (about 5 to 8), "
            "flat 2D like a student's study diagram."
        ) + _ON_PAPER,
    },
    "pencil": {
        "name": "Colored-pencil cutaway",
        "blurb": "Richer pencil texture and hatching, still hand-drawn (like the volcano demo).",
        "lock": (
            " Style (this overrides anything above): a hand-drawn notebook cutaway sketch in black ink and colored "
            "pencil. Black ink outlines with wobbly hand-drawn lines, lots of black cross-hatching and stipple dots "
            "for texture, and dense colored-pencil scribble filling the shapes with clearly visible strokes in warm, "
            "saturated colors. Rough, energetic and hand-made, like an excellent student's notebook, flat 2D or a "
            "simple cutaway block, with ragged pencil edges where the drawing ends. No watercolor, no smooth paint."
        ) + _ON_PAPER,
    },
    "light": {
        "name": "Quick line sketch",
        "blurb": "Mostly black line art, very light color.",
        "lock": (
            " Style (this overrides anything above): a quick hand-drawn notebook sketch, like a teacher drawing on "
            "lined notebook paper with a black marker and a few colored pencils. The black marker LINE ART is the "
            "main thing: bold, slightly wobbly outlines around every shape, plus a little black hatching for shadow. "
            "Color is secondary and sketchy: quick, uneven colored-pencil strokes that cover only part of each shape, "
            "leaving lots of white paper showing; never solid or painted fills. Only the main parts (about 5 to 8), "
            "simplified like a student's study diagram, not a detailed textbook plate."
        ) + _ON_PAPER,
    },
}
# Simple educational cartoon (her pick, Dec 2026): one artist's hand on every topic. It has its own base prompt,
# because the shared one asks for "detailed... textbook-level" art, and it sends reference pictures from the
# approved set so every new picture copies their look (style only, never their content).
STYLE_CANDIDATES["cartoon"] = {
    "name": "Simple cartoon",
    "blurb": "Kids' science-video cartoon: thick outlines, flat bright colors, very few parts.",
    "base": "Educational illustration of {subject}.{style}{people}{simpler}",
    "lock": (
        " Style (this overrides anything above): a simple, friendly educational cartoon like the illustrations in a "
        "kids' science video. Every drawing in this series is by the SAME artist. Reduce the subject to its simplest "
        "recognizable shapes, the way a cartoon would: a heart is one red heart shape with two or three tubes on top "
        "(no chambers, no valves, no inner parts), a cell is a round blob with a nucleus and three or four simple "
        "parts, a building is a few rectangles, a big structure is drawn once with one or two pieces beside it. Never "
        "more than about six separate parts in the whole picture, no small details, no repeated tiny objects, "
        "nothing realistic. Thick, even, smooth black outlines on every shape. Bright flat colors that suit the "
        "subject, one flat color per part, with no shading, no gradients, no texture, no hatching and no "
        "highlights. If people are needed, draw at most two simple rounded cartoon people with dot eyes. Plain white "
        "background, nothing else on the page, the subject centered and filling about two thirds of the square. No "
        "text, letters, numbers, arrows or labels anywhere."
    ),
    # Approved pictures from her Dec 17 style test, on the server's persistent disk (sketch cache): the animal cell
    # (holds biology topics to cartoon simplicity), the bank (how people look) and the circuit (objects).
    # Missing files are skipped and the picture is made from the words alone.
    "ref_keys": "387e3e84e6a6a57170b177ff,c38ffec5c462c8f3308f040e,2f6fa95a624803beed08df18",
}
DEFAULT_STYLE_ID = "notebook"
STYLE_LAB_SUBJECTS = ("plant vs animal cell", "subduction and volcano", "the human heart", "photosynthesis in a leaf",
                      "the water cycle", "how bees make honey")


def style_version(style_id: Optional[str] = None) -> str:
    sid = style_id if style_id in STYLE_CANDIDATES else active_style_id()
    return f"illustration_v7_{sid}"


_STYLE_STATE = {"mtime": None, "id": DEFAULT_STYLE_ID}


def _style_file() -> Path:
    return Path(os.getenv("LUCIDPIE_STYLE_FILE") or str(_DATA_DIR / "style_choice.json"))


def active_style_id() -> str:
    """The house style in use: the choice saved from the style lab (read on change), else the default."""
    path = _style_file()
    try:
        mt = path.stat().st_mtime
    except Exception:  # noqa: BLE001
        mt = None
    if mt != _STYLE_STATE["mtime"]:
        sid = DEFAULT_STYLE_ID
        if mt is not None:
            try:
                sid = str(json.loads(path.read_text(encoding="utf-8")).get("style") or DEFAULT_STYLE_ID)
            except Exception:  # noqa: BLE001
                sid = DEFAULT_STYLE_ID
        _STYLE_STATE.update(mtime=mt, id=sid if sid in STYLE_CANDIDATES else DEFAULT_STYLE_ID)
    _sync_style_globals()
    return _STYLE_STATE["id"]


def set_active_style(style_id: str) -> str:
    if style_id not in STYLE_CANDIDATES:
        raise ValueError(f"unknown style {style_id!r}")
    path = _style_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"style": style_id, "at": time.time()}), encoding="utf-8")
    return active_style_id()


def _sync_style_globals() -> None:
    global STYLE_VERSION, STYLE_LOCK
    sid = _STYLE_STATE["id"]
    STYLE_VERSION = f"illustration_v7_{sid}"
    STYLE_LOCK = STYLE_CANDIDATES[sid]["lock"]


STYLE_VERSION = f"illustration_v7_{DEFAULT_STYLE_ID}"
STYLE_LOCK = STYLE_CANDIDATES[DEFAULT_STYLE_ID]["lock"]

SIMPLER_RULES = " Keep the composition simple and uncluttered: one clear subject, bold continuous outlines."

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


def locked_notebook_prompt(subject: str, *, people: Sequence[str] = (), simpler: bool = False, reference: bool = False,
                           style_id: Optional[str] = None) -> str:
    who = ""
    if people:
        who = " Real people / places shown (keep their true likeness): " + "; ".join(str(p)[:80] for p in people[:4]) + "."
        if reference:
            who += " Use the attached reference photo for likeness and proportions; redraw it in this notebook style."
    cand = STYLE_CANDIDATES[style_id if style_id in STYLE_CANDIDATES else active_style_id()]
    refs = bool(cand.get("ref_keys")) and bool(style_reference_images(style_id))
    style_text = cand["lock"] + (
        " The attached pictures show this artist's style: match their line, color and simplicity exactly, but draw "
        "the new subject; do not copy anything they show." if refs else "")
    return cand.get("base", NOTEBOOK_SKETCH_PROMPT_TEMPLATE).format(
        subject=(subject or "educational diagram").strip()[:200],
        style=style_text,
        people=who,
        simpler=SIMPLER_RULES if simpler else "",
    )


def style_reference_images(style_id: Optional[str] = None) -> List[bytes]:
    """The approved example pictures sent with every request in a style (empty when it has none or they're missing)."""
    sid = style_id if style_id in STYLE_CANDIDATES else active_style_id()
    out: List[bytes] = []
    for key in str(STYLE_CANDIDATES.get(sid, {}).get("ref_keys") or "").split(","):
        key = key.strip()
        if not key:
            continue
        try:
            path = image_path(key)
            if path:
                out.append(path.read_bytes())
        except Exception:  # noqa: BLE001
            continue
    return out[:3]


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


def generate_notebook_sketch_image(subject: str, *, people: Sequence[str] = (), reference: Optional[bytes] = None,
                                   simpler: bool = False, style_id: Optional[str] = None) -> Optional[bytes]:
    """
    Call the first available image API. Returns PNG/JPEG bytes or None.
    Never raises to callers — tutoring must continue without images.
    With a reference photo (real people / landmarks), OpenAI's image edit endpoint redraws it in house style.
    """
    provider = image_gen_provider()
    if not provider:
        return None
    prompt = locked_notebook_prompt(subject, people=people, simpler=simpler, reference=bool(reference), style_id=style_id)
    style_refs = style_reference_images(style_id) if STYLE_CANDIDATES.get(
        style_id if style_id in STYLE_CANDIDATES else active_style_id(), {}).get("ref_keys") else []
    global LAST_ERROR
    LAST_ERROR = ""
    try:
        if provider == "openai":
            return _generate_openai_image(prompt, reference=reference, style_refs=style_refs)
        if provider == "gemini":
            return _generate_gemini_image(prompt)
        if provider == "xai":
            return _generate_xai_image(prompt)
    except Exception as exc:  # noqa: BLE001
        LAST_ERROR = _err_text(exc)
        logger.error("notebook sketch image generation failed (%s): %s", provider, LAST_ERROR)
    return None


# Most recent image API error (shown on /api/live-tutor/illustration-status; never contains a key).
LAST_ERROR = ""
# Image models OpenAI refused for this account (e.g. organization not verified), skipped for a while.
_REFUSED_MODELS: Dict[str, float] = {}
_REFUSE_TTL = 30 * 60


def _err_text(exc: BaseException) -> str:
    msg = getattr(exc, "message", None) or str(exc)
    return (type(exc).__name__ + ": " + re.sub(r"\s+", " ", str(msg))).strip()[:400]


# OpenAI GPT Image models, best first. gpt-image-1 was shut down on 2026-10-23 and DALL-E 2/3 were retired
# on 2026-05-12; current models always return base64 and do not take response_format.
DEFAULT_OPENAI_IMAGE_MODELS = ("gpt-image-2.5-sunburst", "gpt-image-2.5-flare", "gpt-image-2")
_RETIRED_IMAGE_MODELS = {"gpt-image-1", "gpt-image-1-mini", "chatgpt-image-latest", "dall-e-2", "dall-e-3"}


def openai_image_models() -> List[str]:
    """Models to try, best first: OPENAI_IMAGE_MODEL (if set and not retired), then the current GPT Image
    models. OPENAI_IMAGE_FALLBACK_MODELS (comma list) replaces the built-in fallbacks."""
    out: List[str] = []
    primary = (os.getenv("OPENAI_IMAGE_MODEL") or "").strip()
    if primary and primary not in _RETIRED_IMAGE_MODELS:
        out.append(primary)
    fb = os.getenv("OPENAI_IMAGE_FALLBACK_MODELS")
    rest = [m.strip() for m in fb.split(",")] if fb else list(DEFAULT_OPENAI_IMAGE_MODELS)
    for m in rest:
        if m and m not in out and m not in _RETIRED_IMAGE_MODELS:
            out.append(m)
    return out or list(DEFAULT_OPENAI_IMAGE_MODELS)


def _generate_openai_image(prompt: str, reference: Optional[bytes] = None,
                           style_refs: Optional[Sequence[bytes]] = None) -> Optional[bytes]:
    from openai import OpenAI

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"), timeout=float(os.getenv("OPENAI_IMAGE_TIMEOUT", "90")), max_retries=1)
    size = os.getenv("OPENAI_IMAGE_SIZE", "1024x1024")
    quality = (os.getenv("OPENAI_IMAGE_QUALITY") or "medium").strip()
    now = time.time()
    all_models = openai_image_models()
    models = [m for m in all_models if _REFUSED_MODELS.get(m, 0) < now] or all_models[-1:]
    errors: List[str] = []
    result = None
    for model in models:
        extra = {"quality": quality} if quality and quality != "auto" else {}
        images = [("style_%d.png" % i, b, "image/png") for i, b in enumerate(style_refs or [])]
        if reference:
            images.append(("reference.png", reference, "image/png"))
        if images:
            try:
                result = client.images.edit(model=model, image=images if len(images) > 1 else images[0], prompt=prompt,
                                            size=size, n=1, **extra)
            except Exception as exc:  # noqa: BLE001
                logger.warning("image edit with reference failed (%s): %s; generating without it", model, _err_text(exc))
                result = None
        if result is None:
            try:
                result = client.images.generate(model=model, prompt=prompt, size=size, n=1, **extra)
            except Exception as exc:  # noqa: BLE001
                text = _err_text(exc)
                errors.append(model + " -> " + text)
                logger.error("image model %s refused: %s", model, text)
                status = getattr(exc, "status_code", None)
                if status in (400, 401, 403, 404) and len(models) > 1:
                    # Not available to this account (retired, needs verification...): skip it for a while.
                    _REFUSED_MODELS[model] = now + _REFUSE_TTL
                result = None
                continue
        if result is not None:
            logger.info("illustration generated with %s", model)
            break
    if result is None:
        raise RuntimeError("; ".join(errors) or "no image model available")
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


_IMG_KEY = re.compile(r"^[a-f0-9]{24}$")


# Pictures are kept as WebP: about a tenth of the PNG size with no visible difference on the board (a full set of
# one picture's layers went from ~6.9 MB to ~0.7 MB), so the library fits on the server's disk.
WEBP_QUALITY = int(os.getenv("LUCIDPIE_WEBP_QUALITY") or 86)


def to_webp(data: bytes) -> Optional[bytes]:
    """The same image as WebP (transparency kept), or None if it can't be converted."""
    try:
        from io import BytesIO
        from PIL import Image

        im = Image.open(BytesIO(data))
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.getbands() or im.mode == "P" else "RGB")
        out = BytesIO()
        im.save(out, "WEBP", quality=WEBP_QUALITY, method=4, alpha_quality=90)
        return out.getvalue()
    except Exception:  # noqa: BLE001
        return None


def _stored(stem: str) -> Optional[Path]:
    """A picture file by name, WebP first (new), then PNG (saved before WebP)."""
    d = _ensure_cache_dir()
    for ext in (".webp", ".png"):
        p = d / f"{stem}{ext}"
        if p.is_file():
            return p
    return None


def _store(stem: str, data: bytes) -> Path:
    """Save a picture under its name: as WebP when possible, else as given (PNG)."""
    d = _ensure_cache_dir()
    small = to_webp(data)
    if small:
        path = d / f"{stem}.webp"
        path.write_bytes(small)
        old = d / f"{stem}.png"
        if old.is_file():
            try:
                old.unlink()
            except OSError:
                pass
        return path
    path = d / f"{stem}.png"
    path.write_bytes(data)
    return path


def image_path(key: str) -> Optional[Path]:
    """The cached illustration file for a key (served by /api/live-tutor/sketch-image/<key>.png)."""
    if not _IMG_KEY.match(str(key or "")):
        return None
    return _stored(f"img_{key}")


def ink_layer_png(data: bytes) -> Optional[bytes]:
    """The illustration's black line art alone (marker outlines + hatching) on a transparent background.
    The board draws this with the pen first ("sketch"), then brushes in the full-colour image."""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    try:
        arr = np.frombuffer(data, np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return None
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        sat = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[:, :, 1].astype(np.float32)
        # Dark, unsaturated pixels are ink. Soft ramp keeps the anti-aliased edges of the lines.
        dark = np.clip((150.0 - gray) / 80.0, 0.0, 1.0)
        neutral = np.clip((140.0 - sat) / 70.0, 0.0, 1.0)
        alpha = (dark * neutral * 255.0).astype(np.uint8)
        out = np.zeros((img.shape[0], img.shape[1], 4), np.uint8)
        out[:, :, 0], out[:, :, 1], out[:, :, 2] = 24, 27, 30  # BGR near-black ink
        out[:, :, 3] = alpha
        ok, buf = cv2.imencode(".png", out)
        return buf.tobytes() if ok else None
    except Exception:  # noqa: BLE001
        logger.warning("ink layer extraction failed", exc_info=True)
        return None


def cutout_png(data: bytes) -> Optional[bytes]:
    """The full-colour illustration with its paper background made transparent, so it sits on the ruled
    notebook page itself (no box, no seam) and can be revealed in passes without darkening the paper."""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    try:
        img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return None
        h, w = img.shape[:2]
        b = max(2, min(h, w) // 40)
        border = np.concatenate([img[:b].reshape(-1, 3), img[-b:].reshape(-1, 3), img[:, :b].reshape(-1, 3), img[:, -b:].reshape(-1, 3)])
        paper = np.median(border, axis=0).astype(np.float32)
        dist = np.abs(img.astype(np.float32) - paper).max(axis=2)
        alpha = np.clip((dist - 7.0) / 26.0, 0.0, 1.0)
        alpha = cv2.GaussianBlur(alpha, (3, 3), 0)
        out = np.dstack([img, (alpha * 255.0).astype(np.uint8)])
        ok, buf = cv2.imencode(".png", out)
        return buf.tobytes() if ok else None
    except Exception:  # noqa: BLE001
        logger.warning("cutout extraction failed", exc_info=True)
        return None


def paper_mask(data: bytes, crop: Sequence[int], cols: int = 64) -> Optional[List[str]]:
    """Where the drawing actually has pixels, as a coarse grid over the crop ('1' = drawn, '0' = paper),
    so labels can sit on open paper inside the picture's box (like the demos) without covering it."""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    try:
        cut = cutout_png(data)
        if not cut:
            return None
        rgba = cv2.imdecode(np.frombuffer(cut, np.uint8), cv2.IMREAD_UNCHANGED)
        x0, y0, x1, y1 = [int(v) for v in crop]
        a = rgba[max(0, y0):y1, max(0, x0):x1, 3]
        if a.size == 0:
            return None
        rows = max(8, int(round(cols * a.shape[0] / max(1, a.shape[1]))))
        small = cv2.resize((a > 40).astype(np.uint8) * 255, (cols, rows), interpolation=cv2.INTER_AREA)
        small = cv2.dilate((small > 20).astype(np.uint8), np.ones((3, 3), np.uint8))
        return ["".join("1" if v else "0" for v in row) for row in small]
    except Exception:  # noqa: BLE001
        return None


def cut_path(key: str) -> Optional[Path]:
    """Transparent-paper colour layer for a cached illustration; made on first request."""
    if not _IMG_KEY.match(str(key or "")):
        return None
    path = _stored(f"img_{key}_cut")
    if path:
        return path
    src = image_path(key)
    if src is None:
        return None
    data = cutout_png(src.read_bytes())
    if not data:
        return None
    try:
        return _store(f"img_{key}_cut", data)
    except Exception:  # noqa: BLE001
        return None


def ink_path(key: str) -> Optional[Path]:
    """Line-art layer for a cached illustration; made on first request from the stored image."""
    if not _IMG_KEY.match(str(key or "")):
        return None
    path = _stored(f"img_{key}_ink")
    if path:
        return path
    src = image_path(key)
    if src is None:
        return None
    data = ink_layer_png(src.read_bytes())
    if not data:
        return None
    try:
        return _store(f"img_{key}_ink", data)
    except Exception:  # noqa: BLE001
        return None


COLOR_LAYERS = 4


def color_layers_png(data: bytes, k: int = COLOR_LAYERS) -> Optional[List[bytes]]:
    """The colour picture split into k colour groups (lightest first), each on a transparent background,
    so the board can colour it in one colour at a time after drawing the black outline."""
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    try:
        cut = cutout_png(data)
        if not cut:
            return None
        rgba = cv2.imdecode(np.frombuffer(cut, np.uint8), cv2.IMREAD_UNCHANGED)
        bgr = rgba[:, :, :3]
        alpha = rgba[:, :, 3].astype(np.float32) / 255.0
        lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
        sat = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)[:, :, 1].astype(np.float32)
        ink = (gray < 90) & (sat < 90)  # the black line art: drawn by the outline pass, not a colour
        fill = (alpha > 0.35) & ~ink
        # Group by hue more than by brightness (a, b count double), so each layer is one colour family.
        feat = lab * np.array([0.5, 1.0, 1.0], np.float32)
        pts = feat[fill]
        if pts.shape[0] < k * 20:
            return None
        step = max(1, pts.shape[0] // 40000)
        sample = np.ascontiguousarray(pts[::step])
        crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
        _c, _l, centers = cv2.kmeans(sample, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)
        order = np.argsort(-centers[:, 0])  # lightest colour first, darkest last
        centers = centers[order]
        d = ((feat.reshape(-1, 1, 3) - centers.reshape(1, -1, 3)) ** 2).sum(axis=2)
        labels = d.argmin(axis=1).reshape(alpha.shape)
        out: List[bytes] = []
        for i in range(k):
            m = ((labels == i) & fill).astype(np.float32)
            m = cv2.GaussianBlur(m, (5, 5), 0)  # soft edges so neighbouring colours meet without gaps
            layer = np.dstack([bgr, (np.clip(m * alpha, 0, 1) * 255.0).astype(np.uint8)])
            ok, buf = cv2.imencode(".png", layer)
            if not ok:
                return None
            out.append(buf.tobytes())
        return out
    except Exception:  # noqa: BLE001
        logger.warning("colour layers failed", exc_info=True)
        return None


def color_path(key: str, i: int) -> Optional[Path]:
    """One colour layer (0 = lightest) of a cached illustration; all layers are made on first request."""
    if not _IMG_KEY.match(str(key or "")) or not (0 <= int(i) < COLOR_LAYERS):
        return None
    path = _stored(f"img_{key}_c{int(i)}")
    if path:
        return path
    src = image_path(key)
    if src is None:
        return None
    layers = color_layers_png(src.read_bytes())
    if not layers:
        return None
    try:
        for j, data in enumerate(layers):
            _store(f"img_{key}_c{j}", data)
    except Exception:  # noqa: BLE001
        return None
    return _stored(f"img_{key}_c{int(i)}")


def save_image(key: str, data: bytes) -> Optional[str]:
    """Store a generated illustration on the cache disk (persistent on Render: repeats are free)."""
    if not _IMG_KEY.match(str(key or "")):
        return None
    try:
        return str(_store(f"img_{key}", data))
    except Exception:  # noqa: BLE001
        logger.warning("could not save illustration %s", key, exc_info=True)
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
    """Ink first, then coloured pencil, then the fine re-ink ("edge") of hand-drawn sketches."""
    ink = [s for s in strokes if s.get("phase") not in ("color", "edge", "wash")]
    wash = [s for s in strokes if s.get("phase") == "wash"]
    color = [s for s in strokes if s.get("phase") == "color"]
    edge = [s for s in strokes if s.get("phase") == "edge"]
    for s in ink:
        s["phase"] = "ink"
    return ink + wash + color + edge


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
        if phase not in ("ink", "color", "edge", "wash"):
            errors.append(f"stroke[{i}] bad phase")
        if phase in ("color", "edge", "wash"):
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


def _library():
    try:
        from lucidpie import sketch_library as SL  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_library as SL  # type: ignore
    return SL


def _pipeline():
    try:
        from lucidpie import sketch_pipeline as SP  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_pipeline as SP  # type: ignore
    return SP


def procedural_sketch_for_subject(subject: str) -> Optional[Dict[str, Any]]:
    """Retired: illustrations are real generated images now (sketch_pipeline). Never code-drawn."""
    return None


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
    """Retired: illustrations are real generated images (cached on first use). Nothing is seeded."""
    return 0


def resolve_notebook_sketch(
    subject: str,
    *,
    force_refresh: bool = False,
    allow_generate: bool = True,
    question: str = "",
    client: Any = None,
) -> Dict[str, Any]:
    """
    Real illustration for a subject (cache -> image API, see sketch_pipeline). The payload is a "photo":
    image_url + reveal path + labelled parts. When nothing can be generated: an empty payload, and the caller
    draws a vector diagram (never a placeholder drawing).
    """
    subject = (subject or "").strip()
    report: Dict[str, Any] = {}
    payload = None
    if subject and allow_generate:
        if client is None and os.getenv("OPENAI_API_KEY"):
            try:
                from openai import OpenAI

                client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            except Exception:  # noqa: BLE001
                client = None
        payload = _pipeline().resolve(subject, question or subject, client=client,
                                      model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), report=report)
    if payload:
        out = dict(payload)
        out["cache_hit"] = report.get("route") == "cache"
        out["route"] = report.get("route")
        return out
    return {"subject": normalize_sketch_subject(subject), "style_version": STYLE_VERSION, "strokes": [], "source": "none",
            "provider": None, "cache_hit": False, "illustration_status": "no_image_use_vector", "route": report.get("route") or "vector_fallback"}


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
        sketch = resolve_notebook_sketch(subject, allow_generate=True, question=question)
        if not sketch.get("strokes") or sketch.get("kind") == "photo":  # photos ride on the board figure
            out["sketch_status"] = "fallback_vector"
            out["draw"] = "draw_vector"
            return out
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


def compact_images(limit: int = 0) -> Dict[str, Any]:
    """Re-save pictures stored as PNG (before WebP) as WebP, removing each PNG only after its WebP is written
    and opens. Returns what was done. limit > 0 stops after that many files."""
    d = _ensure_cache_dir()
    done, before, after, failed = 0, 0, 0, 0
    for png in sorted(d.glob("img_*.png")):
        if limit and done >= limit:
            break
        try:
            raw = png.read_bytes()
            small = to_webp(raw)
            if not small or len(small) >= len(raw):
                continue
            webp = png.with_suffix(".webp")
            webp.write_bytes(small)
            from io import BytesIO
            from PIL import Image

            Image.open(BytesIO(webp.read_bytes())).load()  # the new file opens before the old one goes
            png.unlink()
            done += 1
            before += len(raw)
            after += len(small)
        except Exception:  # noqa: BLE001
            failed += 1
    left = len(list(d.glob("img_*.png")))
    return {"converted": done, "failed": failed, "png_left": left,
            "mb_before": round(before / 1e6, 1), "mb_after": round(after / 1e6, 1)}
