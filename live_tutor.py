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
# LiveTutorStep = {
#   "say": str,                 # caption / spoken explanation
#   "lines": list[str],         # handwritten lines; markup: *circle* _underline_ ~strike~ ==highlight==
#   "diagram": optional {       # sketched diagram
#       "type": "tree" | "flow" | "axes_curve",
#       ... type-specific fields ...
#   },
#   "arrows": optional list[{ "x0","y0","x1","y1","bend"?,"head"? }],
#   "new_page": optional bool,
# }
#

LIVE_TUTOR_SYSTEM_PROMPT = """You are LucidPie's Live Handwritten Tutor — a warm, expert tutor who explains on a notebook whiteboard by HANDWRITING.

You MUST respond ONLY with NDJSON: one JSON object per line, no markdown fences, no commentary outside JSON.

Each line is one tutoring step with this exact shape:
{"say":"<1-2 spoken sentences for the caption bar>","lines":["<handwritten line 1>","<line 2>"],"diagram":null,"new_page":false}

Rules for "lines" (what the pen writes):
- Keep each line short (ideally under 60 characters). Prefer 1–3 lines per step.
- Use markup when helpful:
  *circle* important terms, _underline_ key phrases, ~strike~ misconceptions, ==highlight== final answers.
- Math-friendly tokens: x^2, log_{2}(n), ->, <-, <=, >=, !=, pi, sqrt
- Do NOT use LaTeX $...$ or Markdown headings/bullets on the board — write like a teacher with a pen.

Rules for "say":
- Conversational spoken explanation synced to that board step (1–2 sentences).
- No markup in "say".

Optional "diagram" (use sparingly, when a sketch clearly helps):
- {"type":"tree","levels":[["n"],["n/2","n/2"],["n/4","n/4","n/4","n/4"]]}
- {"type":"flow","boxes":["Input","Process","Output"]}
- {"type":"axes_curve","label_x":"x","label_y":"y","annotate":"tangent"}
Use null when no diagram.

"new_page": true only when the board should clear for a fresh page mid-explanation.

Stream step-by-step: emit the first step ASAP, then more steps as you continue (typically 4–10 steps total).
Do not emit a single giant step. Build the explanation progressively.
"""


def _sse(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def normalize_step(raw: Any, index: int = 0) -> Optional[Dict[str, Any]]:
    """Validate/normalize a step object into the public schema."""
    if not isinstance(raw, dict):
        return None
    say = (raw.get("say") or raw.get("cap") or "").strip()
    lines = raw.get("lines")
    if isinstance(lines, str):
        lines = [lines]
    if not isinstance(lines, list):
        lines = []
    lines = [str(x).rstrip() for x in lines if str(x).strip() != "" or x == ""]
    # Drop empty trailing-only lines
    while lines and lines[-1] == "":
        lines.pop()
    diagram = raw.get("diagram")
    if diagram is not None and not isinstance(diagram, dict):
        diagram = None
    if isinstance(diagram, dict):
        dtype = diagram.get("type")
        if dtype not in ("tree", "flow", "axes_curve"):
            diagram = None
    arrows = raw.get("arrows")
    if arrows is not None and not isinstance(arrows, list):
        arrows = None
    new_page = bool(raw.get("new_page") or False)
    if not say and not lines and not diagram:
        return None
    if not say and lines:
        say = f"Writing: {lines[0][:80]}"
    return {
        "say": say,
        "lines": lines[:12],
        "diagram": diagram,
        "arrows": arrows,
        "new_page": new_page,
        "index": index,
    }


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
    """Deterministic offline steps when no LLM is available."""
    q = (question or "this topic").strip()
    short = q if len(q) <= 48 else q[:45] + "..."
    steps = [
        {
            "say": f"Let's work through this together: {short}",
            "lines": [f"_Question_: {short}"],
            "diagram": None,
            "new_page": False,
        },
        {
            "say": "I'll start by naming the core idea, then break it into clear steps.",
            "lines": ["Core idea: break it into *small steps*"],
            "diagram": None,
            "new_page": False,
        },
        {
            "say": "Connect what you already know to what we're solving.",
            "lines": ["Known -> Unknown", "Use definitions, then ==check=="],
            "diagram": {"type": "flow", "boxes": ["Known", "Reason", "Answer"]},
            "new_page": False,
        },
        {
            "say": "When the live AI key is configured, you'll get a full handwritten walkthrough for any question.",
            "lines": ["Tip: ask a follow-up anytime", "I can keep writing on this board"],
            "diagram": None,
            "new_page": False,
        },
    ]
    if context.strip():
        steps.insert(
            1,
            {
                "say": "I'm using your study notes as context while I explain.",
                "lines": ["Using your _study notes_ as context"],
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
