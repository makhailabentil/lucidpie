"""Worked problems are written as the tutor says each move, and a Quick Check never shows its answer."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import board_polish as bp  # noqa: E402

SAMPLE = [
    {"narration": "Let's solve 3x + 7 = 22. The goal is to get x by itself.", "lines": [{"text": "3x + 7 = 22"}]},
    {"narration": "First, subtract 7 from both sides.", "lines": [{"text": "3x + 7 - 7 = 22 - 7"}]},
    {"narration": "Simplify to find 3x = 15.", "lines": [{"text": "3x = 15"}]},
    {"narration": "Now divide both sides by 3.", "lines": [{"text": "3x/3 = 15/3"}]},
    {"narration": "So x = 5.", "lines": [{"text": "x = 5"}]},
    {"narration": "Quick check: what is the left side when x = 5?", "lines": [{"text": "3(5) + 7 = 22"}],
     "check_in": {"prompt": "What is the left side when x = 5?", "choices": ["15", "22", "12"], "answer": "22"}},
]


def parts(steps):
    out = []
    for s in steps:
        m = s.get("_math") or {}
        out.append((m.get("from", 0) if m else None, m.get("upto", 5 if m and "rows" in m else None) if m else None))
    return out


def run_stream(raws):
    st = bp.new_stream_state()
    out = [bp.polish_step(r, st) for r in raws]
    return out, st


def test_each_step_writes_what_it_says():
    for out in (run_stream(SAMPLE)[0], bp.polish_lesson(SAMPLE)["steps"]):
        assert parts(out)[:5] == [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5)]
        assert all(not s["lines"] for s in out[:5])  # the block writes them, nothing twice


def test_quick_check_hides_its_answer():
    for out in (run_stream(SAMPLE)[0], bp.polish_lesson(SAMPLE)["steps"]):
        assert [ln["text"] for ln in out[5]["lines"]] == ["3(5) + 7 = ?"]


def test_quick_check_answer_line_dropped_when_not_at_end():
    raw = {"narration": "Which is the answer?", "lines": [{"text": "x = 4 works"}, {"text": "Try each one"}],
           "check_in": {"prompt": "What is x?", "choices": ["x = 3", "x = 4"], "answer": "x = 4"}}
    out = bp.polish_step(raw, bp.new_stream_state())
    assert [ln["text"] for ln in out["lines"]] == ["Try each one"]


def test_whole_problem_on_one_step_when_it_says_every_move():
    raws = [{"narration": "Subtract 7 from both sides to get 3x = 15, then divide by 3: x = 5.",
             "lines": [{"text": "3x + 7 = 22"}]}]
    out, st = run_stream(raws)
    assert out[0]["_math"].get("upto") is None and "pending_solve" not in st


def test_moves_in_words_and_number_words():
    raws = [{"narration": "Here is our equation.", "lines": [{"text": "2x - 4 = 10"}]},
            {"narration": "Add four to each side, so two x equals fourteen.", "lines": []},
            {"narration": "Then we undo the times 2.", "lines": []},
            {"narration": "And x is 7.", "lines": []}]
    out, st = run_stream(raws)
    assert parts(out) == [(0, 1), (1, 3), (3, 4), (4, 5)]


def test_aside_waits_then_new_problem_flushes():
    raws = [{"narration": "Solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]},
            {"narration": "Remember, whatever you do to one side, you do to the other.", "lines": [{"text": "same move both sides"}]},
            {"narration": "Subtract 7 from both sides.", "lines": []},
            {"narration": "Your turn: solve 2y + 1 = 9.", "lines": [{"text": "2y + 1 = 9"}]}]
    out, st = run_stream(raws)
    assert parts(out)[:3] == [(0, 1), (None, None), (1, 2)]
    assert out[3]["_math"]["from"] == 2 and out[3]["_math"]["upto"] == 5  # the rest, before the new problem


def test_stream_end_writes_the_rest():
    out, st = run_stream(SAMPLE[:2])
    tail = bp.flush_paced(st)
    assert tail["_math"]["from"] == 2 and tail["_math"]["upto"] == 5
    assert "x equals 5" in tail["narration"]


def test_batch_end_flush_without_room_puts_it_back_whole():
    raws = SAMPLE[:1]
    out = bp.polish_lesson(raws)["steps"]
    assert out[0]["_math"].get("upto") is None and out[0]["_math"].get("id") is None
