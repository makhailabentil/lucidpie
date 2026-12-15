"""
Golden tests for the structured board contract (board_contract.py).

Offline: recorded model responses for real student prompts in tests/golden/model_responses/
go through the exact server pipeline (schema extraction -> validation/repair -> engine steps).
Online: set OPENAI_API_KEY (and optionally OPENAI_MODEL) to run the same prompts against the
real model via test_real_model_golden_prompts.
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import random
from pathlib import Path

import pytest

import tempfile

os.environ.setdefault("LUCIDPIE_SKETCH_CACHE_DIR", tempfile.mkdtemp(prefix="lp_sketch_"))

from lucidpie import board_contract as bc
from lucidpie import live_tutor

GOLDEN = Path(__file__).parent / "golden" / "model_responses"
REPLAYS = {p.stem: json.loads(p.read_text()) for p in sorted(GOLDEN.glob("*.json"))}

ENGINE_TYPE = {"fraction_bars": "fraction_bars", "area_model": "area", "number_line": "number_line",
               "graph": "graph", "cycle": "cycle", "steps": "flow", "table": "table",
               "timeline": "timeline", "labeled_diagram": "labeled_diagram", "molecule": "molecule",
               **{t: t for t in ("network", "tree", "geometry", "forces", "circuit", "lewis")},
               "illustration": "notebook_sketch", "sketch": "notebook_sketch"}


def steps_for(name):
    r = REPLAYS[name]
    return bc.structured_steps_from_text(json.dumps(r["structured"]), r["prompt"])


def _walk(schema, path="root"):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            props = schema.get("properties", {})
            assert schema.get("additionalProperties") is False, path
            assert sorted(schema.get("required", [])) == sorted(props), path
        for k, v in schema.items():
            _walk(v, f"{path}.{k}")
    elif isinstance(schema, list):
        for i, v in enumerate(schema):
            _walk(v, f"{path}[{i}]")


def test_schema_is_strict_structured_outputs():
    _walk(bc.BOARD_LESSON_SCHEMA)
    rf = bc.response_format()
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    variants = bc.STEP_SCHEMA["properties"]["visual"]["anyOf"]
    kinds = [v["properties"]["type"]["enum"][0] for v in variants if v.get("type") == "object"]
    assert kinds == bc.VISUAL_TYPES
    assert {"type": "null"} in variants


@pytest.mark.parametrize("name", sorted(REPLAYS))
def test_extractor_handles_any_chunking(name):
    text = json.dumps(REPLAYS[name]["structured"], ensure_ascii=False)
    whole = bc.StepArrayExtractor().feed(text)
    rng = random.Random(7)
    ex = bc.StepArrayExtractor()
    got, i = [], 0
    while i < len(text):
        n = rng.randint(1, 40)
        got += ex.feed(text[i : i + n])
        i += n
    assert got == whole == REPLAYS[name]["structured"]["steps"]


@pytest.mark.parametrize("name", sorted(REPLAYS))
def test_golden_prompt_chooses_the_right_visual_early(name):
    r = REPLAYS[name]
    expected = bc.expected_visual_types(r["prompt"])
    assert r["expect"] in expected, (name, expected)
    steps = steps_for(name)
    first_two = [bc.engine_type_of(s["diagram"]) for s in steps[:2]]
    assert ENGINE_TYPE[r["expect"]] in first_two or any(ENGINE_TYPE[t] in first_two for t in expected), (name, first_two)


@pytest.mark.parametrize("name", sorted(REPLAYS))
def test_every_answer_starts_on_a_fresh_page(name):
    steps = steps_for(name)
    assert steps and steps[0]["new_page"] is True
    assert all(s["contract"] == bc.CONTRACT_VERSION and s["draw"] in ("draw_vector", "draw_notebook_sketch") for s in steps)
    # A notebook drawing's strokes ride on exactly the step that first shows it.
    for s in steps:
        assert (s["draw"] == "draw_notebook_sketch") == bool(s.get("notebook_sketch"))


@pytest.mark.parametrize("name", sorted(REPLAYS))
def test_no_freehand_and_only_contract_types(name):
    allowed = set(ENGINE_TYPE.values())
    for s in steps_for(name):
        d = s["diagram"]
        if d:
            assert bc.engine_type_of(d) in allowed, d["type"]
            assert d["type"] != "sketch"  # no freehand model sketches ever reach the board
            if d["type"] == "figure":  # figures are compiled on the server from named parts
                assert d["w"] > 0 and d["h"] > 0 and all("t" in it for it in d["items"])


@pytest.mark.parametrize("name", sorted(REPLAYS))
def test_board_text_keeps_superscripts_and_has_no_unwritable_glyphs(name):
    for s in steps_for(name):
        for ln in s["lines"]:
            t = ln if isinstance(ln, str) else ln["text"]
            assert not any(ch in t for ch in "²³⁴ⁿ₂½–—“”"), t
            assert "$" not in t and "\\" not in t, t


def test_parabola_graph_has_both_branches_axes_through_origin_and_superscript():
    steps = steps_for("parabola")
    graphs = [s["diagram"] for s in steps if s["diagram"] and s["diagram"]["type"] == "graph"]
    assert graphs, "no graph drawn for 'Graph y = x^2'"
    g = graphs[0]
    xs = [p[0] for p in g["series"][0]["points"]]
    assert min(xs) < 0 < max(xs), "only one branch of the parabola"
    left = [p for p in g["series"][0]["points"] if p[0] < 0]
    right = [p for p in g["series"][0]["points"] if p[0] > 0]
    assert len(left) >= 10 and len(right) >= 10
    for x, y in g["series"][0]["points"]:
        assert math.isclose(y, x * x, abs_tol=1e-3)
    assert g["xmin"] < 0 < g["xmax"] and g["ymin"] <= 0 <= g["ymax"] and g["origin_axes"]
    assert g["equation"] == "y = x^2"
    lines = [ln if isinstance(ln, str) else ln["text"] for s in steps for ln in s["lines"]]
    assert "y = x^2" in lines and "y = x" not in lines


def test_fraction_division_draws_bars_with_true_labels_and_exact_answer():
    steps = steps_for("fractions")
    bars = [s["diagram"] for s in steps if s["diagram"] and s["diagram"]["type"] == "fraction_bars"]
    assert bars
    for b in bars[0]["bars"]:
        assert b["label"] == f'{b["shaded"]}/{b["whole"]}' and 0 <= b["shaded"] <= b["whole"]
    pairs = [(b["shaded"], b["whole"]) for b in bars[0]["bars"]]
    assert (3, 4) in pairs and (1, 2) in pairs
    final = [ln if isinstance(ln, str) else ln["text"] for ln in steps[-1]["lines"]]
    assert "3/4 ÷ 1/2 = 3/2" in final  # model wrote "= 3/4"; exact arithmetic corrected it
    # Quick Check survives the contract
    assert any(s.get("check_in", {}).get("answer") == "2" for s in steps)


def test_water_cycle_is_a_cycle_in_order():
    d = steps_for("water_cycle")[0]["diagram"]
    assert d["type"] == "cycle"
    assert d["nodes"][:4] == ["Evaporation", "Condensation", "Precipitation", "Collection"]
    assert len(d["nodes"]) == len({n.lower() for n in d["nodes"]})


def test_table_is_rectangular_and_cells_are_short():
    for name in ("table", "water_cycle", "vignette"):
        for s in steps_for(name):
            d = s["diagram"]
            if d and d["type"] == "table":
                assert all(len(r) == len(d["headers"]) for r in d["rows"])
                assert all(len(c) <= 30 for r in d["rows"] for c in r)
                assert not any(c.split(" ")[-1].lower() in {"of", "and", "the"} for r in d["rows"] for c in r if c)


def test_timeline_sorted_by_year():
    d = steps_for("timeline")[0]["diagram"]
    years = [int(e["t"]) for e in d["events"]]
    assert years == sorted(years)


def test_water_molecule_is_bent_104_5():
    d = steps_for("molecule")[0]["diagram"]
    assert d["type"] == "molecule" and d["formula"] == "H2O"
    o, h1, h2 = d["atoms"]
    a1 = math.atan2(h1["y"] - o["y"], h1["x"] - o["x"])
    a2 = math.atan2(h2["y"] - o["y"], h2["x"] - o["x"])
    ang = abs(math.degrees(a1 - a2))
    assert abs(ang - 104.5) < 0.5


def test_clinical_vignette_gets_reasoning_map_and_safety():
    steps = steps_for("vignette")
    assert steps[0]["diagram"]["type"] == "flow"
    text = json.dumps(steps).lower()
    assert "v4r" in text and "nitroglycerin" in text
    assert any(s.get("check_in", {}).get("answer") == "Nitroglycerin" for s in steps)


# ---------------------------------------------------------------- repair paths

def test_invalid_visual_is_rebuilt_from_question():
    raw = {"narration": "n", "say": "s", "new_page": False, "lines": [],
           "visual": {"type": "graph", "equation": "a parabola!!", "x_min": 0, "x_max": 3, "label_x": "x", "label_y": "y"},
           "check_in": None}
    st = bc.to_engine_step(raw, 0, question="Graph y = x^2")
    assert st["diagram"]["type"] == "graph" and min(p[0] for p in st["diagram"]["series"][0]["points"]) < 0


def test_invalid_visual_is_regenerated_when_it_cannot_be_rebuilt():
    calls = []

    def regen(vtype, bad, err):
        calls.append((vtype, err))
        return {"type": "table", "headers": ["A", "B"], "rows": [["1", "2"]]}

    raw = {"narration": "n", "say": "s", "new_page": False, "lines": [],
           "visual": {"type": "table", "headers": ["only one"], "rows": []}, "check_in": None}
    report = []
    st = bc.to_engine_step(raw, 0, question="What is osmosis?", regenerate=regen, report=report)
    assert calls and calls[0][0] == "table"
    assert st["diagram"]["type"] == "table" and report[0]["action"] == "regenerated"


def test_unrepairable_visual_is_dropped_not_drawn():
    raw = {"narration": "n", "say": "s", "new_page": False, "lines": [{"kind": "text", "text": "keep me", "color": "ink"}],
           "visual": {"type": "molecule", "formula": "Xx", "atoms": [{"el": "C", "x": 0, "y": 0}], "bonds": []}, "check_in": None}
    st = bc.to_engine_step(raw, 0, question="What is a covalent bond?")
    assert st["diagram"] is None and st["lines"] == ["keep me"]


def test_guard_injects_expected_visual_when_model_never_draws_it():
    raws = [
        {"narration": "Hook", "say": "Hook", "new_page": False, "lines": [{"kind": "heading", "text": "Fractions", "color": "ink"}], "visual": None, "check_in": None},
        {"narration": "Boxes", "say": "Boxes", "new_page": False, "lines": [], "visual": {"type": "steps", "items": ["Keep", "Change", "Flip"]}, "check_in": None},
    ]
    out = bc.structured_steps_from_text(json.dumps({"steps": raws}), "Show 2/3 ÷ 1/6 with a visual model")
    assert out[1]["diagram"]["type"] == "fraction_bars"


def test_text_normalization():
    n = bc.normalize_board_text
    assert n("y = x²") == "y = x^2"
    assert n("aₙ₊₁ = 2aₙ") == "a_{n+1} = 2a_n"
    assert n("1½ cups") == "1 1/2 cups"
    assert n(r"$\frac{3}{4} \div \frac{1}{2}$") == "3/4 ÷ 1/2"
    assert n("a – b") == "a - b"


def test_graph_domain_respects_functions_undefined_for_negatives():
    g = bc.build_graph("y = sqrt(x)", 0, 9)
    assert min(p[0] for p in g["series"][0]["points"]) >= 0
    g2 = bc.build_graph("y = x^3 - 2x", 0, 3)
    assert g2["xmin"] < 0


# ---------------------------------------------------------------- streaming endpoint

class _FakeStream:
    def __init__(self, text):
        self.text, self.closed, self.sent = text, False, 0

    def __iter__(self):
        for i in range(0, len(self.text), 17):
            if self.closed:
                return

            class C:
                pass
            c = C()
            d = C()
            d.content = self.text[i : i + 17]
            ch = C()
            ch.delta = d
            c.choices = [ch]
            self.sent += 1
            yield c

    def close(self):
        self.closed = True


class _FakeClient:
    def __init__(self, text, reject_schema=False):
        self.text, self.reject, self.calls, self.streams = text, reject_schema, [], []

        class Comp:
            pass

        self.chat = Comp()
        self.chat.completions = Comp()
        self.chat.completions.create = self._create

    def _create(self, **kw):
        self.calls.append(kw)
        if self.reject and kw.get("response_format"):
            raise RuntimeError("response_format json_schema not supported for this model")
        s = _FakeStream(self.text if kw.get("response_format") else "")
        self.streams.append(s)
        return s


class _Proc:
    def __init__(self, client):
        self.client, self.model = client, "gpt-4o-mini"


async def _collect(agen, limit=None):
    out = []
    async for frame in agen:
        if frame.startswith("data:"):
            out.append(json.loads(frame[5:].strip()))
        if limit and len([o for o in out if o["type"] == "step"]) >= limit:
            break
    await agen.aclose()
    return out


def test_stream_uses_structured_outputs_and_emits_contract_steps():
    r = REPLAYS["parabola"]
    client = _FakeClient(json.dumps(r["structured"]))
    frames = asyncio.run(_collect(live_tutor.stream_live_tutor_events(question=r["prompt"], processor=_Proc(client))))
    assert client.calls[0]["response_format"]["json_schema"]["strict"] is True
    steps = [f["step"] for f in frames if f["type"] == "step"]
    assert steps and all(s.get("contract") == bc.CONTRACT_VERSION for s in steps if s.get("index", 0) < 3)
    assert steps[0]["new_page"] is True
    assert frames[-1]["type"] == "done"


def test_stream_falls_back_to_legacy_prompt_when_schema_rejected():
    client = _FakeClient("", reject_schema=True)
    frames = asyncio.run(_collect(live_tutor.stream_live_tutor_events(question="What is 2+2?", processor=_Proc(client))))
    assert len(client.calls) == 2 and "response_format" not in client.calls[1]
    assert frames[-1]["type"] == "done"


def test_new_question_cancels_in_flight_generation():
    big = {"steps": REPLAYS["water_cycle"]["structured"]["steps"] * 6}
    client = _FakeClient(json.dumps(big))
    asyncio.run(_collect(live_tutor.stream_live_tutor_events(question="Explain the water cycle", processor=_Proc(client)), limit=1))
    # The client disconnected after the first step: the upstream model stream must be closed.
    import time

    for _ in range(50):
        if client.streams and client.streams[0].closed:
            break
        time.sleep(0.02)
    assert client.streams[0].closed


# ---------------------------------------------------------------- real model (optional)

@pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="set OPENAI_API_KEY to run golden prompts on the real model")
@pytest.mark.parametrize("name", sorted(REPLAYS))
def test_real_model_golden_prompts(name):
    from openai import OpenAI  # type: ignore

    r = REPLAYS[name]
    proc = _Proc(OpenAI())
    proc.model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    frames = asyncio.run(_collect(live_tutor.stream_live_tutor_events(question=r["prompt"], processor=proc)))
    steps = [f["step"] for f in frames if f["type"] == "step"]
    assert steps and steps[0]["new_page"]
    types = [bc.engine_type_of(s.get("diagram")) for s in steps[:3]]
    assert any(ENGINE_TYPE[t] in types for t in bc.expected_visual_types(r["prompt"])), types
    if name == "parabola":
        g = next(s["diagram"] for s in steps if (s.get("diagram") or {}).get("type") == "graph")
        xs = [p[0] for p in g["series"][0]["points"]]
        assert min(xs) < 0 < max(xs)
    out = Path(os.environ.get("LT_REAL_OUT", "/tmp/lucidpie_real_golden"))
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.json").write_text(json.dumps(steps, ensure_ascii=False, indent=1))


def test_saved_notebook_keeps_contract_visuals():
    from lucidpie import live_tutor_store as store

    for name in REPLAYS:
        for s in steps_for(name):
            kept = store._trim_step(s)
            d, k = s.get("diagram"), (kept or {}).get("diagram")
            if not d:
                continue
            assert k and k["type"] == d["type"], name
            if d["type"] == "figure":
                assert k["items"] == d["items"] and k.get("kind") == d.get("kind"), name
                continue
            for key in ("bars", "nodes", "headers", "events", "atoms", "parts", "boxes"):
                if key in d:
                    assert k.get(key) == d[key][:16], (name, key)
            if d["type"] == "graph":
                assert k["series"][0]["points"] == d["series"][0]["points"][:80]


def test_fallback_quick_check_is_marked_as_contract_step():
    r = REPLAYS["molecule"]  # this lesson has no check_in, so the server adds one
    client = _FakeClient(json.dumps(r["structured"]))
    frames = asyncio.run(_collect(live_tutor.stream_live_tutor_events(question=r["prompt"], processor=_Proc(client))))
    steps = [f["step"] for f in frames if f["type"] == "step"]
    assert steps[-1].get("check_in") and steps[-1].get("contract") == bc.CONTRACT_VERSION
    assert all(s.get("contract") == bc.CONTRACT_VERSION for s in steps)
    assert steps[-1].get("diagram") is None  # no duplicate molecule pasted onto the Quick Check


# ---------------------------------------------------------------- lesson planner

@pytest.mark.parametrize("q,concept,primary", [
    ("Label the parts of a neuron", "structure", "sketch"),
    ("How does the kidney filter blood?", "structure", "sketch"),
    ("Explain the water cycle", "process", "sketch"),  # the drawn water cycle leads; the cycle template stays an option
    ("Compare mitosis and meiosis in a table", "comparison", "table"),
    ("Graph y = x^2", "relationship", "graph"),
    ("Why did the Roman Empire fall?", "causal", "steps"),
    ("Give me a timeline of the American Revolution", "chronology", "timeline"),
    ("Draw the forces on a block sliding down a 30° incline", "spatial", "forces"),
    ("What is 17 × 24?", "calculation", None),
])
def test_planner_decides_the_picture_without_being_asked(q, concept, primary):
    p = bc.lesson_plan(q)
    assert p["concept"] == concept and p["primary"] == primary


def test_plan_is_in_the_model_brief():
    msgs = live_tutor.build_structured_messages("Label the parts of a neuron")
    assert "LESSON PLAN" in msgs[0]["content"] and '"sketch"' in msgs[0]["content"]


@pytest.mark.parametrize("name", sorted(REPLAYS))
def test_lessons_mix_words_and_pictures(name):
    r = REPLAYS[name]
    g = bc.LessonGuard(r["prompt"])
    for i, raw in enumerate(r["structured"]["steps"]):
        st = bc.to_engine_step(raw, i, question=r["prompt"], state=g.state)
        if st:
            g.apply(st)
    sm = g.summary()
    assert sm["visual_steps"] >= 1, "never a wall of text"
    if sm["steps"] >= 4:
        assert 0.3 <= sm["ratio"], sm


def test_wall_of_text_gets_the_planned_picture():
    q = "Insert 5, 3, 8, 1, 4 into a binary search tree"
    g = bc.LessonGuard(q)
    words = {"narration": "n", "say": "s", "new_page": False, "visual": None, "check_in": None,
             "lines": [{"kind": "text", "text": "smaller keys go left", "color": "ink", "mark": "none", "note": "", "note_color": "orange"}]}
    out = [g.apply(bc.to_engine_step(dict(words), i, question=q, state=g.state)) for i in range(5)]
    assert any(bc.engine_type_of(s["diagram"]) == "tree" for s in out)


def test_plain_oval_upgrades_to_real_drawing():
    q = "What are the parts of a neuron?"
    g = bc.LessonGuard(q)
    raw = {"narration": "n", "say": "s", "new_page": False, "lines": [], "check_in": None,
           "visual": {"type": "labeled_diagram", "center": "Neuron", "parts": [{"label": "Axon", "note": ""}, {"label": "Dendrites", "note": ""}]}}
    st = g.apply(bc.to_engine_step(raw, 0, question=q, state=g.state))
    # No image key in tests: never a code-drawn picture, the clean labeled diagram stays.
    assert bc.engine_type_of(st["diagram"]) == "labeled_diagram"


def test_network_builds_up_on_the_same_drawing():
    steps = steps_for("plexus")
    assert steps[0]["diagram"]["id"] == "plexus"
    assert all(s["diagram"]["anchor"] == "plexus" and s["diagram"]["delta"] for s in steps[1:])
    last = steps[-1]["diagram"]
    assert last["trace"] == ["c7", "middle", "posterior", "radial"]
    assert any(it.get("color") == "orange" and it["t"] == "poly" for it in last["delta"])  # the traced path


def test_live_stream_builds_network_progressively():
    r = REPLAYS["plexus"]
    client = _FakeClient(json.dumps(r["structured"]))
    frames = asyncio.run(_collect(live_tutor.stream_live_tutor_events(question=r["prompt"], processor=_Proc(client))))
    steps = [f["step"] for f in frames if f["type"] == "step"]
    assert steps[0]["diagram"]["id"] == "plexus" and steps[1]["diagram"].get("anchor") == "plexus"


def test_contract_steps_get_no_legacy_sketch_layer():
    """Illustrations ride on the board figure (a real image); no step ever gets a legacy sketch layer
    (the old double-neuron bug) or code-drawn strokes."""
    r = REPLAYS["neuron"]
    client = _FakeClient(json.dumps(r["structured"]))
    frames = asyncio.run(_collect(live_tutor.stream_live_tutor_events(question=r["prompt"], processor=_Proc(client))))
    steps = [f["step"] for f in frames if f["type"] == "step"]
    assert steps and not any(s.get("notebook_sketch") for s in steps)
    assert all(s["draw"] == "draw_vector" for s in steps)



# ---------------------------------------------------------------- picture selection (incl. the image pipeline)

@pytest.mark.parametrize("q,primary", [
    ("Label the parts of the human heart", "sketch"),                # hand-drawn starter set first
    ("Explain how a volcano erupts with a cross-section", "sketch"),
    ("What happened at the Boston Tea Party?", "sketch"),
    ("Graph y = x^2", "graph"),                                       # exact vector when content is precise
    ("Explain a series circuit with a 9 V battery and two resistors", "circuit"),
])
def test_selection_order(q, primary):
    assert bc.lesson_plan(q)["primary"] == primary


def test_no_fake_picture_when_no_sketch_exists():
    st = bc.to_engine_step({"narration": "n", "say": "s", "new_page": False, "lines": [], "check_in": None,
                            "visual": {"type": "sketch", "subject": "the boston tea party",
                                       "parts": [{"label": "Ships", "note": ""}, {"label": "Tea chests", "note": ""}]}},
                           0, question="What happened at the Boston Tea Party?")
    assert st["diagram"]["type"] == "labeled_diagram"  # generic placeholder never drawn




def test_illustration_led_comparison_gets_its_drawing_even_when_model_writes_a_table(monkeypatch):
    """Plant vs animal cell: the model's table alone must not count; the drawing goes on the first free step."""
    import board_contract as BC

    fake = {"type": "figure", "kind": "notebook_sketch", "items": [], "w": 1, "h": 1}
    monkeypatch.setattr(BC, "compile_notebook", lambda v, q, s: dict(fake))
    table = {"type": "table", "columns": ["Part", "Plant", "Animal"], "rows": [["Wall", "yes", "no"]]}
    g = BC.LessonGuard("Plant vs animal cell")
    assert g.sketch_first
    out = [BC.engine_type_of(g.apply(st).get("diagram")) for st in (
        {"lines": ["hook"], "diagram": None}, {"lines": [], "diagram": dict(table)}, {"lines": ["x"], "diagram": None})]
    assert out == ["notebook_sketch", "table", None]
    g = BC.LessonGuard("Plant vs animal cell")
    # The picture leads once it is ready: the model's table moves to the next free step.
    g.state["resolver"] = type("R", (), {"ready": lambda self, *a: True, "subject": lambda self: "Plant vs animal cell"})()
    out = [BC.engine_type_of(g.apply(st).get("diagram")) for st in (
        {"lines": ["a"], "diagram": dict(table)}, {"lines": ["b"], "diagram": None}, {"lines": ["c"], "diagram": None})]
    assert out == ["notebook_sketch", "table", None]
    # A plain table question stays a table lesson.
    assert not BC.LessonGuard("Compare mitosis and meiosis in a table").sketch_first


def _fake_chat(payload_json):
    import types

    class Completions:
        def create(self, **kw):
            msg = types.SimpleNamespace(content=payload_json)
            return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])

    return types.SimpleNamespace(chat=types.SimpleNamespace(completions=Completions()))


def test_resolver_draws_ordinary_lessons_and_guard_shows_it(monkeypatch):
    """'How does the water cycle work?' (a process, kind=diagram) now gets a real illustration."""
    import json
    import time

    import board_contract as BC

    SP, SL = BC._pipeline()
    payload = {"kind": "photo", "image_url": "/x.png"}
    calls = []
    monkeypatch.setattr(SP, "resolve", lambda subject, q, **kw: calls.append(subject) or payload)
    monkeypatch.setattr(SL, "match_topic", lambda *_: None)
    client = _fake_chat(json.dumps({"needs_drawing": True, "subject": "the water cycle", "kind": "diagram", "real_entities": []}))
    r = BC.make_resolver(client, "m", "How does the water cycle work?")
    r.start()
    for _ in range(50):
        if r.ready("the water cycle", "How does the water cycle work?"):
            break
        time.sleep(0.02)
    assert r.wants() and r.subject() == "the water cycle" and calls == ["the water cycle"]
    fake = {"type": "figure", "kind": "notebook_sketch", "items": [], "w": 1, "h": 1}
    seen = []
    monkeypatch.setattr(BC, "compile_notebook", lambda v, q, st: seen.append(v["subject"]) or dict(fake))
    g = BC.LessonGuard("How does the water cycle work?")
    g.state["resolver"] = r
    out = [BC.engine_type_of(g.apply({"lines": [x], "diagram": None}).get("diagram")) for x in "abc"]
    assert out.count("notebook_sketch") == 1 and seen == ["the water cycle"]
    r.shutdown()


def test_resolver_skips_pure_math_and_never_repays_a_failed_drawing(monkeypatch):
    import json
    import time

    import board_contract as BC

    SP, SL = BC._pipeline()
    monkeypatch.setattr(SL, "match_topic", lambda *_: None)
    calls = []
    monkeypatch.setattr(SP, "resolve", lambda subject, q, **kw: calls.append(subject) or None)
    math = BC.make_resolver(_fake_chat("{}"), "m", "Solve 3x + 5 = 20")
    math.start()
    assert not math.wants()
    r = BC.make_resolver(_fake_chat(json.dumps({"needs_drawing": True, "subject": "a volcano", "kind": "illustration",
                                                 "real_entities": []})), "m", "Why do volcanoes erupt?")
    r.start()
    time.sleep(0.2)
    assert r.wants() and not r.ready("a volcano", "Why do volcanoes erupt?")
    assert r("a volcano", "Why do volcanoes erupt?") is None and calls == ["a volcano"]  # no second paid run
    r.shutdown()
    math.shutdown()
