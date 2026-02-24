"""
Handwritten animation service using handanim for live tutor whiteboard writing.
Generates animated writing clips (MP4 / GIF) from text and math expressions.
"""

import hashlib
import os
import tempfile
import logging
from typing import Optional, List, Tuple

logger = logging.getLogger(__name__)

try:
    from handanim.core import Scene
    from handanim.animations import SketchAnimation
    from handanim.primitives import Text, Math
    from handanim.core.styles import StrokeStyle, SketchStyle
    HANDANIM_AVAILABLE = True
    logger.info("handanim loaded successfully")
except ImportError as e:
    HANDANIM_AVAILABLE = False
    logger.warning("handanim not installed – whiteboard animations disabled: %s", e)

CACHE_DIR = os.path.join(tempfile.gettempdir(), "lucidpie_whiteboard_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

SCENE_WIDTH = 800
SCENE_HEIGHT = 200
SCENE_FPS = 18

STROKE_COLOR = (0.08, 0.08, 0.12)
STROKE_WIDTH = 1.6


def _cache_key(content: str, kind: str) -> str:
    h = hashlib.sha256(f"{kind}:{content}".encode()).hexdigest()[:16]
    return h


def _layout_text_lines(text: str, max_chars_per_line: int = 60) -> List[str]:
    """Word-wrap text into lines."""
    words = text.split()
    lines: List[str] = []
    current = ""
    for w in words:
        if current and len(current) + 1 + len(w) > max_chars_per_line:
            lines.append(current)
            current = w
        else:
            current = f"{current} {w}" if current else w
    if current:
        lines.append(current)
    return lines or [""]


def generate_whiteboard_scene(
    segments: List[dict],
    output_format: str = "mp4",
) -> Optional[str]:
    """
    Render a multi-segment whiteboard scene.
    Each segment: {"type": "text"|"math", "content": "..."}

    Returns path to output file or None on failure.
    """
    if not HANDANIM_AVAILABLE:
        return None

    content_key = "|".join(f"{s.get('type','')}:{s.get('content','')}" for s in segments)
    cache_name = _cache_key(content_key, "scene")
    out_path = os.path.join(CACHE_DIR, f"{cache_name}.{output_format}")
    if os.path.exists(out_path):
        return out_path

    y_cursor = 40
    drawables: List[Tuple[str, str, int]] = []  # (kind, content, y_pos)
    for seg in segments:
        kind = seg.get("type", "text")
        content = seg.get("content", "").strip()
        if not content:
            continue
        if kind == "text":
            lines = _layout_text_lines(content, max_chars_per_line=55)
            for line_text in lines:
                drawables.append(("text", line_text, y_cursor))
                y_cursor += 45
        elif kind == "math":
            drawables.append(("math", content, y_cursor))
            y_cursor += 65
        y_cursor += 10

    if not drawables:
        return None

    canvas_height = max(SCENE_HEIGHT, y_cursor + 30)
    scene = Scene(width=SCENE_WIDTH, height=canvas_height, fps=SCENE_FPS,
                  background_color=(1, 1, 1))

    total_duration = min(max(len(drawables) * 1.5, 3.0), 15.0)
    per_item = total_duration / len(drawables)

    for i, (kind, content, y) in enumerate(drawables):
        start = i * per_item
        duration = per_item
        try:
            if kind == "text":
                d = Text(
                    text=content,
                    position=(40, y),
                    font_size=22,
                    stroke_style=StrokeStyle(color=STROKE_COLOR, width=STROKE_WIDTH),
                    sketch_style=SketchStyle(roughness=0.5),
                )
            else:
                d = Math(
                    tex_expression=content,
                    position=(40, y),
                    font_size=26,
                    stroke_style=StrokeStyle(color=STROKE_COLOR, width=STROKE_WIDTH),
                )
            scene.add(SketchAnimation(start_time=start, duration=duration), drawable=d)
        except Exception as e:
            logger.warning("Failed to create drawable for segment %d (%s): %s", i, kind, e)
            continue

    try:
        scene.render(out_path, max_length=total_duration + 0.5)
        if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            logger.info("Rendered whiteboard animation: %s (%.1fs)", out_path, total_duration)
            return out_path
        else:
            logger.error("Render produced empty file: %s", out_path)
            return None
    except Exception as e:
        logger.error("handanim scene render failed: %s", e)
        if os.path.exists(out_path):
            os.remove(out_path)
        return None


def is_available() -> bool:
    return HANDANIM_AVAILABLE
