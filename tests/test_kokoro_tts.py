"""Kokoro TTS optional backend — must stay safe when disabled / missing."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG_PARENT = ROOT.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(PKG_PARENT))


def test_kokoro_status_when_disabled(monkeypatch):
    monkeypatch.delenv("LUCIDPIE_TTS_BACKEND", raising=False)
    monkeypatch.delenv("TTS_BACKEND", raising=False)
    monkeypatch.delenv("KOKORO_TTS_ENABLED", raising=False)
    from lucidpie import kokoro_tts

    st = kokoro_tts.status()
    assert st["requested"] is False
    assert st["available"] is False
    assert kokoro_tts.synthesize("hello") is None


def test_kokoro_resolve_voices():
    from lucidpie import kokoro_tts

    assert kokoro_tts.resolve_voice("graham") == "am_puck"
    assert kokoro_tts.resolve_voice("ginger") == "af_heart"
    assert kokoro_tts.resolve_voice("am_puck") == "am_puck"


def test_kokoro_requested_does_not_crash_without_package(monkeypatch):
    monkeypatch.setenv("LUCIDPIE_TTS_BACKEND", "kokoro")
    from lucidpie import kokoro_tts

    # Reset lazy state for this process
    kokoro_tts._PIPELINE = None
    kokoro_tts._LOAD_ATTEMPTED = False
    kokoro_tts._LOAD_ERROR = None

    st = kokoro_tts.status()
    assert st["requested"] is True
    # Without package/weights, synthesize must return None (never raise)
    assert kokoro_tts.synthesize("Hi from Graham", voice="graham") is None


def test_app_boots_tts_status_with_kokoro_env(monkeypatch):
    monkeypatch.setenv("LUCIDPIE_TTS_BACKEND", "kokoro")
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from lucidpie.web_app import app

    client = TestClient(app)
    res = client.get("/api/live-tutor/tts/status")
    assert res.status_code == 200
    data = res.json()
    assert data["fallback"] == "browser_speech_synthesis"
    assert "kokoro" in data
    assert data["kokoro"]["requested"] is True
