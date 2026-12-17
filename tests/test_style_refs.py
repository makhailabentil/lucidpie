"""Cartoon house style: own base prompt (not the 'detailed textbook' one) and reference pictures sent with every request."""
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from lucidpie import sketch_service as ss  # noqa: E402


def test_cartoon_prompt_is_not_detailed():
    p = ss.locked_notebook_prompt("how the heart pumps blood", style_id="cartoon")
    assert p.startswith("Educational illustration of how the heart pumps blood.")
    assert "Detailed" not in p and "textbook-level" not in p
    assert "no chambers" in p


def test_other_styles_unchanged():
    assert ss.locked_notebook_prompt("x", style_id="notebook").startswith("Detailed educational illustration of x")


def test_reference_pictures_sent(monkeypatch, tmp_path):
    png = b"\\x89PNG fake"
    monkeypatch.setattr(ss, "image_path", lambda key: (tmp_path / key) if (tmp_path / key).exists() else None)
    for k in ss.STYLE_CANDIDATES["cartoon"]["ref_keys"].split(","):
        (tmp_path / k).write_bytes(png)
    refs = ss.style_reference_images("cartoon")
    assert len(refs) == 3
    assert "attached pictures show this artist's style" in ss.locked_notebook_prompt("a volcano", style_id="cartoon")

    seen = {}

    class Images:
        def edit(self, **kw):
            seen["edit"] = kw
            return types.SimpleNamespace(data=[types.SimpleNamespace(b64_json="aGk=")])

        def generate(self, **kw):
            seen["generate"] = kw
            return types.SimpleNamespace(data=[types.SimpleNamespace(b64_json="aGk=")])

    fake = types.ModuleType("openai")
    fake.OpenAI = lambda **kw: types.SimpleNamespace(images=Images())
    monkeypatch.setitem(sys.modules, "openai", fake)
    ss._generate_openai_image("prompt", style_refs=refs)
    assert "edit" in seen and isinstance(seen["edit"]["image"], list) and len(seen["edit"]["image"]) == 3


def test_missing_reference_files_fall_back_to_words(monkeypatch):
    monkeypatch.setattr(ss, "image_path", lambda key: None)
    assert ss.style_reference_images("cartoon") == []
    assert "attached pictures" not in ss.locked_notebook_prompt("a volcano", style_id="cartoon")
