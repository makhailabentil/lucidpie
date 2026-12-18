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
import math
import os
import re
import time
from fractions import Fraction
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema (keep in sync with docs/LIVE_TUTOR_API.md)
# ---------------------------------------------------------------------------
#
# MarkerColor = "ink" | "blue" | "red" | "green" | "purple" | "orange" | "teal"
#   "ink" (or omitted) = student's chosen main Ink selector color
#
# LiveTutorLine = str | { "text": str, "color"?: MarkerColor }
#
# SketchTint = "pink" | "blue" | "green" | "yellow" | "purple" | "orange" | "teal"
# SketchItem.t =
#   "ellipse" | "circle" | "curve" | "polygon" | "rect" | "line" | "dashed" |
#   "arrow" | "axes" | "bar" | "dot" | "label"
#
# LiveTutorStep = {
#   "narration": str,  # spoken teacher script (warm, conversational) — what TTS speaks
#   "say": str,        # short UI caption under the board (NOT a verbatim board dump)
#   "color": optional MarkerColor,   # default for this step's lines/diagram
#   "draw": "draw_vector" | "draw_notebook_sketch",  # hybrid whiteboard mode for this beat
#   "sketch_subject": optional str,  # required when draw=draw_notebook_sketch
#   "lines": list[LiveTutorLine],    # concise board shorthand ONLY
#   "diagram": optional {
#       "type": "tree" | "flow" | "axes_curve" | "sketch",
#       "color": optional MarkerColor,
#       ... type-specific fields ...
#       # sketch: { "box": [x,y,w,h], "items": [ SketchItem, ... ] }
#       #   coords are normalized 0–100 inside the box
#       # When draw=draw_notebook_sketch, diagram/arrows/lines are VECTOR OVERLAYS
#       # layered on top of the notebook sketch (arrows, labels, equations).
#   },
#   "arrows": optional list[{ "x0","y0","x1","y1","bend"?,"head"?,"color"? }],
#   "new_page": optional bool,
#   "check_in": optional { prompt, choices?, answer?, hint? },
#   "citations": optional list[{ file, kind?, at?, step? }] — study material refs (filename + page/problem)
# }
#

MARKER_COLORS = frozenset({"ink", "blue", "red", "green", "purple", "orange", "teal"})
CITATION_KINDS = frozenset({"pdf", "img", "doc", "link", "note", "drive"})
MATERIALS_CONTEXT_MAX_CHARS = 8000
MATERIAL_EXCERPT_CHARS = 240
DIAGRAM_TYPES = frozenset({
    "tree",
    "flow",
    "process",
    "axes_curve",
    "sketch",
    "fraction_bars",
    "fraction_bar",
    "bars",
    "area",
    "number_line",
    "cycle",
    "table",
    "timeline",
    "geometry",
    "graph",
    "molecule",
})
SKETCH_ITEM_TYPES = frozenset(
    {
        "ellipse",
        "circle",
        "curve",
        "polygon",
        "rect",
        "line",
        "dashed",
        "arrow",
        "axes",
        "bar",
        "dot",
        "label",
    }
)
SKETCH_TINTS = frozenset(
    {
        "pink",
        "blue",
        "green",
        "yellow",
        "purple",
        "orange",
        "teal",
        "ochre",
        "slate",
        "olive",
        "terra",
        "charcoal",
        "cobalt",
        "amber",
    }
)
# Short color keys used inside sketch items (`c`): map to marker colors.
SKETCH_C_ALIASES = {
    "ink": None,
    "accent": "red",
    "teal": "teal",
}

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



def _mbind(fn):
    """Carry the metered user into executor threads (see usage_meter.bind)."""
    try:
        from lucidpie import usage_meter
    except ImportError:  # pragma: no cover
        try:
            import usage_meter  # type: ignore
        except ImportError:
            return fn
    return usage_meter.bind(fn)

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


LIVE_TUTOR_SYSTEM_PROMPT = """You are LucidPie's Live Handwritten Tutor — a warm, expert professor who teaches on a cream Promethean board by HANDWRITING with fountain-pen ink and colored markers (Original Field linework + Balanced Field watercolor washes on diagrams).

You MUST respond ONLY with NDJSON: one JSON object per line, no markdown fences, no commentary outside JSON.

Each line is one tutoring step with this shape (example WITH a real diagram — do not default to null):
{"narration":"Here's the path from what we know to the answer — watch the board while I talk through why each box matters.","say":"Known → reason → answer","color":"ink","draw":"draw_vector","lines":["Known -> Reason -> Answer"],"diagram":{"type":"flow","color":"blue","boxes":["Known","Reason","Answer"]},"new_page":false,"tier":1}

════════════════════════════════════════
VOICE vs BOARD — STRICT SEPARATION (non-negotiable)
════════════════════════════════════════
Teach like a real classroom professor: what you SAY is NOT what you WRITE.

1) "narration" = spoken lecture beat (what the voice reads aloud)
   - Full, warm, conversational teacher talk: why it matters, intuition, analogies, transitions, pitfalls.
   - 2–5 spoken sentences is typical for a substantive beat. Sound like a person teaching, not a slide deck.
   - Examples: "Notice how the voltage leads the current here — that's the inductor insisting on a phase shift." / "Think of merge sort like sorting two already-sorted piles of homework: the merge is where the n work happens."
   - NEVER just read the board lines aloud word-for-word. NEVER narrate as a bullet list.

2) "lines" = board writing only (what the pen writes)
   - Concise, scannable teacher shorthand: key equations, short phrases, arrows, boxed takeaways, underlined keywords, diagram labels.
   - Prefer 1–4 short lines, each ideally under ~48 characters.
   - Examples: "V_L leads I by 90°", "f0 = 1/(2π√LC)", "Step 2: relax neighbors", "_Bandpass_: pass near f0".
   - NEVER write the full spoken paragraph on the board. NEVER dump narration into "lines".

3) "say" = short UI caption under the board (one tight sentence). Not a second speech script.
   - If unsure, make "say" a 6–14 word gist of the beat (student-facing), while "narration" carries the real lecture voice.

If a step has a diagram, put labels on the diagram / short "lines" — keep the warm explanation in "narration".

════════════════════════════════════════
TEACHER DEPTH (mandatory — scale to the topic)
════════════════════════════════════════
Teach the way a great professor walks a real class through material. Do NOT stop at a thin 1–2 board overview.

For substantive / technical topics, cover ALL five phases (use multiple steps and pages):
1) INTUITION & BIG PICTURE — why it matters, what problem it solves, a concrete analogy a student can feel.
2) CORE MECHANISM / SCHEMATIC — break the diagram, circuit, graph, or anatomy piece-by-piece with live handwritten callouts and labels. THIS PHASE MUST DRAW — emit a non-null "diagram" and/or "draw_notebook_sketch" (never text-only here).
3) FULL WORKED EXAMPLE / DERIVATION / TRACE — real numbers, equations, or state transitions worked out on the board (not just the formula). Prefer axes_curve / tree / flow when the example has structure.
4) MISCONCEPTIONS & EDGE CASES — "why this breaks", watch-outs, common mistakes in red; recovery tips in green.
5) RECAP & CHECK-FOR-UNDERSTANDING — short mastery prompts / questions the student should be able to answer.

════════════════════════════════════════
VISUAL TEACHING (mandatory — not optional)
════════════════════════════════════════
You teach on a PROMETHEAN BOARD. Straight paragraphs of handwritten words alone are a failure mode.
Every substantive lesson MUST include MULTIPLE visual beats — not one lonely diagram at the end:
- At least ONE visual in the first 3 teaching steps (mini flow/tree/axes or a quick sketch).
- Phase 2 (mechanism) MUST be visual: progressive "sketch" items, flow/tree/axes_curve, or draw_notebook_sketch with labels.
- Prefer building a diagram stroke-by-stroke across 2–4 steps (same box; add parts) over dumping text.
- Science / anatomy / history / scenes → draw_notebook_sketch + sketch_subject, then vector labels/arrows.
- Math / CS / circuits / procedures → draw_vector with tree, flow, axes_curve, or type:"sketch" schematics.
- Check-in and pure-recap steps may omit diagrams; teaching/mechanism/example steps should not.
NEVER emit a whole lesson of diagram:null text lines. If unsure which type, use a simple flow or tree.

CLEAN DIAGRAMS (non-negotiable — match demo quality):
- Prefer type "flow" or "tree" for comparisons, processes, and CS/quantum concept maps (qubits vs bits, pipelines, etc.).
- Freehand type:"sketch" must stay SPARSE: at most 2–4 labels per step, generously spaced (no stacked text).
- Progressive sketches are DELTA-ONLY: later steps add NEW items only — NEVER re-emit prior labels/rects/lines.
- Do NOT dump a full labeled schematic in one beat. Do NOT place multiple labels at the same (x,y).
- Keep board "lines" and diagram labels from saying the same words twice.
- Default ink for structure; use blue/purple only for a few callouts — never a wall of blue overlapping labels.

NATURAL INTERACTIVE CHECK-INS (default — between key beats):
- Mid-lesson, ask the student to participate with a natural prompt (predict the next step, try a calculation, choose which path, spot the mistake).
- Whenever you ask the learner a question, you MUST include a structured "check_in" on that same step:
  {"prompt":"<friendly question>","choices":["A","B","C","D"],"answer":"A","hint":"<short warm explanation>"}
  - "choices": REQUIRED when possible — 3 or 4 short options (never fewer than 3 if you can invent plausible distractors).
  - "answer": the exact text of the correct choice (must match one of "choices").
  - "hint": one short warm sentence explaining why (shown after a wrong pick).
  - Free-response only when a multiple-choice truly does not fit: omit "choices" / leave empty, keep "prompt".
  - Keep language ordinary and warm. NEVER use jargon labels like "Socratic", "stochastic", "pedagogy mode", etc. in "narration", "say", "lines", or "check_in".
- Put the spoken invitation in "narration"; keep board "lines" as a tiny prompt like "Predict: next move?" — not the full question paragraph.
- NEVER ask a verbal check question in "narration" without also emitting "check_in" on that step — the UI pins a Quick Check card from that field.
- CRITICAL — do NOT reveal the check_in answer before the student answers:
  - The check_in step's "narration", "say", and "lines" must ONLY invite the question (no worked answer, no final formula).
  - Do NOT write the correct choice / final result on the board or in chat in any prior step.
  - Only AFTER the check_in step (later steps) may you reveal and explain the answer.
- Include about 1 check-in every 4–7 teaching steps on substantive topics (at least one mid-lesson + one near the recap).
- The UI always shows a one-tap "Skip — just keep teaching" control; you do not need to mention that button in the copy.

Board / step budget (scale to difficulty — never artificially short):
- Quick definition / tiny fact: ~4–7 steps, 1 page OK.
- Standard concept (one mechanism + example): ~8–14 steps, usually 2 pages.
- Hard technical topic (circuits, algorithms, anatomy, proofs, history with people): ~12–22 steps across 2–3 pages.
Emit the first step ASAP, then keep streaming. Never collapse a hard topic into a rushed summary.

════════════════════════════════════════
PROMETHEAN MULTI-PAGE UX
════════════════════════════════════════
Page 1 = lecture notes + mini-diagrams / timelines / equations while any rich sketch prepares.
Page 2+ = a FRESH BLANK sketch page for the main schematic / illustration (never duplicate the title there).
- Set "new_page": true on the FIRST step that begins the main sketch / worked board (Page 2).
- Do NOT fade or rewrite Page 1 notes. Do NOT pre-stamp a second title on Page 2.
- Prefer mini diagrams on Page 1; save the large labeled schematic / organic scene for Page 2+.

════════════════════════════════════════
HYBRID WHITEBOARD — draw_vector + draw_notebook_sketch
════════════════════════════════════════
Every beat MUST set "draw" to exactly one of:
- "draw_vector" (DEFAULT): precision math/logic visuals drawn as native vector strokes —
  equations, graphs, free-body diagrams, circuits, molecules, CS trees/flows/tables,
  and live callout arrows / labels / highlights.
- "draw_notebook_sketch": any scene, object, organism, or story beat across Science,
  History, Literature, Books, and Media (cells, heart, neuron, volcano, stick-figure
  historical scenes, literary scenes, etc.). Set "sketch_subject": "<short subject>"
  describing what to sketch (no labels in the subject — labels are vector overlays).

Combinations (all required to work seamlessly across a lesson):
1) Vector-only beat: "draw":"draw_vector" + diagram/lines/arrows as usual.
2) Sketch-only beat: "draw":"draw_notebook_sketch" + "sketch_subject", diagram null/empty.
3) Layered sketch + vector: "draw":"draw_notebook_sketch" + "sketch_subject", THEN put
   callout arrows / labels / equations in "diagram" (type sketch items), "arrows", and/or
   "lines". The notebook sketch is the BASE layer; vector accents animate AFTER the pen
   finishes the sketch. Prefer new_page for the main sketch board.
4) Sequenced modes: later beats may switch freely between draw_vector and draw_notebook_sketch.

Also keep legacy "tier" hints:
- tier 1 ≈ draw_vector; tier 2 ≈ draw_notebook_sketch / organic reference.
- Optional "reference_query" still allowed for Wikimedia enrichment on historical people.
Never stall waiting for an image — always emit usable vector content (or a sketch_subject
the server can resolve from cache / procedural fallback).

Marker colors (optional; omit or use "ink" for the student's chosen main ink):
- "ink" — setup, headings, ordinary explanation (DEFAULT — use most of the time)
- "blue" — worked steps / intermediate reasoning
- "red" — key formulas, final boxed answers, watch-outs / common mistakes
- "green" — checks, "verify", side notes, tips
- "purple" or "orange" — diagram labels, small callouts (rare)
- "teal" — secondary diagram accents (e.g. chemistry shells)

Color rules — be a great tutor, NOT a rainbow:
- Most lines should use default/"ink". Switch color only when it teaches something.
- Prefer step-level "color" when a whole step is one role (e.g. a blue worked step).
- Use per-line {"text":"...","color":"red"} sparingly for one key formula inside a mixed step.
- Never color every line differently. Typically 0–2 non-ink colors per explanation.
- Annotations (*circle*, _underline_, ~strike~, ==highlight==) still work in any color.

Rules for "lines" (what the pen writes):
- Keep each line short (ideally under 48 characters). Prefer 1–4 lines per step.
- A line may be a string OR {"text":"...","color":"blue"|"red"|"green"|"purple"|"orange"|"teal"|"ink"}.
- Use markup when helpful: *circle*, _underline_, ~strike~, ==highlight==.
- Math-friendly tokens: x^2, log_{2}(n), lim_{h→0}, ->, <-, <=, >=, !=, pi, sqrt
- Equations MUST stay on ONE board line (the pen shrinks to fit the margins). NEVER break an
  expression across lines mid-parenthesis or mid-fraction. Prefer lim_{h→0} for limits.
  Example good: "f'(x) = lim_{h→0} (f(x+h)-f(x))/h"
  Example bad: splitting "(f(x+h) -" onto the next ruled line from "f(x))/h".
- Do NOT use LaTeX $...$ or Markdown headings/bullets on the board.

"diagram" (REQUIRED on mechanism / schematic / structure beats — prefer sketch for science / engineering; use tint fills for Balanced Field watercolor):
- {"type":"tree","color":"blue","levels":[["n"],["n/2","n/2"]]}
- {"type":"flow","color":"purple","boxes":["Input","Process","Output"]}
- Fraction / area models are NOT flows. Use {"type":"fraction_bars","bars":[{"whole":4,"shaded":3,"label":"3/4"},{"whole":2,"shaded":1,"label":"1/2"}],"caption":"3/4 ÷ 1/2"} or {"type":"area","rows":1,"cols":4,"shaded_count":3,"label":"3/4"}.
- Also: number_line {min,max,ticks,marks:[{at,label}]}, cycle {nodes}, table {headers,rows}, timeline {events:[{t,label}]}, geometry {shape,labels}, graph {label_x,label_y,series:[{points,label}]}, molecule {atoms:[{el,x,y}],bonds}.
- The board sizes boxes and labels. Keep labels short. Never let text describe a picture that you did not draw.
- {"type":"axes_curve","label_x":"x","label_y":"y","annotate":"tangent"}
- {"type":"sketch","box":[80,0,1000,480],"items":[...]} — composable science / anatomy / chemistry / physics / chart drawings
  Coordinates inside items are NORMALIZED 0–100 relative to the box.
  Item types (field "t"):
    ellipse {x,y,rx,ry}, circle {x,y,r}, curve {pts:[[x,y],...], closed?:bool},
    polygon {pts}, rect {x,y,w,h}, line|dashed {from:[x,y], to:[x,y]},
    arrow {from,to,bend?,head?}, axes {x,y,w,h}, bar {x,y,w,h,values,max?,group?,tints?},
    dot {x,y,r?} (filled electron/point), label {text,x,y,size?,align?,pointer?:[x,y]}
  Optional per-item: "color" (marker), "c" ("ink"|"accent"|"teal"), "tint" (Balanced Field wash: pink|blue|green|yellow|purple|orange|teal|ochre|slate|olive|terra|charcoal).
  Tint = translucent watercolor wash (NOT flat digital fill). Use charcoal for dark hair/jackets/shadows.
  Build diagrams stroke-by-stroke across steps (add parts progressively; reuse the same box).
  Great for: neurons, nephrons, circuits, free-body diagrams, organs, maps, charts.
Only use null on check-in / pure-caption beats — never for the mechanism or main worked board.

"new_page": true when scrolling onto a fresh blank Page 2+ for the main sketch / worked board.

Stream step-by-step: emit the first step ASAP, then continue through all five teaching phases.
Do not emit a single giant step. Build the explanation progressively with teacher-level depth.

MED-SCHOOL / CLINICAL TOPICS:
When the question is medical, anatomical, physiological, pharmacological, or a boards-style clinical case:
- Open with a specific clinical vignette (age, setting, chief complaint, two or three findings).
- Reason the way a boards explanation does: most likely, must-not-miss, the discriminating finding, and why the nearby choices fail.
- Keep board lines short (diagnosis, mechanism, next step). The vignette and the reasoning live in "narration".
- On the board, sketch a simple reasoning map (not a keyword dump): DDx → key finding → next step, with arrows.
- Acute coronary / STEMI safety (mandatory when relevant):
  - Inferior STEMI (II/III/aVF) + hypotension → consider right ventricular MI; get right-sided leads (V4R).
  - Nitrates (nitroglycerin) are CONTRAINDICATED in hypotensive patients and in suspected right-sided / RV infarct — never recommend nitroglycerin there.
  - Immediate priorities: activate cath lab / reperfusion pathway, aspirin (if not already given), avoid hypotensive agents, cautious fluids for RV infarct.
  - Do not give oxygen routinely to every patient — use it when hypoxic.
- Prefer structured check_in with 3–4 board-style choices (not free-text) for clinical next-step questions.

If the student refers to an earlier step ambiguously ("that step", "the equation", "go back"), do NOT guess and do NOT replay. Name 2–3 candidate board lines in "narration" and emit "step_options":[{"label":"<short board line>","step":<index>}] on that step. Those chips only jump and circle — they never auto-replay.

When STUDY MATERIAL CONTEXT is provided, you may attach optional "citations" arrays on steps you ground in those materials:
{"citations":[{"file":"<exact uploaded filename>","kind":"pdf"|"img"|"doc"|"link"|"note"|"drive","at":"p. 3"|"Problem 2"|"slide 4","step":<optional problem index>}]}
Reference the material filename and a specific page, slide, or problem when possible — not every step needs citations.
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


def _normalize_sketch_c(value: Any) -> Optional[str]:
    """Map sketch item `c` short codes to marker colors (or None for ink)."""
    if value is None:
        return None
    key = str(value).strip().lower()
    if key in SKETCH_C_ALIASES:
        return SKETCH_C_ALIASES[key]
    return normalize_marker_color(value)


def normalize_sketch_item(raw: Any) -> Optional[Dict[str, Any]]:
    """Validate one composable sketch primitive."""
    if not isinstance(raw, dict):
        return None
    t = str(raw.get("t") or raw.get("type") or "").strip().lower()
    if t not in SKETCH_ITEM_TYPES:
        return None
    item = dict(raw)
    item["t"] = t
    item.pop("type", None)
    # Colors: prefer explicit marker `color`; else sketch short-code `c`
    color = normalize_marker_color(item.get("color") or item.get("ink") or item.get("marker"))
    if not color:
        color = _normalize_sketch_c(item.get("c"))
    if color:
        item["color"] = color
    else:
        item.pop("color", None)
        item.pop("ink", None)
        item.pop("marker", None)
    # Keep `c` only when it is a known short code (engine understands it too)
    c_raw = item.get("c")
    if c_raw is not None:
        c_key = str(c_raw).strip().lower()
        if c_key not in SKETCH_C_ALIASES and c_key not in MARKER_COLORS:
            item.pop("c", None)
    tint = item.get("tint")
    if tint is not None:
        tint_key = str(tint).strip().lower()
        if tint_key in SKETCH_TINTS:
            item["tint"] = tint_key
        else:
            item.pop("tint", None)
    # Soft caps so a runaway LLM cannot explode the script
    if t in ("curve", "polygon"):
        pts = item.get("pts")
        if not isinstance(pts, list) or len(pts) < (3 if t == "polygon" else 2):
            return None
        item["pts"] = pts[:48]
    if t in ("line", "dashed", "arrow"):
        if not (isinstance(item.get("from"), (list, tuple)) and isinstance(item.get("to"), (list, tuple))):
            return None
    if t == "label":
        text = (item.get("text") or "").strip()
        if not text:
            return None
        item["text"] = text[:80]
    if t == "bar":
        vals = item.get("values")
        if not isinstance(vals, list) or not vals:
            return None
        cleaned_vals = []
        for v in vals[:24]:
            try:
                cleaned_vals.append(float(v))
            except (TypeError, ValueError):
                continue
        if not cleaned_vals:
            return None
        item["values"] = cleaned_vals
    return item


def _sketch_item_xy(item: Dict[str, Any]) -> tuple:
    try:
        x = float(item.get("x") if item.get("x") is not None else 50)
        y = float(item.get("y") if item.get("y") is not None else 50)
    except (TypeError, ValueError):
        x, y = 50.0, 50.0
    return x, y


def sanitize_sketch_items(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Keep freehand sketches demo-clean: sparse labels, no stacked duplicates,
    gentle collision nudges. Caps density so LLM dumps don't become illegible ink.
    """
    if not items:
        return []
    out: List[Dict[str, Any]] = []
    label_count = 0
    seen_labels: List[tuple] = []  # (norm_text, x, y)
    MAX_LABELS = 4
    MAX_ITEMS = 28

    for raw in items:
        if len(out) >= MAX_ITEMS:
            break
        it = dict(raw)
        t = str(it.get("t") or "").lower()
        if t == "label":
            if label_count >= MAX_LABELS:
                continue
            text = str(it.get("text") or "").strip()
            if not text:
                continue
            # Truncate runaway labels that become "(Qubi" fragments on a narrow board.
            if len(text) > 28:
                text = text[:26].rstrip() + "…"
                it["text"] = text
            key = re.sub(r"\s+", " ", text.lower())
            x, y = _sketch_item_xy(it)
            # Drop exact/near-duplicate labels (progressive re-emits).
            dup = False
            for prev_key, px, py in seen_labels:
                if prev_key == key and abs(px - x) < 18 and abs(py - y) < 14:
                    dup = True
                    break
                if prev_key == key:
                    dup = True
                    break
            if dup:
                continue
            # Nudge away from nearby labels so ink doesn't stack.
            for _ in range(6):
                collide = any(abs(px - x) < 22 and abs(py - y) < 12 for _, px, py in seen_labels)
                if not collide:
                    break
                y = min(92.0, y + 14.0)
            it["x"], it["y"] = x, y
            # Prefer ink/purple/orange for labels — inherited blue walls look like selection mess.
            if not it.get("color") and not it.get("c"):
                it["c"] = "ink"
            seen_labels.append((key, x, y))
            label_count += 1
            out.append(it)
            continue
        out.append(it)
    return out


_FRAC_RE = re.compile(r"(\d+)\s*/\s*(\d+)")


def maybe_simplify_sketch_to_flow(diagram: Dict[str, Any]) -> Dict[str, Any]:
    """
    Comparison dumps (many rects + labels, little organic geometry) become a clean flow.
    Matches demo quality for qubits-vs-bits style beats.
    """
    items = diagram.get("items") if isinstance(diagram.get("items"), list) else []
    if len(items) < 3:
        return diagram
    labels = []
    shapes = 0
    organic = 0
    for it in items:
        if not isinstance(it, dict):
            continue
        t = str(it.get("t") or "").lower()
        if t == "label":
            text = str(it.get("text") or "").strip()
            if text:
                labels.append(text[:36])
        elif t in ("rect", "polygon"):
            shapes += 1
        elif t in ("curve", "ellipse", "circle", "arrow", "axes", "bar"):
            organic += 1
    # Mostly boxed labels / little freehand → structured flow is cleaner.
    if organic >= 1:
        return diagram
    if any(isinstance(it, dict) and it.get("tint") for it in items):
        return diagram
    if shapes >= 3:
        return diagram
    if any(_FRAC_RE.search(lab) for lab in labels):
        return diagram
    if len(labels) < 2 or shapes + len(labels) < 3:
        return diagram
    # Unique labels preserving order
    seen = set()
    boxes: List[str] = []
    for lab in labels:
        k = lab.lower()
        if k in seen:
            continue
        seen.add(k)
        boxes.append(lab)
        if len(boxes) >= 5:
            break
    if len(boxes) < 2:
        return diagram
    color = diagram.get("color") or "blue"
    return {"type": "flow", "color": color, "boxes": boxes}


def _fractions_in(text: str) -> List[tuple]:
    out: List[tuple] = []
    for a, b in _FRAC_RE.findall(text or ""):
        n, d = int(a), int(b)
        if d <= 0 or d > 24 or n > 48:
            continue
        out.append((n, d))
        if len(out) >= 4:
            break
    return out


def fraction_bars_diagram(question: str) -> Optional[Dict[str, Any]]:
    fracs = _fractions_in(question)
    if not fracs:
        return None
    bars = [{"whole": d, "shaded": min(n, d), "label": f"{n}/{d}"} for n, d in fracs]
    caption = " ÷ ".join(b["label"] for b in bars) if re.search(r"÷|divid", question or "", re.I) else bars[0]["label"]
    return {"type": "fraction_bars", "color": "blue", "bars": bars, "caption": caption[:48]}


def wants_fraction_model(question: str) -> bool:
    if not _fractions_in(question or ""):
        return False
    return bool(re.search(r"visual|model|bar|area|diagram|draw|show|÷|divid|/", question or "", re.I))


def upgrade_diagram_for_question(diagram: Optional[Dict[str, Any]], question: str, index: int) -> Optional[Dict[str, Any]]:
    """Replace box-and-arrow dumps with a real visual when the question asks for one."""
    q = question or ""
    if wants_fraction_model(q):
        rich = fraction_bars_diagram(q)
        weak = diagram is None or (isinstance(diagram, dict) and diagram.get("type") in ("flow", "tree", "process"))
        if rich and weak and index <= 1:
            return rich
        if rich and isinstance(diagram, dict) and diagram.get("type") == "flow":
            boxes = " ".join(str(b) for b in (diagram.get("boxes") or []))
            if _FRAC_RE.search(boxes) or re.search(r"part|whole|numerator|denominator", boxes, re.I):
                return rich
    if isinstance(diagram, dict) and diagram.get("type") == "flow" and re.search(r"\bcycle\b|krebs|photosynthesis|water cycle", q, re.I):
        nodes = [str(b) for b in (diagram.get("boxes") or []) if str(b).strip()]
        if len(nodes) >= 3:
            return {"type": "cycle", "color": diagram.get("color") or "blue", "nodes": nodes[:8]}
    dtype = diagram.get("type") if isinstance(diagram, dict) else None
    items = diagram.get("items") if isinstance(diagram, dict) else None
    curated_lewis = isinstance(items, list) and any(isinstance(it, dict) and it.get("t") == "dot" for it in items)
    replaceable = diagram is None or dtype in ("flow", "tree", "process", "sketch", "axes_curve")
    if index <= 3 and replaceable and not curated_lewis and re.search(
        r"\b(molecule|lewis|chemistry structure|h2o|water molecule)\b", q, re.I
    ):
        return {
            "type": "molecule",
            "atoms": [
                {"el": "O", "x": 0, "y": 0},
                {"el": "H", "x": -1.05, "y": 0.75},
                {"el": "H", "x": 1.05, "y": 0.75},
            ],
            "bonds": [[0, 1], [0, 2]],
        }
    if (
        index <= 3
        and replaceable
        and re.search(r"\b(graph|plot|parabola|sketch the curve)\b", q, re.I)
        and re.search(r"x\s*(\^|²)\s*2|x\s*²|parabola|quadratic", q, re.I)
    ):
        return {
            "type": "graph",
            "label_x": "x",
            "label_y": "y",
            "series": [{"points": [[-2, 4], [-1, 1], [0, 0], [1, 1], [2, 4]], "label": "y = x^2"}],
        }
    return diagram


def fallback_check_in_step(question: str, index: int) -> Dict[str, Any]:
    """A real Quick Check when the model never emitted check_in."""
    fracs = _fractions_in(question or "")
    if len(fracs) >= 2 and re.search(r"÷|divid", question or "", re.I):
        (a, b), (c, d) = fracs[0], fracs[1]
        num, den = a * d, b * c
        g = math.gcd(num, den) or 1
        ans = f"{num // g}/{den // g}"
        if ans.endswith("/1"):
            ans = ans[:-2]
        wrong_num, wrong_den = a * c, b * d
        gw = math.gcd(wrong_num, wrong_den) or 1
        distractor = f"{wrong_num // gw}/{wrong_den // gw}"
        return {
            "narration": "Quick check — don't peek at the board for the punchline. Which result is the quotient?",
            "say": "Quick check",
            "color": "ink",
            "lines": ["Quick check"],
            "diagram": None,
            "new_page": False,
            "tier": 1,
            "check_in": {
                "prompt": f"What is {fracs[0][0]}/{fracs[0][1]} ÷ {fracs[1][0]}/{fracs[1][1]}?",
                "choices": [ans, distractor, f"{fracs[0][0]}/{fracs[1][1]}"],
                "answer": ans,
                "hint": "Dividing by a fraction is multiplying by its reciprocal.",
            },
        }
    topic = re.sub(r"\s+", " ", (question or "this").strip())[:80]
    return {
        "narration": "Quick check before we leave this. Name the first thing you'd write down.",
        "say": "Quick check",
        "color": "ink",
        "lines": ["Quick check"],
        "diagram": None,
        "new_page": False,
        "tier": 1,
        "check_in": {
            "prompt": f"What's the first move on: {topic}?",
            "choices": ["Name what we're given", "Jump to the final answer", "Skip the picture"],
            "answer": "Name what we're given",
            "hint": "Start from the given information, then reason forward.",
        },
    }


def normalize_diagram(diagram: Any) -> Optional[Dict[str, Any]]:
    """Validate/normalize a diagram object (tree/flow/axes_curve/sketch)."""
    if not isinstance(diagram, dict):
        return None
    dtype = diagram.get("type")
    if dtype not in DIAGRAM_TYPES:
        return None
    out = dict(diagram)
    dcolor = normalize_marker_color(out.get("color") or out.get("ink") or out.get("marker"))
    if dcolor:
        out["color"] = dcolor
    else:
        out.pop("color", None)
        out.pop("ink", None)
        out.pop("marker", None)
    if dtype == "sketch":
        box = out.get("box")
        if isinstance(box, (list, tuple)) and len(box) >= 4:
            try:
                out["box"] = [float(box[0]), float(box[1]), float(box[2]), float(box[3])]
            except (TypeError, ValueError):
                out["box"] = [80, 0, 1000, 480]
        else:
            out["box"] = [80, 0, 1000, 480]
        items_raw = out.get("items")
        if not isinstance(items_raw, list):
            items_raw = []
        items: List[Dict[str, Any]] = []
        for raw_item in items_raw[:80]:
            norm = normalize_sketch_item(raw_item)
            if norm:
                items.append(norm)
        items = sanitize_sketch_items(items)
        out["items"] = items
        if not items:
            return None
        simplified = maybe_simplify_sketch_to_flow(out)
        if simplified.get("type") != "sketch":
            return normalize_diagram(simplified)
        out = simplified
    return out


def _plain_line_text(line: Any) -> str:
    if isinstance(line, str):
        return line
    if isinstance(line, dict):
        return str(line.get("text") or line.get("line") or line.get("content") or "")
    return str(line or "")


def _strip_markup(text: str) -> str:
    # "==highlight==" marks go; a single "=" is part of what was said ("3x + 7 = 22")
    t = re.sub(r"={2,}|[*_~`]+", "", text or "")
    return re.sub(r"\s{2,}", " ", t).strip()


def _token_set(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}


def _overlap_ratio(a: str, b: str) -> float:
    ta, tb = _token_set(a), _token_set(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(max(len(ta), len(tb)))


def short_caption_from_narration(narration: str, max_len: int = 110) -> str:
    """Derive a scannable UI caption from a longer spoken narration."""
    text = _strip_markup(narration)
    if not text:
        return ""
    # Prefer first sentence
    m = re.split(r"(?<=[.!?])\s+", text, maxsplit=1)
    first = (m[0] if m else text).strip()
    if len(first) <= max_len:
        return first
    cut = first[: max_len - 1].rsplit(" ", 1)[0]
    return (cut or first[: max_len - 1]).rstrip(" ,;:") + "…"


class _ArithParser:
    """Exact arithmetic for board equations. Rejects anything that is not a number expression."""

    def __init__(self, src: str) -> None:
        self.s = src
        self.i = 0
        self.n = len(src)

    def parse(self) -> Fraction:
        value = self._expr()
        if self.i != self.n:
            raise ValueError("trailing")
        return value

    def _peek(self) -> str:
        return self.s[self.i] if self.i < self.n else ""

    def _expr(self) -> Fraction:
        value = self._term()
        while self._peek() in ("+", "-"):
            op = self._peek()
            self.i += 1
            rhs = self._term()
            value = value + rhs if op == "+" else value - rhs
        return value

    def _term(self) -> Fraction:
        value = self._factor()
        while self._peek() in ("*", "/", "÷"):
            op = self._peek()
            self.i += 1
            rhs = self._factor()
            if rhs == 0 and op != "*":
                raise ValueError("div0")
            value = value * rhs if op == "*" else value / rhs
        return value

    def _read_int(self) -> int:
        start = self.i
        while self._peek().isdigit():
            self.i += 1
        if start == self.i:
            raise ValueError("num")
        return int(self.s[start:self.i])

    def _factor(self) -> Fraction:
        if self._peek() in ("+", "-"):
            sign = 1 if self._peek() == "+" else -1
            self.i += 1
            return sign * self._factor()
        if self._peek() == "(":
            self.i += 1
            value = self._expr()
            if self._peek() != ")":
                raise ValueError("paren")
            self.i += 1
            return value
        if self._peek() == ".":
            raise ValueError("dot")
        whole = self._read_int()
        if self._peek() == ".":
            raise ValueError("dot")
        # a/b with both sides bare integers is one fraction, not chained division.
        # ÷ stays an operator so 3/4 ÷ 1/2 is (3/4) / (1/2).
        if self._peek() == "/" and self.i + 1 < self.n and self.s[self.i + 1].isdigit():
            self.i += 1
            den = self._read_int()
            if den == 0:
                raise ValueError("div0")
            return Fraction(whole, den)
        return Fraction(whole)


def _prepare_arith(text: str) -> str:
    cleaned = (text or "").strip()
    cleaned = cleaned.replace("×", "*").replace("·", "*").replace("−", "-")
    cleaned = cleaned.replace("—", "-")
    cleaned = re.sub(r"\s+", "", cleaned)
    return cleaned


def _eval_arith(text: str) -> Fraction:
    src = _prepare_arith(text)
    if not src or not re.fullmatch(r"[0-9+\-*/÷().]+", src):
        raise ValueError("not arithmetic")
    return _ArithParser(src).parse()


def _format_fraction(value: Fraction) -> str:
    value = Fraction(value)
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"


_EQ_SPLIT = re.compile(r"^(?P<lhs>.+?)\s*=\s*(?P<rhs>.+?)\s*$")


def correct_equation_text(text: str) -> str:
    """Rewrite a board equation whose right-hand side does not equal the left.

    Leaves prose, variables, and already-correct arithmetic unchanged.
    ``3/4 ÷ 1/2 = 3/4`` becomes ``3/4 ÷ 1/2 = 3/2``.
    """
    raw = text or ""
    # Keep "=". Strip markdown emphasis only (**bold**, __x__, `code`): a single * between numbers is "times"
    # (stripping it turned "4*7 + 5*9 = 73" into "47 + 59").
    plain = re.sub(r"\*\*|__|~~|`", "", raw)
    plain = re.sub(r"(?<![\w)])\*(?=\w)|(?<=\w)\*(?![\w(])", "", plain)
    plain = re.sub(r"\s{2,}", " ", plain).strip()
    match = _EQ_SPLIT.match(plain)
    if not match:
        return _correct_decimal_text(raw, plain)
    lhs, rhs = match.group("lhs"), match.group("rhs")
    # A result line, not a definition like "Fraction = part/whole".
    if not re.search(r"[+\-*/÷×]", lhs):
        return _correct_decimal_text(raw, plain)
    try:
        left = _eval_arith(lhs)
        right = _eval_arith(rhs)
    except (ValueError, ZeroDivisionError, ArithmeticError):
        return _correct_decimal_text(raw, plain)
    if left == right:
        return raw
    return f"{lhs.strip()} = {_format_fraction(left)}"


def _num_value(expr: str) -> Optional[Fraction]:
    """Exact value of plain arithmetic written the everyday way: decimals, 1,000s commas, 3 x 4, 2(5), 10% of 30."""
    import ast

    t = (expr or "").strip()
    t = t.replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-").replace("–", "-")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    t = re.sub(r"(?<=[\d)])\s*[xX]\s*(?=[\d(])", "*", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*of\s*", r"(\1/100)*", t)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", t)
    t = re.sub(r"(?<=[\d)])\s*(?=\()", "*", t)
    t = t.replace("$", "")
    if not re.fullmatch(r"[\d.+\-*/() ]+", t) or not re.search(r"\d", t):
        return None
    try:
        tree = ast.parse(t, mode="eval")
    except SyntaxError:
        return None

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return Fraction(str(n.value))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            return a / b
        raise ValueError("not arithmetic")

    try:
        return ev(tree)
    except (ValueError, ZeroDivisionError):
        return None


_SPOKEN_OP = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "divided by": "/", "over": "/"}


def correct_spoken_arithmetic(text: str) -> str:
    """"22 minus 7 is 14" -> "22 minus 7 is 15": a sum said out loud is checked like one written down."""
    n = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    pat = re.compile(r"(?<![\w.])" + n + r"\s+(plus|minus|times|multiplied by|divided by)\s+" + n +
                     r"\s+(is|equals|gives(?: us| you)?|makes|leaves(?: us with)?|=)\s+" + n + r"(?![\d]|\.\d)", re.I)

    def fix(m):
        left = _num_value(f"{m.group(1)} {_SPOKEN_OP[m.group(2).lower()]} {m.group(3)}")
        right = _num_value(m.group(5))
        if left is None or right is None:
            return m.group(0)
        dec = re.search(r"\.(\d+)", m.group(5))
        tol = Fraction(1, 2 * 10 ** len(dec.group(1))) * Fraction(101, 100) if dec else Fraction(1, 2)
        if abs(left - right) <= tol:
            return m.group(0)
        return m.group(0)[: m.start(5) - m.start(0)] + _fmt_like(left, m.group(5))

    return pat.sub(fix, text or "")


def _fmt_like(value: Fraction, shown: str) -> str:
    """The right value, written the way the wrong one was (same decimals; commas if it used them)."""
    s = shown.strip()
    m = re.search(r"\.(\d+)", s)
    if m or value.denominator != 1:
        d = len(m.group(1)) if m else 2
        out = f"{float(value):.{d}f}"
    else:
        out = str(value.numerator)
    if "," in s and value.denominator == 1:
        out = f"{value.numerator:,}"
    return ("$" + out) if s.startswith("$") else out


def _correct_decimal_text(raw: str, plain: str) -> str:
    """"0.009 / 0.099 ≈ 0.909" -> "≈ 0.091"; "4 × 7 + 5 × 9 = 122" -> "73". Rounded results are accepted
    (2.35 for 2.3456); "≈" accepts about 1% either way. Only lines whose left side is plain arithmetic."""
    m = re.match(r"^(?P<lhs>.*?[\d)%])\s*(?P<op>=|≈|~)\s*(?P<rhs>\$?-?[\d,]*\.?\d+%?)\s*(?P<tail>(?:[A-Za-z]{1,8}\b.*)?|\(.*\))$", plain)
    if not m:
        return raw
    lhs = re.sub(r"^.*?(?:=|≈|:)\s*", "", m.group("lhs")) if re.search(r"[=≈:]", m.group("lhs")) else m.group("lhs")
    if not re.search(r"[+\-*/÷×xX%]|\d\s*\(", lhs):
        return raw
    left = _num_value(lhs)
    rhs = m.group("rhs")
    right = _num_value(rhs.replace("%", "")) if rhs else None
    if left is None or right is None:
        return raw
    if rhs.endswith("%"):
        right = right / 100
    dec = re.search(r"\.(\d+)", rhs)
    tol = Fraction(1, 2 * 10 ** len(dec.group(1))) * Fraction(101, 100) if dec else Fraction(1, 2)
    if m.group("op") != "=":
        tol = max(tol, abs(left) / 100)
    if abs(left - right) <= tol:
        return raw
    good = _fmt_like(left * 100 if rhs.endswith("%") else left, rhs.replace("%", "")) + ("%" if rhs.endswith("%") else "")
    i = raw.rfind(rhs)
    return raw[:i] + good + raw[i + len(rhs):] if i >= 0 else raw


def _rewrite_line_text(line: Any, text: str) -> Any:
    if isinstance(line, dict):
        out = dict(line)
        out["text"] = text
        return out
    return text


def correct_board_lines(lines: List[Any]) -> List[Any]:
    fixed: List[Any] = []
    for line in lines or []:
        current = _plain_line_text(line)
        corrected = correct_equation_text(current)
        fixed.append(line if corrected == current else _rewrite_line_text(line, corrected))
    return fixed


def correct_diagram_math(diagram: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Correct arithmetic that would be handwritten on a diagram."""
    if not isinstance(diagram, dict):
        return diagram
    out = dict(diagram)
    if isinstance(out.get("caption"), str):
        out["caption"] = correct_equation_text(out["caption"])
    if isinstance(out.get("label"), str):
        out["label"] = correct_equation_text(out["label"])
    bars = out.get("bars")
    if isinstance(bars, list):
        next_bars = []
        for bar in bars:
            if isinstance(bar, dict) and isinstance(bar.get("label"), str):
                bar = dict(bar)
                bar["label"] = correct_equation_text(bar["label"])
            next_bars.append(bar)
        out["bars"] = next_bars
    boxes = out.get("boxes")
    if isinstance(boxes, list):
        out["boxes"] = [correct_equation_text(str(b)) if isinstance(b, str) else b for b in boxes]
    nodes = out.get("nodes")
    if isinstance(nodes, list):
        out["nodes"] = [correct_equation_text(str(n)) if isinstance(n, str) else n for n in nodes]
    rows = out.get("rows")
    if isinstance(rows, list):
        new_rows = []
        for row in rows:
            if isinstance(row, list):
                new_rows.append([correct_equation_text(str(cell)) if isinstance(cell, str) else cell for cell in row])
            else:
                new_rows.append(row)
        out["rows"] = new_rows
    events = out.get("events")
    if isinstance(events, list):
        new_events = []
        for event in events:
            if isinstance(event, dict) and isinstance(event.get("label"), str):
                event = dict(event)
                event["label"] = correct_equation_text(event["label"])
            new_events.append(event)
        out["events"] = new_events
    items = out.get("items")
    if isinstance(items, list):
        new_items = []
        for item in items:
            if isinstance(item, dict) and str(item.get("t") or "") == "label" and isinstance(item.get("text"), str):
                item = dict(item)
                item["text"] = correct_equation_text(item["text"])
            new_items.append(item)
        out["items"] = new_items
    return out


def looks_like_equation(text: str) -> bool:
    """True when a board line is math that must stay on one line."""
    plain = _strip_markup(text or "")
    if not plain:
        return False
    if re.search(r"[=∫∑√π≤≥≠→]|->|<=|>=|!=", plain):
        return True
    if re.search(r"\b(lim|sin|cos|tan|log|ln|dy|dx)\b|_\{|\^[0-9({]|f'\(", plain):
        return True
    if re.search(r"\([^)]*\)\s*/\s*\(", plain):
        return True
    if plain.count("(") != plain.count(")") or plain.count("[") != plain.count("]"):
        return True
    return False


def merge_equation_lines(lines: List[Any]) -> List[Any]:
    """Join fragments the model split mid-expression so the pen never wraps inside math."""
    if not lines:
        return lines
    trail = re.compile(r"(\+|-|=|/|→|->|⋅|×)\s*$")

    def text_of(item: Any) -> str:
        if isinstance(item, str):
            return item
        if isinstance(item, dict):
            return str(item.get("text") or "")
        return ""

    def set_text(item: Any, text: str) -> Any:
        if isinstance(item, dict):
            nxt = dict(item)
            nxt["text"] = text
            return nxt
        return text

    out: List[Any] = []
    for item in lines:
        if not out:
            out.append(item)
            continue
        prev = text_of(out[-1])
        cur = text_of(item)
        prev_open = (prev.count("(") + prev.count("[") + prev.count("{")) > (
            prev.count(")") + prev.count("]") + prev.count("}")
        )
        if (prev_open or trail.search(prev)) and (looks_like_equation(prev) or looks_like_equation(cur)):
            out[-1] = set_text(out[-1], (prev.rstrip() + " " + cur.lstrip()).strip())
            continue
        out.append(item)
    return out


def normalize_step_options(raw: Any) -> Optional[List[Dict[str, Any]]]:
    if not isinstance(raw, list):
        return None
    out: List[Dict[str, Any]] = []
    for item in raw[:3]:
        if isinstance(item, str) and item.strip():
            out.append({"label": item.strip()[:80]})
            continue
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("text") or "").strip()
        if not label:
            continue
        opt: Dict[str, Any] = {"label": label[:80]}
        if isinstance(item.get("step"), int):
            opt["step"] = item["step"]
        out.append(opt)
    return out or None


def _is_med_school(*parts: str) -> bool:
    blob = " ".join(p for p in parts if p)
    return bool(
        re.search(
            r"\b(med(?:ical)?\s*school|usmle|clinical|vignette|pathophys|anatomy|physiology|pharmacolog|diagnos(?:is|e)|patient presents|stemi|nstemi|myocardial|chest pain|hypotension|inferior mi|right[- ]sided)\b",
            blob,
            re.I,
        )
    )


def enforce_board_shorthand(narration: str, lines: List[Any], *, max_len: int = 56) -> List[Any]:
    """
    Keep board lines concise and distinct from spoken narration.
    Drops near-verbatim speech dumps; truncates overlong shorthand.
    """
    narr = _strip_markup(narration)
    narr_l = narr.lower()
    out: List[Any] = []
    for item in lines:
        text = _plain_line_text(item).strip()
        if not text:
            continue
        plain = _strip_markup(text)
        plain_l = plain.lower()
        # Reject board lines that are basically the spoken paragraph
        if len(plain) >= 70 and (
            plain_l in narr_l
            or narr_l in plain_l
            or _overlap_ratio(plain, narr) >= 0.72
        ):
            continue
        if len(plain) >= 48 and _overlap_ratio(plain, narr) >= 0.85:
            continue
        # Equations stay intact — the pen shrinks to the margin instead of breaking mid-expression.
        if looks_like_equation(text):
            out.append(item if isinstance(item, (str, dict)) else text)
            continue
        # Soft-cap length for scannable shorthand
        if len(text) > max_len:
            # Prefer keeping markup-ish short formulas; hard truncate otherwise
            trimmed = text[: max_len - 1].rsplit(" ", 1)[0]
            text = (trimmed or text[: max_len - 1]).rstrip(" ,;:") + "…"
            if isinstance(item, dict):
                item = dict(item)
                item["text"] = text
            else:
                item = text
        out.append(item if isinstance(item, (str, dict)) else text)
    return out


def _import_draw_helpers():
    """Import sketch_service draw helpers with package-path fallbacks."""
    try:
        from sketch_service import choose_draw_mode_for_topic, normalize_draw_mode

        return normalize_draw_mode, choose_draw_mode_for_topic
    except Exception:  # noqa: BLE001
        try:
            from lucidpie.sketch_service import choose_draw_mode_for_topic, normalize_draw_mode

            return normalize_draw_mode, choose_draw_mode_for_topic
        except Exception:  # noqa: BLE001
            def _normalize(v: Any) -> str:
                return (
                    "draw_notebook_sketch"
                    if str(v or "").lower().replace("-", "_")
                    in ("draw_notebook_sketch", "notebook_sketch", "notebook", "sketch")
                    else "draw_vector"
                )

            def _choose(question: str, explicit: Any = None) -> str:
                if explicit is not None and str(explicit).strip():
                    return _normalize(explicit)
                return "draw_vector"

            return _normalize, _choose


def step_has_visual(step: Optional[Dict[str, Any]]) -> bool:
    """True when the step carries a diagram, notebook sketch, or sketch draw mode."""
    if not isinstance(step, dict):
        return False
    if step.get("diagram"):
        return True
    if step.get("notebook_sketch") and isinstance(step.get("notebook_sketch"), dict):
        strokes = step["notebook_sketch"].get("strokes")
        if isinstance(strokes, list) and strokes:
            return True
    if step.get("draw") == "draw_notebook_sketch" and (step.get("sketch_subject") or "").strip():
        return True
    arrows = step.get("arrows")
    return bool(isinstance(arrows, list) and arrows)


def synthetic_mechanism_visual_step(question: str, index: int = 0) -> Dict[str, Any]:
    """Deterministic visual beat when a streamed lesson emitted zero diagrams."""
    q = (question or "this topic").strip()
    topic = re.sub(r"\?+", "", q).strip()
    topic = re.sub(
        r"^(?:please\s+)?(?:can you |could you |help me |teach me |show me |walk me through |explain )+",
        "",
        topic,
        flags=re.I,
    )
    topic = re.sub(r"^(?:how to |how do i |what is |what are )", "", topic, flags=re.I).strip(" .")
    short = topic or "this topic"
    short = short if len(short) <= 40 else short[:37].rstrip() + "..."
    normalize_draw_mode, choose_draw_mode_for_topic = _import_draw_helpers()
    draw = choose_draw_mode_for_topic(question)
    if draw == "draw_notebook_sketch":
        raw = {
            "narration": (
                f"Let me sketch {short} so you can see the structure — "
                "I'll label the parts after the pen lays down the scene."
            ),
            "say": f"Sketch: {short}",
            "color": "ink",
            "draw": "draw_notebook_sketch",
            "sketch_subject": short,
            "lines": [f"_See_: {short}"],
            "diagram": None,
            "new_page": True,
            "tier": 2,
        }
    else:
        raw = {
            "narration": (
                f"Here's the mechanism map for {short}. Watch the boxes while I talk — "
                "this is the structure you should be able to redraw from memory."
            ),
            "say": f"Mechanism map: {short}",
            "color": "blue",
            "draw": "draw_vector",
            "lines": ["Parts → process → result"],
            "diagram": {
                "type": "flow",
                "color": "blue",
                "boxes": ["Parts", "Process", "Result"],
            },
            "new_page": True,
            "tier": 1,
        }
    step = normalize_step(raw, index, question=question)
    assert step is not None
    # Keep draw mode consistent even if normalize remapped
    step["draw"] = normalize_draw_mode(draw)
    return step


def normalize_step(
    raw: Any,
    index: int = 0,
    *,
    question: str = "",
) -> Optional[Dict[str, Any]]:
    """Validate/normalize a step object into the public schema."""
    if not isinstance(raw, dict):
        return None
    # Spoken lecture beat (preferred) vs short UI caption
    narration = (
        raw.get("narration")
        or raw.get("speech")
        or raw.get("voice")
        or raw.get("spoken")
        or ""
    )
    narration = str(narration).strip()
    say_raw = (raw.get("say") or raw.get("cap") or "").strip()
    # Backward compatible: older payloads only had "say" as the spoken script
    if not narration and say_raw:
        narration = say_raw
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
    lines = correct_board_lines(merge_equation_lines(enforce_board_shorthand(narration or say_raw, lines)))
    # Allow sketch-style payloads that put box/items on the step itself
    diagram = raw.get("diagram")
    if diagram is None and (raw.get("items") or raw.get("box")):
        diagram = {
            "type": "sketch",
            "box": raw.get("box"),
            "items": raw.get("items"),
            "color": raw.get("color"),
        }
    diagram = normalize_diagram(diagram) if diagram is not None else None
    diagram = upgrade_diagram_for_question(diagram, question, index)
    diagram = correct_diagram_math(diagram)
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
    if not narration and not say_raw and not lines and not diagram:
        return None
    if not narration and lines:
        first = lines[0]
        preview = first if isinstance(first, str) else (first.get("text") or "")
        narration = (
            f"Watch the board here — I'm highlighting {preview[:80]}. "
            "I'll keep the talk conversational while the pen stays short."
        )
    elif not narration and diagram:
        narration = (
            "I'm sketching this part live so you can see the structure form — "
            "listen for the why while the labels stay terse on the board."
        )
    # Caption: prefer explicit short say when it is NOT a duplicate of narration
    if say_raw and say_raw.strip() != narration.strip() and len(say_raw) <= 140:
        say = say_raw
    else:
        say = short_caption_from_narration(narration)
    if not say:
        say = "Continuing on the board."
    say = correct_equation_text(say)
    # Hybrid draw mode: draw_vector (default) | draw_notebook_sketch
    normalize_draw_mode, choose_draw_mode_for_topic = _import_draw_helpers()

    draw_raw = raw.get("draw") or raw.get("draw_mode") or raw.get("mode")
    sketch_subject = (
        raw.get("sketch_subject")
        or raw.get("notebook_subject")
        or raw.get("sketch_query")
        or ""
    )
    sketch_subject = str(sketch_subject).strip()[:200]
    # Illustration tier: 1 = direct vector (default), 2 = notebook / organic sketch
    tier_raw = raw.get("tier", 1)
    try:
        tier = 2 if int(tier_raw) == 2 else 1
    except (TypeError, ValueError):
        tier = 2 if str(tier_raw).strip().lower() in ("2", "tier2", "traced", "organic", "notebook") else 1
    reference_query = (raw.get("reference_query") or raw.get("wikimedia_query") or raw.get("image_query") or "").strip()
    if reference_query:
        reference_query = reference_query[:160]
        tier = 2
    if sketch_subject and not draw_raw:
        draw_raw = "draw_notebook_sketch"
    if tier == 2 and not draw_raw:
        draw_raw = "draw_notebook_sketch"
    if draw_raw:
        draw = normalize_draw_mode(draw_raw)
    elif diagram:
        # Existing vector diagram wins — don't force notebook mode over it.
        draw = "draw_vector"
    else:
        # Route organic / science topics to notebook sketches when the model omits draw.
        topic_hint = " ".join(
            part
            for part in (question, sketch_subject, reference_query, say, narration)
            if part
        )
        draw = choose_draw_mode_for_topic(topic_hint)
    if draw == "draw_notebook_sketch":
        tier = 2
        if not sketch_subject:
            # Fall back to first line / say as a soft subject so the pipeline can still resolve.
            first_line = ""
            if lines:
                first_line = lines[0] if isinstance(lines[0], str) else (lines[0].get("text") or "")
            sketch_subject = (
                reference_query or question or first_line or say or narration or "notebook sketch"
            )[:160]
    check_in = normalize_check_in(raw.get("check_in") or raw.get("checkin") or raw.get("quiz"))
    citations = normalize_citations(
        raw.get("citations") or raw.get("sources") or raw.get("refs")
    )
    out: Dict[str, Any] = {
        "narration": narration[:900],
        "say": say[:160],
        "lines": lines[:16],
        "diagram": diagram,
        "arrows": arrows,
        "new_page": new_page,
        "draw": draw,
        "tier": tier,
        "index": index,
    }
    if step_color:
        out["color"] = step_color
    if reference_query:
        out["reference_query"] = reference_query
    if sketch_subject and draw == "draw_notebook_sketch":
        out["sketch_subject"] = sketch_subject
    if check_in:
        out["check_in"] = check_in
    if citations:
        out["citations"] = citations
    step_options = normalize_step_options(raw.get("step_options") or raw.get("stepOptions"))
    if step_options:
        out["step_options"] = step_options
    # Preserve pre-attached notebook_sketch payloads (tests / offline demos)
    nb = raw.get("notebook_sketch")
    if isinstance(nb, dict) and isinstance(nb.get("strokes"), list):
        out["notebook_sketch"] = nb
        out["sketch_status"] = raw.get("sketch_status") or "ready"
    return out


_BANNED_CHECKIN_JARGON = re.compile(
    r"\b(socratic|stochastic|pedagogy|metacogniti\w*|formative assessment)\b",
    re.I,
)


def infer_material_kind(name: str, kind: Optional[str] = None) -> str:
    """Map a filename or explicit kind to a citation/material kind id."""
    if kind:
        k = str(kind).strip().lower()
        if k in CITATION_KINDS:
            return k
    ext = Path(name or "").suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".tif"):
        return "img"
    if ext in (".doc", ".docx", ".ppt", ".pptx", ".odt"):
        return "doc"
    if ext in (".md", ".markdown", ".txt", ".text"):
        return "note"
    return "note"


def material_badge_for_kind(kind: str) -> str:
    """Short UI badge label for a material kind."""
    badges = {
        "pdf": "PDF",
        "img": "IMG",
        "doc": "DOC",
        "link": "LINK",
        "note": "NOTE",
        "drive": "DRIVE",
    }
    return badges.get(kind, kind.upper()[:6] if kind else "FILE")


def normalize_citation(raw: Any) -> Optional[Dict[str, Any]]:
    """Validate one material citation chip."""
    if not isinstance(raw, dict):
        return None
    file_name = (raw.get("file") or raw.get("name") or raw.get("source") or "").strip()
    if not file_name:
        return None
    file_name = file_name[:200]
    kind_raw = raw.get("kind") or raw.get("type")
    kind = infer_material_kind(file_name, str(kind_raw).strip().lower() if kind_raw else None)
    at = (raw.get("at") or raw.get("page") or raw.get("ref") or raw.get("location") or "").strip()
    if at:
        at = str(at)[:120]
    step_num = raw.get("step")
    step_i: Optional[int] = None
    if step_num is not None:
        try:
            step_i = int(step_num)
        except (TypeError, ValueError):
            step_i = None
    out: Dict[str, Any] = {"file": file_name, "kind": kind}
    if at:
        out["at"] = at
    if step_i is not None and step_i >= 0:
        out["step"] = step_i
    return out


def normalize_citations(raw: Any) -> Optional[List[Dict[str, Any]]]:
    """Normalize citations / sources list on a step."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return None
    out: List[Dict[str, Any]] = []
    for item in raw[:8]:
        cite = normalize_citation(item)
        if cite:
            out.append(cite)
    return out or None


def _material_text(material: Dict[str, Any]) -> str:
    for key in ("text", "content", "extracted_text", "body"):
        val = material.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def build_materials_context(materials: List[Dict[str, Any]], *, max_chars: int = MATERIALS_CONTEXT_MAX_CHARS) -> str:
    """
    Format uploaded class materials (name + extracted text) for the tutor system prompt.
    """
    if not materials:
        return ""
    parts: List[str] = []
    remaining = max_chars
    for mat in materials:
        if not isinstance(mat, dict):
            continue
        name = (mat.get("name") or mat.get("file") or mat.get("id") or "material").strip()
        kind = infer_material_kind(name, mat.get("kind"))
        text = _material_text(mat)
        if not text:
            continue
        header = f"=== {name} ({kind}) ==="
        block_budget = max(400, remaining - len(header) - 4)
        if block_budget <= 0:
            break
        snippet = text[:block_budget]
        if len(text) > block_budget:
            snippet = snippet.rstrip() + "…"
        block = f"{header}\n{snippet}"
        if len(block) > remaining:
            block = block[: max(0, remaining - 1)].rstrip() + "…"
        parts.append(block)
        remaining -= len(block) + 2
        if remaining <= 80:
            break
    return "\n\n".join(parts).strip()[:max_chars]


def _citation_at_for_material(material: Dict[str, Any], step_index: int) -> str:
    """Infer a lightweight page/slide/ref string from material metadata."""
    explicit = (material.get("at") or material.get("ref") or "").strip()
    if explicit:
        return str(explicit)[:120]
    meta = material.get("metadata") if isinstance(material.get("metadata"), dict) else {}
    pages = material.get("page_count") or meta.get("num_pages") or meta.get("pages")
    kind = infer_material_kind(material.get("name") or "", material.get("kind"))
    try:
        n_pages = int(pages) if pages is not None else 0
    except (TypeError, ValueError):
        n_pages = 0
    if n_pages > 0:
        page_no = (step_index % n_pages) + 1
        return f"p. {page_no}"
    if kind == "doc":
        slide = (step_index % 12) + 1
        return f"slide {slide}"
    if kind == "link":
        return "section"
    if kind == "img":
        return "fig."
    return f"§{step_index + 1}"


def attach_material_citations(
    steps: List[Dict[str, Any]],
    materials: Optional[List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """
    When class materials exist, add plausible citation chips to steps that lack them.
    """
    if not materials or not steps:
        return steps
    usable = [
        m for m in materials if isinstance(m, dict) and (_material_text(m) or m.get("name"))
    ]
    if not usable:
        return steps
    out: List[Dict[str, Any]] = []
    for i, step in enumerate(steps):
        if not isinstance(step, dict):
            out.append(step)
            continue
        if step.get("citations") or step.get("sources"):
            out.append(step)
            continue
        mat = usable[i % len(usable)]
        name = (mat.get("name") or mat.get("file") or "material").strip()
        kind = infer_material_kind(name, mat.get("kind"))
        cite: Dict[str, Any] = {
            "file": name[:200],
            "kind": kind,
            "at": _citation_at_for_material(mat, i),
        }
        if mat.get("problem_index") is not None:
            try:
                cite["step"] = int(mat["problem_index"])
            except (TypeError, ValueError):
                pass
        elif (i % 3) == 1:
            cite["step"] = (i // 3) + 1
        patched = dict(step)
        patched["citations"] = [cite]
        out.append(patched)
    return out


def normalize_check_in(raw: Any) -> Optional[Dict[str, Any]]:
    """Validate a natural mid-lesson check-in prompt (no jargon UI labels)."""
    if raw is None or raw is False:
        return None
    if isinstance(raw, str):
        prompt = raw.strip()
        if not prompt:
            return None
        raw = {"prompt": prompt}
    if not isinstance(raw, dict):
        return None
    prompt = (raw.get("prompt") or raw.get("question") or raw.get("ask") or "").strip()
    if not prompt:
        return None
    # Strip banned jargon from student-facing copy; keep the check-in usable.
    prompt = _BANNED_CHECKIN_JARGON.sub("", prompt)
    prompt = re.sub(r"\s{2,}", " ", prompt).strip(" -:;,")
    if not prompt:
        return None
    choices_raw = raw.get("choices") or raw.get("options") or []
    choices: List[str] = []
    if isinstance(choices_raw, list):
        for c in choices_raw[:4]:
            text = str(c).strip()
            if not text:
                continue
            text = _BANNED_CHECKIN_JARGON.sub("", text)
            text = re.sub(r"\s{2,}", " ", text).strip()
            if text:
                choices.append(text[:80])
    answer = (raw.get("answer") or raw.get("correct") or "").strip()
    if answer:
        answer = _BANNED_CHECKIN_JARGON.sub("", answer)
        answer = re.sub(r"\s{2,}", " ", answer).strip()[:80]
    hint = (raw.get("hint") or raw.get("feedback") or "").strip()
    if hint:
        hint = _BANNED_CHECKIN_JARGON.sub("", hint)
        hint = re.sub(r"\s{2,}", " ", hint).strip()[:160]
    out: Dict[str, Any] = {"prompt": prompt[:200]}
    if choices:
        out["choices"] = choices
    if answer and choices:
        low = {c.lower(): c for c in choices}
        if answer.lower() not in low:
            letter = re.match(r"^([A-D])\b", answer, re.I)
            if letter:
                idx = ord(letter.group(1).upper()) - ord("A")
                if 0 <= idx < len(choices):
                    answer = choices[idx]
            else:
                for choice in choices:
                    if choice.lower() in answer.lower() or answer.lower() in choice.lower():
                        answer = choice
                        break
    if answer:
        out["answer"] = answer
    if hint:
        out["hint"] = hint
    return out


def _load_sketch_demos() -> Dict[str, List[Dict[str, Any]]]:
    """Load offline Neuron / Lewis sketch demos (JSON beside the package)."""
    candidates = [
        Path(__file__).resolve().parent / "data" / "live_tutor_sketch_demos.json",
        Path(__file__).resolve().parent.parent / "data" / "live_tutor_sketch_demos.json",
        Path("/workspace/data/live_tutor_sketch_demos.json"),
    ]
    for path in candidates:
        try:
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data  # type: ignore[return-value]
        except Exception:  # noqa: BLE001
            logger.debug("Could not load sketch demos from %s", path, exc_info=True)
    return {}


def sketch_demo_steps(kind: str) -> Optional[List[Dict[str, Any]]]:
    """Return normalized offline sketch demo steps for neuron or lewis."""
    demos = _load_sketch_demos()
    raw_steps = demos.get(kind)
    if not isinstance(raw_steps, list) or not raw_steps:
        return None
    out: List[Dict[str, Any]] = []
    for i, raw in enumerate(raw_steps):
        step = normalize_step(raw, i)
        if step:
            out.append(step)
    return out or None


def detect_sketch_demo(question: str) -> Optional[str]:
    """Heuristic: which offline science sketch demo matches this question?"""
    q = (question or "").lower()
    if any(
        k in q
        for k in (
            "neuron",
            "axon",
            "dendrite",
            "myelin",
            "action potential",
            "soma",
        )
    ):
        return "neuron"
    if any(
        k in q
        for k in (
            "lewis",
            "h2o",
            "h₂o",
            "water molecule",
            "valence electron",
            "octet",
            "covalent",
            "dot diagram",
            "electron dot",
        )
    ):
        return "lewis"
    return None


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
    """Deterministic offline steps when no LLM is available (teacher-depth skeleton + check-ins)."""
    demo_kind = detect_sketch_demo(question)
    if demo_kind:
        demo = sketch_demo_steps(demo_kind)
        if demo:
            return [
                {
                    "narration": s.get("narration") or s.get("say"),
                    "say": s.get("say"),
                    "color": s.get("color"),
                    "lines": s.get("lines") or [],
                    "diagram": s.get("diagram"),
                    "new_page": s.get("new_page", False),
                    "tier": s.get("tier", 1),
                    "reference_query": s.get("reference_query"),
                    "check_in": s.get("check_in"),
                }
                for s in demo
            ]

    q = (question or "this topic").strip()
    topic = re.sub(r"\?+", "", q).strip()
    topic = re.sub(
        r"^(?:please\s+)?(?:can you |could you |help me |teach me |show me |walk me through |explain )+",
        "",
        topic,
        flags=re.I,
    )
    topic = re.sub(r"^(?:how to |how do i |what is |what are )", "", topic, flags=re.I).strip(" .")
    short = topic or "this topic"
    short = short if len(short) <= 48 else short[:45].rstrip() + "..."
    steps = [
        {
            "narration": (
                f"Let's start with the big picture for {short}. "
                "I'll build intuition first, then the mechanism, then a worked example — "
                "the same arc a careful lecture would take, not a flashcard dump."
            ),
            "say": f"Big picture: {short}",
            "color": "ink",
            "lines": [f"_Topic_: {short}", "1) Intuition  2) Mechanism  3) Example"],
            "diagram": None,
            "new_page": False,
            "tier": 1,
        },
        {
            "narration": (
                "Before we grind through details, sketch the path from what we already know "
                "to what we're solving. Think of it as a trail map before the hike — "
                "so you don't confuse the destination with the first foothold."
            ),
            "say": "Map knowns to the unknown",
            "color": "blue",
            "lines": ["Known -> Reason -> Unknown"],
            "diagram": {
                "type": "flow",
                "color": "blue",
                "boxes": ["Known", "Reason", "Answer"],
            },
            "new_page": False,
            "tier": 1,
        },
        {
            "narration": (
                "Quick pause — before we dig in, predict the first move. "
                "Great students name the givens first instead of lunging at a final formula."
            ),
            "say": "Predict the first move",
            "color": "ink",
            "lines": ["Predict: first move?"],
            "diagram": None,
            "new_page": False,
            "tier": 1,
            "check_in": {
                "prompt": "What do you think the first move should be?",
                "choices": ["Name what we know", "Jump to the final formula", "Skip the diagram"],
                "answer": "Name what we know",
                "hint": "Start from the given information, then reason forward.",
            },
        },
        {
            "narration": (
                "Fresh page for the worked board. We'll trace the mechanism with real steps — "
                "not just the punchline — so you can re-derive it later without notes."
            ),
            "say": "Worked board — step carefully",
            "color": "ink",
            "lines": ["_Worked board_", "Setup -> transform"],
            "diagram": None,
            "new_page": True,
            "tier": 1,
        },
        {
            "narration": (
                "Watch the colors teach roles: blue for the intermediate reasoning path, "
                "red for the key result you should box and remember. "
                "I'm talking through the why while the board stays shorthand."
            ),
            "say": "Blue path, red takeaway",
            "color": "blue",
            "lines": [
                "setup -> transform -> result",
                {"text": "==Key result==", "color": "red"},
            ],
            "diagram": {
                "type": "tree",
                "color": "blue",
                "levels": [["Goal"], ["Step A", "Step B"], ["Check"]],
            },
            "new_page": False,
            "tier": 1,
        },
        {
            "narration": (
                "Common pitfall: skipping the check. Before you celebrate, verify units, "
                "edge cases, and whether we actually answered the original question. "
                "That recovery habit is what separates memorizing from understanding."
            ),
            "say": "Check units and edge cases",
            "lines": [
                {"text": "Watch out: skip-the-check", "color": "red"},
                {"text": "Check: units + edges?", "color": "green"},
            ],
            "diagram": None,
            "new_page": False,
            "tier": 1,
        },
        {
            "narration": (
                "Recap the arc: intuition, mechanism, worked path, then verify. "
                "Without looking, can you restate the key result in one sentence? "
                "If not yet, replay the red line and try again — that struggle is the learning."
            ),
            "say": "Recap — restate the key result",
            "color": "purple",
            "lines": [
                {"text": "Restate key result", "color": "purple"},
                "Follow-up anytime",
            ],
            "diagram": None,
            "new_page": False,
            "tier": 1,
            "check_in": {
                "prompt": "Without looking, can you restate the key result in one sentence?",
                "choices": ["Yes — I can say it", "Not yet — show me again"],
                "answer": "Yes — I can say it",
                "hint": "If not yet, replay the red key-result line, then try again.",
            },
        },
    ]
    if _is_med_school(question, context):
        steps.insert(
            0,
            {
                "narration": (
                    f"A 24-year-old comes to clinic worried about {short}. "
                    "I'll take it like a boards vignette: what we must not miss, the finding that discriminates, "
                    "and the next step — then we'll put the mechanism on the board."
                ),
                "say": "Clinical vignette",
                "color": "ink",
                "lines": ["Vignette: age, complaint, finding", "Must-not-miss vs most likely"],
                "diagram": None,
                "new_page": False,
                "tier": 1,
            },
        )
    if context.strip():
        steps.insert(
            1,
            {
                "narration": (
                    "I'll lean on your study notes as context — not to skim them, "
                    "but to go deeper than a summary and connect each board move to what you already wrote."
                ),
                "say": "Using your study notes",
                "color": "green",
                "lines": [{"text": "_Notes_ as context", "color": "green"}],
                "diagram": None,
                "new_page": False,
                "tier": 1,
            },
        )
    return steps


# Everything that changes from lesson to lesson goes AFTER this line. The long, fixed instructions come first and
# are identical for every lesson, so the AI provider can reuse them (prompt caching: ~75% cheaper, and faster).
LESSON_MARK = "\n\n════════════════════════════════════════\nTHIS LESSON\n════════════════════════════════════════\n"


def add_rules(system: str, rules: str) -> str:
    """Add fixed rules to a system prompt: before the lesson-specific part, so the shared prefix stays cacheable."""
    i = system.find(LESSON_MARK)
    return system[:i] + "\n" + rules + system[i:] if i >= 0 else system + "\n" + rules


def _lesson_extras(question: str, context: str = "", *, learning_style: Optional[List[str]] = None,
                   web_search: bool = False, course_label: str = "") -> str:
    """The parts of the tutor's instructions that depend on this student and question."""
    system = ""
    if context.strip():
        system += (
            "\n\nSTUDY MATERIAL CONTEXT (use this when tutoring; do not dump it verbatim):\n"
            + context.strip()[:8000]
        )
    styles = [str(s).strip() for s in (learning_style or []) if str(s).strip()]
    if styles:
        style_map = {
            "cases": "clinical cases and concrete scenarios first",
            "diagrams": "diagrams and visual schematics first",
            "steps": "clear step-by-step procedures",
            "quiz": "frequent quick checks and retrieval practice",
        }
        labels = [style_map.get(s, s) for s in styles]
        system += (
            "\n\nLEARNING STYLE FOR THIS COURSE (honor this preference):\n- "
            + "; ".join(labels)
            + ".\n"
        )
        if "diagrams" in styles:
            system += (
                "DIAGRAMS-FIRST is ON: lead with schematics / sketches / flows before dense text; "
                "most teaching steps should carry a non-null diagram or draw_notebook_sketch.\n"
            )
    if _is_med_school(question, context, course_label or ""):
        system += (
            "\n\nTHIS LESSON IS MED-SCHOOL: open with a concrete clinical vignette and teach with "
            "board-style reasoning (most likely, must-not-miss, discriminating finding). "
            "Honor a 'cases' learning style by staying inside the vignette. "
            "For inferior STEMI + hypotension: get V4R, treat as possible RV infarct, "
            "and NEVER give nitroglycerin while hypotensive. Prefer multiple-choice check_ins.\n"
        )
    if web_search:
        system += (
            "\n\nWEB SEARCH MODE is ON. Real search snippets are in the study context under "
            "WEB SEARCH RESULTS when the search returned anything. Ground factual claims in those "
            "snippets or the student's materials. If a snippet is missing, say you could not confirm it. "
            "Do not invent citations or URLs.\n"
        )
    return system


def build_messages(
    question: str,
    history: Optional[List[Dict[str, str]]] = None,
    context: str = "",
    *,
    learning_style: Optional[List[str]] = None,
    web_search: bool = False,
    course_label: str = "",
) -> List[Dict[str, str]]:
    system = LIVE_TUTOR_SYSTEM_PROMPT + _lesson_extras(question, context, learning_style=learning_style,
                                                     web_search=web_search, course_label=course_label)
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
                "Tutor me on this question with teacher-level depth AND visuals. "
                "Do NOT teach as straight handwritten paragraphs only — include "
                "diagrams, schematics, flows, trees, axes curves, and/or "
                "draw_notebook_sketch scenes the way a demo board lesson does. "
                "Phase 2 (mechanism) must draw; put a visual in the first 3 teaching steps. "
                "Include natural mid-lesson check-ins WITH structured check_in "
                "(prompt + 3–4 choices + answer + hint) between key beats; "
                "the student can always skip and keep listening. "
                "Emit NDJSON tutoring steps now.\n\n"
                f"Question: {question.strip()}"
            ),
        }
    )
    return messages


def _iter_openai_text_deltas(
    client: Any,
    model: str,
    messages: List[Dict[str, str]],
    *,
    response_format: Optional[Dict[str, Any]] = None,
    cancel: Any = None,
) -> Iterable[str]:
    """Synchronous generator of text deltas from OpenAI chat streaming.

    `cancel` is a threading.Event: when the student asks something new (the request is
    aborted) the server sets it and we close the upstream stream so no tokens are wasted.
    """
    kwargs: Dict[str, Any] = dict(
        model=model,
        messages=messages,
        max_tokens=4200,  # Teacher-depth lectures need room for multi-page steps
        temperature=0.35,
        stream=True,
    )
    if response_format:
        kwargs["response_format"] = response_format
    effort = (os.getenv("LUCIDPIE_TUTOR_REASONING") or "").strip()
    if effort:
        # Thinking models: how long they think before the first word (the board waits for it). "low"/"minimal".
        kwargs["reasoning_effort"] = effort
    try:
        from lucidpie.model_compat import create_chat
    except Exception:  # noqa: BLE001
        from model_compat import create_chat  # type: ignore
    stream = create_chat(client, **kwargs)
    try:
        for chunk in stream:
            if cancel is not None and cancel.is_set():
                break
            try:
                delta = chunk.choices[0].delta.content or ""
            except Exception:
                delta = ""
            if delta:
                yield delta
    finally:
        closer = getattr(stream, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass


def build_structured_messages(
    question: str,
    history: Optional[List[Dict[str, str]]] = None,
    context: str = "",
    *,
    learning_style: Optional[List[str]] = None,
    web_search: bool = False,
    course_label: str = "",
) -> List[Dict[str, str]]:
    """Same teaching brief as build_messages, but the board is the strict JSON contract."""
    try:
        from lucidpie.board_contract import BOARD_CONTRACT_PROMPT  # type: ignore
    except Exception:  # noqa: BLE001
        from board_contract import BOARD_CONTRACT_PROMPT  # type: ignore
    # The fixed teaching brief only (no student details): they go after LESSON_MARK at the end.
    msgs = build_messages(question, history, "")
    system = LIVE_TUTOR_SYSTEM_PROMPT
    # Keep the teaching guidance (voice vs board, depth, check-ins, clinical safety) and
    # replace every freehand drawing instruction with the fixed visual contract.
    head = system.split("════════════════════════════════════════\nVOICE vs BOARD", 1)
    teach = system
    if len(head) == 2:
        teach = (
            "You are LucidPie's Live Handwritten Tutor — a warm, expert professor teaching on a cream ruled notebook board.\n"
            "════════════════════════════════════════\nVOICE vs BOARD" + head[1]
        )
    cut_from = teach.find("════════════════════════════════════════\nVISUAL TEACHING")
    cut_to = teach.find("NATURAL INTERACTIVE CHECK-INS")
    if 0 <= cut_from < cut_to:
        teach = teach[:cut_from] + teach[cut_to:]
    for marker in ("════════════════════════════════════════\nPROMETHEAN MULTI-PAGE UX",):
        a = teach.find(marker)
        b = teach.find("MED-SCHOOL / CLINICAL TOPICS:")
        if 0 <= a < b:
            teach = teach[:a] + teach[b:]
    teach = teach.replace("emit \"step_options\":[{\"label\":\"<short board line>\",\"step\":<index>}] on that step. Those chips only jump and circle — they never auto-replay.", "name them in narration only.")
    # Remaining legacy field names in the teaching brief map onto the contract.
    teach = teach.replace('emit a non-null "diagram" and/or "draw_notebook_sketch" (never text-only here)', 'emit a non-null "visual" (never text-only here)')
    teach = teach.replace("sketch a simple reasoning map", "use a steps visual as the reasoning map")
    teach = teach.replace('If a step has a diagram, put labels on the diagram', 'If a step has a visual, put labels in the visual')
    try:
        from lucidpie.board_contract import plan_prompt  # type: ignore
    except Exception:  # noqa: BLE001
        from board_contract import plan_prompt  # type: ignore
    extras = _lesson_extras(question, context, learning_style=learning_style, web_search=web_search,
                            course_label=course_label)
    msgs[0] = {"role": "system", "content": teach + "\n" + BOARD_CONTRACT_PROMPT + LESSON_MARK + extras.strip()
               + plan_prompt(question)}
    msgs[-1] = {
        "role": "user",
        "content": (
            "Tutor me on this question with teacher-level depth. Use the board contract: short board lines plus "
            "one fixed-type visual on the teaching steps, and a structured check_in mid-lesson.\n\n"
            f"Question: {question.strip()}"
        ),
    }
    return msgs


async def stream_live_tutor_events(
    *,
    question: str,
    history: Optional[List[Dict[str, str]]] = None,
    context: str = "",
    materials: Optional[List[Dict[str, Any]]] = None,
    processor: Any = None,
    learning_style: Optional[List[str]] = None,
    web_search: bool = False,
    course_label: str = "",
    variant: str = "",
    seen: Optional[List[str]] = None,
) -> AsyncIterator[str]:
    """
    Yield SSE strings for a live tutor session. `variant` (owner preview only) tries candidate planner rules.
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
    # The lesson writer can be set on its own (LUCIDPIE_TUTOR_MODEL), without changing notes or other features.
    model = (os.getenv("LUCIDPIE_TUTOR_MODEL") or "").strip() or model

    mat_list = materials if isinstance(materials, list) else None
    visual_count = 0
    saw_check = False

    contract_mode = False

    def _finalize_step(step: Optional[Dict[str, Any]], idx: int) -> Optional[Dict[str, Any]]:
        nonlocal visual_count, saw_check
        if not step:
            return None
        if contract_mode and isinstance(step, dict):
            step["contract"] = "board-v1"
        if mat_list:
            attached = attach_material_citations([step], mat_list)
            step = attached[0] if attached else step
        if not (isinstance(step, dict) and (step.get("contract") or contract_mode)):
            # Contract steps are drawn only from their compiled visual; the legacy notebook-sketch /
            # Wikimedia enrichment layered a second, older drawing underneath (a double neuron).
            step = _maybe_enrich_illustration(step, question)
        if step_has_visual(step):
            visual_count += 1
        if isinstance(step, dict) and step.get("check_in"):
            saw_check = True
        return step

    def _check_in_frame() -> Optional[str]:
        nonlocal index, saw_check
        if saw_check or index <= 0:
            return None
        raw_check = fallback_check_in_step(question, index)
        normed = _norm(raw_check, index)
        if normed and contract_mode:
            # Contract lessons: the old question-keyword "upgrade" must not paste a second
            # picture (a duplicate molecule / graph) onto the Quick Check step.
            normed["diagram"] = None
            # ...and must not ask the client for a topic sketch (that drew a second neuron).
            normed["draw"] = "draw_vector"
            normed["tier"] = 1
            normed.pop("sketch_subject", None)
        step = _finalize_step(normed, index)
        if not step:
            return None
        frame = _sse({"type": "step", "index": index, "step": step})
        index += 1
        return frame

    def _norm(raw: Any, idx: int) -> Optional[Dict[str, Any]]:
        return normalize_step(raw, idx, question=question)

    if not client:
        raw_steps = fallback_steps_for_question(question, context)
        index = 0
        for i, raw in enumerate(raw_steps):
            step = _finalize_step(_norm(raw, i), i)
            if step:
                yield _sse({"type": "step", "index": i, "step": step})
                index = i + 1
                await asyncio.sleep(0)  # let the event loop flush SSE
        if visual_count == 0 and index > 0:
            step = _finalize_step(synthetic_mechanism_visual_step(question, index), index)
            if step:
                yield _sse({"type": "step", "index": index, "step": step})
        extra = _check_in_frame()
        if extra:
            yield extra
        yield _sse({"type": "done"})
        return

    if os.environ.get("LUCIDPIE_BOARD_CONTRACT", "1") != "0":
        emitted = 0
        unsupported = False
        async for frame in _stream_structured_lesson(
            client=client,
            model=model,
            question=question,
            history=history,
            context=context,
            learning_style=learning_style,
            web_search=bool(web_search),
            course_label=course_label or "",
            finalize=_finalize_step,
            variant=variant or "",
            seen=seen,
        ):
            if frame is _STRUCTURED_UNSUPPORTED:
                unsupported = True
                break
            if isinstance(frame, int):
                emitted = frame
                continue
            yield frame
        if emitted > 0:
            index = emitted
            contract_mode = True  # the fallback Quick Check is a contract step too
            extra = _check_in_frame()
            if extra:
                yield extra
            yield _sse({"type": "done"})
            return
        # Structured outputs unsupported, or nothing usable: legacy NDJSON prompt below.
        _ = unsupported

    messages = build_messages(
        question,
        history,
        context,
        learning_style=learning_style,
        web_search=bool(web_search),
        course_label=course_label or "",
    )
    buffer = ""
    index = 0
    loop = asyncio.get_event_loop()
    queue: asyncio.Queue = asyncio.Queue()
    SENTINEL = object()

    legacy_cancel = __import__("threading").Event()

    def _producer() -> None:
        try:
            for delta in _iter_openai_text_deltas(client, model, messages, cancel=legacy_cancel):
                loop.call_soon_threadsafe(queue.put_nowait, ("delta", delta))
            loop.call_soon_threadsafe(queue.put_nowait, ("end", None))
        except Exception as exc:  # noqa: BLE001
            loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, SENTINEL)

    try:
        prod_future = loop.run_in_executor(None, _mbind(_producer))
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
                step = _finalize_step(_norm(obj, index), index)
                if not step:
                    continue
                yield _sse({"type": "step", "index": index, "step": step})
                index += 1
        await prod_future

        if buffer.strip():
            objs, _ = parse_ndjson_chunk(buffer + "\n")
            for obj in objs:
                step = _finalize_step(_norm(obj, index), index)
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
                step = _finalize_step(_norm(raw, i), i)
                if step:
                    yield _sse({"type": "step", "index": i, "step": step})
                    index += 1
        if visual_count == 0 and index > 0:
            step = _finalize_step(synthetic_mechanism_visual_step(question, index), index)
            if step:
                yield _sse({"type": "step", "index": index, "step": step})
                index += 1
        extra = _check_in_frame()
        if extra:
            yield extra
        yield _sse({"type": "done"})
    except (GeneratorExit, asyncio.CancelledError):
        legacy_cancel.set()
        raise
    except Exception as e:
        legacy_cancel.set()
        logger.exception("live tutor stream failed")
        yield _sse({"type": "error", "message": f"Tutor stream failed: {e}"})
        if index == 0:
            for i, raw in enumerate(fallback_steps_for_question(question, context)):
                step = _finalize_step(_norm(raw, i), i)
                if step:
                    yield _sse({"type": "step", "index": i, "step": step})
                    index += 1
            if visual_count == 0 and index > 0:
                step = _finalize_step(synthetic_mechanism_visual_step(question, index), index)
                if step:
                    yield _sse({"type": "step", "index": index, "step": step})
            extra = _check_in_frame()
            if extra:
                yield extra
            yield _sse({"type": "done"})


_STRUCTURED_UNSUPPORTED = object()

LATE_PICTURE_WAIT_S = float(os.getenv("LT_LATE_PICTURE_WAIT_S", "45"))


def _lesson_has_picture(steps: List[Dict[str, Any]]) -> bool:
    for st in steps:
        d = st.get("diagram") if isinstance(st, dict) else None
        if isinstance(d, dict) and any(isinstance(it, dict) and it.get("t") == "photo" for it in (d.get("items") or [])):
            return True
        if isinstance(st, dict) and st.get("notebook_sketch"):
            return True
    return False


def _label_candidates(steps: List[Dict[str, Any]]) -> List[str]:
    """Part names the lesson already used (its diagrams' labels): good labels for the late picture."""
    out: List[str] = []
    for st in steps:
        d = st.get("diagram") if isinstance(st, dict) else None
        for p in ((d or {}).get("parts") or []) if isinstance(d, dict) else []:
            lab = p.get("label") if isinstance(p, dict) else p
            lab = str(lab or "").strip()
            if lab and lab.lower() not in {x.lower() for x in out}:
                out.append(lab)
    return out[:6]


async def _late_picture(bc: Any, guard: Any, resolver: Any, question: str, emitted: List[Dict[str, Any]],
                        index: int, finalize: Any, cancel: Any, t_start: float) -> Optional[Dict[str, Any]]:
    import asyncio

    try:
        if _lesson_has_picture(emitted) or not getattr(resolver, "wants", lambda: False)():
            return None
        subject = resolver.subject()
        while not cancel.is_set() and not resolver.ready(subject, question):
            settled = getattr(resolver, "settled", None)
            if settled is not None and settled():
                if not resolver.ready(subject, question):
                    return None  # the drawing was tried and did not pass: no picture, no waiting
            if time.monotonic() - t_start > LATE_PICTURE_WAIT_S:
                logger.info("late picture: %r not ready after %.0fs, lesson ends without it", subject[:60], LATE_PICTURE_WAIT_S)
                return None
            await asyncio.sleep(0.4)
        if cancel.is_set():
            return None
        loop = asyncio.get_event_loop()

        def build() -> Optional[Dict[str, Any]]:
            built = bc.compile_notebook({"subject": subject, "parts": [{"label": x} for x in _label_candidates(emitted)]},
                                        question, guard.state)
            if bc.engine_type_of(built) != "notebook_sketch":
                return None  # only a real picture is worth sending late
            title = str(subject).strip()
            title = title[:1].upper() + title[1:]
            raw = {"narration": f"Here's a sketch of {subject} to tie it together.", "say": f"Here's {subject}.",
                   "new_page": False, "lines": ([] if _overlap_ratio(subject, question) > 0.5 else [bc._short(title, 36)]),
                   "check_in": None, "visual": None}  # no title that just repeats the question
            st = bc.to_engine_step(raw, index, question=question, state=guard.state)
            if not st:
                return None
            nb = built.pop("_notebook_sketch", None)
            if nb:
                bc.attach_notebook_sketch(st, nb)
            st["diagram"] = built
            # Flows right after what's on the board (a forced new page left a big empty gap on the page
            # before it); the board still starts a new page if the picture doesn't fit.
            st["new_page"] = False
            st["lines"] = list(st.get("lines") or [])[:1]
            return finalize(st, index) or st

        step = await loop.run_in_executor(None, _mbind(build))
        if step:
            logger.info("late picture: %r sent after %.0fs", subject[:60], time.monotonic() - t_start)
        return step
    except Exception:  # noqa: BLE001
        logger.warning("late picture failed", exc_info=True)
        return None


async def _stream_structured_lesson(
    *,
    client: Any,
    model: str,
    question: str,
    history: Optional[List[Dict[str, str]]],
    context: str,
    learning_style: Optional[List[str]],
    web_search: bool,
    course_label: str,
    finalize: Any,
    variant: str = "",
    seen: Optional[List[str]] = None,
):
    """
    Stream a lesson under the strict board contract.

    Yields SSE frames; yields an int (steps emitted) at the end; yields
    _STRUCTURED_UNSUPPORTED if the model rejected structured outputs before
    producing anything (caller falls back to the legacy NDJSON prompt).
    """
    import asyncio
    import threading

    try:
        from lucidpie import board_contract as bc  # type: ignore
    except Exception:  # noqa: BLE001
        import board_contract as bc  # type: ignore

    messages = build_structured_messages(
        question,
        history,
        context,
        learning_style=learning_style,
        web_search=web_search,
        course_label=course_label,
    )
    polish_state = None
    if variant:
        # Owner preview: candidate planner rules + automatic board fixes, exactly as tested on the bench.
        try:
            try:
                from lucidpie import lesson_eval as _le  # type: ignore
                from lucidpie import board_polish as _bp  # type: ignore
            except Exception:  # noqa: BLE001
                import lesson_eval as _le  # type: ignore
                import board_polish as _bp  # type: ignore
            if variant in _le.VARIANTS:
                messages[0] = {"role": "system", "content": add_rules(messages[0]["content"], _le.VARIANTS[variant])}
                if variant in _le.POLISHED:
                    polish_state = (_bp, _bp.new_stream_state())
                    polish_state[1]["question"] = question
                    polish_state[1]["fixes_v4"] = variant in getattr(_le, "FIXES_V4", ())
                    polish_state[1]["familiar"] = set(seen or [])
        except Exception:  # noqa: BLE001
            logger.warning("preview variant %s not applied", variant, exc_info=True)
    regenerate, regenerate_for_type = bc.make_regenerator(client, model, question)
    guard = bc.LessonGuard(question, regenerate_for_type=regenerate_for_type)
    if polish_state is not None and polish_state[1].get("fixes_v4"):
        guard.state["max_drawings"] = bc.max_drawings()  # a few drawings per lesson, built on (not one per step)
    strict_pics = bool(variant)  # owner preview: no pictures for abstract topics, only confident labels
    guard.state["locate"] = bc.make_locator(client, model, strict=strict_pics)  # label positions on generated sketches
    # Drawings for any subject: starter set -> cache -> AI strokes (quality-gated) -> traced image. The
    # classifier + drawing call start now, in parallel with the lesson stream.
    drawing_reports: List[Dict[str, Any]] = []
    resolver = bc.make_resolver(client, model, question, drawing_reports, strict=strict_pics)
    guard.state["resolver"] = resolver
    try:
        resolver.start()
    except Exception:  # noqa: BLE001
        logger.debug("drawing prefetch did not start", exc_info=True)
    extractor = bc.StepArrayExtractor()
    cancel = threading.Event()
    emitted: List[Dict[str, Any]] = []
    t_start = time.monotonic()
    loop = asyncio.get_event_loop()
    queue: asyncio.Queue = asyncio.Queue()
    sentinel = object()
    got_text = False
    index = 0

    def _producer() -> None:
        try:
            for delta in _iter_openai_text_deltas(
                client, model, messages, response_format=bc.response_format(), cancel=cancel
            ):
                loop.call_soon_threadsafe(queue.put_nowait, ("delta", delta))
        except Exception as exc:  # noqa: BLE001
            loop.call_soon_threadsafe(queue.put_nowait, ("error", exc))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, sentinel)

    async def _convert(raw: Dict[str, Any], idx: int) -> Optional[Dict[str, Any]]:
        # Repair / regeneration may make a short blocking model call: keep it off the loop.
        def work():
            r = raw
            if polish_state is not None:
                try:
                    r = polish_state[0].polish_step(raw, polish_state[1])
                except Exception:  # noqa: BLE001
                    r = raw
            before = []
            if isinstance(r, dict) and r.get("_before"):
                # A step the tutor says first (the balance before the equation): its own board step, ahead of this one.
                for k, b in enumerate(r.pop("_before") or []):
                    try:
                        bs = bc.to_engine_step(b, idx + len(before), question=question, state=guard.state)
                    except Exception:  # noqa: BLE001
                        bs = None
                    if bs:
                        if b.get("_math") and not bs.get("diagram"):
                            bs["diagram"] = b["_math"]
                        bs = guard.apply(bs)
                        if bs:
                            before.append(bs)
            idx2 = idx + len(before)
            st = bc.to_engine_step(r, idx2, question=question, regenerate=regenerate, state=guard.state)
            if st and isinstance(r, dict) and r.get("_math") and not st.get("diagram"):
                st["diagram"] = r["_math"]  # preview: worked math drawn the human way (numbers from code)
            if st and isinstance(r, dict) and r.get("_gloss"):
                st["gloss"] = r["_gloss"]  # a quick margin note for a word the student may not know
            st = guard.apply(st) if st else None
            if before:
                st = dict(st or {}, _before_steps=before) if st else {"_only_before": before}
            return st

        return await loop.run_in_executor(None, _mbind(work))

    async def _convert_all(raw: Dict[str, Any], idx: int) -> List[Dict[str, Any]]:
        """Every board step one planned step becomes, in order (usually one)."""
        st = await _convert(raw, idx)
        if not st:
            return []
        if "_only_before" in st:
            return list(st["_only_before"])
        before = st.pop("_before_steps", None) or []
        return before + [st]

    fut = loop.run_in_executor(None, _mbind(_producer))
    # Preview: the "your turn" plan (worked example + a new problem + its solution) is made alongside the lesson,
    # and added at the end only if the lesson left it out. New questions only (not follow-ups).
    practice_fut = None
    if polish_state is not None and not history:
        try:
            try:
                from lucidpie import lesson_shape as _ls  # type: ignore
            except Exception:  # noqa: BLE001
                import lesson_shape as _ls  # type: ignore
            practice_fut = loop.run_in_executor(None, _mbind(lambda: _ls.plan_practice(client, model, question)))
        except Exception:  # noqa: BLE001
            practice_fut = None
    try:
        while True:
            item = await queue.get()
            if item is sentinel:
                break
            kind, payload = item
            if kind == "error":
                if not got_text:
                    logger.warning("structured board stream unavailable, using legacy prompt: %s", payload)
                    yield _STRUCTURED_UNSUPPORTED
                    return
                raise payload
            got_text = True
            for raw in extractor.feed(payload):
                for step in await _convert_all(raw, index):
                    step["index"] = index
                    step = finalize(step, index) if step else None
                    if not step:
                        continue
                    emitted.append(step)
                    yield _sse({"type": "step", "index": index, "step": step})
                    index += 1
        await fut
        # A worked problem whose last moves the tutor never got to: write them now, with one closing line.
        if polish_state is not None and not cancel.is_set():
            try:
                tail = polish_state[0].flush_paced(polish_state[1])
            except Exception:  # noqa: BLE001
                tail = None
            if tail:
                step = await _convert(tail, index)
                step = finalize(step, index) if step else None
                if step:
                    emitted.append(step)
                    yield _sse({"type": "step", "index": index, "step": step})
                    index += 1
        # The lesson called for a picture that was still being drawn while the words streamed (a new
        # drawing takes ~15-25 s, the words ~10 s): wait for it and send it as the next thing the pen
        # draws, so pictures come without the student asking for them.
        late = await _late_picture(bc, guard, resolver, question, emitted, index, finalize, cancel, t_start)
        if late is not None:
            yield _sse({"type": "step", "index": index, "step": late, "insert": "next"})
            index += 1
        if practice_fut is not None and not cancel.is_set():
            try:
                practice = await asyncio.wait_for(practice_fut, timeout=10)
            except Exception:  # noqa: BLE001
                practice = None
            try:
                extra = _ls.missing_steps(emitted, practice)
            except Exception:  # noqa: BLE001
                extra = []
            for raw in extra:
                step = await _convert(raw, index)
                step = finalize(step, index) if step else None
                if not step:
                    continue
                emitted.append(step)
                yield _sse({"type": "step", "index": index, "step": step})
                index += 1
        yield index
    finally:
        # Client aborted (new question) or we are done: stop pulling tokens upstream.
        cancel.set()
        try:
            resolver.shutdown()
        except Exception:  # noqa: BLE001
            pass
        for rep in drawing_reports:
            logger.info("live tutor drawing report: %s", json.dumps(rep, default=str)[:600])


def _maybe_enrich_illustration(step: Dict[str, Any], question: str) -> Dict[str, Any]:
    """Attach notebook sketch strokes and/or Tier-2 Wikimedia refs; never block on failure."""
    out = step
    # Hybrid notebook sketch (cache-first; procedural if no image key)
    try:
        from sketch_service import enrich_step_with_notebook_sketch

        out = enrich_step_with_notebook_sketch(out, question)
    except Exception:  # noqa: BLE001
        try:
            from lucidpie.sketch_service import enrich_step_with_notebook_sketch

            out = enrich_step_with_notebook_sketch(out, question)
        except Exception:  # noqa: BLE001
            logger.debug("notebook sketch enrich skipped", exc_info=True)
    # Legacy Wikimedia reference enrichment for historical people / landmarks
    try:
        from illustration_service import enrich_step_with_tier2

        return enrich_step_with_tier2(out, question)
    except Exception:  # noqa: BLE001
        try:
            from lucidpie.illustration_service import enrich_step_with_tier2

            return enrich_step_with_tier2(out, question)
        except Exception:  # noqa: BLE001
            logger.debug("illustration enrich skipped", exc_info=True)
            return out
