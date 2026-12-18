"""
LucidPie Live Tutor — structured board contract.

The model no longer draws freehand. It returns strict JSON (OpenAI Structured
Outputs) where every board visual is one of a fixed set of types with required
fields. This module owns:

  * BOARD_LESSON_SCHEMA  - the strict JSON schema sent as response_format
  * StepArrayExtractor   - pulls each finished step out of the streamed JSON
  * validate_and_repair  - checks every step; repairs, rebuilds from the
                           question, or asks for a regenerated visual
  * to_engine_step       - converts a validated step into the handwriting
                           engine's step format (one deterministic template
                           per visual type, see static/js/handwriting-engine.js)

Visual types: fraction_bars, area_model, number_line, graph, cycle, steps,
table, timeline, labeled_diagram, molecule. Board text lines are
text | heading | equation (equations keep superscripts as ^ notation and pass
the exact-arithmetic check).
"""

from __future__ import annotations

import copy
import json
import math
import re
import os
from fractions import Fraction
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

import logging

logger = logging.getLogger(__name__)

CONTRACT_VERSION = "board-v1"

LINE_COLORS = ["ink", "blue", "red", "green", "purple", "orange"]
VISUAL_TYPES = [
    "fraction_bars",
    "area_model",
    "number_line",
    "graph",
    "cycle",
    "steps",
    "table",
    "timeline",
    "labeled_diagram",
    "molecule",
    "network",
    "tree",
    "geometry",
    "forces",
    "circuit",
    "lewis",
    "sketch",
]
FIGURE_TYPES = {"network", "tree", "geometry", "forces", "circuit", "lewis", "illustration", "sketch"}

MAX_LINES = 4
MAX_LINE_CHARS = 60
MAX_LABEL_CHARS = 26

# ---------------------------------------------------------------------------
# Schema (OpenAI strict structured outputs: every key required, no extras)
# ---------------------------------------------------------------------------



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

def _obj(props: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(props.keys()), "additionalProperties": False}


_S = {"type": "string"}
_N = {"type": "number"}
_I = {"type": "integer"}


def _arr(items: Dict[str, Any]) -> Dict[str, Any]:
    return {"type": "array", "items": items}


def _const(v: str) -> Dict[str, Any]:
    return {"type": "string", "enum": [v]}


VISUAL_SCHEMAS: Dict[str, Dict[str, Any]] = {
    "fraction_bars": _obj(
        {
            "type": _const("fraction_bars"),
            "caption": _S,
            "bars": _arr(_obj({"whole": _I, "shaded": _I, "label": _S})),
        }
    ),
    "area_model": _obj({"type": _const("area_model"), "rows": _I, "cols": _I, "shaded": _I, "label": _S}),
    "number_line": _obj(
        {
            "type": _const("number_line"),
            "min": _N,
            "max": _N,
            "step": _N,
            "marks": _arr(_obj({"at": _N, "label": _S})),
            "label": _S,
        }
    ),
    "graph": _obj(
        {
            "type": _const("graph"),
            "equation": _S,
            "more_equations": _arr(_S),
            "x_min": _N,
            "x_max": _N,
            "label_x": _S,
            "label_y": _S,
            "shade_from": {"type": ["number", "null"]},
            "shade_to": {"type": ["number", "null"]},
            "points": _arr(_obj({"x": _N, "y": _N, "label": _S})),
        }
    ),
    "cycle": _obj({"type": _const("cycle"), "stages": _arr(_S)}),
    "steps": _obj({"type": _const("steps"), "items": _arr(_S)}),
    "table": _obj({"type": _const("table"), "headers": _arr(_S), "rows": _arr(_arr(_S))}),
    "timeline": _obj({"type": _const("timeline"), "events": _arr(_obj({"when": _S, "label": _S}))}),
    "labeled_diagram": _obj(
        {
            "type": _const("labeled_diagram"),
            "center": _S,
            "parts": _arr(_obj({"label": _S, "note": _S})),
        }
    ),
    "molecule": _obj(
        {
            "type": _const("molecule"),
            "formula": _S,
            "atoms": _arr(_obj({"el": _S, "x": _N, "y": _N})),
            "bonds": _arr(_obj({"a": _I, "b": _I, "order": _I})),
        }
    ),
    "network": _obj(
        {
            "type": _const("network"),
            "id": _S,
            "columns": _arr(_obj({"label": _S, "nodes": _arr(_S)})),
            "edges": _arr(_obj({"from": _S, "to": _S})),
            "show_columns": _I,
            "trace": _arr(_S),
        }
    ),
    "tree": _obj({"type": _const("tree"), "root": _S, "edges": _arr(_obj({"parent": _S, "child": _S, "label": _S}))}),
    "geometry": _obj(
        {
            "type": _const("geometry"),
            "shape": {"type": "string", "enum": ["triangle", "right_triangle", "circle", "rectangle", "square", "polygon"]},
            "vertices": _arr(_S),
            "sides": _arr(_S),
            "angles": _arr(_S),
            "n_sides": _I,
        }
    ),
    "forces": _obj(
        {
            "type": _const("forces"),
            "object": _S,
            "incline_deg": _N,
            "forces": _arr(_obj({"label": _S, "angle_deg": _N, "size": _N})),
        }
    ),
    "circuit": _obj(
        {
            "type": _const("circuit"),
            "source_label": _S,
            "series": _arr(_obj({"kind": {"type": "string", "enum": ["resistor", "bulb", "switch", "capacitor", "ammeter", "voltmeter"]}, "label": _S})),
            "parallel": _arr(_obj({"kind": {"type": "string", "enum": ["resistor", "bulb", "switch", "capacitor", "ammeter", "voltmeter"]}, "label": _S})),
            "current_label": _S,
        }
    ),
    "lewis": _obj(
        {
            "type": _const("lewis"),
            "formula": _S,
            "atoms": _arr(_obj({"el": _S, "x": _N, "y": _N, "lone_pairs": _I})),
            "bonds": _arr(_obj({"a": _I, "b": _I, "order": _I})),
        }
    ),
    "illustration": _obj({"type": _const("illustration"), "subject": _S, "parts": _arr(_obj({"label": _S, "note": _S}))}),
    "sketch": _obj({"type": _const("sketch"), "subject": _S, "parts": _arr(_obj({"label": _S, "note": _S})),
                    "arrows": _arr(_S), "highlight": _arr(_S), "zoom": _S}),
}

NOTE_COLORS = ["orange", "teal", "green", "red", "purple", "blue"]
LINE_SCHEMA = _obj(
    {
        "kind": {"type": "string", "enum": ["text", "heading", "equation"]},
        "text": _S,
        "color": {"type": "string", "enum": LINE_COLORS},
        "mark": {"type": "string", "enum": ["none", "circle", "underline", "highlight", "strike", "check"]},
        "note": _S,
        "note_color": {"type": "string", "enum": NOTE_COLORS},
        "note_to": _S,
        "lead": _S,
        # Symbols a student may not know, labelled under them the first time a formula is written
        # (F = m × a -> F: force, m: mass, a: acceleration). Empty for ordinary lines.
        "parts": _arr(_obj({"to": _S, "label": _S})),
    }
)
BRACE_SCHEMA = _obj({"first": _I, "last": _I, "note": _S})

CHECK_IN_SCHEMA = _obj({"prompt": _S, "choices": _arr(_S), "answer": _S, "hint": _S})

# A question the tutor asks the student before explaining (then answers it after a short think pause).
ASK_SCHEMA = _obj({"question": _S, "answer": _S})

STEP_SCHEMA = _obj(
    {
        "ask": {"anyOf": [ASK_SCHEMA, {"type": "null"}]},
        "narration": _S,
        "say": _S,
        "new_page": {"type": "boolean"},
        "lines": _arr(LINE_SCHEMA),
        "visual": {"anyOf": [VISUAL_SCHEMAS[t] for t in VISUAL_TYPES] + [{"type": "null"}]},
        "check_in": {"anyOf": [CHECK_IN_SCHEMA, {"type": "null"}]},
        "brace": {"anyOf": [BRACE_SCHEMA, {"type": "null"}]},
    }
)

BOARD_LESSON_SCHEMA = _obj({"steps": _arr(STEP_SCHEMA)})


def response_format() -> Dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {"name": "board_lesson", "strict": True, "schema": BOARD_LESSON_SCHEMA},
    }


def single_visual_response_format(vtype: str) -> Dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": f"board_visual_{vtype}",
            "strict": True,
            "schema": _obj({"visual": VISUAL_SCHEMAS[vtype]}),
        },
    }


BOARD_CONTRACT_PROMPT = """
════════════════════════════════════════
BOARD CONTRACT (strict JSON — you never draw freehand)
════════════════════════════════════════
Return ONE JSON object {"steps":[...]} that matches the schema. Each step:
- "ask": a short question you ask the student BEFORE you explain this step, and its one-sentence answer that you
    give after a pause ({"question": "Where do you think the oxygen comes from?", "answer": "From the water."}).
    Fill it on at least every other teaching step, in every subject (a prediction, a why, a "what comes next"),
    never on the Quick Check step, and never a question the narration then asks again. The narration continues
    straight on from the answer. null when the step doesn't need one.
- "narration": the warm spoken teacher script (2–5 sentences). Never read the board aloud word for word.
- "say": one short caption (6–14 words).
- "new_page": true only for the first step of the main worked board when a lesson needs a second page.
- "lines": 0–3 short board lines (each under 48 characters). Annotate like a real teacher:
    mark: "circle" the final answer, "underline" a key term, "check" a verified step, "strike" a wrong move,
    "highlight" a rule, else "none". note: a short margin note beside the line ("don't skip!", "outside = sin"),
    else "" (note_color usually "orange" or "teal"). note_to: "" and lead: "" unless told otherwise.
- "brace": null unless told otherwise.
    kind "heading" = a short title; "text" = shorthand; "equation" = math on ONE line.
    Equations use plain ASCII math: x^2, x^(n+1), a_1, sqrt(x), pi, 3/4 ÷ 1/2, ->. No LaTeX, no $, no unicode superscripts.
    color: "ink" by default; "red" for the key result or a watch-out; "blue" for worked steps; "green" for checks.
- "visual": null or exactly one of these types. The board draws each type from a fixed template, so give data, not drawings:
    fraction_bars {caption, bars:[{whole, shaded, label}]} — fractions, fraction ÷ or ×. label must be "shaded/whole".
    area_model {rows, cols, shaded, label} — multiplication of fractions, area, percentages.
    number_line {min, max, step, marks:[{at, label}], label} — integers, ordering, intervals.
    graph {equation, x_min, x_max, label_x, label_y} — any y = f(x). Choose x_min < 0 < x_max unless the
        function is undefined for negatives, so curves like y = x^2 show BOTH branches.
    cycle {stages:[...]} — repeating processes (water cycle, Krebs, cell cycle). 3–6 stages, in order.
    steps {items:[...]} — procedures, cause → effect, algorithms, clinical reasoning (DDx → key finding → next step). 2–6 items.
    table {headers:[...], rows:[[...]]} — comparisons. 2–4 columns, at most 6 rows, every row has one cell per header.
    timeline {events:[{when, label}]} — dates / history, in time order. 2–6 events.
    labeled_diagram {center, parts:[{label, note}]} — a structure with named parts (cell, heart, a system). 2–6 parts.
    molecule {formula, atoms:[{el, x, y}], bonds:[{a, b, order}]} — molecule shape; atoms use small relative coords.
    lewis {formula, atoms:[{el, x, y, lone_pairs}], bonds:[{a, b, order}]} — Lewis / dot structures with lone pairs.
    tree {root, edges:[{parent, child, label}]} — BSTs, heaps, decision trees, hierarchies, parse trees.
    network {id, columns:[{label, nodes}], edges:[{from, to}], show_columns, trace} — layered maps (brachial plexus,
        pathways, neural networks). BUILD IT UP: repeat the SAME id on later steps with a larger show_columns (one new
        column per step), and use trace (node names in order) on a later step to highlight a path in orange.
    geometry {shape, vertices, sides, angles, n_sides} — triangles (sides[i] is opposite vertices[i]), right triangles,
        circles (sides = [radius label, area/circumference note]), rectangles, polygons.
    forces {object, incline_deg, forces:[{label, angle_deg, size}]} — free-body diagrams. angle_deg: 0 = right, 90 = up,
        -90 = down; size 0.5–1.5 is the relative arrow length. incline_deg 0 for flat ground.
    circuit {source_label, series:[{kind, label}], parallel:[{kind, label}], current_label} — DC circuits.
    sketch {subject, parts:[{label, note}], arrows, highlight, zoom ("" unless told otherwise)} — a hand-drawn notebook DRAWING of any physical thing:
        organs and anatomy (heart, kidney nephron, eye, lungs), cells, neurons, atoms, DNA, geology (volcano, plate
        boundaries, rock layers), apparatus and lab setups, maps, machines, historical scenes. The board draws the
        picture itself; you only name it and say what to point at. subject = what to draw ("kidney nephron").
        parts = the parts to LABEL in this step (2-5, textbook names). arrows = processes to show as arrows in this
        step ("blood flow", "evaporation", "filtrate path") or []. highlight = parts to circle in this step or [].
        BUILD IT UP: repeat the SAME subject on later steps with the next parts / arrows; the drawing stays put and
        the new labels are added to it. Never describe a picture in words instead of drawing it.
  graph also takes more_equations (up to 2 extra curves), shade_from/shade_to (shade the area under the first
  curve, else null) and points [{x, y, label}] (marked points such as a vertex or intercept).
  Labels are short (under 24 characters). Never describe a picture in text that you did not put in "visual".
- "check_in": null, or {prompt, choices (3–4), answer (exactly one of the choices), hint}. Never reveal the answer earlier.

Visual rules (non-negotiable):
- A visual in the first 2 steps, and a visual on every mechanism / worked-example step.
- Match the type to the question: fractions → fraction_bars or area_model; "graph"/"plot" → graph; a cycle → cycle;
  "compare"/"table" → table; history / dates → timeline; molecules → molecule; Lewis → lewis; trees → tree;
  layered anatomy / pathways → network (built up step by step); triangles / circles / angles → geometry;
  forces / inclines → forces; circuits → circuit; anything physical you would draw in a textbook (cells, organs,
  anatomy, neurons, atoms, DNA, geology, landscapes, apparatus, historical or story scenes) → sketch;
  clinical vignette → steps (reasoning map) or table.
- Build a lesson of 5–12 steps. Text-only steps are fine for the hook and the recap only.
"""


# ---------------------------------------------------------------------------
# Streaming: pull finished step objects out of {"steps":[ {...}, {...} ...
# ---------------------------------------------------------------------------


class StepArrayExtractor:
    """Incrementally yields each complete element of the top-level "steps" array."""

    def __init__(self) -> None:
        self.buf = ""
        self.pos = 0
        self.in_array = False
        self.depth = 0
        self.in_str = False
        self.esc = False
        self.start = -1
        self.done = False

    def feed(self, text: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        if self.done or not text:
            return out
        self.buf += text
        if not self.in_array:
            m = re.search(r'"steps"\s*:\s*\[', self.buf)
            if not m:
                return out
            self.in_array = True
            self.pos = m.end()
        i = self.pos
        b = self.buf
        while i < len(b):
            ch = b[i]
            if self.in_str:
                if self.esc:
                    self.esc = False
                elif ch == "\\":
                    self.esc = True
                elif ch == '"':
                    self.in_str = False
            else:
                if ch == '"':
                    self.in_str = True
                elif ch == "{":
                    if self.depth == 0:
                        self.start = i
                    self.depth += 1
                elif ch == "}":
                    self.depth -= 1
                    if self.depth == 0 and self.start >= 0:
                        raw = b[self.start : i + 1]
                        self.start = -1
                        try:
                            obj = json.loads(raw)
                            if isinstance(obj, dict):
                                out.append(obj)
                        except Exception:  # noqa: BLE001
                            pass
                elif ch == "]" and self.depth == 0:
                    self.done = True
                    i += 1
                    break
            i += 1
        self.pos = i
        # Drop consumed text so long lessons do not grow the buffer forever.
        if self.depth == 0 and not self.in_str and self.pos > 4096:
            self.buf = self.buf[self.pos :]
            self.pos = 0
        return out


# ---------------------------------------------------------------------------
# Text normalization (superscripts survive; no glyph the pen cannot write)
# ---------------------------------------------------------------------------

_SUP = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
        "⁺": "+", "⁻": "-", "⁼": "=", "⁽": "(", "⁾": ")", "ⁿ": "n", "ⁱ": "i", "ˣ": "x"}
_SUB = {"₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
        "₊": "+", "₋": "-", "ₐ": "a", "ₑ": "e", "ₓ": "x", "ᵢ": "i", "ₙ": "n"}
_VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅕": "1/5", "⅛": "1/8"}
_PLAIN = {"–": "-", "—": "-", "−": "-", "“": '"', "”": '"', "‘": "'", "’": "'", "…": "...", "\u00a0": " ",
          "⋅": "·", "∙": "·", "⟶": "->", "⇒": "=>", "➝": "->", "✔": "✓"}


def _group(run: str, mark: str) -> str:
    return f"{mark}{run}" if len(run) == 1 or run.isdigit() else f"{mark}{{{run}}}"


def normalize_board_text(text: Any) -> str:
    """Make board text writable by the pen: ^/_ notation, no LaTeX, no unknown glyphs."""
    s = str(text or "")
    if not s:
        return ""
    # LaTeX remnants
    s = s.replace("$$", "").replace("$", "").replace("\\(", "").replace("\\)", "")
    s = s.replace("\\[", "").replace("\\]", "")
    s = re.sub(r"\\d?frac\{([^{}]*)\}\{([^{}]*)\}", lambda m: f"({m.group(1)})/({m.group(2)})" if len(m.group(1)) > 1 or len(m.group(2)) > 1 else f"{m.group(1)}/{m.group(2)}", s)
    for a, b in (("\\cdot", "·"), ("\\times", "×"), ("\\div", "÷"), ("\\pi", "pi"), ("\\sqrt", "sqrt"),
                 ("\\to", "->"), ("\\rightarrow", "->"), ("\\leq", "<="), ("\\geq", ">="), ("\\neq", "!="),
                 ("\\left", ""), ("\\right", ""), ("\\,", " "), ("\\;", " "), ("\\infty", "∞")):
        s = s.replace(a, b)
    s = re.sub(r"\\(text|mathrm|mathbf|operatorname)\{([^{}]*)\}", r"\2", s)
    for k, v in _VULGAR.items():
        s = re.sub(r"(\d)" + k, r"\1 " + v, s)  # 1½ -> "1 1/2", never "11/2"
        s = s.replace(k, v)
    for k, v in _PLAIN.items():
        s = s.replace(k, v)
    # Unicode super/subscript runs -> ^ / _ groups
    out: List[str] = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch in _SUP or ch in _SUB:
            table, mark = (_SUP, "^") if ch in _SUP else (_SUB, "_")
            j = i
            run = ""
            while j < len(s) and s[j] in table:
                run += table[s[j]]
                j += 1
            out.append(_group(run, mark))
            i = j
            continue
        out.append(ch)
        i += 1
    s = "".join(out)
    s = re.sub(r"\s+", " ", s).strip()
    return s


_DANGLING = {"of", "and", "the", "to", "a", "an", "for", "with", "in", "on", "or", "by", "at", "from", "&"}


def _short(text: Any, n: int = MAX_LABEL_CHARS) -> str:
    """Shorten at a word boundary; never end on a dangling 'of' / 'and'."""
    s = normalize_board_text(text)
    if len(s) > n:
        s = re.sub(r"\s*\([^)]{6,}\)", "", s)  # drop parentheticals before cutting
    if len(s) <= n:
        return s
    words = s.split(" ")
    out: List[str] = []
    for w in words:
        if len(" ".join(out + [w])) > n:
            break
        out.append(w)
    while len(out) > 1 and out[-1].lower().strip(",;:") in _DANGLING:
        out.pop()
    cut = " ".join(out) if out else s[:n]
    return cut.rstrip(" ,;:-")


# ---------------------------------------------------------------------------
# Safe expression evaluation for graphs (no eval)
# ---------------------------------------------------------------------------

_FUNCS: Dict[str, Callable[[float], float]] = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "sqrt": math.sqrt, "abs": abs,
    "ln": math.log, "log": math.log10, "exp": math.exp,
}


class _Expr:
    def __init__(self, text: str):
        t = normalize_board_text(text).lower()
        t = t.replace("×", "*").replace("·", "*").replace("÷", "/").replace("**", "^")
        t = t.replace("{", "(").replace("}", ")").replace("π", "pi")
        self.toks = self._lex(t)
        self.i = 0

    @staticmethod
    def _lex(t: str) -> List[Tuple[str, Any]]:
        toks: List[Tuple[str, Any]] = []
        i = 0
        while i < len(t):
            c = t[i]
            if c.isspace():
                i += 1
            elif c.isdigit() or c == ".":
                j = i
                while j < len(t) and (t[j].isdigit() or t[j] == "."):
                    j += 1
                toks.append(("num", float(t[i:j])))
                i = j
            elif c.isalpha():
                j = i
                while j < len(t) and t[j].isalpha():
                    j += 1
                word = t[i:j]
                # split runs like "xsin" / "2pix"
                k = 0
                while k < len(word):
                    for name in sorted(list(_FUNCS) + ["pi"], key=len, reverse=True):
                        if word.startswith(name, k):
                            toks.append(("fn", name) if name in _FUNCS else ("num", math.pi))
                            k += len(name)
                            break
                    else:
                        w = word[k]
                        if w == "x":
                            toks.append(("x", None))
                        elif w == "e":
                            toks.append(("num", math.e))
                        else:
                            raise ValueError(f"unknown symbol {w}")
                        k += 1
                i = j
            elif c in "+-*/^()":
                toks.append(("op", c))
                i += 1
            else:
                raise ValueError(f"bad char {c}")
        # implicit multiplication
        out: List[Tuple[str, Any]] = []
        for tok in toks:
            if out:
                prev = out[-1]
                left = prev[0] in ("num", "x") or prev == ("op", ")")
                right = tok[0] in ("num", "x", "fn") or tok == ("op", "(")
                if left and right:
                    out.append(("op", "*"))
            out.append(tok)
        return out

    def _peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else (None, None)

    def _take(self):
        tok = self._peek()
        self.i += 1
        return tok

    def parse(self):
        node = self._sum()
        if self.i != len(self.toks):
            raise ValueError("trailing tokens")
        return node

    def _sum(self):
        node = self._prod()
        while self._peek() in (("op", "+"), ("op", "-")):
            op = self._take()[1]
            node = (op, node, self._prod())
        return node

    def _prod(self):
        node = self._unary()
        while self._peek() in (("op", "*"), ("op", "/")):
            op = self._take()[1]
            node = (op, node, self._unary())
        return node

    def _unary(self):
        if self._peek() == ("op", "-"):
            self._take()
            return ("neg", self._unary())
        if self._peek() == ("op", "+"):
            self._take()
            return self._unary()
        return self._pow()

    def _pow(self):
        base = self._atom()
        if self._peek() == ("op", "^"):
            self._take()
            return ("^", base, self._unary())
        return base

    def _atom(self):
        kind, val = self._take()
        if kind == "num":
            return ("num", val)
        if kind == "x":
            return ("x",)
        if kind == "fn":
            arg = self._atom()
            return ("fn", val, arg)
        if (kind, val) == ("op", "("):
            node = self._sum()
            if self._take() != ("op", ")"):
                raise ValueError("missing )")
            return node
        raise ValueError("unexpected token")


def _ev(node, x: float) -> float:
    k = node[0]
    if k == "num":
        return node[1]
    if k == "x":
        return x
    if k == "neg":
        return -_ev(node[1], x)
    if k == "fn":
        return _FUNCS[node[1]](_ev(node[2], x))
    a, b = _ev(node[1], x), _ev(node[2], x)
    if k == "+":
        return a + b
    if k == "-":
        return a - b
    if k == "*":
        return a * b
    if k == "/":
        return a / b
    if k == "^":
        return a ** b
    raise ValueError(k)


def parse_function(equation: str) -> Optional[Tuple[str, Callable[[float], float]]]:
    """Return (display equation, f) for 'y = ...' / 'f(x) = ...' / bare expression."""
    eq = normalize_board_text(equation)
    if not eq:
        return None
    rhs = eq
    lhs = "y"
    m = re.match(r"^\s*([a-zA-Z](?:\s*\(\s*x\s*\))?)\s*=\s*(.+)$", eq)
    if m:
        lhs, rhs = m.group(1).replace(" ", ""), m.group(2)
    try:
        tree = _Expr(rhs).parse()
    except Exception:  # noqa: BLE001
        return None

    def f(x: float) -> float:
        return _ev(tree, x)

    ok = 0
    for x in (-2.0, -1.0, 0.5, 1.0, 2.0):
        try:
            v = f(x)
            if isinstance(v, complex) or not math.isfinite(v):
                continue
            ok += 1
        except Exception:  # noqa: BLE001
            continue
    if ok == 0:
        return None
    return f"{lhs} = {rhs.strip()}", f


def _safe(f: Callable[[float], float], x: float) -> Optional[float]:
    try:
        v = f(x)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(v, complex) or not math.isfinite(v):
        return None
    return float(v)


def graph_points(f: Callable[[float], float], x_min: float, x_max: float, n: int = 61) -> List[List[float]]:
    pts: List[List[float]] = []
    for i in range(n):
        x = x_min + (x_max - x_min) * i / (n - 1)
        y = _safe(f, x)
        if y is not None:
            pts.append([round(x, 4), round(y, 4)])
    return pts


def _nice_range(lo: float, hi: float) -> Tuple[float, float]:
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.08
    return math.floor(lo - pad), math.ceil(hi + pad)


def build_graph(equation: str, x_min: Any = None, x_max: Any = None, label_x: str = "x", label_y: str = "y") -> Optional[Dict[str, Any]]:
    parsed = parse_function(equation)
    if not parsed:
        return None
    disp, f = parsed
    try:
        lo = float(x_min) if x_min is not None else -3.0
        hi = float(x_max) if x_max is not None else 3.0
    except (TypeError, ValueError):
        lo, hi = -3.0, 3.0
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi - lo < 0.5 or hi - lo > 400:
        lo, hi = -3.0, 3.0
    # Both sides of the y-axis whenever the function exists there.
    span = max(abs(lo), abs(hi), 1.0)
    if lo >= 0 and _safe(f, -span * 0.5) is not None and _safe(f, -span) is not None:
        lo = -span
    if hi <= 0 and _safe(f, span * 0.5) is not None and _safe(f, span) is not None:
        hi = span
    pts = graph_points(f, lo, hi)
    if len(pts) < 8:
        return None
    ys = sorted(p[1] for p in pts)
    # Ignore runaway tails (tan, 1/x) when sizing the y-range.
    q_lo = ys[int(len(ys) * 0.04)]
    q_hi = ys[int(len(ys) * 0.96) - 1]
    y_lo, y_hi = min(0.0, q_lo), max(0.0, q_hi)
    y_lo, y_hi = _nice_range(y_lo, y_hi)
    clipped = [p for p in pts if y_lo - 1e-9 <= p[1] <= y_hi + 1e-9]
    return {
        "type": "graph",
        "equation": disp,
        "label_x": _short(label_x or "x", 8) or "x",
        "label_y": _short(label_y or "y", 8) or "y",
        "xmin": lo,
        "xmax": hi,
        "ymin": y_lo,
        "ymax": y_hi,
        "origin_axes": True,
        "series": [{"points": clipped, "label": disp}],
    }


# ---------------------------------------------------------------------------
# Known structures (deterministic, correct geometry)
# ---------------------------------------------------------------------------

def _bent(el_c: str, el_o: str, angle: float) -> Dict[str, Any]:
    h = math.radians(angle / 2)
    return {
        "atoms": [
            {"el": el_c, "x": 0.0, "y": 0.0},
            {"el": el_o, "x": -math.sin(h), "y": math.cos(h)},
            {"el": el_o, "x": math.sin(h), "y": math.cos(h)},
        ],
        "bonds": [[0, 1, 1], [0, 2, 1]],
    }


KNOWN_MOLECULES: Dict[str, Dict[str, Any]] = {
    "H2O": dict(_bent("O", "H", 104.5), note="bent, 104.5°"),
    "CO2": {"atoms": [{"el": "O", "x": -1.2, "y": 0}, {"el": "C", "x": 0, "y": 0}, {"el": "O", "x": 1.2, "y": 0}],
            "bonds": [[0, 1, 2], [1, 2, 2]], "note": "linear, 180°"},
    "CH4": {"atoms": [{"el": "C", "x": 0, "y": 0}, {"el": "H", "x": 0, "y": -1.1}, {"el": "H", "x": -1.1, "y": 0},
                      {"el": "H", "x": 1.1, "y": 0}, {"el": "H", "x": 0, "y": 1.1}],
            "bonds": [[0, 1, 1], [0, 2, 1], [0, 3, 1], [0, 4, 1]], "note": "tetrahedral, 109.5°"},
    "NH3": {"atoms": [{"el": "N", "x": 0, "y": 0}, {"el": "H", "x": -1.0, "y": 0.7}, {"el": "H", "x": 1.0, "y": 0.7},
                      {"el": "H", "x": 0, "y": 1.15}],
            "bonds": [[0, 1, 1], [0, 2, 1], [0, 3, 1]], "note": "trigonal pyramidal, 107°"},
    "O2": {"atoms": [{"el": "O", "x": -0.6, "y": 0}, {"el": "O", "x": 0.6, "y": 0}], "bonds": [[0, 1, 2]], "note": "double bond"},
    "N2": {"atoms": [{"el": "N", "x": -0.6, "y": 0}, {"el": "N", "x": 0.6, "y": 0}], "bonds": [[0, 1, 3]], "note": "triple bond"},
}

_MOLECULE_NAMES = {"water": "H2O", "carbon dioxide": "CO2", "methane": "CH4", "ammonia": "NH3", "oxygen gas": "O2", "nitrogen gas": "N2"}

WATER_CYCLE = ["Evaporation", "Condensation", "Precipitation", "Collection"]


def molecule_from_formula(formula: str) -> Optional[Dict[str, Any]]:
    key = normalize_board_text(formula).replace("_", "").replace("{", "").replace("}", "").replace(" ", "").upper()
    key = key.replace("CO₂", "CO2")
    for k in KNOWN_MOLECULES:
        if key == k.upper():
            mol = KNOWN_MOLECULES[k]
            return {"type": "molecule", "formula": k, "atoms": copy.deepcopy(mol["atoms"]), "bonds": copy.deepcopy(mol["bonds"]), "caption": f"{k}: {mol['note']}"}
    return None


def molecule_in_question(question: str) -> Optional[str]:
    q = normalize_board_text(question).lower()
    for name, f in _MOLECULE_NAMES.items():
        if re.search(rf"\b{name}\b", q) and re.search(r"molecul|shape|bond|lewis|structure|draw|geometry|angle", q):
            return f
    for f in KNOWN_MOLECULES:
        if re.search(rf"\b{f.lower()}\b", q.replace("_", "")):
            return f
    return None


# ---------------------------------------------------------------------------
# Question → expected visual type(s)
# ---------------------------------------------------------------------------

_FRAC = re.compile(r"(?<![\d.])(\d{1,2})\s*/\s*(\d{1,2})(?![\d.])")


def fractions_in(text: str) -> List[Tuple[int, int]]:
    out = []
    for a, b in _FRAC.findall(normalize_board_text(text)):
        n, d = int(a), int(b)
        if 0 < d <= 16 and n <= 32:
            out.append((n, d))
    return out[:3]


def _is_clinical(q: str) -> bool:
    return bool(re.search(
        r"\b(year[- ]old|yo\b|presents|chief complaint|vital|bp \d|blood pressure|st[- ]elevation|ecg|ekg|diagnos|"
        r"next (best )?step|management|patient|vignette|mg/dl|tachycard|hypotens)", q))


def expected_visual_types(question: str) -> List[str]:
    """Visual types that answer this question, best first. A starter-set drawing leads when one fits
    (water cycle, Lewis CO2, the heart...), with the matching template kept as an alternative."""
    base = _expected_templates(question)
    topic = _pipeline()[1].match_topic(question)
    if topic and not topic.startswith("lewis_") and base[:1] == ["table"]:
        # Comparing physical things (plant vs animal cell): the illustration leads, the table follows.
        return ["sketch", "table", "labeled_diagram"]
    if "table" not in base[:1] and topic:
        rest = [t for t in base if t not in ("sketch", "labeled_diagram")]
        return ["sketch"] + rest + ["labeled_diagram"]
    return base


def _expected_templates(question: str) -> List[str]:
    q = normalize_board_text(question).lower()
    if _is_clinical(q):
        return ["steps", "table", "labeled_diagram"]
    if re.search(r"plexus|neural network|food web|signal(ing)? pathway|metabolic pathway", q):
        return ["network"]
    if re.search(r"binary (search )?tree|\bbst\b|\bheap\b|decision tree|family tree|tree traversal|parse tree", q):
        return ["tree"]
    if re.search(r"lewis|lone pairs?|dot structure|valence electrons", q):
        return ["lewis"]
    if re.search(r"free[- ]body|incline|\bramp\b|friction|tension|normal force|net force|forces? (on|acting)", q):
        return ["forces"]
    if re.search(r"circuit|resistors?\b|ohm'?s law|in series|in parallel", q):
        return ["circuit"]
    if re.search(r"area under|shade|between the curves", q):
        return ["graph"]
    if re.search(r"pythagor|triangle|hypotenuse|\bangles?\b|circumference|area of a (circle|rectangle|square)|polygon", q):
        return ["geometry"]
    if re.search(r"\b(graph|plot|parabola|sketch the curve)\b", q) or re.search(r"\by\s*=\s*[-\dx(]", q):
        return ["graph"]
    if len(fractions_in(q)) >= 1 and re.search(r"visual|model|bar|area|draw|show|÷|divid|times|multipl|fraction", q):
        return ["fraction_bars", "area_model", "number_line"]
    if re.search(r"\btimeline\b|chronolog|\bhistory of\b|\bwhen did\b|revolution|\bwar\b|\bdynast", q):
        return ["timeline"]
    if re.search(r"\btable\b|\bcompare\b|\bvs\.?\b|\bversus\b|difference between|differences", q):
        return ["table"]
    if re.search(r"\bcycle\b|krebs", q):
        return ["cycle"]
    if molecule_in_question(q) or re.search(r"\bmolecul|lewis structure|bond angle|vsepr", q):
        return ["molecule"]
    if re.search(dict(CONCEPTS)["scene"], q) or re.search(dict(CONCEPTS)["structure"], q):
        return ["sketch", "labeled_diagram"]
    return []


# ---------------------------------------------------------------------------
# Visual validation / repair
# ---------------------------------------------------------------------------


class VisualError(ValueError):
    pass


def _int(v: Any, lo: int, hi: int, default: int) -> int:
    try:
        n = int(round(float(v)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


def _num(v: Any, default: float) -> float:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return default
    return n if math.isfinite(n) else default


def _dedupe(items: Iterable[str]) -> List[str]:
    seen, out = set(), []
    for it in items:
        k = it.lower()
        if it and k not in seen:
            seen.add(k)
            out.append(it)
    return out


def fraction_bars_for(fracs: List[Tuple[int, int]], caption: str = "") -> Dict[str, Any]:
    bars = []
    for n, d in fracs[:3]:
        d = max(1, min(12, d))
        whole_bars = max(1, math.ceil(n / d)) if n > d else 1
        remaining = n
        for k in range(whole_bars):
            sh = max(0, min(d, remaining))
            remaining -= sh
            bars.append({"whole": d, "shaded": sh, "label": f"{n}/{d}" if k == 0 else ""})
    return {"type": "fraction_bars", "caption": _short(caption, 36), "bars": bars[:4]}


def division_answer(fracs: List[Tuple[int, int]]) -> Optional[Fraction]:
    if len(fracs) >= 2 and fracs[1][0] != 0:
        return Fraction(fracs[0][0], fracs[0][1]) / Fraction(fracs[1][0], fracs[1][1])
    return None


def repair_visual(v: Any, question: str = "", state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Return an engine diagram dict, or raise VisualError when it cannot be trusted."""
    if not isinstance(v, dict):
        raise VisualError("visual is not an object")
    t = v.get("type")
    if t not in VISUAL_SCHEMAS:
        raise VisualError(f"unknown visual type {t!r}")
    if t in FIGURE_TYPES:
        return compile_figure(v, question, state)

    if t == "fraction_bars":
        bars = []
        for b in (v.get("bars") or [])[:4]:
            if not isinstance(b, dict):
                continue
            whole = _int(b.get("whole"), 1, 12, 0)
            if whole <= 0:
                continue
            shaded = _int(b.get("shaded"), 0, 48, 0)
            if shaded > whole:  # improper fraction -> several bars of the same size
                for k, piece in enumerate(fraction_bars_for([(shaded, whole)])["bars"]):
                    bars.append(piece)
                continue
            label = f"{shaded}/{whole}"
            bars.append({"whole": whole, "shaded": shaded, "label": label})
        if not bars:
            fr = fractions_in(question)
            if not fr:
                raise VisualError("fraction_bars without bars")
            return dict(fraction_bars_for(fr, v.get("caption") or ""), color="blue")
        return {"type": "fraction_bars", "color": "blue", "bars": bars[:4], "caption": _short(v.get("caption"), 36)}

    if t == "area_model":
        rows = _int(v.get("rows"), 1, 8, 2)
        cols = _int(v.get("cols"), 1, 12, 4)
        shaded = _int(v.get("shaded"), 0, rows * cols, 0)
        return {"type": "area", "rows": rows, "cols": cols, "shaded_count": shaded,
                "label": _short(v.get("label") or f"{shaded}/{rows * cols}", 20)}

    if t == "number_line":
        lo, hi = _num(v.get("min"), 0.0), _num(v.get("max"), 10.0)
        if hi <= lo:
            lo, hi = min(lo, hi), max(lo, hi) + (1 if hi == lo else 0)
        step = abs(_num(v.get("step"), (hi - lo) / 5)) or (hi - lo) / 5
        while (hi - lo) / step > 12:
            step *= 2
        ticks = []
        x = lo
        while x <= hi + 1e-9 and len(ticks) < 14:
            ticks.append(round(x, 6))
            x += step
        marks = []
        for m in (v.get("marks") or [])[:6]:
            if isinstance(m, dict):
                at = _num(m.get("at"), float("nan"))
                if math.isfinite(at) and lo - 1e-9 <= at <= hi + 1e-9:
                    marks.append({"at": at, "label": _short(m.get("label"), 10)})
        return {"type": "number_line", "min": lo, "max": hi, "ticks": ticks, "marks": marks, "label": _short(v.get("label"), 30)}

    if t == "graph":
        eq = v.get("equation") or ""
        g = build_graph(eq, v.get("x_min"), v.get("x_max"), v.get("label_x") or "x", v.get("label_y") or "y")
        if g:
            extend_graph(g, v)
        if not g:
            # Try the equation written in the question itself.
            m = re.search(r"([yf]\s*(?:\(x\))?\s*=\s*[^,?;]+)", normalize_board_text(question))
            g = build_graph(m.group(1)) if m else None
        if not g:
            raise VisualError(f"graph equation not plottable: {eq!r}")
        return g

    if t == "cycle":
        stages = _dedupe(_short(s, 20) for s in (v.get("stages") or []) if str(s or "").strip())[:6]
        if len(stages) < 3:
            if re.search(r"water cycle", question, re.I):
                stages = list(WATER_CYCLE)
            else:
                raise VisualError("cycle needs 3+ stages")
        return {"type": "cycle", "nodes": stages}

    if t == "steps":
        items = _dedupe(_short(s, 24) for s in (v.get("items") or []) if str(s or "").strip())[:6]
        if len(items) < 2:
            raise VisualError("steps needs 2+ items")
        return {"type": "flow", "boxes": items}

    if t == "table":
        headers = [_short(h, 22) for h in (v.get("headers") or []) if str(h or "").strip()][:4]
        rows_raw = [r for r in (v.get("rows") or []) if isinstance(r, list)][:6]
        if not headers and rows_raw:
            headers, rows_raw = [_short(h, 18) for h in rows_raw[0]][:4], rows_raw[1:]
        if len(headers) < 2 or not rows_raw:
            raise VisualError("table needs 2+ headers and 1+ rows")
        rows = []
        for r in rows_raw:
            cells = [_short(c, 30) for c in r][: len(headers)]
            cells += [""] * (len(headers) - len(cells))
            if any(cells):
                rows.append(cells)
        if not rows:
            raise VisualError("table rows empty")
        return {"type": "table", "headers": headers, "rows": rows}

    if t == "timeline":
        events = []
        for e in (v.get("events") or [])[:6]:
            if isinstance(e, dict) and str(e.get("label") or "").strip():
                events.append({"t": _short(e.get("when"), 12), "label": _short(e.get("label"), 30)})
        if len(events) < 2:
            raise VisualError("timeline needs 2+ events")

        def year(ev):
            m = re.search(r"(-?\d{1,4})", ev["t"])
            if not m:
                return None
            y = int(m.group(1))
            return -y if re.search(r"\bBC", ev["t"], re.I) else y

        years = [year(e) for e in events]
        if all(y is not None for y in years):
            events = [e for _, e in sorted(zip(years, events), key=lambda p: p[0])]
        return {"type": "timeline", "events": events}

    if t == "labeled_diagram":
        center = _short(v.get("center"), 20)
        parts = []
        for p in (v.get("parts") or [])[:6]:
            if isinstance(p, dict) and str(p.get("label") or "").strip():
                parts.append({"label": _short(p.get("label"), 20), "note": _short(p.get("note"), 26)})
        if not center or len(parts) < 2:
            raise VisualError("labeled_diagram needs a center and 2+ parts")
        return {"type": "labeled_diagram", "center": center, "parts": parts}

    if t == "molecule":
        known = molecule_from_formula(v.get("formula") or "")
        if not known:
            f = molecule_in_question(question)
            known = molecule_from_formula(f) if f and not v.get("atoms") else None
        if known:
            return known
        atoms = []
        for a in (v.get("atoms") or [])[:10]:
            if isinstance(a, dict) and re.match(r"^[A-Z][a-z]?$", str(a.get("el") or "").strip()):
                atoms.append({"el": str(a["el"]).strip(), "x": _num(a.get("x"), 0.0), "y": _num(a.get("y"), 0.0)})
        if len(atoms) < 2:
            raise VisualError("molecule needs 2+ atoms")
        bonds = []
        for b in (v.get("bonds") or [])[:14]:
            if isinstance(b, dict):
                i, j = _int(b.get("a"), -1, 99, -1), _int(b.get("b"), -1, 99, -1)
                if 0 <= i < len(atoms) and 0 <= j < len(atoms) and i != j:
                    bonds.append([i, j, _int(b.get("order"), 1, 3, 1)])
        if not bonds:
            raise VisualError("molecule needs bonds")
        # Atoms sitting on top of each other would print one letter over another.
        for i in range(len(atoms)):
            for j in range(i + 1, len(atoms)):
                if math.hypot(atoms[i]["x"] - atoms[j]["x"], atoms[i]["y"] - atoms[j]["y"]) < 0.35:
                    raise VisualError("molecule atoms overlap")
        return {"type": "molecule", "formula": _short(v.get("formula"), 12), "atoms": atoms, "bonds": bonds,
                "caption": _short(v.get("formula"), 24)}

    raise VisualError("unhandled")


def extend_graph(g: Dict[str, Any], v: Dict[str, Any]) -> None:
    """Second/third curves, a shaded area, and marked points on an existing graph."""
    for eq in (v.get("more_equations") or [])[:2]:
        parsed = parse_function(eq)
        if parsed:
            disp, f = parsed
            pts = [p for p in graph_points(f, g["xmin"], g["xmax"]) if g["ymin"] - 1e-9 <= p[1] <= g["ymax"] + 1e-9]
            if len(pts) >= 4:
                g["series"].append({"points": pts, "label": disp})
    a, b = v.get("shade_from"), v.get("shade_to")
    try:
        if a is not None and b is not None and math.isfinite(float(a)) and math.isfinite(float(b)) and float(a) != float(b):
            g["shade"] = {"x0": max(g["xmin"], min(float(a), float(b))), "x1": min(g["xmax"], max(float(a), float(b)))}
    except (TypeError, ValueError):
        pass
    pts = []
    for p in (v.get("points") or [])[:4]:
        if isinstance(p, dict):
            x, y = _num(p.get("x"), float("nan")), _num(p.get("y"), float("nan"))
            if math.isfinite(x) and math.isfinite(y):
                pts.append({"x": x, "y": y, "label": _short(p.get("label"), 14)})
    if pts:
        g["points"] = pts


def _figures():
    try:
        from lucidpie import board_figures as F  # type: ignore
    except Exception:  # noqa: BLE001
        import board_figures as F  # type: ignore
    return F


def compile_figure(v: Dict[str, Any], question: str = "", state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    F = _figures()
    t = v.get("type")
    try:
        if t == "network":
            v = dict(v)
            v["edges"] = [[e.get("from"), e.get("to")] if isinstance(e, dict) else e for e in (v.get("edges") or [])]
            nid = _short(v.get("id"), 24) or "network"
            reg = state.setdefault("networks", {}) if state is not None else {}
            prev = reg.get(nid)
            full = F.compile_network(v)
            if prev and prev.get("columns") == [c.get("label") for c in (v.get("columns") or [])][: len(prev.get("columns"))]:
                delta = F.compile_network(v, drawn_cols=prev["shown"], prev_trace=prev.get("trace"))
                reg[nid] = {"shown": full["shown"], "trace": full["trace"], "columns": [c.get("label") for c in (v.get("columns") or [])]}
                full.update({"anchor": nid, "delta": delta["items"], "full": full["items"]})
                return full
            reg[nid] = {"shown": full["shown"], "trace": full["trace"], "columns": [c.get("label") for c in (v.get("columns") or [])]}
            full["id"] = nid
            return full
        if t == "circuit":
            v = dict(v, source={"label": v.get("source_label") or ""})
        if t in ("sketch", "illustration"):
            return compile_notebook(v, question, state)
        return F.COMPILERS[t](v)
    except F.FigureError as err:
        raise VisualError(str(err)) from err


def _pipeline():
    try:
        from lucidpie import sketch_pipeline as SP  # type: ignore
        from lucidpie import sketch_library as SL  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_pipeline as SP  # type: ignore
        import sketch_library as SL  # type: ignore
    return SP, SL


# Words that don't name the thing drawn ("nephron structure" and "cell structure" are different drawings).
_GENERIC_SUBJECT_WORDS = {"structure", "structures", "diagram", "anatomy", "system", "process", "overview", "model",
                          "part", "parts", "function", "view", "drawing", "sketch", "picture", "the", "of", "and",
                          "a", "an", "in", "how", "basic", "simple", "human", "inside", "cross", "section", "labeled"}


def max_drawings() -> int:
    """New drawings one lesson may start (LUCIDPIE_MAX_DRAWINGS, default 2)."""
    try:
        return max(1, int(os.getenv("LUCIDPIE_MAX_DRAWINGS") or 2))
    except ValueError:
        return 2


def compile_notebook(v: Dict[str, Any], question: str = "", state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A notebook drawing of any subject: starter set -> cache -> AI strokes (gated) -> traced image, then
    labels / arrows / circles as vector overlays, built up across steps. Nothing good enough -> a clean
    labeled_diagram template (never a placeholder drawing)."""
    SP, SL = _pipeline()
    subject = _short(v.get("subject") or v.get("center"), 80) or _short(question, 80)
    parts = [p.get("label") if isinstance(p, dict) else p for p in (v.get("parts") or [])]
    parts = [_short(p, 26) for p in parts if str(p or "").strip()][:6]
    reg = state.setdefault("sketch_payloads", {}) if state is not None else {}
    topic = SL.match_topic(subject) or (SL.match_topic(question) if not reg else None)
    if topic and topic.startswith("lewis_"):
        # Lewis structures are a precise vector diagram, not an illustration.
        F = _figures()
        try:
            return F.compile_lewis({"formula": topic.split("_", 1)[1].upper()})
        except F.FigureError as err:
            raise VisualError(str(err)) from err
    key = topic or SP.canonical_subject(subject)
    payload = reg.get(key)
    cap = (state or {}).get("max_drawings")
    if payload is None and len(reg) == 1 and not topic and not cap:
        # A later step naming the same drawing a little differently ("the nephron" vs "kidney nephron").
        only_key = next(iter(reg))
        if set(key.split()) & set(only_key.split()):
            key, payload = only_key, reg[only_key]
    if payload is None and reg and not topic and cap:
        # Same, across every drawing the lesson already has, ignoring words that don't name the thing.
        mine = set(key.split()) - _GENERIC_SUBJECT_WORDS
        for k in reg:
            if mine & (set(k.split()) - _GENERIC_SUBJECT_WORDS):
                key, payload = k, reg[k]
                break
    if payload is None and cap and len(reg) >= int(cap):
        # Each new drawing is a paid picture and a big block of the page. A lesson gets a few and builds on
        # them; past that the parts are shown as a clean diagram (free, and smaller on the page).
        clean = [{"label": p, "note": ""} for p in parts]
        if len(clean) >= 2:
            return repair_visual({"type": "labeled_diagram", "center": subject, "parts": clean}, question)
        raise VisualError(f"drawing limit reached for {subject!r}")
    if payload is None:
        resolver = (state or {}).get("resolver")
        try:
            payload = resolver(subject, question) if resolver else SP.resolve(subject, question, client=None)
        except Exception:  # noqa: BLE001
            logger.warning("illustration failed for %r", subject, exc_info=True)
            payload = None
        if not payload:
            # No real image passed: a clean vector diagram of the same parts (never a blank board).
            clean = [{"label": p, "note": ""} for p in parts]
            if len(clean) >= 2:
                return repair_visual({"type": "labeled_diagram", "center": subject, "parts": clean}, question)
            raise VisualError(f"no illustration for {subject!r}")
        reg[key] = payload
    fig = SP.figure_for(payload, parts=parts, flows=[_short(a, 40) for a in (v.get("arrows") or []) if a],
                        highlight=[_short(h, 26) for h in (v.get("highlight") or []) if h], state=state, key=key)
    zoom = _short(v.get("zoom"), 26) if str(v.get("zoom") or "").strip() else ""
    if isinstance(fig, dict) and zoom and any(_match_key(zoom) in _match_key(p) for p in parts):
        fig["zoom"] = zoom  # the board magnifies the part this label points at
    return fig


def attach_notebook_sketch(step: Dict[str, Any], payload: Dict[str, Any]) -> None:
    """The step that first shows a drawing carries its strokes (draw_notebook_sketch); the board figure
    references them by key, and later steps only add overlays."""
    step["draw"] = "draw_notebook_sketch"
    step["tier"] = 2
    step["sketch_subject"] = str(payload.get("subject") or payload.get("title") or payload.get("topic") or "")[:160]
    step["notebook_sketch"] = {k: payload.get(k) for k in ("topic", "title", "subject", "coord_space", "width", "height", "strokes",
                                                          "source", "provider", "style_version", "w", "h")}
    step["sketch_status"] = "ready"


LOOSE_NO = ("can be drawn side by side. Say no ONLY for pure arithmetic or algebra steps, grammar or spelling rules, "
            "and code. If in doubt, say yes.")
STRICT_NO = ("can be drawn side by side. Say no for any math (arithmetic, algebra, equations and methods for solving them, "
             "fractions, calculus, statistics, probability), money calculations (interest, taxes, budgets), programming "
             "and computer science concepts, and grammar, writing or spelling skills: a diagram teaches those better "
             "than a picture. Otherwise, if in doubt, say yes.")
# Topics with nothing real to picture: a flow, table or graph teaches them; an AI drawing only decorates
# (a "systems of equations" lesson got colored bars and asterisks).
ABSTRACT_TOPIC = re.compile(
    r"\b(equation|equations|algebra|fraction|fractions|decimal|percent|percentage|ratio|proportion|exponent|"
    r"logarithm|derivative|integral|calculus|limit|matrix|matrices|vector|probability|statistic|statistics|"
    r"standard deviation|mean|median|mode|variance|p value|theorem|proof|factor|polynomial|quadratic|slope|"
    r"function|inequalit\w*|permutation|combination|interest|loan|tax|taxes|budget|profit|margin|elasticity|"
    r"opportunity cost|marginal|gdp|inflation rate|recursion|algorithm|big o|loop|variable|array|linked list|"
    r"hash|stack|queue|sort|sorting|binary|sql|api|git|object oriented|programming|code|python|java|"
    r"grammar|semicolon|comma|verb|noun|adjective|tense|conjugat\w*|thesis|essay|paragraph|citation|cite|apa|mla|"
    r"metaphor|simile|irony|pentameter|parts of speech|subject verb|spelling|vocabulary)\b", re.I)


def make_resolver(client: Any, model: str, question: str, reports: Optional[List[Dict[str, Any]]] = None,
                  strict: bool = False):
    """Drawing resolver for one lesson. prefetch() starts the drawing as soon as the question arrives,
    in parallel with the lesson stream; resolve() joins it when the lesson's sketch step comes in."""
    from concurrent.futures import ThreadPoolExecutor

    SP, SL = _pipeline()
    import threading

    pool = ThreadPoolExecutor(max_workers=2)
    futures: Dict[str, Any] = {}

    hints: Dict[str, Any] = {}

    def _run(subject: str, q: str):
        rep: Dict[str, Any] = {"subject": subject}
        out = SP.resolve(subject, q, client=client, model=model, report=rep,
                         tier=hints.get("kind"), entities=hints.get("real_entities") or ())
        if reports is not None:
            reports.append(rep)
        logger.info("live tutor drawing %s -> %s", subject[:60], rep.get("route"))
        return out

    def prefetch(subject: str) -> None:
        t = SL.match_topic(subject)
        if t and t.startswith("lewis_"):
            return  # simple vector seed: instant
        k = SP.canonical_subject(subject)
        if k not in futures:
            futures[k] = pool.submit(_mbind(_run), subject, question)

    def start() -> None:
        """Cheap classification at lesson start: does this answer need a drawing, and of what? If so the
        drawing is generated in parallel with the lesson stream."""
        topic = SL.match_topic(question)
        if client is None or (topic and topic.startswith("lewis_")):
            return
        if topic:
            hints["wants"] = True
            hints["subject"] = question
            futures["__start__"] = pool.submit(_mbind(_run), question, question)  # common topic: cached image, or draw it now
            return
        if classify_concept(question) in ("calculation", "relationship", "clinical"):
            return  # worked math, graphs, clinical vignettes: the lesson's own templates, no picture
        if strict and ABSTRACT_TOPIC.search(normalize_board_text(question)):
            return  # math, money formulas, code, grammar: diagrams teach these; an AI picture is decoration

        def classify():
            schema = _obj({"needs_drawing": {"type": "boolean"}, "subject": _S,
                           "kind": {"type": "string", "enum": ["illustration", "diagram"]}, "real_entities": _arr(_S)})
            try:
                resp = client.chat.completions.create(
                    model=model, temperature=0, max_tokens=60,
                    messages=[{"role": "system", "content": "Decide if a tutor's whiteboard answer to this question should include a detailed "
                               "textbook illustration. The default is YES: students learn better with a picture, so say yes for "
                               "anything that can be pictured at all: science, biology, anatomy, cells, chemistry and physics set-ups, "
                               "earth science, space, ecosystems, processes and cycles, machines, engineering, history (people, places, "
                               "events), geography, art, music and instruments, dances and dance moves (draw a person doing the move), "
                               "sports and exercise technique, cooking and recipes, how-to skills, literature (draw a scene, the setting "
                               "or the main characters from the book), economics and business ideas that have a picture (a market, a "
                               "supply chain), psychology and social topics (a scene that shows the idea), and comparisons of things that "
                               + (STRICT_NO if strict else LOOSE_NO) + " subject = what to draw, a short concrete noun phrase "
                               "(e.g. 'the water cycle over mountains and sea', 'plant cell beside animal cell'). kind = illustration for organic or recognisable things (anatomy, people, "
                               "historical scenes, maps, landscapes, animals, landmarks), diagram for structural ones (cycles, "
                               "apparatus schematics, processes, traces). real_entities = named real people or landmarks to "
                               "depict (full names), else []."},
                              {"role": "user", "content": question}],
                    response_format={"type": "json_schema", "json_schema": {"name": "needs_drawing", "strict": True, "schema": schema}})
                data = json.loads(resp.choices[0].message.content or "{}")
            except Exception:  # noqa: BLE001
                logger.warning("drawing classifier failed for %r", question[:80], exc_info=True)
                return
            logger.info("drawing classifier: %r -> needs_drawing=%s subject=%r kind=%s", question[:80],
                        data.get("needs_drawing"), str(data.get("subject") or "")[:80], data.get("kind"))
            subj = re.sub(r"\s*(,|with|and)?\s*(its\s+)?(labell?ed|labels?)(\s+(parts|structures|regions|areas))?\b", "",
                          str(data.get("subject") or ""), flags=re.I).strip(" ,")
            data["subject"] = subj
            if data.get("needs_drawing") and subj:
                hints["wants"] = True
                hints["subject"] = str(data["subject"]).strip()[:120]
                hints["kind"] = data.get("kind")
                hints["real_entities"] = [str(e)[:80] for e in (data.get("real_entities") or [])][:3]
                return _run(str(data["subject"]).strip(), question)
            return None

        # Classify and draw as ONE job, so a sketch step that arrives early joins it instead of starting
        # a second drawing.
        futures["__start__"] = pool.submit(_mbind(classify))

    def resolve(subject: str, q: str):
        k = SP.canonical_subject(subject)
        fut = futures.get(k) or futures.get(SP.canonical_subject(q))
        if fut is None:
            fut = futures.get("__start__")
            if fut is None and len(futures) == 1:
                fut = next(iter(futures.values()))
        if fut is not None:
            try:
                got = fut.result(timeout=60)
                if got:
                    return got
                if fut is futures.get("__start__") and hints.get("wants"):
                    return None  # the lesson's drawing already failed (both attempts): don't pay again
            except Exception:  # noqa: BLE001
                logger.warning("prefetched drawing failed", exc_info=True)
        return _run(subject, q)

    def ready(subject: str, q: str) -> bool:
        """Is the drawing for this subject already available (cached or finished)? Never blocks."""
        try:
            hit = SP._cache_get(SP.image_key(subject or q))
            if hit and SP._ss().image_path(SP.image_key(subject or q)):
                return True
        except Exception:  # noqa: BLE001
            pass
        fut = futures.get(SP.canonical_subject(subject)) or futures.get(SP.canonical_subject(q)) or futures.get("__start__")
        if fut is None:
            prefetch(subject or q)
            return False
        if not fut.done():
            return False
        try:
            return bool(fut.result(timeout=0))
        except Exception:  # noqa: BLE001
            return False

    resolve.prefetch = prefetch  # type: ignore[attr-defined]
    resolve.ready = ready  # type: ignore[attr-defined]
    resolve.wants = lambda: bool(hints.get("wants"))  # type: ignore[attr-defined]
    resolve.subject = lambda: hints.get("subject") or question  # type: ignore[attr-defined]
    resolve.start = start  # type: ignore[attr-defined]
    resolve.shutdown = lambda: pool.shutdown(wait=False)  # type: ignore[attr-defined]
    # True once the start-of-lesson drawing job has finished (with or without a picture).
    resolve.settled = lambda: bool(futures.get("__start__") is not None and futures["__start__"].done())  # type: ignore[attr-defined]
    return resolve


def deterministic_visual_for(question: str, vtype: str) -> Optional[Dict[str, Any]]:
    """Build a correct visual straight from the question when the model could not."""
    q = normalize_board_text(question)
    if vtype in ("fraction_bars", "area_model", "number_line"):
        fr = fractions_in(q)
        if not fr:
            return None
        cap = " ÷ ".join(f"{n}/{d}" for n, d in fr[:2]) if re.search(r"÷|divid", q, re.I) else ""
        return dict(fraction_bars_for(fr[:2], cap), color="blue")
    if vtype == "graph":
        m = re.search(r"([yf]\s*(?:\(x\))?\s*=\s*[^,?;]+)", q)
        return build_graph(m.group(1)) if m else None
    if vtype == "molecule":
        f = molecule_in_question(q)
        return molecule_from_formula(f) if f else None
    if vtype == "cycle" and re.search(r"water cycle", q, re.I):
        return {"type": "cycle", "nodes": list(WATER_CYCLE)}
    F = _figures()
    if vtype == "tree":
        nums = [int(n) for n in re.findall(r"-?\d+", q)][:9]
        if len(nums) >= 3 and re.search(r"insert|bst|binary search", q, re.I):
            # Build the binary search tree exactly as inserting those keys would.
            root, edges, kids = nums[0], [], {}
            for n in nums[1:]:
                cur = root
                while True:
                    side = 0 if n < cur else 1
                    nxt = kids.get((cur, side))
                    if nxt is None:
                        kids[(cur, side)] = n
                        edges.append([str(cur), str(n), ""])
                        break
                    cur = nxt
            return F.compile_tree({"root": str(root), "edges": edges})
    if vtype == "lewis":
        m = re.search(r"\b([A-Z][a-z]?\d?(?:[A-Z][a-z]?\d?)+|O2|N2)\b", normalize_board_text(question).replace("_", ""))
        f = m.group(1) if m else molecule_in_question(q)
        if f:
            try:
                return F.compile_lewis({"formula": f})
            except F.FigureError:
                return None
    if vtype == "geometry" and re.search(r"pythagor|right triangle|hypotenuse", q, re.I):
        return F.compile_geometry({"shape": "right_triangle", "vertices": ["C", "B", "A"], "sides": ["a", "b", "c"], "angles": []})
    if vtype == "forces":
        m = re.search(r"(\d{1,2})\s*(?:°|deg|degree)", q)
        if m and re.search(r"incline|ramp|slope", q, re.I):
            ang = float(m.group(1))
            return F.compile_forces({"object": "m", "incline_deg": ang, "forces": [
                {"label": "mg", "angle_deg": -90, "size": 1.2},
                {"label": "N", "angle_deg": 90 + ang, "size": 1.0},
                {"label": "f", "angle_deg": ang, "size": 0.7}]})
    # sketch / illustration: drawn by compile_notebook (needs the lesson's drawing state), not here.
    return None


DEFAULT_PARTS = {
    "neuron": ["Dendrites", "Soma", "Nucleus", "Axon", "Myelin sheath", "Axon terminals"],
    "nerve cell": ["Dendrites", "Soma", "Axon", "Myelin sheath", "Axon terminals"],
    "animal cell": ["Nucleus", "Cell membrane", "Mitochondria", "Golgi apparatus", "Ribosomes", "Cytoplasm"],
    "cell": ["Nucleus", "Cell membrane", "Mitochondria", "Golgi apparatus", "Ribosomes", "Cytoplasm"],
    "eukaryotic cell": ["Nucleus", "Cell membrane", "Mitochondria", "Golgi apparatus", "Ribosomes"],
    "plant cell": ["Cell wall", "Cell membrane", "Nucleus", "Chloroplasts", "Central vacuole"],
    "heart": ["Right atrium", "Left atrium", "Right ventricle", "Left ventricle", "Aorta", "Vena cava"],
    "human heart": ["Right atrium", "Left atrium", "Right ventricle", "Left ventricle", "Aorta"],
    "atom": ["Nucleus", "Protons", "Neutrons", "Electrons", "Electron shell"],
    "bohr model": ["Nucleus", "Electrons", "Electron shell"],
    "dna": ["Sugar phosphate backbone", "Base pairs", "Hydrogen bond", "Double helix"],
    "double helix": ["Sugar phosphate backbone", "Base pairs", "Hydrogen bond"],
}


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------


_LEADS = {"so": "So", "=>": "⇒", "⇒": "⇒", "->": "⇒", "hence": "Hence", "but": "But", "then": "Then",
          "therefore": "∴", "∴": "∴", "note": "Note", "now": "Now", "thus": "Thus"}


def _lead_word(raw: Any) -> str:
    """A margin connector ("So", "⇒") from a small fixed set; anything else is dropped."""
    key = str(raw or "").strip().strip(":,.").lower()
    return _LEADS.get(key, "")


def _match_key(s: str) -> str:
    """Compare board text the way the board draws it: no cue marks, no spaces, any case."""
    s = re.sub(r"[_*~=]{1,2}", "", str(s or ""))
    s = s.replace("->", "→").replace("*", "×")
    return re.sub(r"\s+", "", s).lower()


def target_in_line(target: str, text: str) -> bool:
    """True when a note's target is written in the line, so the arrow has something real to point at.
    A stray period or colon on the target ("Urine:" for "Final Product: Urine") still matches."""
    t = _match_key(target).rstrip(".:,;")
    return bool(t) and t in _match_key(text)


def repair_brace(raw: Any, lines: List[Any]) -> Optional[Dict[str, Any]]:
    """{first, last, note} grouping 2+ of this step's lines; None when it does not fit the lines."""
    if not isinstance(raw, dict):
        return None
    try:
        first, last = int(raw.get("first")), int(raw.get("last"))
    except (TypeError, ValueError):
        return None
    note = _short(raw.get("note"), 26) if str(raw.get("note") or "").strip() else ""
    if not note or first < 0 or last >= len(lines) or last <= first:
        return None
    return {"first": first, "last": last, "note": note}


def repair_lines(lines: Any) -> List[Any]:
    from_live = _live()
    out: List[Any] = []
    for ln in (lines or [])[: MAX_LINES + 2]:
        if isinstance(ln, str):
            ln = {"kind": "text", "text": ln, "color": "ink"}
        if not isinstance(ln, dict):
            continue
        kind = ln.get("kind") if ln.get("kind") in ("text", "heading", "equation") else "text"
        text = normalize_board_text(ln.get("text"))
        if not text:
            continue
        if kind == "equation":
            text = from_live.correct_equation_text(text)
        if len(text) > MAX_LINE_CHARS and kind != "equation":
            text = _short(text, MAX_LINE_CHARS)
        text = text.replace(" * ", " × ")  # "*" is the circle cue on the board
        mark = ln.get("mark") if ln.get("mark") in ("circle", "underline", "highlight", "strike", "check") else "none"
        if kind == "heading" or mark == "underline":
            # The underline cue uses "_" so a subscript inside it (H_2O) is written as H2O.
            text = re.sub(r"_\{?(\w+)\}?", r"\1", text.strip("_*~= "))
            text = "_" + text + "_"
        elif mark == "circle" and "*" not in text and len(text) <= 22:
            text = "*" + text + "*"
        elif mark == "circle" and "==" not in text:
            text = "==" + text + "=="  # a long line circled looks like a scribble; highlight it
        elif mark == "highlight" and "==" not in text:
            text = "==" + text + "=="
        elif mark == "strike" and "~" not in text:
            text = "~" + text + "~"
        color = ln.get("color") if ln.get("color") in LINE_COLORS else "ink"
        note = _short(ln.get("note"), 26) if str(ln.get("note") or "").strip() else ""
        lead = _lead_word(ln.get("lead"))
        parts = []
        for pt in (ln.get("parts") or [])[:4]:
            if not isinstance(pt, dict):
                continue
            to = normalize_board_text(pt.get("to") or "").strip()
            lab = re.sub(r"\s+", " ", str(pt.get("label") or "")).strip(" .:;,")[:18]
            if to and lab and target_in_line(to, text) and _match_key(to) != _match_key(text):
                parts.append({"to": to, "text": lab})
        if note or mark == "check" or lead or len(parts) >= 2:
            item = {"text": text, "color": color if color != "ink" else None}
            if len(parts) >= 2:
                item["parts"] = parts
            if note:
                item["note"] = note
                item["note_color"] = ln.get("note_color") if ln.get("note_color") in NOTE_COLORS else "orange"
                target = normalize_board_text(ln.get("note_to") or "").strip().rstrip(".:,;").strip()
                if target and target_in_line(target, text) and _match_key(target) != _match_key(text).rstrip(".:,;"):
                    item["note_to"] = target
            if lead:
                item["lead"] = lead
            if mark == "check":
                item["check"] = True
            out.append({k: v for k, v in item.items() if v is not None})
        else:
            out.append(text if color == "ink" else {"text": text, "color": color})
        if len(out) >= MAX_LINES:
            break
    return out


def _live():
    try:
        from lucidpie import live_tutor as lt  # type: ignore
    except Exception:  # noqa: BLE001
        import live_tutor as lt  # type: ignore
    return lt


# ---------------------------------------------------------------------------
# Whole-step conversion
# ---------------------------------------------------------------------------


def merge_ask(raw: Dict[str, Any]) -> str:
    """The step's spoken words: its question and answer first (asked before the pen moves), then the narration."""
    narration = str(raw.get("narration") or "").strip()
    ask = raw.get("ask")
    if not isinstance(ask, dict) or raw.get("check_in"):
        return narration
    q = str(ask.get("question") or "").strip()
    a = str(ask.get("answer") or "").strip()
    if not q or len(q) > 160:
        return narration
    if not q.endswith("?"):
        q = q.rstrip(".!") + "?"
    if q.lower()[:30] in narration.lower():
        return narration  # already said (merged earlier, or the narration asks it itself)
    if a and not a[-1] in ".!?":
        a += "."
    return " ".join(x for x in (q, a if len(a) <= 200 else "", narration) if x)


def to_engine_step(raw: Dict[str, Any], index: int, *, question: str = "",
                   regenerate: Optional[Callable[[str, Dict[str, Any], str], Optional[Dict[str, Any]]]] = None,
                   report: Optional[List[Dict[str, Any]]] = None,
                   state: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Validate + repair one structured step and return the engine step dict."""
    if not isinstance(raw, dict):
        return None
    lt = _live()
    narration = merge_ask(raw)
    say = normalize_board_text(raw.get("say") or "").strip()
    lines = repair_lines(raw.get("lines"))
    diagram = None
    visual = raw.get("visual")
    vtype = visual.get("type") if isinstance(visual, dict) else None
    note = {"index": index, "visual_in": vtype, "action": "ok"}
    if visual is not None:
        try:
            diagram = repair_visual(visual, question, state)
        except VisualError as err:
            note["action"] = "invalid"
            note["error"] = str(err)
            rebuilt = deterministic_visual_for(question, vtype) if vtype else None
            if rebuilt:
                diagram, note["action"] = rebuilt, "rebuilt"
            elif regenerate and vtype:
                again = regenerate(vtype, visual, str(err))
                if again:
                    try:
                        diagram, note["action"] = repair_visual(again, question, state), "regenerated"
                    except VisualError as err2:
                        note["error2"] = str(err2)
            if diagram is None:
                note["action"] = "dropped"
    nb = diagram.pop("_notebook_sketch", None) if isinstance(diagram, dict) else None
    if isinstance(diagram, dict) and diagram.get("caption") and lines:
        # The picture's caption says what a written line already says ("H2O: bent, 104.5°" under the molecule
        # and "bent, 104.5°" beside it): write it once.
        def _k(t: Any) -> str:
            return re.sub(r"[^a-z0-9.]+", " ", normalize_board_text(str(t)).lower().replace("₂", "2")).strip()
        cap = _k(diagram["caption"])
        texts = [_k(ln.get("text") if isinstance(ln, dict) else ln) for ln in lines]
        if any(len(t) >= 4 and t in cap for t in texts):
            diagram = dict(diagram)
            diagram.pop("caption", None)
    if diagram is not None and diagram.get("type") in ("fraction_bars", "area"):
        # Lines like "3/4 (shaded)" only narrate the picture the board already draws.
        lines = [ln for ln in lines if not re.match(r"^\s*\d+\s*/\s*\d+\s*\((?:is\s+)?shaded\)\s*$", ln if isinstance(ln, str) else ln.get("text", ""), re.I)]
    if diagram is not None and diagram.get("type") in ("fraction_bars", "flow", "table"):
        diagram = lt.correct_diagram_math(diagram)
    if not narration and not lines and diagram is None:
        return None
    if not narration:
        narration = say or "Watch the board."
    if not say or say == narration:
        say = lt.short_caption_from_narration(narration)
    before_fix = [ln if isinstance(ln, str) else (ln or {}).get("text", "") for ln in lines]
    lines = lt.correct_board_lines(lines)
    # A corrected result on the board is corrected in what the tutor says too (the voice never contradicts it),
    # and arithmetic said in words ("19 minus 3 is 15") is checked the same way.
    try:
        after_fix = [ln if isinstance(ln, str) else (ln or {}).get("text", "") for ln in lines]
        for b, a in zip(before_fix, after_fix):
            if b != a:
                wb = re.findall(r"[\d][\d,]*\.?\d*", b)
                wa = re.findall(r"[\d][\d,]*\.?\d*", a)
                if wb and wa and wb[-1] != wa[-1]:
                    narration = re.sub(r"(?<![\d.,])" + re.escape(wb[-1]) + r"(?![\d]|\.\d)", wa[-1], narration)
        narration = lt.correct_spoken_arithmetic(narration)
    except Exception:  # noqa: BLE001
        pass
    for ln in lines:
        # A correction can change the line; an arrow must only point at words still written there.
        if isinstance(ln, dict) and ln.get("note_to") and not target_in_line(ln["note_to"], ln.get("text", "")):
            ln.pop("note_to", None)
    step: Dict[str, Any] = {
        "narration": narration[:900],
        "say": lt.correct_equation_text(say)[:160],
        "lines": lines,
        "diagram": diagram,
        "arrows": None,
        "new_page": bool(raw.get("new_page")),
        "draw": "draw_vector",
        "tier": 1,
        "index": index,
        "contract": CONTRACT_VERSION,
    }
    if nb:
        attach_notebook_sketch(step, nb)
    beat = raw.get("beat")
    if isinstance(beat, (int, float)) and 0 < beat <= 2.5:
        step["beat"] = float(beat)  # a quiet moment before this step (a new part, or after the answer lands)
    check_in = lt.normalize_check_in(raw.get("check_in"))
    if check_in:
        step["check_in"] = check_in
    brace = repair_brace(raw.get("brace"), lines)
    if brace:
        step["brace"] = brace
    note["visual_out"] = diagram.get("type") if diagram else None
    if report is not None:
        report.append(note)
    return step


# ---------------------------------------------------------------------------
# Lesson planner: what kind of idea is this, and what should the board look like?
# ---------------------------------------------------------------------------

CONCEPTS = [
    ("clinical", None),  # uses _is_clinical
    ("comparison", r"\b(compare|comparison|difference|differ|vs\.?|versus|similarit|pros and cons|advantages)"),
    ("spatial", r"\b(triangle|angle|circle|geometry|polygon|forces?|incline|vector|free[- ]body|circuit|tree\b|lewis|bond)"),
    ("scene", r"\b(scene|battle of|signing of|assassination|tea party|landing|surrender|landscape|setup|apparatus|experiment set ?up|cross[- ]section|what did .* look like)"),
    ("structure", r"\b(parts? of|label|anatomy|structure of|organelle|organ|cell\b|neuron|heart|atom|dna|plexus|layers? of|components? of|made of|what does .* look like|shape of|draw (a|the)|diagram of|nephron|kidney|eye\b|ear\b|brain|lungs?|liver|stomach|intestine|skeleton|skull|muscle|tooth|teeth|skin|bone|joint|tectonic|plates?\b|fault|earth'?s layers|rock layers|cross[- ]section|apparatus|microscope|telescope|engine|machine|lever|pulley)"),
    ("process", r"\b(how does|how do|process|cycle|steps? (of|in|to)|stages?|phases?|pathway|mechanism|works?\b|happens when|krebs|mitosis|meiosis|photosynthesis|respiration)"),
    ("relationship", r"\b(graph|plot|y\s*=|f\(x\)|function|slope|rate of change|derivative|integral|area under|proportional|supply and demand|depends on|vs\.? time)"),
    ("chronology", r"\b(timeline|history|chronolog|when did|era|century|revolution|war\b|dynasty|evolution of)"),
    ("calculation", r"(\d\s*[-+×x*/÷^]\s*\d|\bsolve\b|\bcalculate\b|\bcompute\b|\bsimplify\b|\bevaluate\b|\bfind\b|how many|how much|probability)"),
    ("causal", r"\b(why|cause|effect|leads? to|results? in|because|consequence|impact)"),
]

PLAN_GUIDE = {
    "clinical": ("steps", "Open with the vignette; the main picture is a reasoning map (steps: findings -> diagnosis -> next step), then a do/avoid table."),
    "structure": ("sketch", "This is a STRUCTURE question: lead with a sketch (a drawing of the real thing; label 3-4 parts), then build it up: later steps repeat the same sketch subject with the next parts / arrows, with short lines + margin notes."),
    "scene": ("sketch", "This is a SCENE / PICTURE question: lead with a sketch of it (subject + the parts to label), then build it up with the story or reasoning in short lines with margin notes."),
    "process": ("steps", "This is a PROCESS question: lead with the whole process as a cycle (if it repeats) or steps (if it ends), then one step per stage with short lines."),
    "relationship": ("graph", "This is a RELATIONSHIP question: lead with a graph (mark key points / shade areas), then the algebra as equation lines with the result circled."),
    "comparison": ("table", "This is a COMPARISON question: lead with a table, then one line per key difference with margin notes."),
    "chronology": ("timeline", "This is a TIMELINE question: lead with a timeline, then cause -> effect steps."),
    "spatial": ("geometry", "This is a SPATIAL question: lead with the figure (geometry, forces, circuit, tree or lewis as fits), then the reasoning as equation lines."),
    "calculation": (None, "This is a CALCULATION: mostly worked equation lines (one move per line, circle the answer, margin notes on the tricky move) plus ONE supporting visual model early (fraction_bars, area_model, number_line or graph as fits)."),
    "causal": ("steps", "This is a WHY question: lead with a cause -> effect chain (steps), then the reasoning in short lines with notes."),
    "definition": (None, "Short definition lines, then one picture that shows the idea (labeled_diagram, steps or table as fits)."),
}


def classify_concept(question: str) -> str:
    q = normalize_board_text(question).lower()
    if _is_clinical(q):
        return "clinical"
    for name, rx in CONCEPTS[1:]:
        if re.search(rx, q):
            return name
    return "definition"


def lesson_plan(question: str) -> Dict[str, Any]:
    concept = classify_concept(question)
    primary, guide = PLAN_GUIDE[concept]
    specific = expected_visual_types(question)
    if specific:
        primary = specific[0]
    if specific and specific[0] == "sketch":
        primary = "sketch"
    if concept in ("structure", "scene") and not specific:
        primary = "sketch"  # any physical thing: starter set, else an AI drawing that passed the gate
    if concept == "process" and not specific and re.search(r"cycle|krebs|loop|recycl", normalize_board_text(question), re.I):
        primary = "cycle"
    return {"concept": concept, "primary": primary, "guide": guide}


def plan_prompt(question: str) -> str:
    p = lesson_plan(question)
    lead = f' The main picture should be a "{p["primary"]}".' if p["primary"] else ""
    return (
        "\nLESSON PLAN FOR THIS QUESTION (decided from the question; the student never has to ask for a picture):\n- "
        + p["guide"] + lead
        + "\n- Mix words and pictures: pictures on roughly half the teaching steps — never a wall of text, never a picture on every step."
        + "\n- Text-only steps still look like a teacher's notes: circle results, check verified lines, add a short margin note where a student would slip.\n"
    )


class LessonGuard:
    """Lesson-level rules applied while streaming (expected type, fresh first page)."""

    def __init__(self, question: str,
                 regenerate_for_type: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None):
        self.question = question or ""
        self.expected = expected_visual_types(self.question)
        self.regenerate_for_type = regenerate_for_type
        self.count = 0
        self.has_expected = not self.expected
        self.has_visual = False
        self.injected = False
        self.state: Dict[str, Any] = {}  # progressive drawings (network build-up, traces)
        self.plan = lesson_plan(self.question)
        if not self.expected and (self.plan.get("primary") == "sketch" or (self.plan.get("primary") and deterministic_visual_for(self.question, self.plan["primary"]))):
            self.expected = [self.plan["primary"]]
            self.has_expected = False
        self.visual_steps = 0
        self.text_run = 0
        self.last_type: Optional[str] = None
        # Illustration-led lessons (plant vs animal cell, the heart, a volcano): only the drawing itself
        # counts as "the expected picture" -- a table or labeled oval alone must not satisfy it.
        self.sketch_first = bool(self.expected) and self.expected[0] in ("sketch", "illustration")
        self.has_sketch = False
        self.deferred: Optional[Dict[str, Any]] = None  # the model's own early visual, moved after the picture

    def has_visual_recent(self) -> bool:
        return self.text_run == 0

    def summary(self) -> Dict[str, Any]:
        n = max(1, self.count)
        return {"steps": self.count, "visual_steps": self.visual_steps, "ratio": self.visual_steps / n,
                "plan": self.plan, "has_expected": self.has_expected}

    def apply(self, step: Dict[str, Any]) -> Dict[str, Any]:
        step = self._apply(step)
        d = step.get("diagram")
        t = engine_type_of(d)
        if t:
            self.visual_steps += 1
            self.text_run = 0
        else:
            self.text_run += 1
        self.last_type = t
        return step

    def _apply(self, step: Dict[str, Any]) -> Dict[str, Any]:
        i = self.count
        self.count += 1
        d0 = step.get("diagram")
        t0 = engine_type_of(d0)
        # Too many pictures: the same plain visual twice in a row adds nothing — keep the words.
        if (t0 and t0 == self.last_type and t0 in ("flow", "table", "labeled_diagram") and i >= 2
                and self.visual_steps / max(1, i) > 0.6 and not (isinstance(d0, dict) and d0.get("anchor"))):
            step["diagram"] = None
        # A plain labeled oval when a real drawing of that subject exists: use the drawing.
        if t0 == "labeled_diagram" and isinstance(d0, dict) and not self.state.get("sketch_payloads"):
            SP, SL = _pipeline()
            if SL.match_topic(str(d0.get("center") or "")) or SL.match_topic(self.question):
                try:
                    fig = compile_notebook({"subject": d0.get("center") or self.question, "parts": d0.get("parts") or []}, self.question, self.state)
                    nb = fig.pop("_notebook_sketch", None)
                    step["diagram"] = fig
                    if nb:
                        attach_notebook_sketch(step, nb)
                except VisualError:
                    pass
        # A long run of words with no picture: add the planned picture if it can be built exactly.
        if (step.get("diagram") is None and self.text_run >= 2 and i >= 3 and not self.has_visual_recent()
                and self.plan.get("primary") and not step.get("check_in")):
            built = deterministic_visual_for(self.question, self.plan["primary"]) if not self.has_expected else None
            if built is not None:
                step["diagram"] = built
                self.has_expected = True
        if i == 0:
            step["new_page"] = True  # every answer starts on a fresh page
        dd = step.get("diagram")
        if isinstance(dd, dict) and dd.get("anchor"):
            # Like the plexus demo: build-up steps add to the drawing in place. Their board
            # lines would push the next part onto another page, so they stay in the caption.
            step["lines"] = []
        d = step.get("diagram")
        dtype = engine_type_of(d)
        engine_expected = {_ENGINE_TYPE.get(t, t) for t in self.expected}
        if dtype == "notebook_sketch":
            self.has_sketch = True
        if dtype:
            self.has_visual = True
            if self.sketch_first:
                if dtype == "notebook_sketch":
                    self.has_expected = True
            elif dtype in engine_expected:
                self.has_expected = True
        # Illustration-led lesson without its drawing yet: put it on the first step that has room
        # (a text-only step), early, keeping any table the model wrote for the comparison.
        # The model's visual that the picture displaced goes on the next free step (nothing is lost).
        if self.deferred is not None and step.get("diagram") is None and not step.get("check_in") and self.has_sketch:
            step["diagram"] = self.deferred
            self.deferred = None

        def room_for_picture() -> bool:
            if step.get("check_in"):
                return False
            d = step.get("diagram")
            if d is None:
                return True
            # The picture leads: on the first two steps it displaces a plain visual, which moves later --
            # only when the picture is already made (never re-pays for a drawing that failed).
            res = self.state.get("resolver")
            ready = (res is not None and hasattr(res, "ready")
                     and res.ready(res.subject() if hasattr(res, "subject") else self.question, self.question))
            return (ready and i <= 1 and self.deferred is None and isinstance(d, dict) and not d.get("anchor")
                    and not d.get("id") and engine_type_of(d) != "notebook_sketch")

        def place_picture(built: Dict[str, Any]) -> None:
            d = step.get("diagram")
            if isinstance(d, dict):
                self.deferred = d
            nb = built.pop("_notebook_sketch", None)
            if nb:
                attach_notebook_sketch(step, nb)
            step["diagram"] = built

        resolver = self.state.get("resolver")
        drawing_pending = (i < 3 and resolver is not None and hasattr(resolver, "ready")
                           and not resolver.ready(self.question, self.question))
        # Any other lesson the drawing classifier picked (the water cycle, a battle, a machine...): show the
        # real illustration on the first free step once it is ready. Never waits: no picture -> no stall.
        if (not self.sketch_first and not self.has_sketch and i <= 6 and room_for_picture()
                and resolver is not None and hasattr(resolver, "wants")
                and resolver.wants() and resolver.ready(resolver.subject(), self.question)):
            try:
                built = compile_notebook({"subject": resolver.subject(), "parts": []}, self.question, self.state)
                place_picture(built)
                self.has_sketch = engine_type_of(built) == "notebook_sketch"
                self.has_visual = True
                self.injected = True
            except VisualError:
                pass
        if (self.sketch_first and not self.has_expected and i <= 3 and room_for_picture()
                and not drawing_pending):
            # (A drawing still being generated lands on the next free step; by step 4 we wait for it.)
            try:
                built = compile_notebook({"subject": self.question, "parts": []}, self.question, self.state)
                place_picture(built)
                if engine_type_of(built) == "notebook_sketch":
                    self.has_expected = True
                    self.has_sketch = True
                self.has_visual = True
                self.injected = True
            except VisualError:
                pass
        # The question asked for a specific picture and the model has not drawn it by step 2:
        # put the right visual on step 2 (step 1 may be a text-only hook).
        if (not self.has_expected and i == 1
                and not (self.sketch_first and (drawing_pending or engine_type_of(step.get("diagram")) in engine_expected))):
            want = self.expected[0]
            built = deterministic_visual_for(self.question, want)
            if built is None and want in ("sketch", "illustration"):
                try:
                    built = compile_notebook({"subject": self.question, "parts": []}, self.question, self.state)
                    nb = built.pop("_notebook_sketch", None)
                    if nb:
                        attach_notebook_sketch(step, nb)
                except VisualError:
                    built = None
            if built is None and self.regenerate_for_type:
                raw = self.regenerate_for_type(want)
                if raw:
                    try:
                        built = repair_visual(raw, self.question, self.state)
                    except VisualError:
                        built = None
            if built is not None:
                step["diagram"] = built  # fills an empty step or replaces an off-type one
                self.has_expected = True
                self.has_visual = True
                self.injected = True
        # A real illustration owns its page (like the demos): keep only the heading line on the board;
        # the rest of the step is spoken, so the picture is not pushed onto the next page.
        dd2 = step.get("diagram")
        if (isinstance(dd2, dict) and engine_type_of(dd2) == "notebook_sketch"
                and any(isinstance(it, dict) and it.get("t") == "photo" for it in (dd2.get("items") or []))
                and len(step.get("lines") or []) > 1):
            step["lines"] = list(step["lines"])[:1]
        return step


_ENGINE_TYPE = {"area_model": "area", "steps": "flow", "sketch": "notebook_sketch", "illustration": "notebook_sketch"}


def engine_type_of(diagram: Optional[Dict[str, Any]]) -> Optional[str]:
    """Visual type a drawn diagram counts as (figures report their compiled kind)."""
    if not isinstance(diagram, dict):
        return None
    if diagram.get("type") == "figure":
        return diagram.get("kind")
    return diagram.get("type")


# ---------------------------------------------------------------------------
# Regeneration call (one small structured request for one visual)
# ---------------------------------------------------------------------------


def make_regenerator(client: Any, model: str, question: str, timeout: float = 12.0):
    if client is None:
        return None, None

    def _call(vtype: str, hint: str) -> Optional[Dict[str, Any]]:
        if vtype not in VISUAL_SCHEMAS:
            return None
        try:
            resp = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": "You produce one board visual as strict JSON for a handwritten tutor board. "
                     "Labels under 24 characters. " + BOARD_CONTRACT_PROMPT},
                    {"role": "user", "content": f"Question: {question}\nMake a {vtype} visual for it. {hint}"},
                ],
                response_format=single_visual_response_format(vtype),
                temperature=0.2,
                max_tokens=700,
                timeout=timeout,
            )
            text = resp.choices[0].message.content or ""
            data = json.loads(text)
            vis = data.get("visual") if isinstance(data, dict) else None
            return vis if isinstance(vis, dict) else None
        except Exception:  # noqa: BLE001
            return None

    def regenerate(vtype: str, bad: Dict[str, Any], error: str) -> Optional[Dict[str, Any]]:
        return _call(vtype, f"The previous attempt was rejected ({error}). Previous: {json.dumps(bad)[:400]}")

    def regenerate_for_type(vtype: str) -> Optional[Dict[str, Any]]:
        return _call(vtype, "This is the main picture the student asked for.")

    return regenerate, regenerate_for_type


def make_locator(client: Any, model: str, timeout: float = 15.0, strict: bool = False):
    """Ask a vision model where each label's part is in a traced sketch (strict JSON, 0-100 coords)."""
    if client is None:
        return None
    schema = _obj({"parts": _arr(_obj({"label": _S, "found": {"type": "boolean"}, "confidence": _N, "x": _N, "y": _N}))})

    def locate(payload: Dict[str, Any], labels: List[str]) -> Dict[str, Tuple[float, float]]:
        import base64

        png = _figures().rasterize_sketch(payload)
        if not png:
            return {}
        url = "data:image/png;base64," + base64.b64encode(png).decode()
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "You point at parts of a simple line sketch. Coordinates are percent of the image width/height (0-100) from the top-left, at the CENTER of the part. A part is found only if it is clearly drawn as its own object you can point at; ideas, amounts, rates, totals and processes are not parts (found=false). If a part is not visible, or you are not sure, found=false. confidence = 0-1, how sure you are this exact spot is that part."},
                {"role": "user", "content": [
                    {"type": "text", "text": f"Sketch of: {payload.get('subject') or ''}. Where is each part? Parts: " + "; ".join(labels)},
                    {"type": "image_url", "image_url": {"url": url}},
                ]},
            ],
            response_format={"type": "json_schema", "json_schema": {"name": "sketch_parts", "strict": True, "schema": schema}},
            temperature=0,
            max_tokens=400,
            timeout=timeout,
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        out = {}
        for p in data.get("parts") or []:
            if p.get("found") and str(p.get("label") or "").strip() and (not strict or float(p.get("confidence") or 0) >= 0.6):
                out[str(p["label"]).strip().lower()] = (float(p.get("x") or 0), float(p.get("y") or 0))
        # Two labels pointing at the same spot means at least one is wrong: keep neither, never a wrong arrow.
        keys = list(out)
        clash = set()
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                if abs(out[a][0] - out[b][0]) < 6 and abs(out[a][1] - out[b][1]) < 6:
                    clash.update((a, b))
        for k in (clash if strict else ()):
            out.pop(k, None)
        return out

    return locate


def structured_steps_from_text(text: str, question: str = "") -> List[Dict[str, Any]]:
    """Offline helper (tests / replays): full structured JSON text -> engine steps."""
    ex = StepArrayExtractor()
    raws = ex.feed(text)
    guard = LessonGuard(question)
    out = []
    for raw in raws:
        st = to_engine_step(raw, len(out), question=question, state=guard.state)
        if st:
            out.append(guard.apply(st))
    return out
