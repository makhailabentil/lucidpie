"""
Graham and Ginger's voices through DeepInfra's hosted Kokoro-82M (Puck and Heart).

Switched on by setting DEEPINFRA_API_KEY on the server. Returns the audio plus the time each word
starts and ends, so the subtitles and the mouth follow the real voice exactly.

Never raises: any problem returns None and the caller falls back to the next voice provider.
"""

from __future__ import annotations

import base64
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

TUTOR_VOICES = {"graham": "am_puck", "ginger": "af_heart"}
MODEL = "hexgrad/Kokoro-82M"
_ASK_TIMES = [True]  # flips off if DeepInfra rejects the word-timing options
_FAILS: List[float] = []  # recent failure times, to skip a provider that is down instead of waiting on it


def api_key() -> str:
    return (os.getenv("DEEPINFRA_API_KEY") or os.getenv("DEEPINFRA_TOKEN") or "").strip()


def available() -> bool:
    return bool(api_key())


def voice_for(tutor: str) -> str:
    t = (tutor or "graham").strip().lower()
    if t.startswith("am_") or t.startswith("af_") or t.startswith("bm_") or t.startswith("bf_"):
        return t
    env = os.getenv("KOKORO_VOICE_" + ("GINGER" if t.startswith("ginger") else "GRAHAM"))
    if env:
        return env.strip()
    return TUTOR_VOICES["ginger" if t.startswith("ginger") else "graham"]


def _healthy() -> bool:
    now = time.time()
    while _FAILS and now - _FAILS[0] > 20:
        _FAILS.pop(0)
    # Three failures inside a minute: rest this provider for the rest of that minute.
    return len(_FAILS) < 3


def _decode_audio(raw: Any) -> Optional[bytes]:
    if not raw:
        return None
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw)
    s = str(raw)
    m = re.match(r"^data:[^;,]+;base64,(.*)$", s, re.S)
    if m:
        s = m.group(1)
    try:
        return base64.b64decode(s, validate=False)
    except Exception:  # noqa: BLE001
        return None


def synthesize(text: str, tutor: str = "graham", speed: float = 1.0, fmt: str = "mp3",
               timeout: float = 9.0, force: bool = False) -> Optional[Tuple[bytes, str, List[Dict[str, Any]]]]:
    """Return (audio bytes, media type, words[{text,start,end}]) or None. force=True tries even while resting."""
    key = api_key()
    if not key or not text or (not force and not _healthy()):
        return None
    base = (os.getenv("DEEPINFRA_BASE_URL") or "https://api.deepinfra.com").rstrip("/")
    body = {
        "text": text,
        "preset_voice": [voice_for(tutor)],
        "speed": max(0.5, min(2.0, float(speed or 1.0))),
        "output_format": fmt,
    }
    # Ask for the time each word is spoken (exact subtitles). If DeepInfra ever rejects the option,
    # retry without it and stop asking, so the voice itself never breaks over timings.
    if _ASK_TIMES[0]:
        body["return_timestamps"] = True
        body["timestamp_granularities"] = ["word"]
    try:
        import json as _json
        import urllib.error
        import urllib.request

        req = urllib.request.Request(
            f"{base}/v1/inference/{MODEL}",
            data=_json.dumps(body).encode("utf-8"),
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 (fixed https host)
            status, raw_body, ctype = resp.status, resp.read(), (resp.headers.get("Content-Type") or "").lower()
        except urllib.error.HTTPError as he:
            status, raw_body, ctype = he.code, he.read() or b"", ""

        class _R:  # tiny response shim
            status_code = status
            content = raw_body
            text = raw_body[:400].decode("utf-8", "replace")
            headers = {"content-type": ctype}

            @staticmethod
            def json():
                return _json.loads(raw_body.decode("utf-8"))

        r = _R()
        if r.status_code in (400, 422) and _ASK_TIMES[0]:
            logger.warning("deepinfra tts rejected word timings (%s); retrying without them", r.status_code)
            _ASK_TIMES[0] = False
            return synthesize(text, tutor, speed, fmt, timeout, force)
        if r.status_code != 200:
            print("[tts] deepinfra http %s: %s" % (r.status_code, r.text[:200]))
            _FAILS.append(time.time())
            return None
        ctype = (r.headers.get("content-type") or "").lower()
        if ctype.startswith("audio/"):
            return r.content, ctype.split(";")[0], []
        data = r.json()
        audio = _decode_audio(data.get("audio"))
        if not audio:
            logger.warning("deepinfra tts: no audio in response")
            _FAILS.append(time.time())
            return None
        out_fmt = (data.get("output_format") or fmt or "mp3").lower()
        media = {"mp3": "audio/mpeg", "wav": "audio/wav", "opus": "audio/ogg", "flac": "audio/flac"}.get(out_fmt, "audio/mpeg")
        words = []
        if not data.get("words"):
            print("[tts] deepinfra: no word timings returned (keys: %s)" % ",".join(sorted(data.keys()))[:200])
        for w in data.get("words") or []:
            try:
                words.append({"text": str(w.get("text", "")), "start": float(w.get("start")), "end": float(w.get("end"))})
            except Exception:  # noqa: BLE001
                continue
        try:  # meter it like every other voice call (cheap: about $1 per million characters)
            from lucidpie import usage_meter

            cost = float((data.get("inference_status") or {}).get("cost") or 0.0) or len(text) * 0.99 / 1e6
            usage_meter.record("speech", "kokoro-82m-deepinfra", tokens_in=len(text) // 4, cost=cost,
                               tts_chars=len(text), tts_minutes=len(text.split()) / getattr(usage_meter, "SPOKEN_WPM", 150))
        except Exception:  # noqa: BLE001
            pass
        return audio, media, words
    except Exception as exc:  # noqa: BLE001
        print("[tts] deepinfra failed: %s" % exc)
        _FAILS.append(time.time())
        return None


def words_header(words: List[Dict[str, Any]], limit: int = 7000) -> str:
    """Compact word timings for a response header: JSON [[text,start,end],...] in plain ASCII."""
    import json

    out = []
    size = 2
    for w in words:
        item = [w["text"][:24], round(w["start"], 2), round(w["end"], 2)]
        enc = json.dumps(item, ensure_ascii=True, separators=(",", ":"))
        size += len(enc) + 1
        if size > limit:
            break
        out.append(item)
    return json.dumps(out, ensure_ascii=True, separators=(",", ":"))
