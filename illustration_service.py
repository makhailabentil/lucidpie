"""
2-tier illustration helpers for LucidPie / LucidNotes.

Tier 1 — direct vector sketches (client handwriting engine).
Tier 2 — optional Wikimedia Commons / Wikipedia reference lookup + graceful
          fallback when tracing / generation is unavailable.

Designed for fast, cached, $0 reference lookups. Never blocks tutoring:
callers always keep a Tier-1 diagram as the usable board content.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

logger = logging.getLogger(__name__)

CACHE_DIR = os.path.join(tempfile.gettempdir(), "lucidpie_illustration_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

USER_AGENT = "LucidPieTutor/1.0 (educational; https://lucidpie.onrender.com)"
WIKI_API = "https://commons.wikimedia.org/w/api.php"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
CACHE_TTL_S = 60 * 60 * 24 * 14  # 14 days


def _cache_path(key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return os.path.join(CACHE_DIR, f"{digest}.json")


def _read_cache(key: str) -> Optional[Dict[str, Any]]:
    path = _cache_path(key)
    try:
        if not os.path.isfile(path):
            return None
        if time.time() - os.path.getmtime(path) > CACHE_TTL_S:
            return None
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _write_cache(key: str, payload: Dict[str, Any]) -> None:
    path = _cache_path(key)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
    except Exception:  # noqa: BLE001
        logger.debug("illustration cache write failed", exc_info=True)


def _http_get_json(url: str, timeout: float = 4.0) -> Optional[Dict[str, Any]]:
    """Tiny JSON GET with optional httpx, falling back to urllib."""
    try:
        import httpx

        with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url)
            if resp.status_code != 200:
                return None
            data = resp.json()
            return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        try:
            from urllib.request import Request, urlopen

            req = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(req, timeout=timeout) as resp:  # noqa: S310
                raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            logger.debug("illustration HTTP GET failed for %s", url, exc_info=True)
            return None


def normalize_reference_query(query: str) -> str:
    q = re.sub(r"\s+", " ", (query or "").strip())
    return q[:160]


def needs_tier2(question: str, step: Optional[Dict[str, Any]] = None) -> bool:
    """Heuristic: does this lesson benefit from a real-people / landmark reference?"""
    if step:
        if int(step.get("tier") or 1) == 2:
            return True
        if step.get("reference_query"):
            return True
    q = (question or "").lower()
    cues = (
        "portrait of",
        "who was",
        "historical",
        "history of",
        "civil rights",
        "president",
        "scientist",
        "composer",
        "band ",
        "one direction",
        "statue of",
        "eiffel",
        "big ben",
        "landmark",
        "map of",
        "battle of",
        "world war",
        "renaissance",
        "photograph of",
    )
    return any(c in q for c in cues)


def lookup_wikimedia_reference(query: str) -> Optional[Dict[str, Any]]:
    """
    Fast free Wikimedia Commons / Wikipedia image lookup.
    Returns {query, title, thumburl, url, source, cached} or None.
    """
    q = normalize_reference_query(query)
    if not q:
        return None
    cache_key = f"wm:{q.lower()}"
    hit = _read_cache(cache_key)
    if hit:
        hit["cached"] = True
        return hit

    # 1) Commons search for File: pages with image info
    commons_url = (
        f"{WIKI_API}?action=query&format=json&origin=*"
        f"&generator=search&gsrsearch={quote(q)}&gsrlimit=5&gsrnamespace=6"
        f"&prop=imageinfo&iiprop=url|mime|size&iiurlwidth=800"
    )
    data = _http_get_json(commons_url)
    result = _pick_image_from_query(data, q, source="commons")
    if not result:
        # 2) Wikipedia pageimages fallback
        wiki_url = (
            f"{WIKIPEDIA_API}?action=query&format=json&origin=*"
            f"&generator=search&gsrsearch={quote(q)}&gsrlimit=5"
            f"&prop=pageimages|info&piprop=thumbnail|original&pithumbsize=800&inprop=url"
        )
        data = _http_get_json(wiki_url)
        result = _pick_image_from_query(data, q, source="wikipedia")

    if result:
        _write_cache(cache_key, result)
        result = dict(result)
        result["cached"] = False
    return result


def _pick_image_from_query(data: Optional[Dict[str, Any]], query: str, source: str) -> Optional[Dict[str, Any]]:
    if not data:
        return None
    pages = (data.get("query") or {}).get("pages") or {}
    if not isinstance(pages, dict):
        return None
    candidates: List[Tuple[int, Dict[str, Any]]] = []
    for page in pages.values():
        if not isinstance(page, dict):
            continue
        title = page.get("title") or ""
        thumb = None
        full = None
        mime = ""
        info = page.get("imageinfo")
        if isinstance(info, list) and info:
            ii = info[0] or {}
            thumb = ii.get("thumburl") or ii.get("url")
            full = ii.get("url")
            mime = (ii.get("mime") or "").lower()
        else:
            th = page.get("thumbnail") or {}
            thumb = th.get("source")
            orig = page.get("original") or {}
            full = orig.get("source") or thumb
            mime = "image/"
        if not thumb:
            continue
        if mime and not mime.startswith("image/"):
            continue
        # Prefer photographic / portrait-ish pages; skip obvious SVGs/icons when possible
        score = 0
        low = title.lower()
        if any(k in low for k in ("portrait", "photo", "group", query.lower().split(" ")[0])):
            score += 2
        if low.endswith(".svg"):
            score -= 3
        candidates.append((score, {
            "query": query,
            "title": title,
            "thumburl": thumb,
            "url": full or thumb,
            "source": source,
            "pageid": page.get("pageid"),
        }))
    if not candidates:
        return None
    candidates.sort(key=lambda x: x[0], reverse=True)
    return candidates[0][1]


def enrich_step_with_tier2(step: Dict[str, Any], question: str = "") -> Dict[str, Any]:
    """
    Attach a Tier-2 reference lookup when requested. Never removes the Tier-1 diagram.
    On failure, leaves step unchanged aside from a soft status flag.
    """
    out = dict(step)
    query = normalize_reference_query(
        out.get("reference_query")
        or (question if needs_tier2(question, out) else "")
    )
    if int(out.get("tier") or 1) != 2 and not out.get("reference_query"):
        if not needs_tier2(question, out):
            out.setdefault("tier", 1)
            return out
        out["tier"] = 2
    if not query:
        out["tier"] = 1
        out["illustration_status"] = "fallback_tier1_no_query"
        return out
    out["reference_query"] = query
    try:
        ref = lookup_wikimedia_reference(query)
    except Exception:  # noqa: BLE001
        logger.exception("Tier-2 lookup failed")
        ref = None
    if ref:
        out["reference"] = {
            "title": ref.get("title"),
            "thumburl": ref.get("thumburl"),
            "url": ref.get("url"),
            "source": ref.get("source"),
            "cached": bool(ref.get("cached")),
        }
        out["illustration_status"] = "reference_ready"
        # Tracing happens client-side / offline; keep Tier-1 diagram as instant board content.
        out["tier"] = 2
    else:
        out["illustration_status"] = "fallback_tier1"
        # Keep teaching — graceful fallback to the crisp vector diagram already on the step.
        out["tier"] = 1
    return out


def preflight_quality_ok(reference: Optional[Dict[str, Any]]) -> bool:
    """Strict-but-fast gate: reject empty / non-http references."""
    if not reference:
        return False
    url = (reference.get("thumburl") or reference.get("url") or "").strip()
    return url.startswith("http://") or url.startswith("https://")
