"""v4 preview: pages with room to breathe, no copy-pictures, a few drawings per lesson, complete lists."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("LUCIDPIE_SKETCH_CACHE_DIR", tempfile.mkdtemp(prefix="lp_sketch_"))

import board_contract as BC  # noqa: E402
import board_polish as bp  # noqa: E402
import lesson_eval as le  # noqa: E402

AMENDMENTS = [["1", "Speech, religion, press"], ["2", "Bear arms"], ["3", "No quartering soldiers"],
              ["4", "No unreasonable searches"], ["5", "Rights in criminal cases"], ["6", "Fair, speedy trial"],
              ["7", "Jury in civil cases"], ["8", "No cruel punishment"], ["9", "Rights kept by people"],
              ["10", "Powers left to states"]]


def _state(v4: bool = True):
    st = bp.new_stream_state()
    st["question"] = "the 10 amendments in the bill of rights"
    st["fixes_v4"] = v4
    return st


def test_a_picture_that_only_repeats_the_line_is_dropped():
    raw = {"narration": "Citrate gets rearranged into isocitrate, ready for the next step.",
           "lines": [{"text": "Citrate -> Isocitrate (isomerization)"}],
           "visual": {"type": "cycle", "stages": ["Citrate", "Isocitrate"]}}
    out = bp.polish_step(raw, _state())
    assert not out.get("visual") and out["lines"]
    # A real picture (says more than the line) stays.
    raw2 = dict(raw, visual={"type": "cycle", "stages": ["Citrate", "Isocitrate", "Ketoglutarate", "Succinate"]})
    out2 = bp.polish_step(raw2, _state())
    assert (out2.get("_math") or {}).get("kind") == "loop"  # v4: the real cycle stays, drawn as a story loop
    # Students' current rules (not v4) are unchanged until approved.
    assert bp.polish_step(raw, _state(v4=False)).get("visual")


def test_a_long_list_is_split_over_two_pictures_never_cut():
    # A wide table (no story style fits 3 columns x 10 rows) is split over two pictures, never cut at 6.
    rows = [[r[0], r[1], "yes"] for r in AMENDMENTS]
    raw = {"narration": "Let's put all ten amendments in one table so you see the whole Bill of Rights.",
           "lines": [{"text": "Bill of Rights = first 10 amendments"}],
           "visual": {"type": "table", "headers": ["Amendment", "Protects", "Still used"], "rows": rows}}
    out = bp.polish_step(raw, _state())
    first = out["_before"][0]
    assert first["narration"].startswith("Let's put all ten") and first["lines"]
    assert first["visual"]["rows"] + out["visual"]["rows"] == rows
    assert all(len(p["visual"]["rows"]) <= 6 for p in (first, out))
    assert out["narration"] == "And the rest, 6 to 10." and out["lines"] == []
    for part in (first, out):
        eng = BC.to_engine_step(part, 0, question=_state()["question"])
        assert eng["diagram"]["type"] == "table" and len(eng["diagram"]["rows"]) == len(part["visual"]["rows"])


def test_too_many_labelled_parts_become_a_complete_set_of_cards():
    parts = [{"label": f"Amendment {r[0]}", "note": r[1]} for r in AMENDMENTS]
    raw = {"narration": "Here's the Constitution with its ten amendments around it.", "lines": [],
           "visual": {"type": "labeled_diagram", "center": "U.S. Constitution", "parts": parts}}
    out = bp.polish_step(raw, _state())
    pics = [s["_math"] for s in out.get("_before") or []] + [out["_math"]]
    got = [k.split(" ", 1)[0] for p in pics for k in p["unit_keys"]]
    assert all(p["kind"] == "cards" for p in pics) and got == [r[0] for r in AMENDMENTS]


def test_a_quick_check_step_is_never_split():
    raw = {"narration": "Which amendment protects a fair trial?", "lines": [],
           "check_in": {"prompt": "Which amendment protects a fair trial?", "choices": ["1st", "6th"], "answer": "6th"},
           "visual": {"type": "table", "headers": ["A", "B"], "rows": AMENDMENTS}}
    out = bp.polish_step(raw, _state())
    assert not out.get("_before")


def test_at_most_two_new_drawings_then_clean_diagrams(monkeypatch):
    SP, SL = BC._pipeline()
    drawn = []
    monkeypatch.setattr(SL, "match_topic", lambda *_: None)
    monkeypatch.setattr(SP, "figure_for", lambda payload, **kw: {"type": "figure", "kind": "notebook_sketch",
                                                                   "items": [], "of": payload["subject"]})
    state = {"max_drawings": 2, "resolver": lambda subject, q: drawn.append(subject) or {"subject": subject}}
    q = "how do the kidneys filter blood"
    parts = [{"label": "cortex"}, {"label": "medulla"}]
    a = BC.compile_notebook({"subject": "kidney anatomy", "parts": parts}, q, state)
    b = BC.compile_notebook({"subject": "nephron", "parts": parts}, q, state)
    c = BC.compile_notebook({"subject": "glomerulus filtration", "parts": parts}, q, state)
    d = BC.compile_notebook({"subject": "nephron tubules", "parts": parts}, q, state)
    assert drawn == ["kidney anatomy", "nephron"]  # only two paid drawings
    assert a["of"] == "kidney anatomy" and b["of"] == "nephron"
    assert c["type"] == "labeled_diagram"  # third new subject: a free, smaller diagram of its parts
    assert d.get("of") == "nephron"  # same thing named differently: the existing drawing is reused
    # "structure" alone doesn't make two drawings the same thing: a cell gets its own drawing, not the nephron's.
    e = BC.compile_notebook({"subject": "cell structure", "parts": parts}, q, dict(state, sketch_payloads={"nephron structure": {"subject": "x"}}))
    assert e["of"] == "cell structure"


def test_without_the_limit_lessons_draw_as_before(monkeypatch):
    SP, SL = BC._pipeline()
    drawn = []
    monkeypatch.setattr(SL, "match_topic", lambda *_: None)
    monkeypatch.setattr(SP, "figure_for", lambda payload, **kw: {"type": "figure", "items": [], "of": payload["subject"]})
    state = {"resolver": lambda subject, q: drawn.append(subject) or {"subject": subject}}
    for s in ("kidney anatomy", "nephron", "glomerulus filtration"):
        BC.compile_notebook({"subject": s, "parts": [{"label": "a"}, {"label": "b"}]}, "q", state)
    assert drawn == ["kidney anatomy", "nephron", "glomerulus filtration"]


def test_the_reviewer_sees_what_each_picture_shows_as_the_board_draws_it():
    t = le.picture_text({"type": "table", "headers": ["Amendment", "Protects"], "rows": AMENDMENTS})
    assert "1 | Speech, religion, press" in t and "6 | Fair, speedy trial" in t
    assert "7 | Jury" not in t and "+4 more NOT shown" in t
    assert le.picture_text({"type": "cycle", "stages": ["a", "b", "c"]}) == "a; b; c"
    assert le.picture_text({"type": "labeled_diagram", "center": "Heart", "parts": [{"label": "aorta", "note": "out"}]}) == "Heart: aorta: out"
    assert le.picture_text(None) == ""


def test_v4_rules_are_a_preview_on_top_of_what_students_get():
    assert "never skipping one" in le.VARIANTS["v4"] and "never skipping one" not in le.VARIANTS["v3"]
    assert "v4" in le.POLISHED and le.FIXES_V4 == {"v4"}


def test_a_caption_that_repeats_a_written_line_is_written_once():
    raw = {"narration": "Water is bent, about 104.5 degrees.", "lines": [{"kind": "heading", "text": "H2O shape"}, {"text": "bent, 104.5°"}],
           "visual": {"type": "molecule", "formula": "H2O", "atoms": [{"el": "H", "x": 0, "y": 0}, {"el": "O", "x": 1, "y": 1}, {"el": "H", "x": 2, "y": 0}],
                      "bonds": [{"a": 0, "b": 1, "order": 1}, {"a": 1, "b": 2, "order": 1}]}}
    eng = BC.to_engine_step(raw, 0, question="Draw a water molecule and explain its shape")
    assert eng["diagram"]["type"] == "molecule" and not eng["diagram"].get("caption")
    raw["lines"] = [{"kind": "heading", "text": "H2O shape"}]
    eng = BC.to_engine_step(raw, 0, question="Draw a water molecule and explain its shape")
    assert "bent" in (eng["diagram"].get("caption") or "")  # no line says it: the caption stays
