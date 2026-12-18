"""Library pictures are stored small (WebP) and older PNG pictures keep working."""

from __future__ import annotations

import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

import sketch_service as ss  # noqa: E402

KEY = "a" * 24


def _picture() -> bytes:
    """A 1024px drawing like the generated ones: paper, black outlines, coloured fills, some texture."""
    rng = np.random.default_rng(1)
    base = (245 + rng.integers(-6, 6, (1024, 1024, 3))).clip(0, 255).astype("uint8")
    im = Image.fromarray(base, "RGB")
    d = ImageDraw.Draw(im)
    d.ellipse([200, 200, 800, 800], fill=(230, 120, 110), outline=(20, 20, 20), width=10)
    d.rectangle([350, 420, 650, 600], fill=(120, 170, 230), outline=(20, 20, 20), width=8)
    d.polygon([(500, 120), (600, 300), (400, 300)], fill=(250, 210, 90), outline=(20, 20, 20))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def test_new_pictures_are_saved_small_and_open(monkeypatch, tmp_path):
    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    png = _picture()
    saved = ss.save_image(KEY, png)
    assert saved and saved.endswith(".webp")
    assert not (tmp_path / f"img_{KEY}.png").exists()
    size = Path(saved).stat().st_size
    assert size < len(png) / 3, (size, len(png))
    im = Image.open(saved)
    assert im.size == (1024, 1024)
    # Close to the original (no visible change on the board).
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB"), dtype=float)
    b = np.asarray(im.convert("RGB"), dtype=float)
    assert np.abs(a - b).mean() < 4


def test_layers_are_made_from_a_webp_picture_and_keep_transparency(monkeypatch, tmp_path):
    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    ss.save_image(KEY, _picture())
    cut = ss.cut_path(KEY)
    ink = ss.ink_path(KEY)
    c0 = ss.color_path(KEY, 0)
    for p in (cut, ink, c0):
        assert p is not None and p.suffix == ".webp", p
        im = Image.open(p)
        im.load()
        assert im.mode == "RGBA"
    # Transparent paper survives the WebP save.
    alpha = np.asarray(Image.open(cut))[..., 3]
    assert (alpha < 20).mean() > 0.2 and (alpha > 235).mean() > 0.1
    # Asking again reuses the saved file (no re-making).
    assert ss.cut_path(KEY) == cut


def test_older_png_pictures_still_serve_and_can_be_compacted(monkeypatch, tmp_path):
    monkeypatch.setattr(ss, "_CACHE_DIR", tmp_path)
    png = _picture()
    old = tmp_path / f"img_{KEY}.png"
    old.write_bytes(png)
    assert ss.image_path(KEY) == old
    cut = ss.cut_path(KEY)  # a layer made from an old PNG is saved small
    assert cut is not None and cut.suffix == ".webp"
    (tmp_path / f"img_{KEY}_ink.png").write_bytes(png)  # an older layer saved as PNG
    assert ss.ink_path(KEY).suffix == ".png"
    out = ss.compact_images()
    assert out["converted"] == 2 and out["failed"] == 0 and out["png_left"] == 0
    assert out["mb_after"] < out["mb_before"]
    assert ss.image_path(KEY).suffix == ".webp"
    Image.open(ss.image_path(KEY)).load()
