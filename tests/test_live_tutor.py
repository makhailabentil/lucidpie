"""Tests for Live Handwritten AI Tutor streaming helpers."""

import json
import sys
from pathlib import Path

import pytest

# Allow importing lucidpie when running from repo root / workspace
ROOT = Path(__file__).resolve().parents[1]
PKG_PARENT = ROOT.parent
if str(PKG_PARENT) not in sys.path:
    # Docker layout uses /app/lucidpie; locally symlink or path inject
    sys.path.insert(0, str(ROOT))

try:
    from live_tutor import (  # type: ignore
        build_messages,
        fallback_steps_for_question,
        normalize_marker_color,
        normalize_step,
        parse_ndjson_chunk,
        stream_live_tutor_events,
    )
except ImportError:
    sys.path.insert(0, "/tmp/lucidpie_pkg")
    from lucidpie.live_tutor import (  # type: ignore
        build_messages,
        fallback_steps_for_question,
        normalize_marker_color,
        normalize_step,
        parse_ndjson_chunk,
        stream_live_tutor_events,
    )


def test_normalize_step_basic():
    step = normalize_step(
        {
            "say": "Hello",
            "lines": ["_Merge Sort_", "T(n) = *n*"],
            "diagram": {"type": "tree", "levels": [["n"]]},
        },
        index=2,
    )
    assert step is not None
    assert step["say"] == "Hello"
    assert step["lines"][0] == "_Merge Sort_"
    assert step["diagram"]["type"] == "tree"
    assert step["index"] == 2
    assert step["new_page"] is False
    assert "color" not in step


def test_normalize_step_rejects_empty():
    assert normalize_step({"say": "", "lines": []}) is None


def test_normalize_step_rejects_bad_diagram():
    step = normalize_step({"say": "x", "lines": ["y"], "diagram": {"type": "pie"}})
    assert step["diagram"] is None


def test_normalize_marker_color_named_and_semantic():
    assert normalize_marker_color("red") == "red"
    assert normalize_marker_color("BLUE") == "blue"
    assert normalize_marker_color("ink") is None
    assert normalize_marker_color("formula") == "red"
    assert normalize_marker_color("checks") == "green"
    assert normalize_marker_color("nope") is None


def test_normalize_step_with_colors():
    step = normalize_step(
        {
            "say": "Key formula",
            "color": "blue",
            "lines": [
                "worked step",
                {"text": "E = mc^2", "color": "red"},
                {"text": "check units", "color": "check"},
            ],
            "diagram": {"type": "flow", "color": "purple", "boxes": ["A", "B"]},
        },
        index=0,
    )
    assert step["color"] == "blue"
    assert step["lines"][0] == "worked step"
    assert step["lines"][1] == {"text": "E = mc^2", "color": "red"}
    assert step["lines"][2] == {"text": "check units", "color": "green"}
    assert step["diagram"]["color"] == "purple"


def test_parse_ndjson_chunk_partial():
    buf = '{"say":"a","lines":["one"]}\n{"say":"b"'
    objs, rest = parse_ndjson_chunk(buf)
    assert len(objs) == 1
    assert objs[0]["say"] == "a"
    assert rest.startswith('{"say":"b"')


def test_parse_ndjson_chunk_tolerates_fences():
    buf = "```json\n{\"say\":\"ok\",\"lines\":[\"x\"]}\n```\n"
    objs, rest = parse_ndjson_chunk(buf)
    assert len(objs) == 1
    assert objs[0]["say"] == "ok"
    assert rest == ""


def _line_text(line):
    return line if isinstance(line, str) else (line.get("text") or "")


def test_fallback_steps_include_question():
    steps = fallback_steps_for_question("Why is merge sort fast?", context="notes here")
    assert len(steps) >= 3
    joined = " ".join(_line_text(l) for s in steps for l in (s.get("lines") or []))
    assert "merge sort" in (steps[0].get("say") or "").lower() or "merge sort" in joined.lower()
    assert "study notes" in joined.lower()
    # Offline demo intentionally uses multiple marker colors
    colors = {s.get("color") for s in steps if s.get("color")}
    line_colors = {
        l.get("color")
        for s in steps
        for l in (s.get("lines") or [])
        if isinstance(l, dict) and l.get("color")
    }
    assert colors | line_colors
    assert "red" in (colors | line_colors) or any(
        isinstance(l, dict) and l.get("color") == "red"
        for s in steps
        for l in (s.get("lines") or [])
    )


def test_build_messages_includes_context():
    msgs = build_messages("Explain Bayes", history=[{"role": "user", "content": "hi"}], context="Prior probability matters")
    assert msgs[0]["role"] == "system"
    assert "Prior probability matters" in msgs[0]["content"]
    assert msgs[-1]["role"] == "user"
    assert "Explain Bayes" in msgs[-1]["content"]


def test_stream_fallback_without_client():
    import asyncio

    async def _collect():
        events = []
        async for frame in stream_live_tutor_events(question="What is Big-O?", processor=None):
            assert frame.startswith("data: ")
            events.append(json.loads(frame[len("data: ") :].strip()))
        return events

    events = asyncio.run(_collect())
    types = [e["type"] for e in events]
    assert "status" in types
    assert "step" in types
    assert types[-1] == "done"
    steps = [e for e in events if e["type"] == "step"]
    assert steps[0]["step"]["lines"]
