"""Notebook drawings for any topic: starter set matching, AI drawing gate/repair/regenerate, cache, routes."""

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import sketch_library as SL  # noqa: E402
import sketch_pipeline as SP  # noqa: E402

DRAW = ROOT / "tests" / "drawings"


@pytest.fixture(autouse=True)
def _tmp_cache(tmp_path, monkeypatch):
    import sketch_service as ss
    from lucidpie import sketch_service as ss2  # the pipeline imports the package copy

    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    monkeypatch.setattr(ss2, "_CACHE_DIR", tmp_path)
    for k in ("OPENAI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "XAI_API_KEY"):
        monkeypatch.delenv(k, raising=False)


# ---------------------------------------------------------------- matching by meaning
@pytest.mark.parametrize("q,topic", [
    ("how does blood move through the heart?", "heart"),
    ("Why do volcanoes erupt?", "volcano"),
    ("what happens when lava comes out", "volcano"),
    ("How does a nerve signal travel?", "neuron"),
    ("what are the organelles in an animal cell", "animal_cell"),
    ("What does the mitochondria do", "animal_cell"),
    ("label a plant cell", "plant_cell"),
    ("why do plant cells have a cell wall", "plant_cell"),
    ("what's inside an atom?", "atom"),
    ("explain the bohr model", "atom"),
    ("how does DNA base pairing work", "dna"),
    ("where does rain come from?", "water_cycle"),
    ("what is evaporation and condensation", "water_cycle"),
    ("what is the order of the planets", "solar_system"),
    ("draw the Lewis structure of water", "lewis_h2o"),
    ("Lewis structure of CO2", "lewis_co2"),
    ("lewis dot structure for methane", "lewis_ch4"),
    ("how do we breathe?", "lungs"),
    ("what happens in the alveoli", "lungs"),
    ("walk me through the stages of mitosis", "mitosis"),
    ("how do plants make their food", "photosynthesis"),
    ("explain photosynthesis", "photosynthesis"),
])
def test_questions_hit_the_right_drawing(q, topic):
    assert SL.match_topic(q) == topic


@pytest.mark.parametrize("q", [
    "what is 3/4 divided by 1/2",
    "explain the kidney nephron",
    "the Krebs cycle",
    "compare mitosis and meiosis",  # meiosis: not the mitosis drawing
    "lewis structure of NaCl",       # not the water Lewis drawing
    "plant cell vs animal cell",    # both named: neither single drawing is the answer
    "write an essay about the heartbreak of war",
])
def test_no_drawing_when_it_does_not_fit(q):
    assert SL.match_topic(q) is None


# ---------------------------------------------------------------- starter set quality
@pytest.mark.parametrize("topic", sorted(SL.TOPICS))
def test_starter_set_drawings_are_complete(topic):
    p = SL.sketch_payload(topic)
    phases = [s["phase"] for s in p["strokes"]]
    order = {"ink": 0, "color": 1, "edge": 2}
    assert [order[x] for x in phases] == sorted(order[x] for x in phases)  # ink, colour, re-ink
    lewis = topic.startswith("lewis_")
    assert phases.count("ink") >= (6 if lewis else 10) and phases.count("color") >= (2 if lewis else 3)
    for s in p["strokes"]:
        assert all(-1 <= x <= 101 and -1 <= y <= 101 for x, y in s["pts"]), topic  # inside its own box
    assert len(p["parts"]) >= 2
    for pid, part in p["parts"].items():
        ax, ay = part["anchor"]
        assert 0 <= ax <= p["w"] and 0 <= ay <= p["h"], (topic, pid)


@pytest.mark.parametrize("topic", sorted(SL.TOPICS))
def test_starter_set_labels_never_collide(topic):
    """Every label the drawing can carry, added step by step, ends up clear of every other label."""
    p = SL.sketch_payload(topic)
    st = {}
    order = list(p["part_order"])
    fig = None
    for i in range(0, max(1, len(order)), 3):
        fig = SP.figure_for(p, parts=order[i:i + 3], flows=list(p["flows"]) if i + 3 >= len(order) else [], state=st, key=topic)
    labels = [it for it in fig["items"] if it["t"] == "label"]
    boxes = [SP._lbox(it) for it in labels]
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            overlap = not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])
            assert not overlap, (topic, labels[i]["text"], labels[j]["text"])
    for b in boxes:  # inside the figure frame
        assert b[0] >= -2 and b[2] <= fig["w"] + 2, topic


def test_sketch_builds_up_on_one_drawing():
    p = SL.sketch_payload("heart")
    st = {}
    f1 = SP.figure_for(p, parts=["Right atrium", "Right ventricle"], state=st, key="heart")
    f2 = SP.figure_for(p, parts=["left ventricle", "aorta"], flows=["to_body"], state=st, key="heart")
    assert f1["id"] == "sketch:heart" and f1["items"][0]["t"] == "sketch" and f1["items"][0]["ref"] == "notebook_sketch"
    assert f2["anchor"] == "sketch:heart"
    texts = [it["text"] for it in f2["delta"] if it["t"] == "label"]
    assert texts == ["Left ventricle", "Aorta"] and any(it["t"] == "arrow" for it in f2["delta"])
    assert f1["w"] == f2["w"] and f1["h"] == f2["h"]  # same frame: the anchor never moves


# ---------------------------------------------------------------- the quality gate
def _load(name):
    return SP.sanitize(json.loads((DRAW / f"{name}.json").read_text()))


def test_gate_passes_a_real_drawing():
    d, notes = SP.repair(_load("eye_good"))
    ok, reasons, m = SP.gate(d)
    assert ok, reasons
    assert m["parts"] >= 4 and m["filled"] >= 2 and not m["collisions"]


def test_gate_rejects_the_generic_oval():
    d, _ = SP.repair(_load("generic_bad"))
    ok, reasons, _ = SP.gate(d)
    assert not ok and any("parts" in r for r in reasons)


def test_gate_catches_collisions_and_plain_shapes():
    d = _load("collide_bad")
    ok, reasons, m = SP.gate(d)
    assert not ok and m["collisions"]
    d2, notes = SP.repair(d)
    assert any("separated" in n for n in notes)
    ok2, reasons2, m2 = SP.gate(d2)
    assert not m2["collisions"]  # repair pulled the siblings apart
    assert not ok2 and any("plain oval" in r for r in reasons2)  # still too generic: regenerate


def test_repair_scales_a_tiny_drawing_to_fill_the_box():
    d = _load("small_fixable")
    ok, reasons, _ = SP.gate(d)
    assert not ok and any("fill" in r for r in reasons)
    d2, notes = SP.repair(d)
    ok2, reasons2, m = SP.gate(d2)
    assert ok2, reasons2
    assert m["span"][0] >= 85 or m["span"][1] >= 85


def test_rendered_ai_drawing_matches_the_starter_set_format():
    d, _ = SP.repair(_load("eye_good"))
    p = SP.render(d)
    phases = [s["phase"] for s in p["strokes"]]
    assert phases.index("color") > phases.index("ink") and "edge" in phases
    assert p["coord_space"] == "normalized_0_100" and p["parts"] and p["source"] == "ai_strokes"
    # labels sit beside the drawing, never on top of each other
    fig = SP.figure_for(p, parts=list(p["part_order"]), state={}, key="eye")
    boxes = [SP._lbox(it) for it in fig["items"] if it["t"] == "label"]
    assert len(boxes) == len(p["part_order"])
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


# ---------------------------------------------------------------- routes with a fake model
class _Resp:
    def __init__(self, content):
        self.choices = [type("C", (), {"message": type("M", (), {"content": content})()})()]


class _FakeDrawer:
    """Answers drawing calls from a queue of drawings; records every call."""

    def __init__(self, *drawings):
        self.queue = list(drawings)
        self.calls = []
        self.chat = type("Chat", (), {})()
        self.chat.completions = self

    def create(self, **kw):
        self.calls.append(kw)
        name = kw["response_format"]["json_schema"]["name"]
        if name == "needs_drawing":
            return _Resp(json.dumps({"needs_drawing": True, "subject": "human eye"}))
        assert name == "board_drawing"
        d = self.queue.pop(0) if self.queue else {}
        return _Resp(json.dumps(d))


def _raw(name):
    return json.loads((DRAW / f"{name}.json").read_text())


def test_ai_drawing_passes_first_time_and_is_cached():
    fake = _FakeDrawer(_raw("eye_good"))
    rep = {}
    p = SP.resolve("human eye", "how does the eye focus light?", client=fake, report=rep)
    assert p and rep["route"] == "ai_strokes" and len(fake.calls) == 1
    assert p["gate"]["parts"] >= 4
    # Next student: instant, no model call.
    again = SP.resolve("the human eye", "label the eye", client=_FakeDrawer(), report=(rep2 := {}))
    assert again and rep2["route"] == "cache"


def test_failed_drawing_is_regenerated_with_the_gate_reasons():
    fake = _FakeDrawer(_raw("generic_bad"), _raw("eye_good"))
    rep = {}
    p = SP.resolve("human eye", "draw the eye", client=fake, report=rep)
    assert p and rep["route"] == "ai_strokes" and len(fake.calls) == 2
    retry_msgs = fake.calls[1]["messages"]
    assert "failed the quality check" in retry_msgs[-1]["content"]
    assert not rep["attempts"][0]["ok"] and rep["attempts"][1]["ok"]


def test_never_a_weak_drawing_template_instead():
    fake = _FakeDrawer(_raw("generic_bad"), _raw("generic_bad"))
    rep = {}
    assert SP.resolve("kidney", "explain the kidney", client=fake, report=rep) is None
    assert rep["route"] == "template" and rep["image"] == "no image provider configured"


def test_library_topics_never_call_the_model():
    fake = _FakeDrawer()
    p = SP.resolve("heart", "how does blood move through the heart?", client=fake)
    assert p["topic"] == "heart" and not fake.calls


def test_scenes_go_to_the_image_path_not_strokes():
    fake = _FakeDrawer(_raw("eye_good"))
    rep = {}
    SP.resolve("the signing of the Declaration of Independence", "what did the signing look like?", client=fake, report=rep)
    assert not fake.calls and rep["image"] == "no image provider configured" and rep["route"] == "template"


def test_lesson_resolver_prefetches_in_parallel_and_joins():
    import board_contract as bc

    fake = _FakeDrawer(_raw("eye_good"))
    reports = []
    r = bc.make_resolver(fake, "gpt-4o-mini", "how does the eye focus light?", reports)
    r.start()  # classifier says: draw the human eye -> drawing starts now
    p = r("human eye", "how does the eye focus light?")
    r.shutdown()
    names = [c["response_format"]["json_schema"]["name"] for c in fake.calls]
    assert names.count("needs_drawing") == 1 and names.count("board_drawing") == 1  # prefetched once, joined
    assert p and p["source"] == "ai_strokes" and reports and reports[0]["route"] == "ai_strokes"


def test_no_classifier_call_for_math():
    import board_contract as bc

    fake = _FakeDrawer()
    r = bc.make_resolver(fake, "gpt-4o-mini", "What is 17 x 24?", [])
    r.start()
    r.shutdown()
    assert not fake.calls


def test_drawing_schema_is_strict():
    def walk(s):
        if isinstance(s, dict):
            if s.get("type") == "object":
                assert s.get("additionalProperties") is False and set(s["required"]) == set(s["properties"])
            for v in s.values():
                walk(v)
        elif isinstance(s, list):
            for v in s:
                walk(v)

    walk(SP.DRAWING_SCHEMA)
    ex = SP.example_drawings()
    assert {e["subject"] for e in ex} == {"human heart", "volcano cross-section"}
    for e in ex:  # the few-shot examples pass the same gate the model's drawings must pass
        ok, reasons, _ = SP.gate(SP.repair(SP.sanitize(e))[0])
        assert ok, (e["subject"], reasons)


def test_lesson_compiles_an_ai_drawing_into_one_notebook_step():
    import board_contract as bc

    fake = _FakeDrawer(_raw("eye_good"))
    g = bc.LessonGuard("how does the eye focus light?")
    g.state["resolver"] = bc.make_resolver(fake, "gpt-4o-mini", "how does the eye focus light?", [])
    raw = {"narration": "n", "say": "s", "new_page": False, "lines": [], "check_in": None,
           "visual": {"type": "sketch", "subject": "human eye", "parts": [{"label": "Cornea", "note": ""}, {"label": "Lens", "note": ""}],
                      "arrows": ["light"], "highlight": []}}
    s1 = g.apply(bc.to_engine_step(raw, 0, question="how does the eye focus light?", state=g.state))
    raw2 = dict(raw, visual=dict(raw["visual"], parts=[{"label": "Retina", "note": ""}], arrows=[]))
    s2 = g.apply(bc.to_engine_step(raw2, 1, question="how does the eye focus light?", state=g.state))
    assert s1["draw"] == "draw_notebook_sketch" and s1["notebook_sketch"]["strokes"]
    assert s2["draw"] == "draw_vector" and not s2.get("notebook_sketch")
    assert s2["diagram"]["anchor"] == s1["diagram"]["id"]
    assert [it["text"] for it in s2["diagram"]["delta"] if it["t"] == "label"] == ["Retina"]
