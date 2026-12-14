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
        LIVE_TUTOR_SYSTEM_PROMPT,
        build_messages,
        detect_sketch_demo,
        enforce_board_shorthand,
        fallback_steps_for_question,
        normalize_check_in,
        normalize_diagram,
        normalize_marker_color,
        normalize_sketch_item,
        normalize_step,
        parse_ndjson_chunk,
        short_caption_from_narration,
        sketch_demo_steps,
        stream_live_tutor_events,
    )
except ImportError:
    sys.path.insert(0, "/tmp/lucidpie_pkg")
    from lucidpie.live_tutor import (  # type: ignore
        LIVE_TUTOR_SYSTEM_PROMPT,
        build_messages,
        detect_sketch_demo,
        enforce_board_shorthand,
        fallback_steps_for_question,
        normalize_check_in,
        normalize_diagram,
        normalize_marker_color,
        normalize_sketch_item,
        normalize_step,
        parse_ndjson_chunk,
        short_caption_from_narration,
        sketch_demo_steps,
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
    assert "notes" in joined.lower() and "context" in joined.lower()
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
    assert "check-in" in msgs[-1]["content"].lower() or "check-ins" in msgs[-1]["content"].lower()
    assert "visual" in msgs[-1]["content"].lower() or "diagram" in msgs[-1]["content"].lower()


def test_teacher_depth_prompt_and_check_ins():
    prompt = LIVE_TUTOR_SYSTEM_PROMPT.lower()
    assert "intuition" in prompt
    assert "misconception" in prompt or "watch-out" in prompt or "watch out" in prompt
    assert "check_in" in prompt or "check-in" in prompt
    assert "skip" in prompt and "keep teaching" in prompt or "skip" in prompt
    assert "new_page" in prompt
    assert "tier" in prompt
    assert "draw_vector" in LIVE_TUTOR_SYSTEM_PROMPT
    assert "draw_notebook_sketch" in LIVE_TUTOR_SYSTEM_PROMPT
    assert "narration" in prompt
    assert "strict separation" in prompt or "voice vs board" in prompt
    assert "never" in prompt and "word-for-word" in prompt

    ci = normalize_check_in(
        {
            "prompt": "What happens next in the circuit?",
            "choices": ["Current rises", "Current falls", "Nothing"],
            "answer": "Current rises",
            "hint": "Look at the inductor term.",
        }
    )
    assert ci["prompt"].startswith("What happens")
    assert len(ci["choices"]) == 3
    assert ci["answer"] == "Current rises"

    banned = normalize_check_in({"prompt": "A Socratic stochastic quiz: pick one", "choices": ["A"]})
    assert banned is not None
    assert "socratic" not in banned["prompt"].lower()
    assert "stochastic" not in banned["prompt"].lower()

    step = normalize_step(
        {
            "say": "Quick check before we dig in.",
            "lines": ["Predict the next step"],
            "check_in": {
                "prompt": "Which path first?",
                "choices": ["Knowns", "Final answer"],
                "answer": "Knowns",
            },
            "new_page": False,
            "tier": 2,
            "reference_query": "One Direction 2010 X Factor",
        },
        index=3,
    )
    assert step["check_in"]["prompt"] == "Which path first?"
    assert step["tier"] == 2
    assert "One Direction" in step["reference_query"]

    fallback = fallback_steps_for_question("Explain an RLC bandpass filter")
    assert len(fallback) >= 5
    assert any(s.get("new_page") for s in fallback)
    assert any(s.get("check_in") for s in fallback)


def test_balanced_field_tints_accepted():
    item = normalize_sketch_item(
        {"t": "ellipse", "x": 40, "y": 40, "rx": 12, "ry": 10, "tint": "charcoal"}
    )
    assert item is not None
    assert item["tint"] == "charcoal"
    ochre = normalize_sketch_item(
        {"t": "rect", "x": 10, "y": 10, "w": 20, "h": 15, "tint": "ochre"}
    )
    assert ochre is not None
    assert ochre["tint"] == "ochre"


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


def test_normalize_sketch_item_and_diagram():
    item = normalize_sketch_item(
        {
            "t": "circle",
            "x": 50,
            "y": 40,
            "r": 8,
            "tint": "pink",
            "c": "accent",
        }
    )
    assert item is not None
    assert item["t"] == "circle"
    assert item["tint"] == "pink"
    assert item["color"] == "red"  # accent → red for sketch short-codes

    bad = normalize_sketch_item({"t": "polygon", "pts": [[0, 0]]})
    assert bad is None

    diagram = normalize_diagram(
        {
            "type": "sketch",
            "box": [80, 0, 900, 480],
            "items": [
                {"t": "ellipse", "x": 30, "y": 50, "rx": 10, "ry": 14, "tint": "purple"},
                {"t": "label", "text": "Soma", "x": 10, "y": 20, "pointer": [28, 45]},
                {"t": "dot", "x": 55, "y": 50, "r": 0.8, "c": "ink"},
                {"t": "nope", "x": 1},
            ],
        }
    )
    assert diagram is not None
    assert diagram["type"] == "sketch"
    assert len(diagram["items"]) == 3
    assert diagram["items"][1]["t"] == "label"


def test_normalize_step_accepts_sketch_diagram():
    step = normalize_step(
        {
            "say": "Here's the soma.",
            "lines": [],
            "diagram": {
                "type": "sketch",
                "box": [80, 0, 1000, 480],
                "items": [
                    {
                        "t": "curve",
                        "pts": [[10, 50], [20, 40], [30, 50], [20, 60]],
                        "closed": True,
                        "tint": "pink",
                    }
                ],
            },
        },
        index=1,
    )
    assert step is not None
    assert step["diagram"]["type"] == "sketch"
    assert step["diagram"]["items"][0]["t"] == "curve"


def test_normalize_diagram_cleans_overlapping_comparison_sketch():
    """Qubits-vs-bits style dumps must become a clean flow, not stacked blue labels."""
    from live_tutor import normalize_diagram

    messy = {
        "type": "sketch",
        "color": "blue",
        "box": [80, 100, 900, 400],
        "items": [
            {"t": "rect", "x": 10, "y": 20, "w": 35, "h": 20},
            {"t": "rect", "x": 55, "y": 20, "w": 35, "h": 20},
            {"t": "label", "text": "Classical Bits", "x": 12, "y": 28},
            {"t": "label", "text": "Classical Bits", "x": 12, "y": 29},
            {"t": "label", "text": "Quantum Bits", "x": 57, "y": 28},
            {"t": "label", "text": "Quantum Bits", "x": 57, "y": 30},
            {"t": "label", "text": "(Qubits)", "x": 57, "y": 31},
            {"t": "label", "text": "Parallel", "x": 30, "y": 60},
        ],
    }
    out = normalize_diagram(messy)
    assert out is not None
    assert out["type"] == "flow"
    assert "Classical Bits" in out["boxes"]
    assert "Quantum Bits" in out["boxes"]
    assert len(out["boxes"]) <= 5


def test_prompt_requires_clean_diagrams():
    low = LIVE_TUTOR_SYSTEM_PROMPT.lower()
    assert "clean diagrams" in low
    assert "delta-only" in low or "delta only" in low


def test_detect_and_load_sketch_demos():
    assert detect_sketch_demo("Sketch a neuron and explain signal flow") == "neuron"
    assert detect_sketch_demo("Draw the Lewis dot diagram for H2O") == "lewis"
    assert detect_sketch_demo("Explain qubits vs classical bits") == "qubits"
    assert detect_sketch_demo("mitosis vs meiosis") == "compare"
    # "cellular" must not substring-block compare via a bare "cell" gate
    assert detect_sketch_demo("photosynthesis versus cellular respiration") == "compare"
    assert detect_sketch_demo("What is Big-O?") is None


def test_curated_visual_steps_live_parity():
    from live_tutor import curated_visual_steps

    neuron = curated_visual_steps("Teach me how a neuron works")
    assert neuron and len(neuron) >= 4
    boxes = [s["diagram"]["box"] for s in neuron if s.get("diagram")]
    assert boxes and all(b == boxes[0] for b in boxes)

    qubits = curated_visual_steps("Qubits vs classical bits")
    assert qubits and len(qubits) >= 3
    assert any((s.get("diagram") or {}).get("type") in ("flow", "tree") for s in qubits)


def test_progressive_visual_state_strips_reemitted_labels():
    from live_tutor import ProgressiveVisualState

    prog = ProgressiveVisualState()
    s1 = prog.apply(
        {
            "diagram": {
                "type": "sketch",
                "box": [110, 118, 900, 470],
                "items": [{"t": "label", "text": "Soma", "x": 10, "y": 10}],
            }
        }
    )
    s2 = prog.apply(
        {
            "diagram": {
                "type": "sketch",
                "box": [200, 200, 800, 400],
                "items": [
                    {"t": "label", "text": "Soma", "x": 10, "y": 10},
                    {"t": "label", "text": "Axon", "x": 50, "y": 50},
                    {"t": "curve", "pts": [[0, 0], [1, 1]]},
                ],
            }
        }
    )
    assert s1["diagram"]["items"][0]["text"] == "Soma"
    # Later step reuses first box and drops duplicate Soma.
    assert s2["diagram"]["box"] == [110.0, 118.0, 900.0, 470.0]
    labels = [it["text"] for it in s2["diagram"]["items"] if it.get("t") == "label"]
    assert labels == ["Axon"]


def test_stream_uses_curated_pack_even_with_client():
    import asyncio
    from unittest.mock import MagicMock
    from live_tutor import stream_live_tutor_events

    processor = MagicMock()
    processor.client = MagicMock()
    processor.model = "fake"

    async def _collect():
        events = []
        async for frame in stream_live_tutor_events(
            question="Explain qubits vs classical bits",
            processor=processor,
        ):
            events.append(json.loads(frame[len("data: ") :].strip()))
        return events

    events = asyncio.run(_collect())
    steps = [e["step"] for e in events if e.get("type") == "step"]
    assert len(steps) >= 3
    # Must not have called the LLM — curated pack short-circuits.
    processor.client.chat.completions.create.assert_not_called()
    assert any(s.get("diagram", {}).get("type") in ("flow", "tree") for s in steps)

    neuron = sketch_demo_steps("neuron")
    assert neuron and neuron[0]["diagram"]["type"] == "sketch"
    assert any(it.get("t") == "label" for it in neuron[0]["diagram"]["items"])

    # Progressive neuron steps must share one absolute board box (prototype layout)
    boxes = [s["diagram"]["box"] for s in neuron]
    assert all(len(b) >= 4 for b in boxes)
    assert all(b[1] >= 40 for b in boxes), "absolute Y keeps parts on one canvas"
    assert all(b == boxes[0] for b in boxes), "shared coordinate space across steps"
    # Connected anatomy primitives appear across the sequence
    all_items = [it for s in neuron for it in s["diagram"]["items"]]
    types = {it.get("t") for it in all_items}
    labels = {it.get("text") for it in all_items if it.get("t") == "label"}
    assert "curve" in types and "arrow" in types
    assert {"Nucleus", "Soma", "Dendrites", "Axon", "Myelin sheath", "Axon terminals"} <= labels

    lewis = sketch_demo_steps("lewis")
    assert lewis and any(
        it.get("t") == "dot" for s in lewis for it in (s.get("diagram") or {}).get("items") or []
    )

    offline = fallback_steps_for_question("Explain the neuron axon and myelin")
    assert offline[0].get("diagram", {}).get("type") == "sketch"

def test_progressive_keeps_duplicate_atom_labels_at_different_positions():
    """Water has two H labels — hygiene must not collapse them into one."""
    from live_tutor import ProgressiveVisualState

    state = ProgressiveVisualState()
    step = {
        "diagram": {
            "type": "sketch",
            "box": [100, 100, 800, 400],
            "items": [
                {"t": "label", "text": "H", "x": 35, "y": 55},
                {"t": "label", "text": "H", "x": 65, "y": 55},
                {"t": "label", "text": "1 e-", "x": 30, "y": 70},
                {"t": "label", "text": "1 e-", "x": 70, "y": 70},
            ],
        }
    }
    out = state.apply(step)
    labels = [it["text"] for it in out["diagram"]["items"] if it.get("t") == "label"]
    assert labels.count("H") == 2
    assert labels.count("1 e-") == 2
    # Re-emitting the same H at the same spot is still stripped.
    again = state.apply({
        "diagram": {
            "type": "sketch",
            "box": [100, 100, 800, 400],
            "items": [{"t": "label", "text": "H", "x": 35, "y": 55}],
        }
    })
    assert again.get("diagram") is None or not again["diagram"].get("items")
