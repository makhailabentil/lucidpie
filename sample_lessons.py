"""Sample lessons for visitors who are not signed in.

Each sample is a real lesson the real AI tutor taught once (captured by the owner from the live tutor and saved
on the server's disk). Visitors replay it on the board with the tutor's real voice, without an account. The voice
for a sample is recorded the first time a visitor needs it and kept, so replays cost nothing after that.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from lucidpie.database import DB_DIR  # type: ignore
except Exception:  # noqa: BLE001
    DB_DIR = Path(__file__).parent / "data"

SAMPLES: List[Dict[str, str]] = [
    {"id": "solve-equation", "label": "Solve 3x + 7 = 22", "kind": "Math",
     "question": "Solve 3x + 7 = 22 step by step"},
    {"id": "photosynthesis", "label": "How does photosynthesis work?", "kind": "Science",
     "question": "How does photosynthesis work?"},
    {"id": "push-cart", "label": "Push a cart: F = ma", "kind": "Physics",
     "question": "A 5 kg cart is pushed with a 20 N force. How fast does it speed up?"},
    {"id": "sky-blue", "label": "Why is the sky blue?", "kind": "Everyday",
     "question": "Why is the sky blue?"},
]
BY_ID = {s["id"]: s for s in SAMPLES}

# The greeting lines the board speaks (live-tutor-product.js greetWords). Recorded once, served from disk to
# everyone, so the first thing a visitor hears is always Graham's or Ginger's real voice, instantly.
FIXED_LINES = [
    "Hey, it's Graham. What are we working on today?",
    "Hi! I'm Graham. What do you want to learn?",
    "Hi! I'm Ginger. What do you want to learn?",
    "Welcome back! What should we dig into next?",
]


def is_fixed_line(text: str) -> bool:
    t = _norm(text)
    return any(t == _norm(x) for x in FIXED_LINES)

DIR = Path(DB_DIR) / "samples"
AUDIO = DIR / "audio"
_lock = threading.Lock()
_narr_cache: Dict[str, Any] = {"at": 0.0, "texts": []}
# Recording a voice line costs a little; a visitor can only ever trigger lines from the saved lessons, and the
# number of new recordings a day is capped so nothing can run up a bill.
_DAILY_NEW = {"day": "", "n": 0}
DAILY_NEW_CAP = 300


def _path(sid: str) -> Path:
    return DIR / f"{sid}.json"


def load(sid: str) -> Optional[Dict[str, Any]]:
    if sid not in BY_ID:
        return None
    p = _path(sid)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


def listing() -> List[Dict[str, Any]]:
    return [dict(s, ready=_path(s["id"]).exists()) for s in SAMPLES]


def save(sid: str, steps: List[Dict[str, Any]], *, title: str = "") -> Dict[str, Any]:
    if sid not in BY_ID:
        raise ValueError("unknown sample")
    if not isinstance(steps, list) or not steps or len(steps) > 40:
        raise ValueError("steps must be a non-empty list")
    data = {"id": sid, "question": BY_ID[sid]["question"], "title": title or BY_ID[sid]["label"],
            "steps": steps, "saved_at": int(time.time())}
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = _path(sid).with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_path(sid))
    _narr_cache["at"] = 0.0
    return {"id": sid, "steps": len(steps), "bytes": _path(sid).stat().st_size}


def frames(sid: str) -> List[Dict[str, Any]]:
    """The saved lesson as the same events the live stream sends."""
    data = load(sid)
    if not data:
        return []
    out: List[Dict[str, Any]] = [{"type": "status", "message": "Starting the sample lesson"}]
    for st in data.get("steps") or []:
        out.append({"type": "step", "step": st})
    out.append({"type": "done"})
    return out


# ---------------------------------------------------------------- voice for samples

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def _narrations() -> List[str]:
    if time.time() - _narr_cache["at"] < 60:
        return _narr_cache["texts"]
    texts: List[str] = []
    for s in SAMPLES:
        data = load(s["id"]) or {}
        for st in data.get("steps") or []:
            for k in ("narration", "say", "chat", "spoken"):
                v = st.get(k)
                if isinstance(v, str) and v.strip():
                    texts.append(_norm(v))
            ci = st.get("check_in")
            if isinstance(ci, dict):
                for v in ci.values():
                    if isinstance(v, str) and v.strip():
                        texts.append(_norm(v))
    _narr_cache.update(at=time.time(), texts=texts)
    return texts


def text_is_sample(text: str) -> bool:
    """Only words from a saved sample lesson may be voiced for a visitor."""
    if is_fixed_line(text):
        return True
    t = _norm(text)
    if len(t) < 2 or len(t) > 1200:
        return False
    blob = " \n ".join(_narrations())
    if t in blob:
        return True
    # The player may tidy punctuation or join sentences; allow it when every word appears in one narration.
    words = re.findall(r"[a-z0-9']+", t)
    if not words:
        return False
    for n in _narrations():
        nw = set(re.findall(r"[a-z0-9']+", n))
        if all(w in nw for w in words) and len(" ".join(words)) <= len(n) + 20:
            return True
    return False


def _voice_sig(voice: str) -> str:
    try:
        from lucidpie import deepinfra_tts  # type: ignore
    except Exception:  # noqa: BLE001
        try:
            import deepinfra_tts  # type: ignore
        except Exception:  # noqa: BLE001
            return voice
    return deepinfra_tts.voice_signature(voice)


def _key(text: str, voice: str, pace: str) -> str:
    # Filed under the real voice (speaker + pitch): switching Graham's voice re-records instead of replaying the old one.
    return hashlib.sha1(f"{_voice_sig(voice)}|{pace}|{_norm(text)}".encode("utf-8")).hexdigest()


def cached_audio(text: str, voice: str, pace: str) -> Optional[Tuple[bytes, str, Optional[List[Any]]]]:
    k = _key(text, voice, pace)
    p = AUDIO / f"{k}.mp3"
    if not p.exists():
        return None
    words = None
    wp = AUDIO / f"{k}.json"
    if wp.exists():
        try:
            words = json.loads(wp.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            words = None
    return p.read_bytes(), "audio/mpeg", words


def may_record_new() -> bool:
    day = time.strftime("%Y-%m-%d")
    with _lock:
        if _DAILY_NEW["day"] != day:
            _DAILY_NEW.update(day=day, n=0)
        if _DAILY_NEW["n"] >= DAILY_NEW_CAP:
            return False
        _DAILY_NEW["n"] += 1
        return True


def store_audio(text: str, voice: str, pace: str, audio: bytes, words: Optional[List[Any]]) -> None:
    if not audio:
        return
    AUDIO.mkdir(parents=True, exist_ok=True)
    k = _key(text, voice, pace)
    (AUDIO / f"{k}.mp3").write_bytes(audio)
    if words:
        (AUDIO / f"{k}.json").write_text(json.dumps(words), encoding="utf-8")
