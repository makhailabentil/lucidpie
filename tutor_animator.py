"""
Handwritten animation service using handanim for live tutor whiteboard writing.

Two rendering paths:
  1. generate_whiteboard_frames() — returns progressive SVG snapshots for real-time
     playback on the client (live drawing on the whiteboard).
  2. generate_whiteboard_video()  — renders an MP4 file for downloading recorded
     tutor/lecture sessions.
"""

import hashlib
import os
import re
import tempfile
import logging
from typing import Optional, List, Tuple

logger = logging.getLogger(__name__)

try:
    from handanim.core import Scene
    from handanim.animations import SketchAnimation
    from handanim.primitives import Text, Math
    from handanim.core.styles import StrokeStyle, SketchStyle
    import cairo as _cairo
    import numpy as _np
    HANDANIM_AVAILABLE = True
    print("[animator-debug] handanim + cairo loaded successfully")
except ImportError as e:
    HANDANIM_AVAILABLE = False
    print(f"[animator-debug] handanim/cairo import FAILED: {e}")
except Exception as e:
    HANDANIM_AVAILABLE = False
    print(f"[animator-debug] handanim/cairo unexpected error: {e}")

CACHE_DIR = os.path.join(tempfile.gettempdir(), "lucidpie_whiteboard_cache")
os.makedirs(CACHE_DIR, exist_ok=True)

SCENE_WIDTH = 800
SCENE_HEIGHT = 200
SCENE_FPS = 18

STROKE_COLOR = (0.08, 0.08, 0.12)
STROKE_WIDTH = 1.6


def _cache_key(content: str, kind: str) -> str:
    return hashlib.sha256(f"{kind}:{content}".encode()).hexdigest()[:16]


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


def _build_scene(segments: List[dict], transparent_bg: bool = True):
    """
    Shared helper: create a handanim Scene with Text/Math drawables laid out
    vertically.  Returns (scene, total_duration, canvas_height) or None.
    """
    print(f"[animator-debug] _build_scene called with {len(segments)} segments, transparent_bg={transparent_bg}")
    y_cursor = 40
    drawables: List[Tuple[str, str, int]] = []
    for seg in segments:
        kind = seg.get("type", "text")
        content = seg.get("content", "").strip()
        if not content:
            continue
        if kind == "text":
            for line_text in _layout_text_lines(content, max_chars_per_line=55):
                drawables.append(("text", line_text, y_cursor))
                y_cursor += 45
        elif kind == "math":
            drawables.append(("math", content, y_cursor))
            y_cursor += 65
        y_cursor += 10

    print(f"[animator-debug] Drawables created: {len(drawables)}")
    if not drawables:
        return None

    canvas_height = max(SCENE_HEIGHT, y_cursor + 30)
    bg = None if transparent_bg else (1, 1, 1)
    print(f"[animator-debug] Creating Scene: {SCENE_WIDTH}x{canvas_height} fps={SCENE_FPS} bg={bg}")
    scene = Scene(width=SCENE_WIDTH, height=canvas_height, fps=SCENE_FPS,
                  background_color=bg)

    total_duration = min(max(len(drawables) * 1.5, 3.0), 15.0)
    per_item = total_duration / len(drawables)
    print(f"[animator-debug] total_duration={total_duration}, per_item={per_item}")

    added_count = 0
    for i, (kind, content, y) in enumerate(drawables):
        start = i * per_item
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
            scene.add(SketchAnimation(start_time=start, duration=per_item), drawable=d)
            added_count += 1
        except Exception as e:
            print(f"[animator-debug] Failed to create drawable {i} ({kind}): {e}")
            import traceback
            traceback.print_exc()

    print(f"[animator-debug] Added {added_count}/{len(drawables)} drawables to scene")
    return scene, total_duration, canvas_height


def _clean_svg_for_web(raw_svg: str, width: int, height: int) -> str:
    """Strip XML declaration and make the SVG responsive for web embedding."""
    svg = re.sub(r'<\?xml[^?]*\?>\s*', '', raw_svg)
    svg = re.sub(
        r'(<svg[^>]*)\bwidth="[^"]*"',
        r'\1width="100%"',
        svg,
    )
    svg = re.sub(
        r'(<svg[^>]*)\bheight="[^"]*"',
        r'\1height="auto"',
        svg,
    )
    if 'viewBox' not in svg:
        svg = svg.replace('<svg ', f'<svg viewBox="0 0 {width} {height}" ', 1)
    return svg


# ── Live whiteboard: progressive SVG frames ──────────────────────────


def generate_whiteboard_frames(
    segments: List[dict],
    num_frames: int = 12,
) -> Optional[dict]:
    """
    Render progressive SVG snapshots showing handwriting being drawn.
    Returns {frames: [svg_string, …], duration: float, frame_interval: float,
             width: int, height: int} or None.
    """
    print(f"[animator-debug] generate_whiteboard_frames called. HANDANIM_AVAILABLE={HANDANIM_AVAILABLE}")
    print(f"[animator-debug] segments={segments}")
    if not HANDANIM_AVAILABLE:
        print("[animator-debug] ABORT: handanim not available")
        return None

    result = _build_scene(segments, transparent_bg=True)
    print(f"[animator-debug] _build_scene returned: {result is not None}")
    if result is None:
        print("[animator-debug] ABORT: _build_scene returned None (no drawables?)")
        return None
    scene, total_duration, canvas_height = result
    print(f"[animator-debug] scene built: duration={total_duration}, height={canvas_height}, fps={scene.fps}")

    try:
        print("[animator-debug] Creating event timeline...")
        opsset_list = scene.create_event_timeline(max_length=total_duration + 0.5)
        print(f"[animator-debug] Timeline length: {len(opsset_list) if opsset_list else 0}")
        if not opsset_list:
            print("[animator-debug] ABORT: empty timeline")
            return None

        frames: List[str] = []
        for fi in range(num_frames):
            t = (fi + 1) / num_frames * total_duration
            idx = int(min(round(t * scene.fps), len(opsset_list) - 1))
            frame_ops = opsset_list[idx]

            svg_path = os.path.join(CACHE_DIR, f"_frametmp_{fi}.svg")
            try:
                with _cairo.SVGSurface(svg_path, scene.width, canvas_height) as surface:
                    ctx = _cairo.Context(surface)
                    scene.viewport.apply_to_context(ctx)
                    frame_ops.render(ctx)
                    surface.finish()

                with open(svg_path, "r", encoding="utf-8") as fh:
                    raw = fh.read()
                frames.append(_clean_svg_for_web(raw, scene.width, canvas_height))
            except Exception as frame_err:
                print(f"[animator-debug] Frame {fi} render error: {frame_err}")
            finally:
                if os.path.exists(svg_path):
                    os.remove(svg_path)

        print(f"[animator-debug] Generated {len(frames)} SVG frames (duration={total_duration:.1f}s)")
        if frames:
            print(f"[animator-debug] First frame preview (100 chars): {frames[0][:100]}")
        return {
            "frames": frames,
            "duration": total_duration,
            "frame_interval": total_duration / num_frames,
            "width": SCENE_WIDTH,
            "height": canvas_height,
        }
    except Exception as e:
        import traceback
        print(f"[animator-debug] SVG frame generation EXCEPTION: {e}")
        traceback.print_exc()
        return None


# ── Recorded session download: MP4 video ─────────────────────────────


def generate_whiteboard_video(
    segments: List[dict],
    output_format: str = "mp4",
) -> Optional[str]:
    """
    Render a full whiteboard animation video for session download.
    Returns the file path or None.
    """
    if not HANDANIM_AVAILABLE:
        return None

    content_key = "|".join(f"{s.get('type','')}:{s.get('content','')}" for s in segments)
    cache_name = _cache_key(content_key, "video")
    out_path = os.path.join(CACHE_DIR, f"{cache_name}.{output_format}")
    if os.path.exists(out_path):
        return out_path

    result = _build_scene(segments, transparent_bg=False)
    if result is None:
        return None
    scene, total_duration, _ = result

    try:
        scene.render(out_path, max_length=total_duration + 0.5)
        if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            return out_path
        return None
    except Exception as e:
        logger.error("Video render failed: %s", e)
        if os.path.exists(out_path):
            os.remove(out_path)
        return None


def is_available() -> bool:
    return HANDANIM_AVAILABLE
