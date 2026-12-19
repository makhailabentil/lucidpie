"""Story pictures (v4 preview): plain lists, tables and cycles become colourful pictures drawn part by part."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import board_polish as bp  # noqa: E402
import story_figures as SF  # noqa: E402

AMEND = [["1", "Speech, religion, press"], ["2", "Right to bear arms"], ["3", "No quartering soldiers"],
         ["4", "No unreasonable searches"], ["5", "Rights in criminal cases"], ["6", "Fair, speedy trial"],
         ["7", "Jury in civil cases"], ["8", "No cruel punishment"], ["9", "Rights kept by people"],
         ["10", "Powers left to states"]]


def _units(fig):
    return [it["u"] for it in fig["items"] if it.get("t") == "unit"]


def _state(v4=True, q="q"):
    st = bp.new_stream_state()
    st["question"], st["fixes_v4"] = q, v4
    return st


def test_each_style_is_drawn_in_parts_with_icons_and_colour():
    loop = SF.upgrade({"type": "cycle", "stages": ["Evaporation", "Condensation", "Precipitation", "Collection"]})
    assert loop["kind"] == "loop" and _units(loop) == [0, 1, 2, 3]
    assert any(it.get("tint") for it in loop["items"])  # colour
    chain = SF.upgrade({"type": "steps", "items": ["Colonists taxed", "Protests grow", "War", "Independence"]})
    assert chain["kind"] == "chain" and _units(chain) == [0, 1, 2, 3]
    vs = SF.upgrade({"type": "table", "headers": ["Feature", "Mitosis", "Meiosis"],
                     "rows": [["Divisions", "1", "2"], ["Identical?", "yes", "no"]]})
    assert vs["kind"] == "versus" and _units(vs) == [0, 1, 2]
    mach = SF.upgrade({"type": "steps", "items": ["IN: sunlight, water and CO2", "Photosynthesis", "OUT: glucose + oxygen"]})
    assert mach["kind"] == "machine" and mach["unit_keys"] == ["sunlight", "water", "CO2", "Photosynthesis", "glucose", "oxygen"]
    cards = SF.upgrade({"type": "table", "headers": ["Amendment", "Protects"], "rows": AMEND[:4]})
    assert cards["kind"] == "cards" and _units(cards) == [0, 1, 2, 3]


def test_plain_maths_and_real_structures_keep_their_own_pictures():
    assert SF.upgrade({"type": "table", "headers": ["x", "y"], "rows": [["-2", "4"], ["-1", "1"], ["0", "0"]]}) is None
    few = {"type": "labeled_diagram", "center": "H2O", "parts": [{"label": "Bond"}, {"label": "Bond"}, {"label": "Lone pair"}, {"label": "Lone pair"}]}
    assert SF.upgrade(few) is None  # a structure with a few parts keeps its labelled drawing
    assert SF.upgrade({"type": "graph", "equation": "y = x^2"}) is None


def test_two_sides_go_side_by_side_and_names_with_meanings_become_cards():
    do = SF.upgrade({"type": "table", "headers": ["Do", "Avoid"], "rows": [["V4R ECG", "Nitroglycerin"], ["IV fluids", "Morphine"]]})
    assert do["kind"] == "versus"
    terms = SF.upgrade({"type": "table", "headers": ["Stage", "What changes"], "rows": [["Evaporation", "liquid to gas"], ["Condensation", "gas to liquid"]]})
    assert terms["kind"] == "cards"


def test_icons_match_whole_words_and_never_guess():
    assert SF.pick_icon("Speech, religion, press") == "speech"  # "religion" is not an "ion"
    assert SF.pick_icon("Condensation") == "cloud"
    assert SF.pick_icon("Inferior STEMI") == ""  # nothing fits: no random star


def test_the_pen_waits_for_each_part_to_be_named():
    loop = SF.upgrade({"type": "cycle", "stages": ["Evaporation", "Condensation", "Precipitation", "Collection"]})
    SF.unit_cues(loop, "First the sun heats the sea: evaporation. Then the vapour cools, condensation. "
                       "Precipitation falls as rain, and collection gathers it in lakes.")
    cues = loop["unit_cues"]
    assert list(cues) == ["0", "1", "2", "3"] and list(cues.values()) == sorted(cues.values())
    assert loop["cue_of"] > max(cues.values())


def test_a_long_set_is_spread_over_pictures_that_name_their_cards_and_count_up():
    raw = {"narration": "Here are all ten amendments in the Bill of Rights.", "lines": [{"kind": "heading", "text": "Bill of Rights"}],
           "visual": {"type": "table", "headers": ["Amendment", "Protects"], "rows": AMEND}}
    out = bp.polish_step(json.loads(json.dumps(raw)), _state(q="the 10 amendments in the bill of rights"))
    pics = [s["_math"] for s in out["_before"]] + [out["_math"]]
    assert all(p["kind"] == "cards" for p in pics) and len(pics) >= 2
    titles = [k.split(" ", 1)[0] for p in pics for k in p["unit_keys"]]
    assert titles == [r[0] for r in AMEND]  # every amendment, once, in order
    assert out["_before"][0]["narration"].startswith("Here are all ten") and out["_before"][0]["lines"]
    assert out["narration"].startswith("Next: Amendment") and "unit_cues" in out["_math"]
    # the "collected" dots: each picture shows all ten, with the earlier ones filled
    starts = [sum(1 for it in p["items"] if it.get("t") == "ellipse" and it.get("tint") == "green" and it.get("y") < 60) for p in pics]
    assert starts[-1] >= len(AMEND)


def test_students_keep_todays_pictures_until_v4_is_approved():
    raw = {"narration": "x", "lines": [], "visual": {"type": "cycle", "stages": ["A b", "C d", "E f"]}}
    out = bp.polish_step(json.loads(json.dumps(raw)), _state(v4=False))
    assert out.get("visual") and not out.get("_math")


def test_text_always_wraps_into_balanced_lines():
    assert SF.wrap("No unreasonable searches", 4.3, 288) == ["No unreasonable", "searches"]
    assert SF.wrap("Fair trial", 4.3, 288) == ["Fair trial"]


def test_a_picture_the_words_never_name_gets_a_short_tour():
    raw = {"narration": "The water cycle is the planet's recycling loop.", "lines": [],
           "visual": {"type": "cycle", "stages": ["Evaporation", "Condensation", "Precipitation", "Collection"]}}
    out = bp.polish_step(json.loads(json.dumps(raw)), _state(q="Explain the water cycle"))
    assert out["narration"].endswith("Round it goes: evaporation, condensation, precipitation, collection, and back to evaporation.")
    assert list(out["_math"]["unit_cues"]) == ["0", "1", "2", "3"]
    named = {"narration": "Evaporation lifts water, condensation makes clouds, precipitation brings rain, collection gathers it.",
             "lines": [], "visual": raw["visual"]}
    out2 = bp.polish_step(json.loads(json.dumps(named)), _state(q="Explain the water cycle"))
    assert "Round it goes" not in out2["narration"]  # already said: no tour
    m = SF.upgrade({"type": "steps", "items": ["IN: sunlight, water", "Photosynthesis", "OUT: glucose, oxygen"]})
    assert SF.tour(m) == "In go sunlight and water; photosynthesis turns them into glucose and oxygen."


def _v4_state():
    import board_polish as bp
    st = bp.new_stream_state()
    st["question"] = "q"
    st["fixes_v4"] = True
    return bp, st


def test_story_picture_drawn_once_then_circled():
    bp, state = _v4_state()
    chain = {"type": "steps", "items": ["Stock Market Crash", "Bank Failures", "Business Closures", "Mass Unemployment"]}
    first = bp.polish_step({"narration": "It was a chain reaction.", "lines": [], "visual": chain}, state)
    assert first["_math"]["id"] == "story1" and len(first["_math"]["boxes"]) == 4
    second = bp.polish_step({"narration": "Then business closures led to mass unemployment.", "lines": [], "visual": chain}, state)
    m = second["_math"]
    assert m["anchor"] == "story1" and m["pointing"] and "items" not in m
    assert m["unit_keys"] == ["Business Closures", "Mass Unemployment"]
    assert len(m["full"]) == len([i for i in first["_math"]["items"] if i.get("t") != "unit"]) + len(m["delta"])


def test_repeat_naming_nothing_adds_no_picture():
    bp, state = _v4_state()
    loop = {"type": "cycle", "stages": ["Evaporation", "Condensation", "Precipitation", "Collection"]}
    bp.polish_step({"narration": "Round and round it goes.", "lines": [], "visual": loop}, state)
    again = bp.polish_step({"narration": "So that is how water keeps moving.", "lines": [], "visual": loop}, state)
    assert again.get("_math") is None and again.get("visual") is None


def test_piece_of_timeline_circles_that_piece():
    bp, state = _v4_state()
    ev = [{"when": "1765", "label": "Stamp Act"}, {"when": "1770", "label": "Boston Massacre"},
          {"when": "1773", "label": "Boston Tea Party"}, {"when": "1775", "label": "Lexington and Concord"}]
    first = bp.polish_step({"narration": "The road to revolution.", "lines": [], "visual": {"type": "timeline", "events": ev}}, state)
    assert first["_math"]["kind"] == "timeline_story"
    part = bp.polish_step({"narration": "A protest over a tax.", "lines": [], "visual": {"type": "timeline", "events": ev[2:]}}, state)
    assert part["_math"]["anchor"] == "story1" and len(part["_math"]["unit_keys"]) == 2


def test_different_picture_is_new():
    bp, state = _v4_state()
    bp.polish_step({"narration": "x", "lines": [], "visual": {"type": "steps", "items": ["Alpha one", "Beta two", "Gamma three"]}}, state)
    other = bp.polish_step({"narration": "y", "lines": [], "visual": {"type": "steps", "items": ["Delta four", "Epsilon five", "Zeta six"]}}, state)
    assert other["_math"]["id"] == "story2"


def test_timeline_reads_in_date_order():
    import story_figures as SF
    fig = SF.upgrade({"type": "timeline", "events": [{"when": "1776", "label": "Declaration"}, {"when": "1765", "label": "Stamp Act"},
                                                     {"when": "1783", "label": "Treaty of Paris"}]})
    assert [k.split()[0] for k in fig["unit_keys"]] == ["1765", "1776", "1783"]


def test_whole_card_set_not_redrawn_for_recap():
    bp, state = _v4_state()
    parts = [{"label": f"Amendment {i}", "note": f"right number {i}"} for i in range(1, 11)]
    v = {"type": "labeled_diagram", "center": "Constitution", "parts": parts}
    first = bp.polish_step({"narration": "Here are all ten.", "lines": [], "visual": dict(v)}, state)
    assert first.get("_before")
    recap = bp.polish_step({"narration": "To sum up, all ten protect you.", "lines": [{"text": "10 rights"}], "visual": dict(v)}, state)
    assert recap.get("_math") is None and recap.get("visual") is None and not recap.get("_before")
    assert recap["lines"]


def test_recap_table_of_same_cards_not_redrawn():
    bp, state = _v4_state()
    notes = ["Speech, religion, press", "Right to bear arms", "No quartering of soldiers", "No unreasonable searches",
             "Rights in criminal cases", "Right to a speedy trial", "Jury trial in civil cases", "No cruel punishment"]
    parts = [{"label": f"Amendment {i}", "note": n} for i, n in enumerate(notes, 1)]
    bp.polish_step({"narration": "Here they are.", "lines": [], "visual": {"type": "labeled_diagram", "center": "C", "parts": parts}}, state)
    rows = [[str(i), n.replace("Right to a speedy trial", "Fair, speedy trial")] for i, n in enumerate(notes, 1)]
    recap = bp.polish_step({"narration": "Summary.", "lines": [{"text": "Summary"}],
                            "visual": {"type": "table", "headers": ["Amendment", "Protects"], "rows": rows}}, state)
    assert recap.get("_math") is None and recap.get("visual") is None and not recap.get("_before")


def test_every_chain_and_card_box_gets_a_corner_picture():
    import story_figures as SF
    chain = SF.chain([{"title": t} for t in ["Stock Market Crash", "Bank Failures", "Business Closures", "Mass Unemployment", "Zorbly thing"]])
    # each box: its outline, then at least one icon shape before its title
    curves_per_unit = []
    n = -1
    for it in chain["items"]:
        if it.get("t") == "unit":
            n += 1
            curves_per_unit.append(0)
        elif it.get("t") == "curve" and n >= 0:
            curves_per_unit[n] += 1
    assert all(c >= 1 for c in curves_per_unit), curves_per_unit
    u = set()
    picks = []
    for t in ["Stock Market Crash", "Bank Failures", "Business Closures", "Mass Unemployment", "Less Spending"]:
        p = SF.pick_icon(t, u)
        u.add(p)
        picks.append(p)
    assert len(set(picks)) == 5 and "" not in picks
    assert SF.pick_icon("work done by a force") == ""  # physics "work" is not a job
