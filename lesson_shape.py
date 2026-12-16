"""Make sure practicable lessons end the way good tutors teach: idea -> one worked example -> "Your turn" with a new
problem of the same kind -> the board works that problem out.

The main planner is asked for this shape but often skips it (9 of 72 test lessons had a real "your turn"). So a
small planner call runs in parallel with the lesson; when the lesson is done, code checks what it already has and
adds only what is missing. Every arithmetic line of an added solution is checked by code; if any line is wrong,
nothing is added (a wrong worked solution is worse than none).
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

PRACTICE_PROMPT = """You help a tutor finish a lesson. Decide whether the student's question is a skill you PRACTISE
with a concrete problem (math, physics or chemistry calculations, economics numbers, unit conversions, grammar or
coding exercises) or something to understand/remember (history, biology facts, definitions, "why" questions).

Return JSON only:
{"kind": "practice" or "concept",
 "example": {"title": "<short board heading, e.g. 'Example: 2x + 3 = 11'>",
             "say": "<1-2 sentences the tutor says while working it>",
             "lines": ["<up to 5 short board lines, each one step, e.g. '2x = 8', 'x = 4'>"]},
 "your_turn": {"say": "<1 sentence, starts with 'Your turn!'>",
               "board": "<the problem as a short board line, e.g. 'Your turn: 3x + 2 = 14'>",
               "prompt": "<the Quick Check question, e.g. 'Solve 3x + 2 = 14. What is x?'>",
               "choices": ["<4 short options, one correct, the others common mistakes>"],
               "answer": "<exactly one of the choices>",
               "solution_say": "<1-2 sentences walking through the solution>",
               "solution_lines": ["<up to 5 short board lines, each one step, ending with the answer>"]}}
Rules: the your_turn problem is NEW: same kind as the question, different numbers, NOT the example's numbers and
NOT the student's own numbers. Keep numbers small and friendly. Every line must be correct. Use plain text math
(x^2, sqrt(), *, /). For "concept" questions return {"kind": "concept"} only."""


def plan_practice(client: Any, model: str, question: str) -> Optional[Dict[str, Any]]:
    try:
        try:
            from lucidpie.model_compat import create_chat  # type: ignore
        except Exception:  # noqa: BLE001
            from model_compat import create_chat  # type: ignore
        r = create_chat(
            client,
            model=model,
            messages=[{"role": "system", "content": PRACTICE_PROMPT},
                      {"role": "user", "content": f"Student's question: {question[:600]}"}],
            max_tokens=700,
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        data = json.loads(r.choices[0].message.content or "{}")
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------------------------- what is there

_NUM_EQ = re.compile(r"=\s*[-+(]?\s*\d")


def _line_text(x: Any) -> str:
    return str(x.get("text") or "") if isinstance(x, dict) else str(x or "")


def _has_worked_numbers(step: Dict[str, Any]) -> bool:
    if any(_NUM_EQ.search(_line_text(x)) for x in (step.get("lines") or [])):
        return True
    vis = step.get("visual") or step.get("diagram") or {}
    return isinstance(vis, dict) and vis.get("type") in ("solve", "math_work")


def _is_practice_prompt(p: str) -> bool:
    p = (p or "").strip()
    return bool(re.search(r"\d", p)) and bool(re.search(
        r"(your turn|try|find|solve|calculate|compute|work out|how (many|much|far|long|fast)|what is|simplify|evaluate)", p, re.I))


def shape_of(steps: List[Dict[str, Any]]) -> Dict[str, bool]:
    qi = [i for i, s in enumerate(steps) if isinstance(s.get("check_in"), dict)]
    practice_qc = [i for i in qi if _is_practice_prompt(str(steps[i]["check_in"].get("prompt") or ""))]
    first_qc = practice_qc[0] if practice_qc else (qi[0] if qi else len(steps))
    return {
        "worked_example": any(_has_worked_numbers(s) for s in steps[:first_qc]),
        "your_turn": bool(practice_qc),
        "solution_after": bool(practice_qc) and any(_has_worked_numbers(s) for s in steps[practice_qc[0] + 1:practice_qc[0] + 3]),
    }


# ---------------------------------------------------------------------------------------------- arithmetic check

_SAFE = re.compile(r"^[\d\s.+\-*/()^]+$")


def _num(expr: str) -> Optional[float]:
    e = expr.strip().replace("^", "**").replace("×", "*").replace("÷", "/").replace("−", "-")
    if not e or not _SAFE.match(expr.strip().replace("×", "*").replace("÷", "/").replace("−", "-")):
        return None
    try:
        return float(eval(e, {"__builtins__": {}}, {}))  # noqa: S307 - digits and operators only (checked above)
    except Exception:  # noqa: BLE001
        return None


def arithmetic_ok(lines: List[str]) -> bool:
    """Every 'numbers = numbers' line must be true (lines with letters are left to the planner)."""
    for ln in lines or []:
        parts = [p for p in re.split(r"(?<![<>!])=(?!=)", str(ln)) if p.strip()]
        if len(parts) < 2:
            continue
        vals = [_num(p) for p in parts]
        known = [v for v in vals if v is not None]
        if len(known) >= 2 and max(known) - min(known) > 1e-6 * max(1.0, abs(max(known))):
            return False
    return True


def _valid(p: Dict[str, Any]) -> bool:
    yt = p.get("your_turn") or {}
    ch = [str(c) for c in (yt.get("choices") or []) if str(c).strip()]
    ans = str(yt.get("answer") or "")
    if p.get("kind") != "practice" or not yt.get("prompt") or len(ch) < 2 or ans not in ch:
        return False
    sol = [str(x) for x in (yt.get("solution_lines") or [])][:6]
    ex = [str(x) for x in ((p.get("example") or {}).get("lines") or [])][:6]
    return bool(sol) and arithmetic_ok(sol) and arithmetic_ok(ex)


# ---------------------------------------------------------------------------------------------- steps to add

def _line(text: str, kind: str = "text", color: str = "ink") -> Dict[str, Any]:
    return {"kind": kind, "text": text, "color": color, "mark": "none", "note": "", "note_color": "orange",
            "note_to": "", "lead": ""}


def _step(say: str, lines: List[Dict[str, Any]], check_in: Optional[Dict[str, Any]] = None,
          new_page: bool = False) -> Dict[str, Any]:
    return {"narration": say, "say": say, "new_page": new_page, "lines": lines, "visual": None,
            "check_in": check_in, "brace": None}


def missing_steps(steps: List[Dict[str, Any]], practice: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Raw board steps to append so the lesson ends with example -> your turn -> solution (only what is missing)."""
    if not practice or not _valid(practice):
        return []
    have = shape_of(steps)
    if have["your_turn"] and have["solution_after"]:
        return []
    out: List[Dict[str, Any]] = []
    ex = practice.get("example") or {}
    if not have["worked_example"] and ex.get("lines"):
        lines = [_line(str(ex.get("title") or "Example"), "heading")]
        lines += [_line(str(x), "equation") for x in ex["lines"][:5]]
        out.append(_step(str(ex.get("say") or "Let's work one example together."), lines, new_page=False))
    if not have["your_turn"]:
        yt = practice["your_turn"]
        say = str(yt.get("say") or "Your turn! Try this one.")
        out.append(_step(say, [_line(str(yt.get("board") or yt["prompt"]), "heading", "blue")], {
            "prompt": str(yt["prompt"]), "choices": [str(c) for c in yt["choices"]][:4],
            "answer": str(yt["answer"]), "hint": ""}))
        sol = [_line(str(x), "equation") for x in yt["solution_lines"][:5]]
        out.append(_step(str(yt.get("solution_say") or "Here's how it works out."), sol))
    return out
