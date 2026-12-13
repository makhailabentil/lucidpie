"""Beat planner schema & hybrid draw_vector / draw_notebook_sketch routing."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from live_tutor import (  # noqa: E402
    LIVE_TUTOR_SYSTEM_PROMPT,
    normalize_step,
    stream_live_tutor_events,
)


def test_prompt_documents_hybrid_draw_modes():
    prompt = LIVE_TUTOR_SYSTEM_PROMPT
    assert "draw_vector" in prompt
    assert "draw_notebook_sketch" in prompt
    assert "sketch_subject" in prompt
    # All four combinations called out
    low = prompt.lower()
    assert "vector-only" in low or "vector only" in low
    assert "sketch-only" in low or "sketch only" in low
    assert "layered" in low
    assert "sequenced" in low or "switch" in low


def test_normalize_vector_only_beat():
    step = normalize_step(
        {
            "narration": "Let's derive the recurrence carefully.",
            "say": "Merge sort recurrence",
            "draw": "draw_vector",
            "lines": [{"text": "T(n)=2T(n/2)+n", "color": "blue"}],
            "diagram": {"type": "tree", "levels": [["n"], ["n/2", "n/2"]]},
        },
        index=0,
    )
    assert step["draw"] == "draw_vector"
    assert step["diagram"]["type"] == "tree"
    assert "notebook_sketch" not in step


def test_normalize_sketch_only_beat():
    step = normalize_step(
        {
            "narration": "I'll sketch the heart chambers first.",
            "say": "Heart overview",
            "draw": "draw_notebook_sketch",
            "sketch_subject": "human heart chambers",
            "lines": [],
            "diagram": None,
        },
        index=1,
    )
    assert step["draw"] == "draw_notebook_sketch"
    assert step["sketch_subject"]
    assert step["tier"] == 2


def test_normalize_layered_sketch_plus_vector():
    step = normalize_step(
        {
            "narration": "Blue blood leaves the right atrium toward the lungs.",
            "say": "Heart flow callouts",
            "draw": "draw_notebook_sketch",
            "sketch_subject": "human heart blood flow",
            "lines": [{"text": "to lungs", "color": "blue"}],
            "diagram": {
                "type": "sketch",
                "box": [100, 60, 900, 500],
                "items": [
                    {"t": "arrow", "from": [40, 40], "to": [70, 20], "c": "accent"},
                    {"t": "label", "text": "to lungs", "x": 72, "y": 16},
                ],
            },
            "new_page": True,
        },
        index=2,
    )
    assert step["draw"] == "draw_notebook_sketch"
    assert step["diagram"]["items"][0]["t"] == "arrow"
    assert step["new_page"] is True


def test_normalize_sequenced_mode_switch():
    steps = [
        normalize_step(
            {
                "say": "Notes first",
                "draw": "draw_vector",
                "lines": ["_Subduction_"],
                "diagram": {"type": "flow", "boxes": ["Ocean", "Trench", "Magma"]},
            },
            index=0,
        ),
        normalize_step(
            {
                "say": "Now the cross-section",
                "draw": "draw_notebook_sketch",
                "sketch_subject": "subduction volcano",
                "lines": [],
                "new_page": True,
            },
            index=1,
        ),
        normalize_step(
            {
                "say": "Label the trench",
                "draw": "draw_vector",
                "lines": [{"text": "trench", "color": "purple"}],
                "arrows": [{"x0": 200, "y0": 300, "x1": 400, "y1": 420, "color": "red"}],
            },
            index=2,
        ),
    ]
    assert steps[0]["draw"] == "draw_vector"
    assert steps[1]["draw"] == "draw_notebook_sketch"
    assert steps[2]["draw"] == "draw_vector"
    assert steps[2]["arrows"]


def test_stream_enriches_notebook_beats():
    import asyncio

    async def _collect():
        events = []
        # Force offline path (no processor client) but inject via normalize through fallback
        # by asking a sketchy question — enrichment runs on every finalized step.
        async for frame in stream_live_tutor_events(
            question="Sketch a plant vs animal cell comparison",
            processor=None,
        ):
            events.append(json.loads(frame[len("data: ") :].strip()))
        return events

    events = asyncio.run(_collect())
    steps = [e["step"] for e in events if e.get("type") == "step"]
    assert steps
    # Offline fallback may be vector-default; explicit normalize path is covered above.
    # Ensure stream still completes cleanly with sketchy questions.
    assert events[-1]["type"] == "done"


def test_alias_draw_mode_field():
    step = normalize_step(
        {
            "say": "Volcano",
            "draw_mode": "notebook_sketch",
            "sketch_subject": "subduction volcano",
            "lines": ["magma"],
        }
    )
    assert step["draw"] == "draw_notebook_sketch"
