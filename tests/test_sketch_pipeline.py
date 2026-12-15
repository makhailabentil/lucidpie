"""Real generated illustrations: topic matching, cache, image API route, retry, fallback, labels, board figure."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import sketch_library as SL  # noqa: E402
import sketch_pipeline as SP  # noqa: E402

pytest.importorskip("cv2")
from test_sketch_trace import portrait_like  # noqa: E402


@pytest.fixture()
def fake_api(tmp_path, monkeypatch):
    """Image API stand-in: counts calls; returns a notebook-style PNG (or None to simulate a failure)."""
    import sketch_service as ss
    from lucidpie import sketch_service as ss2

    calls = {"n": 0, "fail": 0, "prompts": []}

    def gen(subject, people=(), reference=None, simpler=False):
        calls["n"] += 1
        calls["prompts"].append(ss.locked_notebook_prompt(subject, people=people, simpler=simpler))
        if calls["fail"] > 0:
            calls["fail"] -= 1
            return None
        return portrait_like()

    for mod in (ss, ss2):
        monkeypatch.setattr(mod, "_CACHE_DIR", tmp_path)
        monkeypatch.setattr(mod, "image_gen_provider", lambda: "openai")
        monkeypatch.setattr(mod, "generate_notebook_sketch_image", gen)
    return calls


# ---------------------------------------------------------------- matching by meaning
@pytest.mark.parametrize("q,topic", [
    ("how does blood move through the heart?", "heart"),
    ("Why do volcanoes erupt?", "volcano"),
    ("subduction and volcano", "subduction_volcano"),
    ("Plant vs. Animal Cell", "plant_vs_animal_cell"),
    ("what are the organelles in an animal cell", "animal_cell"),
    ("label a plant cell", "plant_cell"),
    ("How does a nerve signal travel?", "neuron"),
    ("where does rain come from?", "water_cycle"),
    ("how do we breathe?", "lungs"),
    ("how do plants make their food", "photosynthesis"),
    ("Lewis structure of CO2", "lewis_co2"),
])
def test_questions_map_to_topics_by_meaning(q, topic):
    assert SL.match_topic(q) == topic


@pytest.mark.parametrize("q", ["what is 3/4 divided by 1/2", "explain the kidney nephron", "lewis structure of NaCl",
                               "write an essay about the heartbreak of war"])
def test_no_topic_when_none_fits(q):
    assert SL.match_topic(q) is None


def test_every_phrasing_shares_one_cached_image():
    assert SP.image_key("how does blood move through the heart?") == SP.image_key("Label the human heart")
    assert SP.image_key("plant vs animal cell") != SP.image_key("animal cell")
    assert SP.image_key("the kidney nephron") == SP.image_key("Kidney nephron")


# ---------------------------------------------------------------- the image route
def test_real_image_is_generated_once_then_cached(fake_api):
    rep = {}
    p = SP.resolve("plant vs animal cell", "plant vs animal cell", report=rep)
    assert p and p["kind"] == "photo" and rep["route"] == "image" and fake_api["n"] == 1
    assert p["image_url"].startswith("/api/live-tutor/sketch-image/") and p["image_url"].endswith(".png")
    assert p["reveal"]["ink"], "the pen needs the image's ink lines to follow"
    import sketch_service as ss
    assert ss.image_path(p["image_key"]) is not None  # the actual pixels are stored on the cache disk
    rep2 = {}
    again = SP.resolve("Plant vs. Animal Cell", "compare plant and animal cells", report=rep2)
    assert again and rep2["route"] == "cache" and fake_api["n"] == 1  # repeats are free and instant


def test_house_prompt_is_the_locked_one(fake_api):
    SP.resolve("subduction and volcano", "subduction and volcano")
    prompt = fake_api["prompts"][0]
    assert prompt.startswith("Detailed educational illustration of subduction and volcano, drawn by a skilled teacher in a notebook")
    assert "NO text, NO letters, NO numbers, NO labels, NO arrows, NO captions" in prompt
    assert "#FCFBF7" in prompt and "#1E1B18" in prompt
    assert "translucent glazes" in prompt.lower()
    assert "stick figure" not in prompt.lower() and "not polished" not in prompt.lower()
    assert "NOT watercolor" not in prompt


def test_generation_failure_retries_once_then_vector_fallback(fake_api):
    fake_api["fail"] = 1
    rep = {}
    assert SP.resolve("human eye", "how does the eye focus light?", report=rep)  # second try succeeds
    assert fake_api["n"] == 2
    fake_api["fail"] = 2
    rep = {}
    assert SP.resolve("kidney nephron", "explain the kidney nephron", report=rep) is None
    assert rep["route"] == "vector_fallback" and fake_api["n"] == 4


def test_no_key_means_vector_fallback_not_a_placeholder(tmp_path, monkeypatch):
    import sketch_service as ss
    from lucidpie import sketch_service as ss2

    for mod in (ss, ss2):
        monkeypatch.setattr(mod, "_CACHE_DIR", tmp_path)
        monkeypatch.setattr(mod, "image_gen_provider", lambda: None)
    rep = {}
    assert SP.resolve("heart", "how does blood move through the heart?", report=rep) is None
    assert rep["image"] == "no image provider configured" and rep["route"] == "vector_fallback"


# ---------------------------------------------------------------- the board figure
def test_photo_figure_reveals_the_real_image_and_labels_it(fake_api):
    p = SP.resolve("human face", "draw a face")
    p["parts"] = {"eye": {"anchor": [p["w"] * 0.4, p["h"] * 0.35], "label": "Eye"},
                  "mouth": {"anchor": [p["w"] * 0.5, p["h"] * 0.55], "label": "Mouth"},
                  "coat": {"anchor": [p["w"] * 0.5, p["h"] * 0.85], "label": "Coat"}}
    st = {}
    f1 = SP.figure_for(p, parts=["Eye", "Mouth"], state=st, key="face")
    photo = f1["items"][0]
    assert photo["t"] == "photo" and photo["src"] == p["image_url"] and photo["reveal"]["ink"]
    labels = [it for it in f1["items"] if it["t"] == "label"]
    assert [l["text"] for l in labels] == ["Eye", "Mouth"] and all(l.get("pointer") for l in labels)
    f2 = SP.figure_for(p, parts=["coat"], state=st, key="face")
    assert f2["anchor"] == f1["id"] and [it["text"] for it in f2["delta"] if it["t"] == "label"] == ["Coat"]
    # labels never overlap each other and stay inside the frame
    boxes = [SP._lbox(it) for it in f2["items"] if it["t"] == "label"]
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
    for b in boxes:
        assert b[0] >= -2 and b[2] <= f2["w"] + 2 and b[1] >= -2 and b[3] <= f2["h"] + 2


def test_lesson_step_gets_a_photo_or_a_clean_vector_fallback(fake_api):
    import board_contract as bc

    raw = {"narration": "n", "say": "s", "new_page": False, "lines": [], "check_in": None,
           "visual": {"type": "sketch", "subject": "plant vs animal cell", "parts": [{"label": "Cell wall", "note": ""}, {"label": "Nucleus", "note": ""}],
                      "arrows": [], "highlight": []}}
    g = bc.LessonGuard("plant vs animal cell")
    st = g.apply(bc.to_engine_step(raw, 0, question="plant vs animal cell", state=g.state))
    assert st["diagram"]["kind"] == "notebook_sketch" and st["diagram"]["items"][0]["t"] == "photo"
    assert st["draw"] == "draw_vector" and not st.get("notebook_sketch")  # the photo rides on the figure
    fake_api["fail"] = 2
    raw2 = dict(raw, visual=dict(raw["visual"], subject="kidney nephron"))
    g2 = bc.LessonGuard("explain the kidney nephron")
    st2 = g2.apply(bc.to_engine_step(raw2, 0, question="explain the kidney nephron", state=g2.state))
    assert st2["diagram"]["type"] == "labeled_diagram"  # never a blank board


def test_lewis_stays_a_vector_diagram(fake_api):
    import board_contract as bc

    raw = {"narration": "n", "say": "s", "new_page": False, "lines": [], "check_in": None,
           "visual": {"type": "sketch", "subject": "Lewis structure of CO2", "parts": [], "arrows": [], "highlight": []}}
    st = bc.to_engine_step(raw, 0, question="Lewis structure of CO2", state={})
    assert st["diagram"]["kind"] == "lewis" and fake_api["n"] == 0


def test_resolver_starts_drawing_while_the_lesson_streams(fake_api):
    import board_contract as bc

    class Fake:
        def __init__(self):
            self.chat = type("C", (), {})()
            self.chat.completions = self
            self.calls = []

        def create(self, **kw):
            self.calls.append(kw["response_format"]["json_schema"]["name"])
            body = {"needs_drawing": True, "subject": "human eye", "kind": "illustration", "real_entities": []} \
                if self.calls[-1] == "needs_drawing" else {"subject_correct": True, "has_text": False, "parts": []}
            return type("R", (), {"choices": [type("X", (), {"message": type("M", (), {"content": json.dumps(body)})()})()]})()

    fake = Fake()
    r = bc.make_resolver(fake, "gpt-4o-mini", "how does the eye focus light?", [])
    r.start()
    p = r("human eye", "how does the eye focus light?")
    r.shutdown()
    assert p and p["kind"] == "photo" and fake_api["n"] == 1 and fake.calls.count("needs_drawing") == 1
