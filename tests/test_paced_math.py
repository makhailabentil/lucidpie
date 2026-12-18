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
        # a move goes down with what it leaves (−7 and 3x = 15 together); the step that only repeats it writes nothing
        assert parts(out)[:5] == [(0, 1), (1, 3), (None, None), (3, 5), (None, None)]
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
    assert parts(out) == [(0, 1), (1, 3), (3, 5), (None, None)]


def test_aside_waits_then_new_problem_flushes():
    raws = [{"narration": "Solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]},
            {"narration": "Remember, whatever you do to one side, you do to the other.", "lines": [{"text": "same move both sides"}]},
            {"narration": "Subtract 7 from both sides.", "lines": []},
            {"narration": "Your turn: solve 2y + 1 = 9.", "lines": [{"text": "2y + 1 = 9"}]}]
    out, st = run_stream(raws)
    assert parts(out)[:3] == [(0, 1), (None, None), (1, 3)]
    assert out[3]["_math"]["from"] == 3 and out[3]["_math"]["upto"] == 5  # the rest, before the new problem


def test_stream_end_writes_the_rest():
    out, st = run_stream(SAMPLE[:2])
    tail = bp.flush_paced(st)
    assert tail["_math"]["from"] == 3 and tail["_math"]["upto"] == 5
    assert "x equals 5" in tail["narration"]


def test_batch_end_flush_without_room_puts_it_back_whole():
    raws = SAMPLE[:1]
    out = bp.polish_lesson(raws)["steps"]
    assert out[0]["_math"].get("upto") is None and out[0]["_math"].get("id") is None


def test_plan_sentence_waits_for_the_doing_sentence():
    raws = [{"narration": "Let's solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]},
            {"narration": "First, subtract 7 from both sides.", "lines": []},
            {"narration": "Simplifying gives us 3x = 15. The next step is to isolate x by dividing both sides by 3.",
             "lines": []},
            {"narration": "Let's divide both sides by 3. This will give us x = 5.", "lines": []},
            {"narration": "So x = 5.", "lines": []}]
    out, _ = run_stream(raws)
    assert parts(out) == [(0, 1), (1, 3), (None, None), (3, 5), (None, None)]


def test_numbered_recap_line_is_not_new_math():
    raws = SAMPLE[:5] + [{"narration": "To recap the steps.", "lines": [{"text": "1. Subtract 7: 3x + 7 - 7 = 22 - 7"},
                                                                     {"text": "2. 3x = 15"}, {"text": "3. x = 5"}]}]
    out, st = run_stream(raws)
    assert not out[5].get("_math") and bp.flush_paced(st) is None


def test_new_problem_with_the_same_answer_is_its_own_problem():
    raws = SAMPLE[:5] + [{"narration": "Your turn: subtract 5 from both sides, then divide by 3.",
                          "lines": [{"text": "3x + 5 = 20"}]}]
    out, _ = run_stream(raws)
    assert out[5]["_math"]["rows"][0]["eq"] == "3x + 5 = 20"


def test_letter_on_the_right_stays_on_the_right():
    raws = [{"narration": "The fare gives us 17 = 3 + 2m.", "lines": [{"text": "17 = 3 + 2m"}]},
            {"narration": "Subtract 3 from both sides, so 14 = 2m.", "lines": []},
            {"narration": "Divide both sides by 2: m = 7.", "lines": []}]
    out, st = run_stream(raws)
    assert [r["eq"] for r in out[0]["_math"]["rows"]] == ["17 = 3 + 2m", "14 = 2m", "7 = m"]
    assert parts(out) == [(0, 1), (1, 3), (3, 5)] and "pending_solve" not in st


def test_problem_said_out_loud_is_written_as_it_is_said():
    raws = [{"narration": "Let's start by solving the equation x/3 + 2 = 7. The goal is to isolate x.", "lines": []},
            {"narration": "To eliminate the 2, subtract 2 from both sides.", "lines": [{"text": "x/3 = 5"}]},
            {"narration": "Multiplying both sides by 3 gives x = 15.", "lines": []}]
    out, st = run_stream(raws)
    assert out[0]["_math"]["rows"][0]["eq"] == "x/3 + 2 = 7"
    assert parts(out) == [(0, 1), (1, 3), (3, 5)] and not out[1]["lines"]


def test_quick_check_step_writes_its_moves_but_not_its_answer():
    base = SAMPLE[:4]
    other = {"narration": "We find that x = 5. Quick check: what was the first step?", "lines": [{"text": "x = 5"}],
             "check_in": {"prompt": "What was the first step?", "choices": ["Subtract 7", "Divide by 3"], "answer": "Subtract 7"}}
    out, st = run_stream(base + [other])
    assert not out[4].get("_math") and not out[4]["lines"]  # x = 5 is already down (and circled): not again
    asks = {"narration": "Divide both sides by 3. What is x?", "lines": [],
            "check_in": {"prompt": "What is x?", "choices": ["3", "5", "15"], "answer": "5"}}
    out, st = run_stream(base[:3] + [asks])
    assert out[3]["_math"]["upto"] == 4  # the ÷3 goes down, the x = 5 waits for the answer


def test_quick_check_answer_comes_from_the_math():
    raw = {"narration": "Your turn!", "lines": [],
           "check_in": {"prompt": "Solve 3(2x + 2) - 5 = 4x + 1. What is x?", "choices": [], "answer": "x = 1"}}
    out = bp.polish_step(raw, bp.new_stream_state())
    assert out["check_in"]["answer"] == "x = 0"
    raw["check_in"] = {"prompt": "Solve 2x + 1 = 9", "choices": ["3", "4", "5"], "answer": "5"}
    assert bp.polish_step(raw, bp.new_stream_state())["check_in"]["answer"] == "4"


def test_x_used_as_times_is_not_solved():
    import math_work as mw
    assert mw.solve_steps("13 x 6 = 78") is None
    assert mw.solve_steps("3x + 6 = 78") is not None
    out, st = run_stream([{"narration": "13 goes into 84 six times.", "lines": [{"text": "13 x 6 = 78"}]}])
    assert not out[0].get("_math") and [ln["text"] for ln in out[0]["lines"]] == ["13 x 6 = 78"]


def test_pen_waits_for_the_word_that_says_the_move():
    raws = [{"narration": "Let's solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]},
            {"narration": "First, we need to eliminate the constant on the left side. We can do this by subtracting 7 "
                          "from both sides of the equation.", "lines": []},
            {"narration": "Subtract 7 from both sides.", "lines": []}]
    out, _ = run_stream(raws[:2])
    m = out[1]["_math"]
    words = out[1]["narration"].split()
    # the move waits for "subtracting"; its result is said as it goes down ("That leaves 3x = 15.")
    assert words[m["unit_cues"]["1"]] == "subtracting" and m["cue_of"] == len(words)
    assert "That leaves 3x = 15." in out[1]["narration"] and words[m["unit_cues"]["2"]] == "3x"
    out, _ = run_stream([raws[0], raws[2]])
    assert "1" not in (out[1]["_math"].get("unit_cues") or {})  # said right away: the pen starts with the voice


def test_questions_come_before_the_pen():
    raws = [{"narration": "Let's solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]},
            {"narration": "How do we get rid of the plus 7? We subtract 7 from both sides. 22 minus 7 is 15.",
             "lines": []}]
    out, _ = run_stream(raws)
    m, words = out[1]["_math"], out[1]["narration"].split()
    assert words[m["unit_cues"]["1"]] == "subtract"  # not the question's "get rid of the plus 7"
    assert words[m["unit_cues"]["2"]] == "is" and "That leaves" not in out[1]["narration"]


def test_gloss_once_per_word_never_on_a_quick_check():
    st = bp.new_stream_state()
    a = bp.polish_step({"narration": "Let's solve 7 - 2x = 15.", "lines": [{"text": "7 - 2x = 15"}]}, st)
    b = bp.polish_step({"narration": "First, we need to eliminate the constant on the left. Subtract 7.", "lines": []}, st)
    c = bp.polish_step({"narration": "The constant is gone now.", "lines": []}, st)
    q = bp.polish_step({"narration": "What is the coefficient?", "lines": [],
                        "check_in": {"prompt": "What is the coefficient?", "choices": ["-2", "7"], "answer": "-2"}}, st)
    assert b["_gloss"]["text"].startswith("constant:") and b["_gloss"]["to"] == "7"
    assert "_gloss" not in c and "_gloss" not in q and "_gloss" not in a


def test_constant_gloss_points_at_the_row_the_move_acts_on():
    st = bp.new_stream_state()
    bp.polish_step({"narration": "Let's solve 7 - 2x = 15.", "lines": [{"text": "7 - 2x = 15"}]}, st)
    b = bp.polish_step({"narration": "First, we want to eliminate the constant term. Subtract 7 from both sides, "
                                     "so -2x = 8.", "lines": []}, st)
    assert b["_math"]["upto"] == 3 and b["_gloss"]["to"] == "7"


def test_equation_lesson_writes_the_problem_not_a_flow_and_labels_its_parts():
    st = bp.new_stream_state()
    st["question"] = "Solve 3x + 7 = 22 step by step"
    a = bp.polish_step({"narration": "Let's start solving the equation 3x + 7 = 22. The goal is to isolate x. "
                                     "This process is essential in algebra.", "lines": [],
                        "visual": {"type": "flow", "boxes": ["Identify the equation", "Isolate x", "Find x"]}}, st)
    assert a.get("visual") is None and a["_math"]["rows"][0]["eq"] == "3x + 7 = 22"
    assert [p["text"] for p in a["_gloss"]["parts"]] == ["coefficient", "variable", "constant"]
    assert "essential" not in a["narration"]


def test_your_turn_working_is_written_as_it_is_explained():
    st = bp.new_stream_state()
    q = bp.polish_step({"narration": "Your turn!", "lines": [{"text": "_Your turn: 3x + 5 = 20_"}],
                        "check_in": {"prompt": "Solve 3x + 5 = 20. What is x?", "choices": ["5", "3"], "answer": "5"}}, st)
    s = bp.polish_step({"narration": "First, subtract 5 from both sides, then divide by 3.", "lines": []}, st)
    assert s["_math"]["rows"][0]["eq"] == "3x + 5 = 20" and s["_math"].get("upto", 5) >= 4


def test_filler_and_repeats_are_trimmed():
    st = bp.new_stream_state()
    a = bp.polish_step({"narration": "Whatever you do to one side, you must do to the other. Subtract 7.", "lines": []}, st)
    b = bp.polish_step({"narration": "Now divide by 3. Remember, whatever you do to one side, you must do to the other. "
                                     "This step is crucial because it isolates x.", "lines": []}, st)
    assert b["narration"] == "Now divide by 3."


def test_equals_line_joins_and_action_notes_drop():
    import board_polish as bp
    st = bp.new_stream_state()
    o = bp.polish_step({"narration": "Check", "lines": [
        {"text": "3(5) + 7 = 15 + 7", "note": "Calculating left side."}, {"text": "= 22"}]}, st)
    assert len(o["lines"]) == 1
    assert bp._text(o["lines"][0]).startswith("3(5) + 7 = 15 + 7 = ")
    assert not o["lines"][0].get("note")


def _lesson(raws, q="Solve 3x + 7 = 22"):
    st = bp.new_stream_state()
    st["question"] = q
    out = []
    for r in raws:
        p = bp.polish_step(r, st)
        out.extend(p.pop("_before", None) or [])
        out.append(p)
    return out


def test_balance_first_then_symbols_and_moves_tied_to_it():
    out = _lesson([
        {"narration": "Let's solve 3x + 7 = 22. Think of it like a balancing scale.", "lines": [{"text": "3x + 7 = 22"}]},
        {"narration": "First, we need to eliminate the constant. We can do this by subtracting 7 from both sides.",
         "lines": []},
        {"narration": "Now we have 3x = 15. Divide both sides by 3.", "lines": []},
    ])
    assert out[0]["_math"]["type"] == "figure" and out[0]["_math"]["kind"] == "balance"
    assert "3 bags" in out[0]["narration"] and "22 blocks" in out[0]["narration"]
    assert "scale" not in out[1]["narration"] and out[1]["narration"].startswith("Now let's write")
    assert out[2]["narration"].startswith("What's in the way of getting x alone? The plus 7.")
    assert "7 blocks off each side" in out[2]["narration"]
    assert out[3]["narration"].startswith("Now we have 3x = 15. 3x means 3 times x. How do we undo times 3?")
    for o in out[1:]:  # every pen cue still points at the word that says the move
        m = o.get("_math") or {}
        if "cue_word" in m:
            assert m["cue_of"] == len(bp._spoken(o["narration"]).split())


def test_no_picture_for_equations_a_balance_cannot_show():
    out = _lesson([{"narration": "Let's solve 7 - 2x = 15.", "lines": [{"text": "7 - 2x = 15"}]}], q="Solve 7 - 2x = 15")
    assert all((o.get("_math") or {}).get("type") != "figure" for o in out)


def test_tutor_talks_not_reads():
    assert bp.conversational("Let us check. We will see that it is 5. In order to do this we do not guess.") == \
        "Let's check. We'll see that it's 5. To do this we don't guess."


def test_returning_student_skips_the_picture_and_labels():
    st = bp.new_stream_state()
    st["question"], st["familiar"] = "Solve 3x + 7 = 22", {"balance", "parts"}
    p = bp.polish_step({"narration": "Let's solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]}, st)
    assert not p.get("_before") and not p.get("_gloss")
    assert p["narration"].startswith("You've seen how a balance works")


def test_picture_step_opens_the_lesson():
    out = _lesson([{"narration": "Let's solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]}])
    assert out[0]["narration"].startswith("Let's solve 3x + 7 = 22 together. First, a picture: a balance.")


def test_beats_between_ideas():
    out = _lesson([
        {"narration": "Let's solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]},
        {"narration": "Subtract 7 from both sides.", "lines": []},
        {"narration": "Divide both sides by 3, so x = 5.", "lines": []},
        {"narration": "We found x = 5.", "lines": []},
        {"narration": "Your turn! Solve 2x + 1 = 9.", "lines": [{"text": "Your turn: 2x + 1 = 9"}]},
    ])
    beats = [o.get("beat") for o in out]
    assert beats[0] is None and beats[2] == 0.4   # nothing before the opening; a breath between moves
    assert beats[4] == 1.0 and beats[5] == 1.2    # the answer lands; then a breath before the student's turn


def test_recap_points_back_once():
    out = _lesson([
        {"narration": "Let's solve 3x + 7 = 22.", "lines": [{"text": "3x + 7 = 22"}]},
        {"narration": "Subtract 7 from both sides.", "lines": []},
        {"narration": "Divide by 3, so x = 5.", "lines": []},
        {"narration": "Let's recap the steps we took.",
         "lines": [{"text": "Steps: Subtract, Divide, Verify"}, {"text": "1. Start: 3x + 7 = 22"},
                   {"text": "2. Subtract 7: 3x = 15"}, {"text": "3. Divide by 3: x = 5"}],
         "visual": {"type": "flow", "boxes": ["Start: 3x + 7 = 22", "Subtract 7: 3x = 15", "Divide by 3: x = 5"]}},
    ])
    last = out[-1]
    assert [bp._text(x) for x in last["lines"]] == ["Steps: Subtract, Divide, Verify"] and not last.get("visual")


def test_a_recap_of_new_ideas_keeps_one_list():
    st = bp.new_stream_state()
    p = bp.polish_step({"narration": "To recap.", "lines": [{"text": "1. Light in"}, {"text": "2. Sugar out"}],
                        "visual": {"type": "flow", "boxes": ["Light in", "Sugar out"]}}, st)
    assert len(p["lines"]) == 2 and not p.get("visual")  # the same list twice: written once


def test_ask_slot_is_said_first_in_any_subject():
    import board_contract as bc
    r = {"ask": {"question": "Where does the oxygen come from", "answer": "From the water"},
         "narration": "Plants split water using light.", "lines": ["H2O -> O2"]}
    p = bp.polish_step(r, bp.new_stream_state())
    assert p["narration"].startswith("Where does the oxygen come from? From the water. Plants")
    assert bc.to_engine_step(p, 0)["narration"].count("Where does the oxygen") == 1
    qc = {"ask": {"question": "What is x?", "answer": "5"}, "narration": "Pick one.",
          "check_in": {"prompt": "What is x?", "choices": ["5", "6"], "answer": "5"}}
    assert "What is x? 5" not in bp.polish_step(qc, bp.new_stream_state())["narration"]


def test_never_points_at_a_missing_picture():
    st = bp.new_stream_state()
    p = bp.polish_step({"narration": "Picture a seesaw. As you can see in the diagram, both sides match. "
                                     "So we keep it level.", "lines": []}, st)
    assert p["narration"] == "Think of a seesaw. So we keep it level."
    st2 = bp.new_stream_state()
    bp.polish_step({"narration": "Here is the heart.", "lines": [],
                    "visual": {"type": "sketch", "subject": "heart", "parts": [], "arrows": [], "highlight": [], "zoom": ""}}, st2)
    q = bp.polish_step({"narration": "As you can see in the diagram, blood enters here.", "lines": []}, st2)
    assert "As you can see" in q["narration"]  # the picture is on the board from the last step


def test_long_plain_writing_becomes_a_picture():
    st = bp.new_stream_state()
    bp.polish_step({"narration": "a", "lines": [{"text": "Rome grew too big"}, {"text": "Taxes rose"}]}, st)
    p = bp.polish_step({"narration": "b", "lines": [{"text": "Armies split"}, {"text": "Invasions came"}]}, st)
    assert p["visual"] == {"type": "steps", "items": ["Armies split", "Invasions came"]} and not p["lines"]


def test_arithmetic_is_checked_on_the_board_and_in_speech():
    import live_tutor as lt
    import board_contract as bc
    assert lt.correct_equation_text("4*7 + 5*9 + 6*11 = 122") == "4*7 + 5*9 + 6*11 = 139"  # * is times, not markdown
    assert lt.correct_equation_text("0.009 / 0.099 ≈ 0.909") == "0.009 / 0.099 ≈ 0.091"
    assert lt.correct_equation_text("10% of 30,000 = 4,000") == "10% of 30,000 = 3,000"
    assert lt.correct_equation_text("Speed = 120 / 3 = 50 km/h") == "Speed = 120 / 3 = 40 km/h"
    assert lt.correct_equation_text("7.5 / 9.8 = 0.77") == "7.5 / 9.8 = 0.77"  # rounded is fine
    for ok in ("x = 5", "F = 20 N", "Fraction = part/whole", "6x - 4x = -7 + 3"):
        assert lt.correct_equation_text(ok) == ok
    assert lt.correct_spoken_arithmetic("So 22 minus 7 is 14.") == "So 22 minus 7 is 15."
    e = bc.to_engine_step({"narration": "The first element is 122.", "lines": ["4 × 7 + 5 × 9 + 6 × 11 = 122"]}, 0)
    assert e["lines"] == ["4 × 7 + 5 × 9 + 6 × 11 = 139"] and "139" in e["narration"]
