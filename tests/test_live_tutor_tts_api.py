"""Live Tutor TTS status / auth smoke tests (no OpenAI key required)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG_PARENT = ROOT.parent
if str(PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(PKG_PARENT))

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="module")
def client():
    from lucidpie.web_app import app

    return TestClient(app)


def test_tts_status_reports_fallback(client):
    res = client.get("/api/live-tutor/tts/status")
    assert res.status_code == 200
    data = res.json()
    assert "available" in data
    assert data.get("fallback") == "browser_speech_synthesis"
    assert data.get("provider") in ("openai", "kokoro", "none")
    assert "tutors" in data
    assert data["tutors"].get("graham") == "am_puck"
    assert data["tutors"].get("ginger") == "af_heart"
    assert "kokoro" in data


def test_tts_requires_auth(client):
    res = client.post("/api/live-tutor/tts", json={"text": "Hello from the lecture."})
    assert res.status_code == 401


def test_schema_includes_narration_and_tts(client):
    res = client.get("/api/live-tutor/schema")
    assert res.status_code == 200
    data = res.json()
    assert data.get("version") >= 7
    assert "narration" in data["step"]
    assert "tts" in data
    assert "lines" in data["step"]
    assert "draw_vector" in (data.get("draw_modes") or [])
    assert "draw_notebook_sketch" in (data.get("draw_modes") or [])
    assert "sketch" in data
    assert "draw" in data["step"]
    assert "sketch_subject" in data["step"]


def test_sketch_endpoint_requires_auth(client):
    res = client.post("/api/live-tutor/sketch", json={"subject": "human heart"})
    assert res.status_code == 401
    res2 = client.post("/api/sketch", json={"subject": "human heart"})
    assert res2.status_code == 401
