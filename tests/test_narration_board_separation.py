"""Spoken narration must stay distinct from concise board writing."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT.parent) not in sys.path:
    sys.path.insert(0, str(ROOT))

from live_tutor import (  # type: ignore
    LIVE_TUTOR_SYSTEM_PROMPT,
    enforce_board_shorthand,
    fallback_steps_for_question,
    normalize_step,
    short_caption_from_narration,
)


def _line_text(line) -> str:
    return line if isinstance(line, str) else str((line or {}).get("text") or "")


def test_normalize_step_keeps_narration_separate_from_board():
    narration = (
        "Notice how the voltage leads the current here — that's the inductor "
        "insisting on a ninety-degree phase shift before the current can catch up."
    )
    step = normalize_step(
        {
            "narration": narration,
            "say": "Voltage leads current",
            "lines": [
                "V_L leads I by 90°",
                # Verbatim dump of speech should be stripped
                narration,
                {"text": "f0 = 1/(2π√LC)", "color": "red"},
            ],
        },
        index=0,
    )
    assert step is not None
    assert step["narration"].startswith("Notice how the voltage")
    assert step["say"] == "Voltage leads current"
    board = [_line_text(l) for l in step["lines"]]
    assert "V_L leads I by 90°" in board
    assert any("f0" in b for b in board)
    assert narration not in board
    assert all(len(_line_text(l)) <= 60 for l in step["lines"])


def test_legacy_say_becomes_narration_with_short_caption():
    step = normalize_step(
        {
            "say": (
                "Think of merge sort like sorting two already-sorted piles of homework: "
                "each level does about n work, and there are log n levels."
            ),
            "lines": ["_Merge Sort_", "T(n)=2T(n/2)+n", "==O(n log n)=="],
        },
        index=1,
    )
    assert step["narration"].startswith("Think of merge sort")
    assert len(step["say"]) < len(step["narration"])
    assert "Merge Sort" in " ".join(_line_text(l) for l in step["lines"])


def test_enforce_board_shorthand_drops_speech_dumps():
    narr = "A long spoken explanation about why resonance peaks near f0 and why the bandwidth matters for selectivity."
    lines = enforce_board_shorthand(
        narr,
        [
            "f0 = 1/(2π√LC)",
            narr,
            "Bandwidth ↔ selectivity",
        ],
    )
    texts = [_line_text(l) for l in lines]
    assert "f0 = 1/(2π√LC)" in texts
    assert narr not in texts


def test_fallback_lecture_has_distinct_voice_and_board():
    steps = fallback_steps_for_question("Explain how an RLC bandpass filter works")
    assert len(steps) >= 5
    for s in steps:
        narr = (s.get("narration") or s.get("say") or "").strip()
        lines = s.get("lines") or []
        assert narr, "every beat needs spoken narration"
        board = " ".join(_line_text(l) for l in lines)
        # Board should not equal the spoken paragraph
        assert board.strip().lower() != narr.strip().lower()
        if lines:
            assert all(len(_line_text(l)) <= 70 for l in lines)
    # Prompt itself teaches the separation rule
    pl = LIVE_TUTOR_SYSTEM_PROMPT.lower()
    assert "narration" in pl and "lines" in pl
    assert "never" in pl


def test_short_caption_helper():
    cap = short_caption_from_narration(
        "First sentence is the gist. Second sentence adds color and analogy."
    )
    assert cap.startswith("First sentence")
    assert "Second sentence" not in cap
