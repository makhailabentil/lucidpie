"""
Handwritten animation service using handanim for live tutor whiteboard writing.
Generates animated writing clips (SVG snapshots / GIF) from text and math expressions.
"""

import hashlib
import os
import tempfile
import logging
from typing import Optional, List

logger = logging.getLogger(__name__)

try:
    from handanim.core import Scene
    from handanim.animations import SketchAnimation
    from handanim.primitives import Text, Math, Line
    from handanim.core.styles import StrokeStyle, SketchStyle
    HANDANIM_AVAILABLE = True
except ImportError:
    HANDANIM_AVAILABLE = False
    logger.warning("handanim not installed – whiteboard animations disabled")

CACHE_DIR = os.path.join(tempfile.gettempdir(), "lucidpie_whiteboard_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

SCENE_WIDTH = 800
SCENE_HEIGHT = 200
SCENE_FPS = 18


def _cache_key(content: str, kind: str) -> str:
    h = hashlib.sha256(f"{kind}:{content}".encode()).hexdigest()[:16]
    return h


def _layout_text_lines(text: str, max_chars_per_line: int = 60) -> List[str]:
    """Word-wrap text into lines."""
    words = text.split()
    lines, current = [], ""
    for w in words:
        if current and len(current) + 1 + len(w) > max_chars_per_line:
            lines.append(current)
            current = w
        else:
            current = f"{current} {w}" if current else w
    if current:
        lines.append(current)
    return lines or [""]


def generate_handwritten_text(
    text: str,
    output_format: str = "gif",
) -> Optional[str]:
    """
    Render text as a handwritten animation and return the path to the output file.
    Returns None if handanim is unavailable.
    """
    if not HANDANIM_AVAILABLE:
        return None

    cache_name = _cache_key(text, "text")
    out_path = os.path.join(CACHE_DIR, f"{cache_name}.{output_format}")
    if os.path.exists(out_path):
        return out_path

    lines = _layout_text_lines(text, max_chars_per_line=55)
    line_height = 50
    canvas_height = max(SCENE_HEIGHT, len(lines) * line_height + 60)
    scene = Scene(width=SCENE_WIDTH, height=canvas_height, fps=SCENE_FPS)

    total_duration = min(max(len(text) * 0.06, 2.0), 8.0)
    per_line_duration = total_duration / len(lines)

    for i, line_text in enumerate(lines):
        y_pos = 40 + i * line_height
        t = Text(
            text=line_text,
            position=(40, y_pos),
            font_size=24,
            stroke_style=StrokeStyle(color=(0.1, 0.1, 0.15), width=1.8),
            sketch_style=SketchStyle(roughness=0.6),
        )
        start = i * per_line_duration
        end = start + per_line_duration
        scene.add(SketchAnimation(start_time=start, end_time=end), drawable=t)

    try:
        scene.render(out_path, max_length=total_duration + 0.3)
        return out_path
    except Exception as e:
        logger.error("handanim text render failed: %s", e)
        return None


def generate_handwritten_math(
    tex_expression: str,
    output_format: str = "gif",
) -> Optional[str]:
    """
    Render a TeX math expression as a handwritten animation.
    Returns the file path or None on failure.
    """
    if not HANDANIM_AVAILABLE:
        return None

    cache_name = _cache_key(tex_expression, "math")
    out_path = os.path.join(CACHE_DIR, f"{cache_name}.{output_format}")
    if os.path.exists(out_path):
        return out_path

    scene = Scene(width=SCENE_WIDTH, height=SCENE_HEIGHT, fps=SCENE_FPS)

    duration = min(max(len(tex_expression) * 0.1, 2.0), 10.0)

    m = Math(
        tex_expression=tex_expression,
        position=(40, 80),
        font_size=28,
        stroke_style=StrokeStyle(color=(0.1, 0.1, 0.15), width=1.8),
    )
    scene.add(SketchAnimation(start_time=0, end_time=duration), drawable=m)

    try:
        scene.render(out_path, max_length=duration + 0.3)
        return out_path
    except Exception as e:
        logger.error("handanim math render failed: %s", e)
        return None


def generate_whiteboard_scene(
    segments: List[dict],
    output_format: str = "gif",
) -> Optional[str]:
    """
    Render a multi-segment whiteboard scene.
    Each segment: {"type": "text"|"math", "content": "...", "y": optional_int}

    Returns path to output file.
    """
    if not HANDANIM_AVAILABLE:
        return None

    content_key = "|".join(f"{s['type']}:{s['content']}" for s in segments)
    cache_name = _cache_key(content_key, "scene")
    out_path = os.path.join(CACHE_DIR, f"{cache_name}.{output_format}")
    if os.path.exists(out_path):
        return out_path

    y_cursor = 40
    drawables = []
    for seg in segments:
        if seg["type"] == "text":
            lines = _layout_text_lines(seg["content"], max_chars_per_line=55)
            for line_text in lines:
                drawables.append(("text", line_text, y_cursor))
                y_cursor += 45
        elif seg["type"] == "math":
            drawables.append(("math", seg["content"], y_cursor))
            y_cursor += 65
        y_cursor += 10

    canvas_height = max(SCENE_HEIGHT, y_cursor + 30)
    scene = Scene(width=SCENE_WIDTH, height=canvas_height, fps=SCENE_FPS)

    total_duration = min(max(len(drawables) * 1.5, 3.0), 15.0)
    per_item = total_duration / max(len(drawables), 1)

    for i, (kind, content, y) in enumerate(drawables):
        start = i * per_item
        end = start + per_item
        if kind == "text":
            d = Text(
                text=content,
                position=(40, y),
                font_size=22,
                stroke_style=StrokeStyle(color=(0.1, 0.1, 0.15), width=1.6),
                sketch_style=SketchStyle(roughness=0.5),
            )
        else:
            d = Math(
                tex_expression=content,
                position=(40, y),
                font_size=26,
                stroke_style=StrokeStyle(color=(0.1, 0.1, 0.15), width=1.6),
            )
        scene.add(SketchAnimation(start_time=start, end_time=end), drawable=d)

    try:
        scene.render(out_path, max_length=total_duration + 0.5)
        return out_path
    except Exception as e:
        logger.error("handanim scene render failed: %s", e)
        return None


def is_available() -> bool:
    return HANDANIM_AVAILABLE
