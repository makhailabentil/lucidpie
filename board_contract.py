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
from fractions import Fraction
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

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
]

MAX_LINES = 4
MAX_LINE_CHARS = 60
MAX_LABEL_CHARS = 26

# ---------------------------------------------------------------------------
# Schema (OpenAI strict structured outputs: every key required, no extras)
# ---------------------------------------------------------------------------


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
            "x_min": _N,
            "x_max": _N,
            "label_x": _S,
            "label_y": _S,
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
}

LINE_SCHEMA = _obj(
    {
        "kind": {"type": "string", "enum": ["text", "heading", "equation"]},
        "text": _S,
        "color": {"type": "string", "enum": LINE_COLORS},
    }
)

CHECK_IN_SCHEMA = _obj({"prompt": _S, "choices": _arr(_S), "answer": _S, "hint": _S})

STEP_SCHEMA = _obj(
    {
        "narration": _S,
        "say": _S,
        "new_page": {"type": "boolean"},
        "lines": _arr(LINE_SCHEMA),
        "visual": {"anyOf": [VISUAL_SCHEMAS[t] for t in VISUAL_TYPES] + [{"type": "null"}]},
        "check_in": {"anyOf": [CHECK_IN_SCHEMA, {"type": "null"}]},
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
- "narration": the warm spoken teacher script (2–5 sentences). Never read the board aloud word for word.
- "say": one short caption (6–14 words).
- "new_page": true only for the first step of the main worked board when a lesson needs a second page.
- "lines": 0–3 short board lines (each under 48 characters).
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
    molecule {formula, atoms:[{el, x, y}], bonds:[{a, b, order}]} — molecules; atoms use small relative coords.
  Labels are short (under 24 characters). Never describe a picture in text that you did not put in "visual".
- "check_in": null, or {prompt, choices (3–4), answer (exactly one of the choices), hint}. Never reveal the answer earlier.

Visual rules (non-negotiable):
- A visual in the first 2 steps, and a visual on every mechanism / worked-example step.
- Match the type to the question: fractions → fraction_bars or area_model; "graph"/"plot" → graph; a cycle → cycle;
  "compare"/"table" → table; history / dates → timeline; molecules → molecule; clinical vignette → steps (reasoning map) or table.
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
          "⋅": "·", "∙": "·", "⟶": "->", "⇒": "=>", "➝": "->"}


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
    q = normalize_board_text(question).lower()
    if _is_clinical(q):
        return ["steps", "table", "labeled_diagram"]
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


def repair_visual(v: Any, question: str = "") -> Dict[str, Any]:
    """Return an engine diagram dict, or raise VisualError when it cannot be trusted."""
    if not isinstance(v, dict):
        raise VisualError("visual is not an object")
    t = v.get("type")
    if t not in VISUAL_SCHEMAS:
        raise VisualError(f"unknown visual type {t!r}")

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
    return None


# ---------------------------------------------------------------------------
# Lines
# ---------------------------------------------------------------------------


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
        if kind == "heading":
            # The underline cue uses "_" so a subscript inside a heading (H_2O) is written as H2O.
            text = re.sub(r"_\{?(\w+)\}?", r"\1", text.strip("_*~= "))
            text = "_" + text + "_"
        color = ln.get("color") if ln.get("color") in LINE_COLORS else "ink"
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


def to_engine_step(raw: Dict[str, Any], index: int, *, question: str = "",
                   regenerate: Optional[Callable[[str, Dict[str, Any], str], Optional[Dict[str, Any]]]] = None,
                   report: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """Validate + repair one structured step and return the engine step dict."""
    if not isinstance(raw, dict):
        return None
    lt = _live()
    narration = str(raw.get("narration") or "").strip()
    say = normalize_board_text(raw.get("say") or "").strip()
    lines = repair_lines(raw.get("lines"))
    diagram = None
    visual = raw.get("visual")
    vtype = visual.get("type") if isinstance(visual, dict) else None
    note = {"index": index, "visual_in": vtype, "action": "ok"}
    if visual is not None:
        try:
            diagram = repair_visual(visual, question)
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
                        diagram, note["action"] = repair_visual(again, question), "regenerated"
                    except VisualError as err2:
                        note["error2"] = str(err2)
            if diagram is None:
                note["action"] = "dropped"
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
    step: Dict[str, Any] = {
        "narration": narration[:900],
        "say": lt.correct_equation_text(say)[:160],
        "lines": lt.correct_board_lines(lines),
        "diagram": diagram,
        "arrows": None,
        "new_page": bool(raw.get("new_page")),
        "draw": "draw_vector",
        "tier": 1,
        "index": index,
        "contract": CONTRACT_VERSION,
    }
    check_in = lt.normalize_check_in(raw.get("check_in"))
    if check_in:
        step["check_in"] = check_in
    note["visual_out"] = diagram.get("type") if diagram else None
    if report is not None:
        report.append(note)
    return step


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

    def apply(self, step: Dict[str, Any]) -> Dict[str, Any]:
        i = self.count
        self.count += 1
        if i == 0:
            step["new_page"] = True  # every answer starts on a fresh page
        d = step.get("diagram")
        dtype = d.get("type") if isinstance(d, dict) else None
        engine_expected = {_ENGINE_TYPE.get(t, t) for t in self.expected}
        if dtype:
            self.has_visual = True
            if dtype in engine_expected:
                self.has_expected = True
        # The question asked for a specific picture and the model has not drawn it by step 2:
        # put the right visual on step 2 (step 1 may be a text-only hook).
        if not self.has_expected and i == 1:
            want = self.expected[0]
            built = deterministic_visual_for(self.question, want)
            if built is None and self.regenerate_for_type:
                raw = self.regenerate_for_type(want)
                if raw:
                    try:
                        built = repair_visual(raw, self.question)
                    except VisualError:
                        built = None
            if built is not None:
                step["diagram"] = built  # fills an empty step or replaces an off-type one
                self.has_expected = True
                self.has_visual = True
                self.injected = True
        return step


_ENGINE_TYPE = {"area_model": "area", "steps": "flow"}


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


def structured_steps_from_text(text: str, question: str = "") -> List[Dict[str, Any]]:
    """Offline helper (tests / replays): full structured JSON text -> engine steps."""
    ex = StepArrayExtractor()
    raws = ex.feed(text)
    guard = LessonGuard(question)
    out = []
    for raw in raws:
        st = to_engine_step(raw, len(out), question=question)
        if st:
            out.append(guard.apply(st))
    return out
