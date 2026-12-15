"""Tier 2 tracing (sketch_trace v3) and the image route: thin ink, broad dark fills, washes, QA, retry."""

import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
pytest.importorskip("skimage")

import sketch_trace as ST  # noqa: E402

CREAM = (247, 251, 252)  # BGR of #FCFBF7


def _png(img) -> bytes:
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()


def portrait_like() -> bytes:
    """A cream page with: a face outline + features in thin ink, a BROAD black hair mass, and two
    watercolour fills (skin, a blue coat). The black-hair case is the bug we hit before."""
    img = np.full((800, 800, 3), CREAM, np.uint8)
    cv2.ellipse(img, (400, 380), (150, 190), 0, 0, 360, (150, 190, 236), -1)  # skin wash (BGR)
    cv2.ellipse(img, (400, 300), (175, 120), 0, 180, 360, (24, 22, 26), -1)   # broad black hair
    cv2.rectangle(img, (260, 560), (540, 760), (225, 160, 110), -1)          # blue coat wash
    cv2.ellipse(img, (400, 380), (150, 190), 0, 0, 360, (24, 27, 30), 3)    # face outline (thin ink)
    for x in (345, 455):
        cv2.circle(img, (x, 370), 14, (24, 27, 30), 3)                          # eyes
    cv2.line(img, (400, 390), (390, 440), (24, 27, 30), 3)                     # nose
    cv2.ellipse(img, (400, 480), (45, 18), 0, 10, 170, (24, 27, 30), 3)        # mouth
    cv2.rectangle(img, (260, 560), (540, 760), (24, 27, 30), 3)                # coat outline
    return _png(img)


def test_thin_lines_are_ink_and_broad_black_is_a_wash():
    p = ST.trace(portrait_like())
    ink = [s for s in p["strokes"] if s["phase"] == "ink"]
    washes = [s for s in p["strokes"] if s["phase"] == "wash"]
    assert 8 <= len(ink) <= 200, len(ink)
    colours = {w["color"] for w in washes}
    assert ST.CHARCOAL in colours or ST.INDIGO in colours, colours  # the hair is paint, not spiky ink
    # the hair's outer contour is inked once, not skeletonized into a spiky interior
    hair_like = [s for s in ink if s["pts"][0] == s["pts"][-1] and len(s["pts"]) >= 8]
    assert hair_like, "broad dark region should get an outer contour stroke"
    # order: all ink, then the washes (two glazes are laid by the board)
    phases = [s["phase"] for s in p["strokes"]]
    assert phases == sorted(phases, key=lambda ph: 0 if ph == "ink" else 1)
    ok, reasons = ST.qa(p)
    assert ok, reasons


def test_colours_snap_to_the_house_palette():
    p = ST.trace(portrait_like())
    allowed = set(ST.PALETTE) | {ST.CHARCOAL, ST.INDIGO, ST.ROSE}
    for w in (s for s in p["strokes"] if s["phase"] == "wash"):
        assert w["color"] in allowed, w["color"]


def test_drawing_is_cropped_to_fill_its_panel():
    img = np.full((1000, 1000, 3), CREAM, np.uint8)
    cv2.circle(img, (500, 500), 120, (24, 27, 30), 3)
    cv2.circle(img, (500, 500), 100, (150, 190, 236), -1)
    p = ST.trace(_png(img))
    xs = [x for s in p["strokes"] for x, _ in s["pts"]]
    ys = [y for s in p["strokes"] for _, y in s["pts"]]
    assert min(xs) < 12 and max(xs) > 88 and min(ys) < 12 and max(ys) > 88
    assert abs(p["aspect"] - 1.0) < 0.1


def test_messy_trace_fails_qa():
    rng = np.random.default_rng(3)
    img = np.full((800, 800, 3), CREAM, np.uint8)
    for _ in range(1500):  # scribbly noise: hundreds of tiny fragments
        x, y = rng.integers(20, 780, 2)
        cv2.line(img, (int(x), int(y)), (int(x + rng.integers(-6, 6)), int(y + rng.integers(-6, 6))), (24, 27, 30), 2)
    ok, reasons = ST.qa(ST.trace(_png(img)))
    assert not ok and reasons


def test_image_route_retries_simpler_then_falls_back(monkeypatch, tmp_path):
    import sketch_pipeline as SP
    from lucidpie import sketch_service as ss2
    import sketch_service as ss

    for mod in (ss, ss2):
        monkeypatch.setattr(mod, "_CACHE_DIR", tmp_path)
        monkeypatch.setattr(mod, "image_gen_provider", lambda: "openai")
    calls = []
    rng = np.random.default_rng(5)
    noise = np.full((600, 600, 3), CREAM, np.uint8)
    for _ in range(1500):
        x, y = rng.integers(10, 590, 2)
        cv2.line(noise, (int(x), int(y)), (int(x + 4), int(y + 3)), (24, 27, 30), 2)

    def fake_gen(subject, people=(), reference=None, simpler=False):
        calls.append(simpler)
        return _png(noise) if not simpler else portrait_like()

    for mod in (ss, ss2):
        monkeypatch.setattr(mod, "generate_notebook_sketch_image", fake_gen)
    # A messy trace (e.g. two cells side by side) only shapes the pen's reveal path: the real image is kept.
    looks = iter([{"subject_correct": False, "has_text": False, "parts": []},
                  {"subject_correct": True, "has_text": False, "parts": []}])
    monkeypatch.setattr(SP, "look", lambda *a, **k: next(looks))
    rep = {}
    p = SP.resolve("portrait of Ada Lovelace", "who was Ada Lovelace?", report=rep, tier="illustration")
    # Only the vision check rejects: first draw "wrong subject" -> one simpler retry, which is shown.
    assert calls == [False, True]
    assert p and rep["route"] == "image" and p["kind"] == "photo" and p["reveal"]["ink"]
    assert rep["image_attempts"][0]["qa"] != "ok" and rep["image_attempts"][1]["qa"] == "ok"
    # cached: the next student pays nothing
    calls.clear()
    again = SP.resolve("Ada Lovelace portrait", "who was Ada Lovelace?", report=(r2 := {}), tier="illustration")
    assert again and r2["route"] == "cache" and not calls



def test_messy_trace_does_not_drop_a_good_image(monkeypatch, tmp_path):
    import sketch_pipeline as SP
    from lucidpie import sketch_service as ss2
    import sketch_service as ss

    for mod in (ss, ss2):
        monkeypatch.setattr(mod, "_CACHE_DIR", tmp_path)
        monkeypatch.setattr(mod, "image_gen_provider", lambda: "openai")
    calls = []
    two = np.full((600, 900, 3), CREAM, np.uint8)  # two separate subjects, open outlines
    cv2.ellipse(two, (220, 300), (160, 200), 0, 20, 330, (24, 27, 30), 4)
    cv2.circle(two, (660, 300), 170, (24, 27, 30), 4)
    for k in range(60):
        cv2.line(two, (100 + 9 * k, 120), (110 + 9 * k, 480), (60, 140, 60), 1)

    def fake_gen(subject, people=(), reference=None, simpler=False):
        calls.append(simpler)
        return _png(two)

    for mod in (ss, ss2):
        monkeypatch.setattr(mod, "generate_notebook_sketch_image", fake_gen)
    monkeypatch.setattr(SP, "look", lambda *a, **k: {"subject_correct": True, "has_text": False, "parts": []})
    rep = {}
    p = SP.resolve("plant vs animal cell", "plant vs animal cell", report=rep)
    assert calls == [False]  # first good image is used: no second paid call, no fallback
    assert p and rep["route"] == "image" and p["kind"] == "photo"
