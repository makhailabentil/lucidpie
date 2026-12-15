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
    assert "#FCFBF7" in prompt and "stick figure" not in low
    assert "one step up" not in low and "not polished" not in low
    # MaKhaila's base prompt, word for word; the style lock follows it.
    assert prompt.startswith(
        "Detailed educational illustration of human heart, drawn by a skilled teacher in a notebook: confident black "
        "fine-liner ink outlines with varied line weight and cross-hatching, rich colored-pencil and watercolor fills "
        "with visible pencil texture, accurate textbook-level anatomy/structure, warm cream paper background #FCFBF7, "
        "clean white space around the subject. NO text, NO letters, NO labels, NO arrows, NO captions anywhere in the image.")
    assert "not photorealistic" in low and "felt-tip" in low
    assert "no text" in low and "numbers" in low and "labels" in low and "arrows" in low
    assert "not a digital painting" in low  # notebook sketch, not a painted textbook plate
    assert "student's study diagram" not in low and "leaving lots of white paper" not in low
    people = locked_notebook_prompt("signing of the declaration", people=["Thomas Jefferson"], reference=True)
    assert "Thomas Jefferson" in people and "reference photo" in people
    assert "simple and uncluttered" in locked_notebook_prompt("x", simpler=True) and "uncluttered" not in prompt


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
    from lucidpie import sketch_service as ss2

    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    monkeypatch.setattr(ss2, "_CACHE_DIR", tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    out = resolve_notebook_sketch("generic classroom sketch", allow_generate=True)
    # Nothing matches and nothing can be generated: no placeholder drawing, the caller uses a template.
    assert out["strokes"] == [] and out["source"] == "none"
    lib = resolve_notebook_sketch("why do volcanoes erupt?", allow_generate=True)
    assert lib["strokes"] == [] and lib["route"] == "vector_fallback"  # no code-drawn "seed" ever


def test_enrich_step_modes():
    vector_step = enrich_step_with_notebook_sketch(
        {"say": "Derive it", "lines": ["x^2"], "draw": "draw_vector", "diagram": None},
        "Derive quadratic",
    )
    assert vector_step["draw"] == "draw_vector"
    assert "notebook_sketch" not in vector_step

    # No image key: the legacy notebook-sketch request falls back to the vector diagram (never a placeholder).
    sketch_step = enrich_step_with_notebook_sketch(
        {"say": "Here's the heart", "lines": ["Flow"], "draw": "draw_notebook_sketch", "sketch_subject": "human heart blood flow",
         "diagram": {"type": "sketch", "box": [80, 40, 900, 500], "items": [{"t": "arrow", "from": [20, 40], "to": [60, 40], "c": "accent"}]}},
        "Explain heart flow",
    )
    assert sketch_step["draw"] == "draw_vector" and "notebook_sketch" not in sketch_step
    assert sketch_step["diagram"]["items"][0]["t"] == "arrow"


def test_seed_reference_sketches_idempotent(tmp_path, monkeypatch):
    import sketch_service as ss

    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    # Seed sketches are retired: illustrations are real generated images. Nothing is seeded.
    n1 = seed_reference_sketches()
    assert n1 == 0
    assert read_sketch_cache("human heart blood flow chambers notebook sketch") is None


def test_openai_image_uses_current_models_and_falls_back(monkeypatch):
    """Retired names are never sent; sunburst refused -> flare makes the picture; no response_format."""
    import base64
    import sys
    import types

    import sketch_service as ss

    calls = []

    class Refused(Exception):
        status_code = 400
        message = "The model 'gpt-image-2.5-sunburst' does not exist."

    class Images:
        def generate(self, **kw):
            calls.append(kw)
            assert "response_format" not in kw
            if kw.get("model") == "gpt-image-2.5-sunburst":
                raise Refused()
            return types.SimpleNamespace(data=[types.SimpleNamespace(b64_json=base64.b64encode(b"PNGDATA").decode(), url=None)])

    class FakeOpenAI:
        def __init__(self, **kw):
            self.images = Images()

    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeOpenAI))
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("OPENAI_IMAGE_MODEL", "gpt-image-1")  # retired: ignored
    monkeypatch.delenv("OPENAI_IMAGE_FALLBACK_MODELS", raising=False)
    monkeypatch.setattr(ss, "_REFUSED_MODELS", {})
    assert ss.openai_image_models() == ["gpt-image-2.5-sunburst", "gpt-image-2.5-flare", "gpt-image-2"]
    assert ss._generate_openai_image("a heart") == b"PNGDATA"
    assert [c["model"] for c in calls] == ["gpt-image-2.5-sunburst", "gpt-image-2.5-flare"]
    assert all(c.get("quality") == "medium" for c in calls)
    calls.clear()
    assert ss._generate_openai_image("a volcano") == b"PNGDATA"
    assert [c["model"] for c in calls] == ["gpt-image-2.5-flare"]  # refused model skipped for a while


def test_image_error_reason_is_kept(monkeypatch):
    import sys
    import types

    import sketch_service as ss

    class Boom(Exception):
        status_code = 400
        message = "Billing hard limit has been reached."

    class FakeOpenAI:
        def __init__(self, **kw):
            self.images = types.SimpleNamespace(generate=lambda **kw: (_ for _ in ()).throw(Boom()))

    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeOpenAI))
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(ss, "_REFUSED_MODELS", {})
    monkeypatch.setattr(ss, "image_gen_provider", lambda: "openai")
    assert ss.generate_notebook_sketch_image("a heart") is None
    assert "Billing hard limit" in ss.LAST_ERROR


def test_style_lab_choice_switches_prompt_and_keys(tmp_path, monkeypatch):
    import sketch_service as ss
    import sketch_pipeline as sp

    monkeypatch.setenv("LUCIDPIE_STYLE_FILE", str(tmp_path / "style.json"))
    ss._STYLE_STATE.update(mtime="x")
    assert ss.active_style_id() == ss.DEFAULT_STYLE_ID
    base = ss.locked_notebook_prompt("plant vs animal cell")
    assert base.startswith("Detailed educational illustration of plant vs animal cell, drawn by a skilled teacher")
    assert "NO captions anywhere in the image." in base and ss.STYLE_CANDIDATES["notebook"]["lock"] in base
    k1 = sp.image_key("plant vs animal cell")
    assert ss.set_active_style("marker") == "marker"
    assert ss.STYLE_CANDIDATES["marker"]["lock"] in ss.locked_notebook_prompt("plant vs animal cell")
    assert sp.image_key("plant vs animal cell") != k1 == sp.image_key("plant vs animal cell", "notebook")
    assert ss.locked_notebook_prompt("x", style_id="pencil").endswith(ss.STYLE_CANDIDATES["pencil"]["lock"])
