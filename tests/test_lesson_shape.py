import lesson_shape as ls

PRACTICE = {
    "kind": "practice",
    "example": {"title": "Example: 2x + 3 = 11", "say": "Watch this one.", "lines": ["2x = 11 - 3", "2x = 8", "x = 4"]},
    "your_turn": {"say": "Your turn! Try this.", "board": "Your turn: 3x + 2 = 14", "prompt": "Solve 3x + 2 = 14. What is x?",
                  "choices": ["4", "5", "12", "16/3"], "answer": "4", "solution_say": "Take away 2, then divide by 3.",
                  "solution_lines": ["3x = 14 - 2", "3x = 12", "x = 12 / 3", "12 / 3 = 4"]},
}


def test_adds_example_your_turn_and_solution_when_missing():
    lesson = [{"lines": [{"text": "Linear equations keep things balanced"}]},
              {"lines": ["Do the same to both sides"], "check_in": {"prompt": "What must stay balanced?"}}]
    add = ls.missing_steps(lesson, PRACTICE)
    assert [bool(s["check_in"]) for s in add] == [False, True, False]
    assert add[0]["lines"][0]["kind"] == "heading" and "Example" in add[0]["lines"][0]["text"]
    assert add[1]["check_in"]["answer"] == "4" and "Your turn" in add[1]["lines"][0]["text"]
    assert any("x = 12 / 3" == l["text"] for l in add[2]["lines"])


def test_only_your_turn_when_example_already_there():
    lesson = [{"lines": ["2x + 3 = 11", "x = 4"]}, {"check_in": {"prompt": "What did we do first?"}, "lines": []}]
    add = ls.missing_steps(lesson, PRACTICE)
    assert len(add) == 2 and add[0]["check_in"]


def test_nothing_when_lesson_already_has_the_shape():
    lesson = [{"lines": ["2x + 3 = 11", "x = 4"]},
              {"check_in": {"prompt": "Your turn: solve 5x - 1 = 9"}, "lines": []},
              {"lines": ["5x = 10", "x = 2"]}]
    assert ls.missing_steps(lesson, PRACTICE) == []


def test_wrong_arithmetic_adds_nothing():
    bad = {**PRACTICE, "your_turn": {**PRACTICE["your_turn"], "solution_lines": ["3x = 14 - 2", "14 - 2 = 11", "x = 4"]}}
    assert ls.missing_steps([{"lines": ["idea"]}], bad) == []


def test_concept_and_broken_plans_add_nothing():
    assert ls.missing_steps([{"lines": ["idea"]}], {"kind": "concept"}) == []
    assert ls.missing_steps([{"lines": ["idea"]}], None) == []
    broken = {**PRACTICE, "your_turn": {**PRACTICE["your_turn"], "answer": "7"}}  # answer not a choice
    assert ls.missing_steps([{"lines": ["idea"]}], broken) == []


def test_arithmetic_checker():
    assert ls.arithmetic_ok(["2 + 2 = 4", "x = 4", "12 / 3 = 4", "3^2 = 9"])
    assert not ls.arithmetic_ok(["7 * 8 = 54"])


def test_added_steps_pass_the_board_contract():
    import board_contract as bc
    add = ls.missing_steps([{"lines": ["idea"]}], PRACTICE)
    for i, raw in enumerate(add):
        st = bc.to_engine_step(raw, i, question="Solve 2x + 3 = 11")
        assert st, raw
