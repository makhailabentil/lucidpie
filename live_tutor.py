"""
Live Handwritten AI Tutor — streaming LLM → structured board steps.

Platform-agnostic step schema (web + future mobile) is documented in
docs/LIVE_TUTOR_API.md and mirrored by the TypeScript-ish comments below.

SSE event types:
  - status: { type, message }
  - step:   { type, index, step: LiveTutorStep }
  - done:   { type }
  - error:  { type, message }
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema (keep in sync with docs/LIVE_TUTOR_API.md)
# ---------------------------------------------------------------------------
#
# MarkerColor = "ink" | "blue" | "red" | "green" | "purple" | "orange"
#   "ink" (or omitted) = student's chosen main Ink selector color
#
# LiveTutorLine = str | { "text": str, "color"?: MarkerColor }
#
# LiveTutorStep = {
#   "say": str,
#   "color": optional MarkerColor,   # default for this step's lines/diagram
#   "lines": list[LiveTutorLine],    # markup: *circle* _underline_ ~strike~ ==highlight==
#   "diagram": optional {
#       "type": "tree" | "flow" | "axes_curve",
#       "color": optional MarkerColor,
#       ... type-specific fields ...
#   },
#   "arrows": optional list[{ "x0","y0","x1","y1","bend"?,"head"?,"color"? }],
#   "new_page": optional bool,
# }
#

MARKER_COLORS = frozenset({"ink", "blue", "red", "green", "purple", "orange"})

# Semantic aliases the model may emit; normalized to named marker colors.
MARKER_SEMANTIC_ALIASES = {
    "default": "ink",
    "main": "ink",
    "setup": "ink",
    "body": "ink",
    "step": "blue",
    "steps": "blue",
    "work": "blue",
    "worked": "blue",
    "formula": "red",
    "formulas": "red",
    "key": "red",
    "warn": "red",
    "warning": "red",
    "watch": "red",
    "watchout": "red",
    "check": "green",
    "checks": "green",
    "note": "green",
    "notes": "green",
    "ok": "green",
    "label": "purple",
    "labels": "purple",
    "accent": "orange",
    "highlight_marker": "orange",  # not the ==highlighter== swipe
}


def normalize_marker_color(value: Any) -> Optional[str]:
    """Return a canonical marker color id, or None (meaning default/ink)."""
    if value is None:
        return None
    raw = str(value).strip().lower().replace("-", "").replace("_", "")
    if not raw or raw in ("ink", "default", "main", "none", "null"):
        return None  # omit → client uses student's Ink selector
    # Accept underscored semantic keys too
    key = str(value).strip().lower().replace("-", "_")
    if key in MARKER_COLORS and key != "ink":
        return key
    if key in MARKER_SEMANTIC_ALIASES:
        mapped = MARKER_SEMANTIC_ALIASES[key]
        return None if mapped == "ink" else mapped
    # Compact forms without underscore
    compact_aliases = {k.replace("_", ""): v for k, v in MARKER_SEMANTIC_ALIASES.items()}
    if raw in compact_aliases:
        mapped = compact_aliases[raw]
        return None if mapped == "ink" else mapped
    if raw in MARKER_COLORS and raw != "ink":
        return raw
    return None


LIVE_TUTOR_SYSTEM_PROMPT = """You are LucidPie's Live Handwritten Tutor — a warm, expert tutor who explains on a notebook whiteboard by HANDWRITING with colored markers (like a real professor).

You MUST respond ONLY with NDJSON: one JSON object per line, no markdown fences, no commentary outside JSON.

Each line is one tutoring step with this shape:
{"say":"<1-2 spoken sentences>","color":"ink","lines":["<line>",{"text":"<colored line>","color":"red"}],"diagram":null,"new_page":false}

Marker colors (optional; omit or use "ink" for the student's chosen main ink):
- "ink" — setup, headings, ordinary explanation (DEFAULT — use most of the time)
- "blue" — worked steps / intermediate reasoning
- "red" — key formulas, final boxed answers, watch-outs / common mistakes
- "green" — checks, "verify", side notes, tips
- "purple" or "orange" — diagram labels, small callouts (rare)

Color rules — be a great tutor, NOT a rainbow:
- Most lines should use default/"ink". Switch color only when it teaches something.
- Prefer step-level "color" when a whole step is one role (e.g. a blue worked step).
- Use per-line {"text":"...","color":"red"} sparingly for one key formula inside a mixed step.
- Never color every line differently. Typically 0–2 non-ink colors per explanation.
- Annotations (*circle*, _underline_, ~strike~, ==highlight==) still work in any color.

Rules for "lines" (what the pen writes):
- Keep each line short (ideally under 60 characters). Prefer 1–3 lines per step.
- A line may be a string OR {"text":"...","color":"blue"|"red"|"green"|"purple"|"orange"|"ink"}.
- Use markup when helpful: *circle*, _underline_, ~strike~, ==highlight==.
- Math-friendly tokens: x^2, log_{2}(n), ->, <-, <=, >=, !=, pi, sqrt
- Do NOT use LaTeX $...$ or Markdown headings/bullets on the board.

Rules for "say":
- Conversational spoken explanation synced to that board step (1–2 sentences).
- No markup in "say".

Optional "diagram" (use sparingly):
- {"type":"tree","color":"blue","levels":[["n"],["n/2","n/2"]]}
- {"type":"flow","color":"purple","boxes":["Input","Process","Output"]}
- {"type":"axes_curve","label_x":"x","label_y":"y","annotate":"tangent"}
Use null when no diagram.

"new_page": true only when the board should clear for a fresh page mid-explanation.

Stream step-by-step: emit the first step ASAP, then more steps (typically 4–10).
Do not emit a single giant step. Build the explanation progressively.
"""


def _sse(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def normalize_line(item: Any) -> Optional[Any]:
    """Normalize a board line to str or {text, color?}."""
    if isinstance(item, str):
        text = item.rstrip()
        return text if text != "" or item == "" else None
    if isinstance(item, dict):
        text = (item.get("text") or item.get("line") or item.get("content") or "").rstrip()
        if text == "" and item.get("text") != "":
            return None
        color = normalize_marker_color(item.get("color") or item.get("ink") or item.get("marker"))
        if color:
            return {"text": text, "color": color}
        return text
    return None


def normalize_step(raw: Any, index: int = 0) -> Optional[Dict[str, Any]]:
    """Validate/normalize a step object into the public schema."""
    if not isinstance(raw, dict):
        return None
    say = (raw.get("say") or raw.get("cap") or "").strip()
    step_color = normalize_marker_color(raw.get("color") or raw.get("ink") or raw.get("marker"))
    lines_raw = raw.get("lines")
    if isinstance(lines_raw, str):
        lines_raw = [lines_raw]
    if not isinstance(lines_raw, list):
        lines_raw = []
    lines: List[Any] = []
    for item in lines_raw:
        norm = normalize_line(item)
        if norm is None:
            continue
        lines.append(norm)
    while lines and lines[-1] == "":
        lines.pop()
    diagram = raw.get("diagram")
    if diagram is not None and not isinstance(diagram, dict):
        diagram = None
    if isinstance(diagram, dict):
        dtype = diagram.get("type")
        if dtype not in ("tree", "flow", "axes_curve"):
            diagram = None
        else:
            diagram = dict(diagram)
            dcolor = normalize_marker_color(
                diagram.get("color") or diagram.get("ink") or diagram.get("marker")
            )
            if dcolor:
                diagram["color"] = dcolor
            else:
                diagram.pop("color", None)
                diagram.pop("ink", None)
                diagram.pop("marker", None)
    arrows = raw.get("arrows")
    if arrows is not None and not isinstance(arrows, list):
        arrows = None
    elif isinstance(arrows, list):
        cleaned_arrows = []
        for a in arrows:
            if not isinstance(a, dict):
                continue
            aa = dict(a)
            acolor = normalize_marker_color(aa.get("color") or aa.get("ink") or aa.get("marker"))
            if acolor:
                aa["color"] = acolor
            else:
                aa.pop("color", None)
                aa.pop("ink", None)
                aa.pop("marker", None)
            cleaned_arrows.append(aa)
        arrows = cleaned_arrows or None
    new_page = bool(raw.get("new_page") or False)
    if not say and not lines and not diagram:
        return None
    if not say and lines:
        first = lines[0]
        preview = first if isinstance(first, str) else (first.get("text") or "")
        say = f"Writing: {preview[:80]}"
    out: Dict[str, Any] = {
        "say": say,
        "lines": lines[:12],
        "diagram": diagram,
        "arrows": arrows,
        "new_page": new_page,
        "index": index,
    }
    if step_color:
        out["color"] = step_color
    return out


def parse_ndjson_chunk(buffer: str) -> tuple[List[Dict[str, Any]], str]:
    """Pull complete NDJSON objects from a streaming text buffer."""
    objects: List[Dict[str, Any]] = []
    while True:
        nl = buffer.find("\n")
        if nl < 0:
            break
        line, buffer = buffer[:nl], buffer[nl + 1 :]
        line = line.strip().lstrip("\ufeff")
        if not line:
            continue
        # Tolerate accidental markdown fences or commas
        if line in ("```", "```json", "```ndjson"):
            continue
        if line.endswith(","):
            line = line[:-1].rstrip()
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            # Try extracting a JSON object substring
            m = re.search(r"\{[\s\S]*\}", line)
            if not m:
                continue
            try:
                obj = json.loads(m.group(0))
            except json.JSONDecodeError:
                continue
        if isinstance(obj, dict):
            objects.append(obj)
    return objects, buffer


def fallback_steps_for_question(question: str, context: str = "") -> List[Dict[str, Any]]:
    """Deterministic offline steps when no LLM is available (shows marker colors)."""
    q = (question or "this topic").strip()
    short = q if len(q) <= 48 else q[:45] + "..."
    steps = [
        {
            "say": f"Let's work through this together: {short}",
            "color": "ink",
            "lines": [f"_Question_: {short}"],
            "diagram": None,
            "new_page": False,
        },
        {
            "say": "First I'll name the core idea in the main marker, then switch colors for the worked steps.",
            "lines": ["Core idea: break it into *small steps*"],
            "diagram": None,
            "new_page": False,
        },
        {
            "say": "In blue, here's the worked path from what we know to what we're solving.",
            "color": "blue",
            "lines": ["Known -> Reason -> Unknown"],
            "diagram": {
                "type": "flow",
                "color": "blue",
                "boxes": ["Known", "Reason", "Answer"],
            },
            "new_page": False,
        },
        {
            "say": "I'll put the key formula in red — that's the piece to remember — and a green check tip beside it.",
            "lines": [
                {"text": "Key result: ==remember this==", "color": "red"},
                {"text": "Check: does it match the setup?", "color": "green"},
            ],
            "diagram": None,
            "new_page": False,
        },
        {
            "say": "Ask a follow-up anytime — I'll keep color-coding the board like a real tutor.",
            "color": "purple",
            "lines": [{"text": "Tip: ask a follow-up anytime", "color": "purple"}],
            "diagram": None,
            "new_page": False,
        },
    ]
    if context.strip():
        steps.insert(
            1,
            {
                "say": "I'm using your study notes as context while I explain.",
                "color": "green",
                "lines": [{"text": "Using your _study notes_ as context", "color": "green"}],
                "diagram": None,
                "new_page": False,
            },
        )
    return steps


def build_messages(
    question: str,
    history: Optional[List[Dict[str, str]]] = None,
    context: str = "",
) -> List[Dict[str, str]]:
    system = LIVE_TUTOR_SYSTEM_PROMPT
    if context.strip():
        system += (
            "\n\nSTUDY MATERIAL CONTEXT (use this when tutoring; do not dump it verbatim):\n"
            + context.strip()[:8000]
        )
    messages: List[Dict[str, str]] = [{"role": "system", "content": system}]
    for turn in (history or [])[-16:]:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            # History may contain prior spoken summaries; keep compact
            messages.append({"role": role, "content": content[:2000]})
    messages.append(
        {
            "role": "user",
            "content": (
                "Tutor me on this question. Emit NDJSON tutoring steps now.\n\n"
                f"Question: {question.strip()}"
            ),
        }
    )
    return messages


def _iter_openai_text_deltas(client: Any, model: str, messages: List[Dict[str, str]]) -> Iterable[str]:
    """Synchronous generator of text deltas from OpenAI chat streaming."""
    stream = client.chat.completions.create(
        model=model,
        messages=messages,
        max_tokens=1800,
        temperature=0.35,
        stream=True,
    )
    for chunk in stream:
        try:
            delta = chunk.choices[0].delta.content or ""
        except Exception:
            delta = ""
        if delta:
            yield delta


async def stream_live_tutor_events(
    *,
    question: str,
    history: Optional[List[Dict[str, str]]] = None,
    context: str = "",
    processor: Any = None,
) -> AsyncIterator[str]:
    """
    Yield SSE strings for a live tutor session.
    Uses OpenAI streaming when available; otherwise emits fallback steps.
    """
    import asyncio

    question = (question or "").strip()
    if not question:
        yield _sse({"type": "error", "message": "Question is required"})
        return

    yield _sse({"type": "status", "message": "Tutor is picking up the pen..."})

    client = getattr(processor, "client", None) if processor is not None else None
    model = getattr(processor, "model", None) if processor is not None else None

    if not client:
        steps = fallback_steps_for_question(question, context)
        for i, raw in enumerate(steps):
            step = normalize_step(raw, i)
            if step:
                yield _sse({"type": "step", "index": i, "step": step})
                await asyncio.sleep(0)  # let the event loop flush SSE
        yield _sse({"type": "done"})
        return

    messages = build_messages(question, history, context)
    buffer = ""
    index = 0
    loop = asyncio.get_event_loop()
    queue: asyncio.Queue = asyncio.Queue()
    SENTINEL = object()

    def _producer() -> None:
        try:
            for delta in _iter_openai_text_deltas(client, model, messages):
                loop.call_soon_threadsafe(queue.put_nowait, ("delta", delta))
            loop.call_soon_threadsafe(queue.put_nowait, ("end", None))
        except Exception as exc:  # noqa: BLE001
            loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, SENTINEL)

    try:
        prod_future = loop.run_in_executor(None, _producer)
        while True:
            item = await queue.get()
            if item is SENTINEL:
                break
            kind, payload = item
            if kind == "error":
                raise payload
            if kind == "end":
                continue
            buffer += payload
            objs, buffer = parse_ndjson_chunk(buffer)
            for obj in objs:
                step = normalize_step(obj, index)
                if not step:
                    continue
                yield _sse({"type": "step", "index": index, "step": step})
                index += 1
        await prod_future

        if buffer.strip():
            objs, _ = parse_ndjson_chunk(buffer + "\n")
            for obj in objs:
                step = normalize_step(obj, index)
                if not step:
                    continue
                yield _sse({"type": "step", "index": index, "step": step})
                index += 1

        if index == 0:
            text = buffer.strip() or "Let's break this down step by step."
            for i, raw in enumerate(fallback_steps_for_question(question, context)):
                if i == 0:
                    raw = {
                        "say": text[:220],
                        "lines": [
                            f"_Topic_: {(question[:50] + '...') if len(question) > 50 else question}"
                        ],
                        "diagram": None,
                        "new_page": False,
                    }
                step = normalize_step(raw, i)
                if step:
                    yield _sse({"type": "step", "index": i, "step": step})
                    index += 1
        yield _sse({"type": "done"})
    except Exception as e:
        logger.exception("live tutor stream failed")
        yield _sse({"type": "error", "message": f"Tutor stream failed: {e}"})
        if index == 0:
            for i, raw in enumerate(fallback_steps_for_question(question, context)):
                step = normalize_step(raw, i)
                if step:
                    yield _sse({"type": "step", "index": i, "step": step})
            yield _sse({"type": "done"})
