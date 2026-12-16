"""Automatic board fixes applied to every planned lesson (free: plain code, no model calls).

The planner usually follows the board rules, but not always. These fixes catch the most common slips so a
student never sees them:

  * a wall of plain lines (3+ on one step, no picture)  -> drawn as a flow, table or labeled list instead
  * Quick Check choices copied onto the board           -> removed (the card already shows them)
  * the same line written twice in one lesson           -> the repeat is dropped
  * a lesson with no teacher marks at all               -> the first key term is underlined and each result
                                                            line ("... = 8/3") is circled

Works on the planner's raw steps (the board contract JSON), before they are turned into board steps.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Dict, List, Optional

ARROW = re.compile(r"\s*(?:->|→|=>)\s*")
DEF = re.compile(r"^\s*([^:=]{2,28}?)\s*(?::|=| - )\s*(.{2,60})$")
LETTER = re.compile(r"^\s*(?:[A-Da-d][).:]|\(?[A-Da-d]\))\s+")
NUMBERED = re.compile(r"^\s*(?:\d{1,2}[.)]|[-•*])\s+")


def _text(line: Any) -> str:
    return str(line.get("text") or "") if isinstance(line, dict) else str(line or "")


def _kind(line: Any) -> str:
    return str(line.get("kind") or "text") if isinstance(line, dict) else "text"


def _norm(s: str) -> str:
    s = LETTER.sub("", NUMBERED.sub("", s or ""))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _looks_math(s: str) -> bool:
    return bool(re.search(r"\d\s*[-+*/×÷^=]\s*\d|[a-z]\^|\bsqrt\(|\d/\d", s, re.I))


def _wall_to_visual(lines: List[Any]) -> Optional[Dict[str, Any]]:
    """3+ plain lines -> one visual that says the same thing, or None if it should stay as writing."""
    texts = [_text(x).strip() for x in lines]
    if any(_looks_math(t) for t in texts):
        return None  # worked math stays written out, line by line
    # "a -> b -> c" on one line, or a short chain spread over lines -> steps flow
    if len(texts) == 1 and len(ARROW.split(texts[0])) >= 3:
        items = [t for t in ARROW.split(texts[0]) if t]
        return {"type": "steps", "items": items[:6]}
    # "term: meaning" rows -> table
    pairs = [DEF.match(t) for t in texts]
    if all(pairs) and len(pairs) >= 3:
        rows = [[m.group(1).strip()[:24], m.group(2).strip()[:40]] for m in pairs][:6]
        return {"type": "table", "headers": ["Term", "Meaning"], "rows": rows}
    # numbered or ordered list -> steps flow
    items = [NUMBERED.sub("", LETTER.sub("", t)).strip() for t in texts]
    items = [i for i in items if i]
    if 3 <= len(items) <= 6:
        return {"type": "steps", "items": [i[:40] for i in items]}
    return None


def polish_lesson(raws: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return {"steps": fixed raw steps, "fixes": {...counts}}. The input is not modified."""
    steps = copy.deepcopy([s for s in raws if isinstance(s, dict)])
    fixes = {"walls_to_visuals": 0, "choices_removed": 0, "repeats_dropped": 0, "marks_added": 0}

    # 1) Quick Check choices never belong on the board.
    for st in steps:
        ci = st.get("check_in")
        if not isinstance(ci, dict):
            continue
        choices = {_norm(str(c)) for c in (ci.get("choices") or []) if str(c).strip()}
        keep = []
        for ln in st.get("lines") or []:
            if _norm(_text(ln)) in choices or (LETTER.match(_text(ln)) and len(choices) >= 2):
                fixes["choices_removed"] += 1
                continue
            keep.append(ln)
        st["lines"] = keep

    # 2) The same line twice in one lesson: drop the repeat.
    seen = set()
    for st in steps:
        keep = []
        for ln in st.get("lines") or []:
            key = _norm(_text(ln))
            if len(key) >= 6 and key in seen and _kind(ln) != "heading":
                fixes["repeats_dropped"] += 1
                continue
            if len(key) >= 6:
                seen.add(key)
            keep.append(ln)
        st["lines"] = keep

    # 3) Walls of plain writing become a visual (only where the step has no visual yet).
    for st in steps:
        if st.get("visual") or st.get("check_in"):
            continue
        lines = st.get("lines") or []
        heads = [ln for ln in lines if _kind(ln) == "heading"]
        body = [ln for ln in lines if _kind(ln) == "text"]
        if len(body) < 3 or len(body) != len(lines) - len(heads):
            continue
        vis = _wall_to_visual(body)
        if vis:
            st["visual"] = vis
            st["lines"] = heads
            fixes["walls_to_visuals"] += 1

    # 4) A board with no teacher marks gets the basics: underline the first key term, circle results.
    def has_marks() -> bool:
        return any(isinstance(ln, dict) and str(ln.get("mark") or "none") not in ("", "none")
                   for st in steps for ln in (st.get("lines") or []))

    if not has_marks():
        done_underline = False
        for st in steps:
            for ln in st.get("lines") or []:
                if not isinstance(ln, dict):
                    continue
                t = _text(ln)
                if not done_underline and _kind(ln) == "text" and 2 <= len(t) <= 30 and not _looks_math(t):
                    ln["mark"] = "underline"
                    done_underline = True
                    fixes["marks_added"] += 1
                elif re.search(r"=\s*[-\d.$%/]+\s*$", t) and str(ln.get("mark") or "none") == "none":
                    ln["mark"] = "circle"
                    fixes["marks_added"] += 1
    return {"steps": steps, "fixes": fixes}


def new_stream_state() -> Dict[str, Any]:
    return {"seen": set(), "marks": 0}


CAUSE = re.compile(r"^(.{3,40}?)\s+(?:leads? to|creates?|causes?|results? in|produces?|turns? into|becomes?|drives?)\s+(.{2,40})$", re.I)


def shorthand(text: str) -> str:
    """A sentence on the board becomes a teacher's shorthand: "Adaptation leads to survival." -> "Adaptation -> survival"."""
    t = (text or "").strip()
    if len(t) < 18 or re.search(r"[=^/?]|\d\s*[-+*×÷]", t) or re.match(r"(?i)(what|why|how|which|who|when|where|does|do|is|are|can)\b", t):
        return t
    core = t.rstrip(".!")
    m = CAUSE.match(core)
    if m:
        return f"{m.group(1).strip()} -> {m.group(2).strip()}"
    return core if t.endswith(".") and len(core.split()) <= 7 else t


def polish_step(raw: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
    """The same fixes, one step at a time, for lessons that stream to the board as they are planned."""
    if not isinstance(raw, dict):
        return raw
    st = copy.deepcopy(raw)
    ci = st.get("check_in")
    if isinstance(ci, dict):
        choices = {_norm(str(c)) for c in (ci.get("choices") or []) if str(c).strip()}
        st["lines"] = [ln for ln in (st.get("lines") or [])
                       if not (_norm(_text(ln)) in choices or (LETTER.match(_text(ln)) and len(choices) >= 2))]
    keep = []
    for ln in st.get("lines") or []:
        key = _norm(_text(ln))
        if len(key) >= 6 and key in state["seen"] and _kind(ln) != "heading":
            continue
        if len(key) >= 6:
            state["seen"].add(key)
        keep.append(ln)
    st["lines"] = keep
    for ln in st["lines"]:
        if isinstance(ln, dict) and _kind(ln) == "text":
            ln["text"] = shorthand(_text(ln))
    if not st.get("visual") and not st.get("check_in"):
        heads = [ln for ln in keep if _kind(ln) == "heading"]
        body = [ln for ln in keep if _kind(ln) == "text"]
        if len(body) >= 3 and len(body) == len(keep) - len(heads):
            vis = _wall_to_visual(body)
            if vis:
                st["visual"] = vis
                st["lines"] = heads
    # Underline means "this is the key term": at most one per step, and never a whole sentence.
    under = 0
    for ln in st.get("lines") or []:
        if isinstance(ln, dict) and str(ln.get("mark") or "") == "underline":
            under += 1
            if under > 1 or len(_text(ln)) > 36:
                ln["mark"] = "none"
    for ln in st.get("lines") or []:
        if isinstance(ln, dict) and str(ln.get("mark") or "none") not in ("", "none"):
            state["marks"] += 1
    if state["marks"] == 0:
        for ln in st.get("lines") or []:
            if isinstance(ln, dict) and re.search(r"=\s*[-\d.$%/]+\s*$", _text(ln)) and str(ln.get("mark") or "none") == "none":
                ln["mark"] = "circle"
                state["marks"] += 1
    return st
