import board_contract as bc


def test_note_target_must_be_written_in_the_line():
    assert bc.target_in_line("C6H12O6", "6CO2 + 6H2O -> C6H12O6 + 6O2")
    assert bc.target_in_line("(x, 0)", "x-int: (x,0)")
    assert not bc.target_in_line("glucose", "6CO2 + 6H2O -> C6H12O6 + 6O2")


def test_repair_lines_keeps_real_targets_and_drops_made_up_ones():
    out = bc.repair_lines([
        {"kind": "equation", "text": "F = ma = 12 N", "note": "net force", "note_to": "ma", "lead": "So"},
        {"kind": "text", "text": "x-int: (x, 0)", "note": "crosses x-axis", "note_to": "(y, 0)", "lead": "because"},
    ])
    assert out[0]["note_to"] == "ma" and out[0]["lead"] == "So"
    assert "note_to" not in out[1] and "lead" not in out[1]


def test_whole_line_target_is_just_a_side_note():
    out = bc.repair_lines([{"kind": "text", "text": "plug in x = 0", "note": "always", "note_to": "plug in x = 0"}])
    assert "note_to" not in out[0]


def test_brace_must_cover_two_or_more_real_lines():
    lines = ["a", "b", "c"]
    assert bc.repair_brace({"first": 0, "last": 2, "note": "in a 2.0 L flask"}, lines) == {"first": 0, "last": 2, "note": "in a 2.0 L flask"}
    assert bc.repair_brace({"first": 1, "last": 1, "note": "x"}, lines) is None
    assert bc.repair_brace({"first": 0, "last": 5, "note": "x"}, lines) is None
    assert bc.repair_brace({"first": 0, "last": 1, "note": ""}, lines) is None
