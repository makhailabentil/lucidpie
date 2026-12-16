"""
LucidPie Live Tutor — real AI illustrations on the notebook board, for ANY topic.

Every illustration is a REAL generated image (OpenAI gpt-image-1 / Gemini image / xAI grok image, whichever
key is set), kept at full quality: its actual pixels end up on the board. Nothing is drawn with code except
the handwritten labels, leader arrows and titles on top.

    cache (style version + normalized subject, persistent disk: instant, free)
      -> generate at 1024x1024 in the locked notebook style (retry once)
      -> QA (a real subject on the page, line work present)
      -> reveal path: the image's ink lines (traced ONLY to steer the reveal mask, never shown) + region
         boxes for the colour swipes
      -> parts: a vision call returns label text + target coordinates for each labelable part
      -> cache
    nothing passed -> None: the caller draws a clean vector diagram instead (never a blank board).

On the board (handwriting-engine.js, "photo" item): Graham's pen runs along the ink lines revealing the real
image under a canvas mask, then diagonal brush swipes reveal the colour; the final frame is the full image.
Labels come from label_layout (near their parts, leader lines, no overlaps, never on the drawing).
"""

from __future__ import annotations

import hashlib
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
ARROW_COLORS = ["blue", "red", "green", "orange", "teal", "purple"]
LABEL_SIZE = 4.3
CHAR_W = 5.0  # handwriting advance per character (x label size): measured 4.1 avg, up to 5.9 for wide words
LINE_H = (8.1 + 3.6) * LABEL_SIZE + 8  # vertical room one label needs
BOARD_AVAIL_W = 1040.0  # the board is 1200 units wide on every device; minus margins
BOARD_AVAIL_H = 470.0   # a page body below a heading (title + figure on one page)
PHOTO_W = 640.0         # board units for a square illustration before fitting
MAX_REVEAL_LINES = 70   # the pen follows the longest ink lines (the silhouette first)
MAX_PARTS = 10
RECENT: List[Dict[str, Any]] = []  # last image attempts, for /api/live-tutor/illustration-status


def _note(entry: Dict[str, Any]) -> None:
    RECENT.insert(0, dict(entry, at=time.strftime("%Y-%m-%d %H:%M:%S")))
    del RECENT[20:]


def _ss():
    try:
        from lucidpie import sketch_service as ss  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_service as ss  # type: ignore
    return ss


def _short(s: Any, n: int = 24) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip().strip("*_~=")
    if len(t) > n:
        t = t[: n - 1].rsplit(" ", 1)[0].rstrip(",;:-") or t[:n]
    return t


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
    ss = _ss()
    hit = ss.read_sketch_cache("illustration:" + key)
    return hit if hit and hit.get("strokes") else None


def _cache_put(key: str, payload: Dict[str, Any]) -> None:
    ss = _ss()
    try:
        ss.write_sketch_cache("illustration:" + key, payload)
    except Exception:  # noqa: BLE001
        logger.debug("drawing cache write failed", exc_info=True)



# ---------------------------------------------------------------------------
# Image -> board payload
def _tracer():
    try:
        from lucidpie import sketch_trace as ST  # type: ignore
    except Exception:  # noqa: BLE001
        try:
            import sketch_trace as ST  # type: ignore
        except Exception:  # noqa: BLE001
            return None
    return ST if ST.available() else None


def image_key(subject: str, style_id: Optional[str] = None) -> str:
    """Stable file key: style version + normalized subject (topic-normalized for common topics)."""
    ss = _ss()
    topic = SL.match_topic(subject)
    norm = ("topic " + topic) if topic else canonical_subject(subject)
    return hashlib.sha256(f"{ss.style_version(style_id)}|{norm}".encode()).hexdigest()[:24]


def reveal_plan(img: bytes) -> Optional[Dict[str, Any]]:
    """Where the pen should go to reveal this image (its own ink lines, longest first) + the drawing's
    content box (so the illustration fills its panel). The traced lines are only a mask path."""
    ST = _tracer()
    if ST is None:
        return None
    tr = ST.trace(img)
    ok, reasons = ST.qa(tr)
    ink = [s for s in tr.get("strokes") or [] if s.get("phase") == "ink"]
    ink.sort(key=lambda s: -sum(math.dist(s["pts"][i], s["pts"][i + 1]) for i in range(len(s["pts"]) - 1)))
    ink = ink[:MAX_REVEAL_LINES]
    washes = [s["pts"] for s in tr.get("strokes") or [] if s.get("phase") == "wash"][:24]
    return {"ok": ok, "reasons": reasons, "crop": tr.get("crop"), "aspect": tr.get("aspect") or 1.0,
            "ink": [s["pts"] for s in ink], "wash": washes, "metrics": tr.get("metrics")}


def _size(img: bytes) -> Tuple[int, int]:
    from io import BytesIO

    from PIL import Image

    im = Image.open(BytesIO(img))
    return im.size


PARTS_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["subject_correct", "has_text", "parts"], "properties": {
    "subject_correct": {"type": "boolean"}, "has_text": {"type": "boolean"},
    "parts": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["label", "x", "y"],
                                         "properties": {"label": {"type": "string"}, "x": {"type": "number"}, "y": {"type": "number"}}}}}}


def look(client: Any, model: str, img: bytes, subject: str, wanted: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    """Vision check + part finder in one call: is this the subject, is there text in it, and where is each
    labelable part (label text + target coordinates, % of the image)."""
    if client is None:
        return None
    import base64

    ask = ("Label these parts: " + "; ".join(wanted)) if wanted else "List the 6-10 parts a textbook would label."
    try:
        resp = client.chat.completions.create(
            model=model, temperature=0, max_tokens=700,
            messages=[{"role": "system", "content": "You check a tutor's illustration and point at its parts. Coordinates are percent "
                       "of the image width / height from the top-left, on the part itself (not empty paper). Labels: textbook names, "
                       "at most 24 characters, correctly spelled. subject_correct: the image really shows the subject. has_text: "
                       "any letters / numbers / labels are drawn in the image."},
                      {"role": "user", "content": [{"type": "text", "text": f"Subject: {subject}. {ask}"},
                                                   {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(img).decode()}}]}],
            response_format={"type": "json_schema", "json_schema": {"name": "illustration_parts", "strict": True, "schema": PARTS_SCHEMA}})
        return json.loads(resp.choices[0].message.content or "{}")
    except Exception:  # noqa: BLE001
        logger.warning("illustration vision check failed", exc_info=True)
        return None


def build_payload(subject: str, img: bytes, plan: Dict[str, Any], seen: Optional[Dict[str, Any]], key: str) -> Dict[str, Any]:
    iw, ih = _size(img)
    crop = plan.get("crop") or [0, 0, iw, ih]
    tsc = min(1.0, 1024.0 / float(max(iw, ih)))  # the tracer works on a <=1024 px copy
    crop = [int(round(c / tsc)) for c in crop]
    cw, chh = max(1, crop[2] - crop[0]), max(1, crop[3] - crop[1])
    aspect = cw / chh
    W = PHOTO_W * (min(1.6, aspect) if aspect >= 1 else 1.0)
    H = W / aspect
    parts: Dict[str, Dict[str, Any]] = {}
    for p in (seen or {}).get("parts") or []:
        lab = _short(p.get("label"), 24)
        if not lab:
            continue
        # image % -> crop-relative board units
        x = (float(p.get("x") or 0) / 100.0 * iw - crop[0]) / cw * W
        y = (float(p.get("y") or 0) / 100.0 * ih - crop[1]) / chh * H
        if 0 <= x <= W and 0 <= y <= H:
            pid = re.sub(r"[^a-z0-9]+", "_", lab.lower()).strip("_")[:32]
            parts.setdefault(pid, {"anchor": [round(x, 1), round(y, 1)], "label": lab})
    return {
        "kind": "photo", "subject": subject, "image_key": key, "image_url": f"/api/live-tutor/sketch-image/{key}.png",
        "image_size": [iw, ih], "crop": crop, "w": round(W, 1), "h": round(H, 1),
        "reveal": {"ink": plan.get("ink") or [], "wash": plan.get("wash") or []},
        "parts": parts, "part_order": list(parts)[:MAX_PARTS], "flows": {}, "fixed": [],
        "mask": _ss().paper_mask(img, crop) if hasattr(_ss(), "paper_mask") else None,
        "source": "generated", "provider": _ss().image_gen_provider(), "style_version": _ss().STYLE_VERSION,
        "coord_space": "normalized_0_100", "width": 100, "height": 100,
        "strokes": [{"phase": "ink", "pts": pts, "width": 2.4} for pts in plan.get("ink") or []]
                   + [{"phase": "wash", "pts": pts} for pts in plan.get("wash") or []],  # occupancy for the label layout
    }


def image_drawing(subject: str, *, client: Any = None, model: str = "gpt-4o-mini", report: Optional[Dict[str, Any]] = None,
                  entities: Sequence[str] = (), style_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Generate (retry once) -> QA -> reveal plan -> parts -> payload. None when nothing passes."""
    ss = _ss()
    report = report if report is not None else {}
    provider = ss.image_gen_provider()
    if not provider:
        report["image"] = "no image provider configured"
        _note({"subject": subject[:80], "generated": False, "error": "no image API key set"})
        logger.warning("live tutor illustration skipped: no image API key set (OPENAI_API_KEY / GEMINI_API_KEY / XAI_API_KEY)")
        return None
    key = image_key(subject, style_id)
    ref = _reference_photo(entities) if entities else None
    for attempt in range(2):
        t0 = time.time()
        img = ss.generate_notebook_sketch_image(subject, people=list(entities), reference=ref, simpler=attempt == 1,
                                               **({"style_id": style_id} if style_id else {}))
        dt = round(time.time() - t0, 2)
        logger.info(
            "live tutor image API call: provider=%s subject=%r attempt=%d ok=%s seconds=%s cache_hit=False",
            provider,
            subject[:80],
            attempt + 1,
            bool(img),
            dt,
        )
        entry = {"subject": subject[:80], "attempt": attempt + 1, "generated": bool(img), "seconds": dt, "provider": provider}
        if not img and getattr(ss, "LAST_ERROR", ""):
            entry["error"] = ss.LAST_ERROR
        _note(entry)
        rec: Dict[str, Any] = {"attempt": attempt + 1, "seconds": dt, "generated": bool(img)}
        report.setdefault("image_attempts", []).append(rec)
        if not img:
            continue
        plan = reveal_plan(img)
        if plan is None:  # no opencv: still show the real image, revealed by swipes only
            plan = {"ok": True, "reasons": [], "crop": None, "ink": [], "wash": []}
        seen = look(client, model, img, subject)
        # The board shows the image's real pixels; the trace only guides the pen's reveal path. A messy
        # trace (two subjects side by side, open outlines) is not a reason to drop a good picture.
        if not plan.get("ok"):
            rec["trace"] = list(plan.get("reasons") or [])
        bad: List[str] = []
        if seen is not None and not seen.get("subject_correct", True):
            bad.append("image does not show the subject")
        if seen is not None and seen.get("has_text"):
            bad.append("image contains text")
        rec["qa"] = bad or "ok"
        if bad and attempt == 0:
            continue
        if bad and any("subject" in b or "text" in b for b in bad):
            continue  # a wrong subject or baked-in text is never shown
        if not ss.save_image(key, img) or ss.image_path(key) is None:
            # The board loads the picture from the cache disk: if it cannot be stored, it cannot be shown.
            logger.error("live tutor illustration not stored (cache dir %s not writable?) -> vector fallback", ss._CACHE_DIR)
            report["image"] = "could not store image"
            return None
        payload = build_payload(subject, img, plan, seen, key)
        report["image"] = "ok"
        return payload
    report["image"] = "failed"
    return None


def _reference_photo(entities: Sequence[str]) -> Optional[bytes]:
    """Free Wikimedia Commons / Wikipedia photo of the first real person / landmark (likeness reference)."""
    if not entities:
        return None
    try:
        try:
            from lucidpie import illustration_service as IS  # type: ignore
        except Exception:  # noqa: BLE001
            import illustration_service as IS  # type: ignore
        ref = IS.lookup_wikimedia_reference(str(entities[0]))
        url = (ref or {}).get("thumburl") or (ref or {}).get("url")
        raw = _ss()._http_get_bytes(url, timeout=6.0) if url else None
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
        return None


# Pictures are memory-hungry (image decode, outline/colour layers, label rasterising). The server has 512 MB,
# so pictures are made one at a time across all lessons, memory is released after each, and the process size
# is logged so a creep is visible. A lesson that can't get a turn within 45 s goes without its picture.
import gc as _gc
import sys as _sys
import threading as _threading

_PICTURE_TURN = _threading.BoundedSemaphore(1)


def _rss_mb() -> float:
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except Exception:  # noqa: BLE001
        pass
    return -1.0


def resolve(subject: str, question: str = "", **kw: Any) -> Optional[Dict[str, Any]]:
    """The illustration for a subject (one picture at a time server-wide; see _PICTURE_TURN)."""
    report = kw.get("report")
    if not _PICTURE_TURN.acquire(timeout=45):
        if isinstance(report, dict):
            report["route"] = "busy"
        print(f"[mem] picture skipped (another picture still being made) rss={_rss_mb()}MB", file=_sys.stderr)
        return None
    try:
        return _resolve_one(subject, question, **kw)
    finally:
        _PICTURE_TURN.release()
        _gc.collect()
        print(f"[mem] after picture rss={_rss_mb()}MB", file=_sys.stderr)


def _resolve_one(subject: str, question: str = "", *, client: Any = None, model: str = "gpt-4o-mini",
                 report: Optional[Dict[str, Any]] = None, entities: Sequence[str] = (), style_id: Optional[str] = None,
                 **_: Any) -> Optional[Dict[str, Any]]:
    """The illustration for a subject: cache -> generate. None -> the caller draws a vector diagram."""
    report = report if report is not None else {}
    t0 = time.time()
    subj = subject or question
    key = image_key(subj, style_id)
    hit = _cache_get(key)
    if hit and _ss().image_path(key):
        dt = round(time.time() - t0, 2)
        report["route"] = "cache"
        report["seconds"] = dt
        logger.info(
            "live tutor image API call: provider=%s subject=%r attempt=0 ok=True seconds=%s cache_hit=True",
            hit.get("provider") or _ss().image_gen_provider() or "cache",
            (subj or "")[:80],
            dt,
        )
        return hit
    payload = image_drawing(subj, client=client, model=model, report=report, entities=entities, style_id=style_id)
    report["seconds"] = round(time.time() - t0, 2)
    if payload:
        _cache_put(key, payload)
        report["route"] = "image"
        return payload
    report["route"] = "vector_fallback"
    return None


# ---------------------------------------------------------------------------
# Board figure: the notebook sketch once, then labels / flows / circles step by step (vector overlays)
def _short_label(text: Any) -> str:
    """Board label for a picture part: at most two words (the demos use 'nucleus', 'cell wall', 'magma')."""
    words = [w for w in re.split(r"\s+", str(text or "").strip()) if w]
    if not words:
        return ""
    # Only articles go: "small intestine" and "large intestine" must stay different labels.
    drop = {"the", "a", "an", "of"}
    core = [w for w in words if w.lower() not in drop] or words
    two = " ".join(core[-2:])
    return two if len(two) <= 18 else core[-1]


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
        photo = payload.get("kind") == "photo"
        if photo:
            # A real illustration is the hero of the page (like the demos): its size is fixed first --
            # about two thirds of the board -- and the labels fit into the paper around it.
            k = min(1.0, (BOARD_AVAIL_H * 0.96) / max(1.0, H), (BOARD_AVAIL_W * 0.68) / max(1.0, W))
        for _ in range(1 if photo else 4):
            Wk, Hk = W * k, H * k
            grid = LL.occupancy(payload, Wk, Hk)
            if photo:
                # Labels sit on the paper -- around the picture or in its open areas -- never on its pixels.
                mask = payload.get("mask")
                if mask:
                    mr, mc = len(mask), max(1, len(mask[0]))
                    for yy, row in enumerate(mask):
                        for xx, v in enumerate(row):
                            if v == "1":
                                LL.mark(grid, (xx * Wk / mc, yy * Hk / mr, (xx + 1) * Wk / mc, (yy + 1) * Hk / mr))
                else:
                    LL.mark(grid, (0.0, 0.0, Wk, Hk))
            for f in payload.get("fixed") or []:  # text that is part of the drawing (atom symbols)
                fb = _lbox(dict(_label_item(f["text"], f["x"] * k, f["y"] * k, f.get("align") or "center"), size=max(LABEL_SIZE, f.get("size", LABEL_SIZE) * k)))
                LL.mark(grid, (max(0.0, fb[0]), max(0.0, fb[1]), min(Wk, fb[2]), min(Hk, fb[3])))
            items = [{"id": pid, "text": (_short_label(renames.get(pid) or p.get("label") or pid) if photo
                                          else _short(renames.get(pid) or p.get("label") or pid, 26)),
                      "anchor": [p["anchor"][0] * k, p["anchor"][1] * k]}
                     for pid, p in pdata.items()]
            items += [{"id": "flow:" + fid, "text": f["label"], "anchor": [(f["a"][0] + f["b"][0]) / 2 * k, (f["a"][1] + f["b"][1]) / 2 * k]}
                      for fid, f in fdata.items() if f.get("label")]
            # Demo look first: labels in the free paper right around the drawing; whatever does not fit
            # near its part goes to aligned columns beside it.
            widest = max([LL.text_w(i["text"]) for i in items] + [0.0])
            mx = min(widest + 40, max(120.0, (BOARD_AVAIL_W - Wk) / 2))
            my = 70.0
            if photo:
                mx = max(60.0, (BOARD_AVAIL_W - Wk) / 2)
                my = max(30.0, min(70.0, (BOARD_AVAIL_H - Hk) / 2 + 30.0))
            pos, unplaced, frame = LL.layout_near(items, Wk, Hk, grid, margin_x=mx, margin_y=my)
            if unplaced and photo:
                # Never shrink the picture for a label: what does not fit beside it is left to the narration.
                unplaced = []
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
    if payload.get("kind") == "photo":
        late = []  # a picture's labels were placed once around it; extras would push the picture smaller
    if late:
        reg["pos"] = LL.add_labels(reg["pos"], [{"id": pid, "text": pdata[pid].get("label") or pid, "anchor": pdata[pid]["anchor"]} for pid in late],
                                   reg["frame"], reg["ext"], reg["top"], reg["bot"], {})
    new_items: List[Dict[str, Any]] = []
    for pid in want:
        if pid in reg["labels"] or pid not in pdata or pid not in reg["pos"]:
            continue
        L = reg["pos"][pid]
        raw = renames.get(pid) or pdata[pid].get("label") or pid
        text = _short_label(raw) if payload.get("kind") == "photo" else _short(raw, 26)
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

    box = [round(-fx0, 1), round(-fy0, 1), round(W, 1), round(H, 1)]
    if payload.get("kind") == "photo":
        # The real generated image, revealed on the board by the pen (ink lines) then brush swipes (colour).
        url = payload["image_url"]
        sketch_item = {"t": "photo", "box": box, "src": url, "crop": payload.get("crop"),
                       "ink": url[:-4] + "-ink.png" if url.endswith(".png") else None,
                       "cut": url[:-4] + "-cut.png" if url.endswith(".png") else None,
                       "colors": [url[:-4] + "-c%d.png" % i for i in range(4)] if url.endswith(".png") else None,
                       "size": payload.get("image_size"), "reveal": payload.get("reveal") or {}}
    else:
        sketch_item = {"t": "sketch", "box": box, "ref": "notebook_sketch", "key": key}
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
