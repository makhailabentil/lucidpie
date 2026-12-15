"""Tests for hybrid notebook sketch pipeline: cache, routing, stroke-order tracer."""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sketch_service import (  # noqa: E402
    STYLE_VERSION,
    assign_stroke_timing,
    choose_draw_mode_for_topic,
    enrich_step_with_notebook_sketch,
    locked_notebook_prompt,
    normalize_draw_mode,
    normalize_sketch_subject,
    procedural_sketch_for_subject,
    read_sketch_cache,
    resolve_notebook_sketch,
    seed_reference_sketches,
    subject_cache_key,
    trace_image_to_strokes,
    validate_stroke_payload,
    write_sketch_cache,
)


def test_normalize_draw_mode_and_routing():
    assert normalize_draw_mode(None) == "draw_vector"
    assert normalize_draw_mode("draw_vector") == "draw_vector"
    assert normalize_draw_mode("vector") == "draw_vector"
    assert normalize_draw_mode("draw_notebook_sketch") == "draw_notebook_sketch"
    assert normalize_draw_mode("notebook") == "draw_notebook_sketch"
    assert normalize_draw_mode("organic") == "draw_notebook_sketch"

    assert choose_draw_mode_for_topic("Derive the quadratic formula") == "draw_vector"
    assert choose_draw_mode_for_topic("Sketch a plant vs animal cell") == "draw_notebook_sketch"
    assert choose_draw_mode_for_topic("Sarajevo 1914 assassination scene") == "draw_notebook_sketch"
    assert (
        choose_draw_mode_for_topic("anything", explicit="draw_notebook_sketch")
        == "draw_notebook_sketch"
    )


def test_subject_normalization_and_cache_key_stable():
    a = normalize_sketch_subject("  Human Heart  FLOW!! ")
    b = normalize_sketch_subject("human heart flow")
    assert a == b
    assert subject_cache_key("Human Heart Flow") == subject_cache_key("human heart flow")
    assert STYLE_VERSION in subject_cache_key("x")


def test_locked_prompt_matches_notebook_aesthetic():
    prompt = locked_notebook_prompt("human heart")
    low = prompt.lower()
    assert "#FCFBF7" in prompt and "#1E1B18" in prompt  # cream paper, house ink
    assert "fountain-pen" in low and "watercolor" in low and "ink outlines first" in low
    assert "human heart" in low
    assert "no text" in low and "labels" in low and "arrows" in low
    assert "1-2 large faces or iconic objects" in prompt  # likenesses survive tracing
    people = locked_notebook_prompt("signing of the declaration", people=["Thomas Jefferson"], reference=True)
    assert "Thomas Jefferson" in people and "reference photo" in people
    assert "SIMPLER" in locked_notebook_prompt("x", simpler=True) and "SIMPLER" not in prompt


def test_cache_hit_miss_and_normalization(tmp_path, monkeypatch):
    monkeypatch.setenv("LUCIDPIE_SKETCH_CACHE_DIR", str(tmp_path))
    # Re-import path helpers pick up env via Path at call time — write/read use _CACHE_DIR
    # which was set at import. Bypass by writing through resolve after patching module attr.
    import sketch_service as ss

    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)

    subject = "Unit Test Heart Diagram"
    assert ss.read_sketch_cache(subject) is None

    payload = ss.procedural_sketch_for_subject(subject)
    key = ss.write_sketch_cache(subject, payload)
    assert key
    hit = ss.read_sketch_cache(subject)
    assert hit is not None
    assert hit.get("cache_hit") is True
    assert hit.get("cached") is True
    assert isinstance(hit.get("strokes"), list) and len(hit["strokes"]) >= 2

    # Normalized subject must hit the same cache entry
    hit2 = ss.read_sketch_cache("unit test heart diagram")
    assert hit2 is not None
    assert hit2.get("cache_key") == hit.get("cache_key")


def test_procedural_reference_subjects_have_ink_before_color():
    subjects = [
        "what are the parts of a plant cell",
        "how does blood move through the heart?",
        "why do volcanoes erupt?",
        "how does a neuron send a signal",
    ]
    for subj in subjects:
        payload = procedural_sketch_for_subject(subj)
        errs = validate_stroke_payload(payload)
        assert not errs, (subj, errs)
        phases = [s["phase"] for s in payload["strokes"]]
        assert "ink" in phases and "color" in phases
        # ink, then colour, then the fine re-ink: never ink after colour has started
        order = {"ink": 0, "wash": 1, "color": 1, "edge": 2}
        assert [order[p] for p in phases] == sorted(order[p] for p in phases), subj


def test_stroke_timing_non_overlapping():
    raw = procedural_sketch_for_subject("neuron")
    strokes = assign_stroke_timing(
        [{"phase": s["phase"], "color": s["color"], "width": s["width"], "pts": s["pts"]} for s in raw["strokes"]]
    )
    prev = None
    for st in strokes:
        assert st["t1"] > st["t0"]
        if prev is not None:
            assert st["t0"] >= prev - 1e-9
        prev = st["t1"]
    assert not validate_stroke_payload({"strokes": strokes})


def test_trace_image_ink_before_color_invariants():
    pytest.importorskip("PIL")
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (200, 160), (252, 251, 247))
    d = ImageDraw.Draw(im)
    # Dark ink rectangle outline
    d.rectangle([40, 30, 160, 120], outline=(30, 27, 24), width=3)
    # Light blue wash fill region
    d.ellipse([70, 50, 130, 100], fill=(125, 159, 233))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    traced = trace_image_to_strokes(buf.getvalue())
    assert traced["ink_count"] >= 1
    errs = validate_stroke_payload(traced)
    assert not errs, errs
    # Coordinates finite and inside image bounds (with small pad)
    for st in traced["strokes"]:
        for x, y in st["pts"]:
            assert -5 <= x <= traced["width"] + 5
            assert -5 <= y <= traced["height"] + 5


def test_resolve_without_image_key_is_non_crashing(monkeypatch, tmp_path):
    import sketch_service as ss

    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    out = resolve_notebook_sketch("generic classroom sketch", allow_generate=True)
    # Nothing matches and nothing can be generated: no placeholder drawing, the caller uses a template.
    assert out["strokes"] == [] and out["source"] == "none"
    lib = resolve_notebook_sketch("why do volcanoes erupt?", allow_generate=True)
    assert lib["strokes"] and lib["source"] == "library" and not validate_stroke_payload(lib)


def test_enrich_step_modes():
    vector_step = enrich_step_with_notebook_sketch(
        {"say": "Derive it", "lines": ["x^2"], "draw": "draw_vector", "diagram": None},
        "Derive quadratic",
    )
    assert vector_step["draw"] == "draw_vector"
    assert "notebook_sketch" not in vector_step

    sketch_step = enrich_step_with_notebook_sketch(
        {
            "say": "Here's the heart",
            "lines": ["Flow"],
            "draw": "draw_notebook_sketch",
            "sketch_subject": "human heart blood flow",
            "diagram": {
                "type": "sketch",
                "box": [80, 40, 900, 500],
                "items": [{"t": "arrow", "from": [20, 40], "to": [60, 40], "c": "accent"}],
            },
        },
        "Explain heart flow",
    )
    assert sketch_step["draw"] == "draw_notebook_sketch"
    assert sketch_step.get("sketch_status") == "ready"
    assert sketch_step["notebook_sketch"]["strokes"]
    # Layered: vector overlay diagram preserved beside sketch strokes
    assert sketch_step["diagram"]["type"] == "sketch"
    assert sketch_step["diagram"]["items"][0]["t"] == "arrow"


def test_seed_reference_sketches_idempotent(tmp_path, monkeypatch):
    import sketch_service as ss

    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    # The starter set lives in sketch_library (built in memory); nothing crude is written to the cache.
    n1 = seed_reference_sketches()
    assert n1 >= 12
    assert read_sketch_cache("human heart blood flow chambers notebook sketch") is None
