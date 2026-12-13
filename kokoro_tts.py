"""
Optional Kokoro-82M TTS backend for LucidPie Live Tutor.

Graham  -> am_puck
Ginger  -> af_heart

This module is intentionally lazy: importing it must never load model weights.
Enable on Render (or locally) only when memory allows:

  LUCIDPIE_TTS_BACKEND=kokoro
  KOKORO_MODEL_PATH=/path/to/kokoro-v1.0.onnx   (optional)
  KOKORO_VOICES_PATH=/path/to/voices-v1.0.bin    (optional)

If Kokoro is not enabled, not installed, or weights are missing, callers should
fall through to OpenAI TTS / browser speechSynthesis. Startup of the web app
must remain safe on Render's smaller memory tiers.
"""

from __future__ import annotations

import io
import logging
import os
import wave
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# Tutor id -> Kokoro voice id
TUTOR_VOICES = {
    "graham": "am_puck",
    "ginger": "af_heart",
    "am_puck": "am_puck",
    "af_heart": "af_heart",
}

_PIPELINE = None
_LOAD_ATTEMPTED = False
_LOAD_ERROR: Optional[str] = None


def backend_requested() -> bool:
    """True when env asks for Kokoro (does not imply it is loadable)."""
    raw = (
        os.getenv("LUCIDPIE_TTS_BACKEND")
        or os.getenv("TTS_BACKEND")
        or ""
    ).strip().lower()
    if raw in ("kokoro", "kokoro-onnx", "kokoro82m", "kokoro-82m"):
        return True
    flag = (os.getenv("KOKORO_TTS_ENABLED") or "").strip().lower()
    return flag in ("1", "true", "yes", "on")


def resolve_voice(voice: Optional[str]) -> str:
    key = (voice or "graham").strip().lower()
    return TUTOR_VOICES.get(key, "am_puck")


def status() -> dict:
    """Lightweight status for /api/live-tutor/tts/status (never loads weights)."""
    requested = backend_requested()
    available = False
    detail = None
    if not requested:
        detail = "disabled"
    else:
        # Probe import only — do not construct the pipeline here.
        try:
            import importlib.util

            has_onnx = importlib.util.find_spec("kokoro_onnx") is not None
            has_pkg = importlib.util.find_spec("kokoro") is not None
            if has_onnx or has_pkg:
                available = True
                detail = "importable"
            else:
                detail = "package_missing"
        except Exception as exc:  # noqa: BLE001
            detail = f"probe_failed:{exc}"
    return {
        "requested": requested,
        "available": available and requested,
        "detail": detail,
        "voices": list(dict.fromkeys(TUTOR_VOICES.values())),
        "tutors": {"graham": "am_puck", "ginger": "af_heart"},
        "load_error": _LOAD_ERROR,
    }


def _model_paths() -> Tuple[Optional[str], Optional[str]]:
    model = os.getenv("KOKORO_MODEL_PATH") or os.getenv("KOKORO_ONNX_PATH")
    voices = os.getenv("KOKORO_VOICES_PATH") or os.getenv("KOKORO_VOICES_BIN")
    return model or None, voices or None


def _get_pipeline():
    """Lazily construct a Kokoro pipeline. Never called at import / app boot."""
    global _PIPELINE, _LOAD_ATTEMPTED, _LOAD_ERROR
    if _PIPELINE is not None:
        return _PIPELINE
    if _LOAD_ATTEMPTED:
        return None
    _LOAD_ATTEMPTED = True
    model_path, voices_path = _model_paths()
    try:
        # Preferred: kokoro-onnx (lighter / ONNX Runtime)
        from kokoro_onnx import Kokoro  # type: ignore

        if not model_path or not voices_path:
            _LOAD_ERROR = (
                "kokoro-onnx installed but KOKORO_MODEL_PATH / KOKORO_VOICES_PATH unset"
            )
            logger.warning("[kokoro-tts] %s", _LOAD_ERROR)
            return None
        if not os.path.isfile(model_path) or not os.path.isfile(voices_path):
            _LOAD_ERROR = "kokoro-onnx model or voices file not found on disk"
            logger.warning("[kokoro-tts] %s", _LOAD_ERROR)
            return None
        _PIPELINE = ("onnx", Kokoro(model_path, voices_path))
        logger.info("[kokoro-tts] kokoro-onnx pipeline ready")
        return _PIPELINE
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001
        _LOAD_ERROR = f"kokoro-onnx init failed: {exc}"
        logger.warning("[kokoro-tts] %s", _LOAD_ERROR)
        return None

    try:
        # Alternate: official kokoro package (heavier; often needs torch)
        from kokoro import KPipeline  # type: ignore

        lang = (os.getenv("KOKORO_LANG") or "a").strip() or "a"
        _PIPELINE = ("pkg", KPipeline(lang=lang))
        logger.info("[kokoro-tts] kokoro KPipeline ready (lang=%s)", lang)
        return _PIPELINE
    except ImportError:
        _LOAD_ERROR = "neither kokoro-onnx nor kokoro is installed"
        logger.info("[kokoro-tts] %s — falling back", _LOAD_ERROR)
        return None
    except Exception as exc:  # noqa: BLE001
        _LOAD_ERROR = f"kokoro init failed: {exc}"
        logger.warning("[kokoro-tts] %s", _LOAD_ERROR)
        return None


def _pcm16_to_wav(samples, sample_rate: int) -> bytes:
    import numpy as np

    arr = np.asarray(samples)
    if arr.dtype != np.int16:
        # float [-1, 1] -> int16
        clipped = np.clip(arr.astype(np.float64), -1.0, 1.0)
        arr = (clipped * 32767.0).astype("int16")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(arr.tobytes())
    return buf.getvalue()


def synthesize(
    text: str,
    voice: Optional[str] = "graham",
    speed: float = 1.0,
) -> Optional[bytes]:
    """
    Synthesize speech with Kokoro when enabled and loadable.

    Returns WAV bytes, or None if Kokoro cannot serve this request
    (disabled / missing / OOM-risk / runtime error). Never raises for
    "not available" cases — callers fall back cleanly.
    """
    if not backend_requested():
        return None
    text = (text or "").strip()
    if not text:
        return None

    pipe = _get_pipeline()
    if pipe is None:
        return None

    kind, engine = pipe
    voice_id = resolve_voice(voice)
    # Clamp; Kokoro speed is relative to natural pacing.
    try:
        spd = float(speed)
    except (TypeError, ValueError):
        spd = 1.0
    spd = max(0.5, min(2.0, spd))

    try:
        if kind == "onnx":
            samples, sample_rate = engine.create(text, voice=voice_id, speed=spd)
            return _pcm16_to_wav(samples, sample_rate)

        # Official kokoro KPipeline: yields (graphemes, phonemes, audio)
        chunks = []
        sample_rate = 24000
        for _gs, _ps, audio in engine(text, voice=voice_id, speed=spd):
            if audio is None:
                continue
            chunks.append(audio)
            # Some builds expose sample rate on the pipeline
            sr = getattr(engine, "sample_rate", None) or getattr(audio, "sample_rate", None)
            if sr:
                sample_rate = int(sr)
        if not chunks:
            return None
        try:
            import numpy as np

            audio_cat = np.concatenate([np.asarray(c).reshape(-1) for c in chunks])
        except Exception:
            # Fallback: assume list-like already
            audio_cat = chunks[0]
        return _pcm16_to_wav(audio_cat, sample_rate)
    except MemoryError as exc:
        global _LOAD_ERROR
        _LOAD_ERROR = f"OOM during synthesis: {exc}"
        logger.error("[kokoro-tts] %s", _LOAD_ERROR)
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kokoro-tts] synthesis failed: %s", exc)
        return None
