"""Live Tutor class-material context, citations, and upload API."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG_PARENT = ROOT.parent
if str(PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(PKG_PARENT) not in sys.path:
    sys.path.insert(0, str(PKG_PARENT))

try:
    from live_tutor import (  # type: ignore
        attach_material_citations,
        build_materials_context,
        normalize_citation,
        normalize_step,
    )
except ImportError:
    from lucidpie.live_tutor import (  # type: ignore
        attach_material_citations,
        build_materials_context,
        normalize_citation,
        normalize_step,
    )

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="module")
def client():
    from lucidpie.web_app import app

    return TestClient(app)


@pytest.fixture
def auth_headers():
    from lucidpie.auth import create_token

    token = create_token("materials-test-user", "materials@test.local")
    return {"Authorization": f"Bearer {token}"}


def test_build_materials_context_caps_and_formats():
    materials = [
        {"name": "lecture-a.pdf", "kind": "pdf", "text": "Ohm's law summary for resistive networks."},
        {"name": "slides.pptx", "kind": "doc", "text": "Slide content about RL circuits."},
    ]
    ctx = build_materials_context(materials, max_chars=1200)
    assert "lecture-a.pdf" in ctx
    assert "slides.pptx" in ctx
    assert len(ctx) <= 1200

    tight = build_materials_context(materials, max_chars=400)
    assert len(tight) <= 400


def test_normalize_step_accepts_citations_and_sources_alias():
    step = normalize_step(
        {
            "narration": "From your worksheet.",
            "lines": ["V = IR"],
            "sources": [{"file": "hw.pdf", "kind": "pdf", "at": "p. 2"}],
        },
        index=0,
    )
    assert step is not None
    assert step["citations"][0]["file"] == "hw.pdf"
    assert step["citations"][0]["at"] == "p. 2"


def test_normalize_citation_rejects_missing_file():
    assert normalize_citation({"kind": "pdf"}) is None


def test_attach_material_citations_adds_chips_when_missing():
    materials = [
        {
            "name": "chapter-3.pdf",
            "kind": "pdf",
            "text": "Inductors store energy in a magnetic field.",
            "page_count": 4,
        }
    ]
    steps = [
        normalize_step({"narration": "Intro", "lines": ["L stores energy"]}, 0),
        normalize_step(
            {
                "narration": "Already cited",
                "lines": ["x"],
                "citations": [{"file": "chapter-3.pdf", "at": "p. 1"}],
            },
            1,
        ),
    ]
    out = attach_material_citations([s for s in steps if s], materials)
    assert out[0].get("citations")
    assert out[0]["citations"][0]["file"] == "chapter-3.pdf"
    assert "p." in out[0]["citations"][0]["at"]
    assert out[1]["citations"][0]["at"] == "p. 1"


def test_materials_endpoint_requires_auth(client):
    res = client.post(
        "/api/live-tutor/materials",
        json={"text": "Class notes about mesh analysis."},
    )
    assert res.status_code == 401


def test_materials_endpoint_json_text(client, auth_headers):
    res = client.post(
        "/api/live-tutor/materials",
        headers=auth_headers,
        json={
            "text": "Mesh current method summary.",
            "links": [{"url": "https://example.edu/ee101", "title": "EE101"}],
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert "context" in data
    assert "mesh current" in data["context"].lower()
    assert len(data["materials"]) >= 2
    kinds = {m["kind"] for m in data["materials"]}
    assert "note" in kinds
    assert "link" in kinds


def test_materials_endpoint_multipart_txt(client, auth_headers):
    res = client.post(
        "/api/live-tutor/materials",
        headers=auth_headers,
        files={"files": ("worksheet.txt", io.BytesIO(b"Problem 1: KCL at node A"), "text/plain")},
    )
    assert res.status_code == 200
    data = res.json()
    assert any("worksheet.txt" in m["name"] for m in data["materials"])
    assert "Problem 1" in data["context"]