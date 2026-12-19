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
import math
from typing import Tuple, Any, Dict, List, Optional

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

    # 1) Quick Check choices never belong on the board, and neither does the answer it is asking for.
    for st in steps:
        ci = st.get("check_in")
        if not isinstance(ci, dict):
            continue
        if _fix_check_answer(st):
            fixes["check_answers_corrected"] = fixes.get("check_answers_corrected", 0) + 1
        if _hide_check_answer(st):
            fixes["check_answers_hidden"] = fixes.get("check_answers_hidden", 0) + 1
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

    # 3b) Worked math drawn the human way (numbers from code).
    mstate = {"seen": set(), "marks": 0}
    for st in steps:
        for e in _eqs_in_words(str(st.get("narration") or "")):
            mstate.setdefault("eqs", []).append(e)
        if st.get("check_in") and not st.get("visual") and mstate.get("pending_solve"):
            _continue_on_check(st, mstate)
        if not st.get("visual") and not st.get("check_in"):
            before = len(st.get("lines") or [])
            _attach_math(st, mstate)
            if st.get("_math"):
                fixes["worked_math"] = fixes.get("worked_math", 0) + 1
                fixes["math_lines_replaced"] = fixes.get("math_lines_replaced", 0) + before - len(st.get("lines") or [])
    p = mstate.get("pending_solve")
    if p:
        # The lesson ended with part of a worked problem unsaid: the rest goes on the last step after the
        # one that wrote the most so far (or, if there is none, the whole problem goes back on its first step).
        after = steps.index(p.get("last") or p["origin"]) if (p.get("last") or p["origin"]) in steps else len(steps)
        spot = next((st for st in reversed(steps[after + 1:])
                     if not st.get("visual") and not st.get("check_in") and not st.get("_math")), None)
        if spot is not None:
            _continue_paced(spot, mstate, force=True)
        else:
            m = p["origin"].get("_math") or {}
            m.pop("id", None)
            m.pop("upto", None)
            for st in steps:
                if (st.get("_math") or {}).get("anchor") == p["id"]:
                    st.pop("_math", None)
            mstate.pop("pending_solve", None)
        fixes["worked_math_flushed"] = fixes.get("worked_math_flushed", 0) + 1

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
                if not done_underline and _kind(ln) == "text" and 2 <= len(t) <= 30 and not _looks_math(t) and "=" not in t:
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
    try:
        # The step's question is part of what is said: it goes first, before anything else is timed to the words.
        try:
            from lucidpie.board_contract import merge_ask  # type: ignore
        except Exception:  # noqa: BLE001
            from board_contract import merge_ask  # type: ignore
        st["narration"] = merge_ask(st)
        st.pop("ask", None)
    except Exception:  # noqa: BLE001
        pass
    n_lines = len(st.get("lines") or [])
    ci = st.get("check_in")
    if isinstance(ci, dict):
        _fix_check_answer(st)
        _hide_check_answer(st)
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
    # "= 22" on its own line continues the line above ("3(5) + 7 = 15 + 7 = 22"), as a person writes it
    joined: List[Any] = []
    for ln in st["lines"]:
        t = _text(ln).strip()
        if joined and re.match(r"^=\s*\S", t) and "=" in _text(joined[-1]) and len(_text(joined[-1]) + t) < 40:
            prev = joined[-1]
            if isinstance(prev, dict):
                prev["text"] = _text(prev).rstrip() + " " + t
            else:
                joined[-1] = str(prev).rstrip() + " " + t
            continue
        joined.append(ln)
    st["lines"] = joined
    for ln in st["lines"]:
        if isinstance(ln, dict) and _kind(ln) == "text":
            ln["text"] = shorthand(_text(ln))
    if st.get("narration"):
        st["narration"] = conversational(str(st["narration"]))
        if not st.get("visual"):
            # (pointing back at a picture drawn on an earlier step is fine)
            st["narration"] = no_phantom_picture(str(st["narration"]), drop_looks=not state.get("drew_picture"))
    if st.get("visual"):
        state["drew_picture"] = True
    trim_talk(st, state)
    try:
        recap_once(st, state)
    except Exception:  # noqa: BLE001
        pass
    if state.get("solved_keys"):
        # "x = 5" again under a worked problem that already wrote (and circled) it: once is enough.
        st["lines"] = [ln for ln in st["lines"] if _eqkey(_text(ln).strip().strip("*=_").strip()) not in state["solved_keys"]]
    # A lesson that solves an equation: the worked solution IS the visual. A flow of "Identify / Isolate / Find"
    # boxes is filler that takes the place of writing the problem, so it is dropped.
    if state.get("eq_lesson") is None:
        q = str(state.get("question") or "")
        state["eq_lesson"] = any((_mw().solve_steps(e) or [None, None])[1:] for e in _eqs_in_words(q))
    vis = st.get("visual")
    if state.get("eq_lesson") and isinstance(vis, dict) and vis.get("type") in ("flow", "steps", "process", "chain"):
        st["visual"] = None
    if state.get("fixes_v4"):
        try:
            drop_echo_picture(st)
        except Exception:  # noqa: BLE001
            pass
    if isinstance(ci, dict):
        # "Your turn: solve 3x + 5 = 20": the next step's explanation writes that working on the board.
        for e in _eqs_in_words(str(ci.get("prompt") or "")):
            rows = _mw().solve_steps(e)
            if rows and len(rows) >= 2:
                state["qc_rows"] = rows
                break
    # Worked math the human way, every number computed in code (math_work.py).
    for e in _eqs_in_words(str(st.get("narration") or "")):
        state.setdefault("eqs", []).append(e)  # a problem said out loud counts as the start of its working
    if not st.get("visual") and not st.get("check_in"):
        _attach_math(st, state)
    elif st.get("check_in") and not st.get("visual") and state.get("pending_solve"):
        _continue_on_check(st, state)
    else:
        for ln in st.get("lines") or []:
            tt = _text(ln).strip().strip("*=_").strip()
            if "=" in tt:
                state.setdefault("eqs", []).append(tt)
    try:
        m = st.get("_math") or {}
        state["_step_from"] = m.get("from") if m.get("anchor") else (0 if m.get("id") else None)
        attach_gloss(st, state)
    except Exception:  # noqa: BLE001
        pass
    finally:
        state.pop("_step_from", None)
    m0 = st.get("_math") or {}
    if m0.get("id") and not state.get("eq_rows"):
        state["eq_rows"] = m0.get("rows") or []
    elif m0.get("id") and state.get("qc_rows") and (m0.get("rows") or [{}])[0].get("eq") == state["qc_rows"][0].get("eq"):
        state["qc_rows_used"] = True  # the student's turn: no leading questions, no picture
    try:
        if state.get("eq_lesson") and not m0.get("id"):
            _ask_first(st, state)
    except Exception:  # noqa: BLE001
        pass
    try:
        add_balance(st, state)
    except Exception:  # noqa: BLE001
        pass
    try:
        pace_solve_talk(st)
    except Exception:  # noqa: BLE001
        pass
    try:
        set_beat(st, state)
    except Exception:  # noqa: BLE001
        pass
    p = state.get("pending_solve")
    if p:
        state["last_rows"] = p["rows"]
    if not st.get("visual") and not st.get("check_in"):
        heads = [ln for ln in keep if _kind(ln) == "heading"]
        body = [ln for ln in keep if _kind(ln) == "text"]
        if len(body) >= 3 and len(body) == len(keep) - len(heads):
            vis = _wall_to_visual(body)
            if vis:
                st["visual"] = vis
                st["lines"] = heads
        # Across steps too: after a long run of plain writing with no picture, a short list becomes a picture
        # (the board never turns into a page of sentences).
        plain = [ln for ln in (st.get("lines") or []) if _kind(ln) == "text" and not _looks_math(_text(ln))]
        if not st.get("visual") and not st.get("_math"):
            run = state.get("plain_run", 0) + len(plain)
            if run >= 4 and len(plain) >= 2 and len(plain) == len(st.get("lines") or []) - len(heads):
                items = [NUMBERED.sub("", LETTER.sub("", _text(x))).strip()[:40] for x in plain]
                items = [i for i in items if i]
                if 2 <= len(items) <= 6 and all(len(i) <= 40 for i in items):
                    st["visual"] = {"type": "steps", "items": items}
                    st["lines"] = heads
                    run = 0
            state["plain_run"] = run
    if st.get("visual") or st.get("_math"):
        state["plain_run"] = 0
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
            if isinstance(ln, dict) and re.match(r"^\s*[A-Za-z][\w ]{0,18}=\s*[-\d.,$%/]+\s*$", _text(ln)) and str(ln.get("mark") or "none") == "none":
                ln["mark"] = "circle"
                state["marks"] += 1
    if st.get("brace") and len(st.get("lines") or []) != n_lines:
        st["brace"] = None  # its line numbers pointed at lines that moved or went away
    _tidy_notes(st)
    if state.get("fixes_v4"):
        try:
            story_pictures(st, state)
        except Exception:  # noqa: BLE001
            pass
        try:
            split_long_list(st)
        except Exception:  # noqa: BLE001
            pass
    return st



# ---------------------------------------------------------------- pictures that fit and say something
_PIC_LIMIT = 6  # the board draws at most 6 rows, boxes, events or labelled parts in one picture


def _pic_items(v: Dict[str, Any]) -> List[str]:
    t = v.get("type")
    if t == "cycle":
        return [str(x) for x in (v.get("stages") or [])]
    if t == "steps":
        return [str(x) for x in (v.get("items") or [])]
    return []


def _words_of(s: str) -> set:
    return {w for w in re.findall(r"[a-z][a-z0-9]+", s.lower()) if len(w) > 2}


def drop_echo_picture(st: Dict[str, Any]) -> bool:
    """A flow or cycle whose boxes only repeat the line written beside it (a two-box "cycle" under
    "Citrate -> Isocitrate") is a second copy, not a picture: the line stays, the copy goes."""
    v = st.get("visual")
    if not isinstance(v, dict) or v.get("type") not in ("cycle", "steps"):
        return False
    items = [i for i in _pic_items(v) if i.strip()]
    written = " ".join(_text(ln) for ln in (st.get("lines") or []))
    if not items or not written.strip():
        return False
    iw = set().union(*(_words_of(i) for i in items))
    if not iw:
        return False
    if len(iw & _words_of(written)) / len(iw) >= 0.8:
        st["visual"] = None
        return True
    return False


def _rest_said(first: str, last: str) -> str:
    a, b = first.strip(), last.strip()
    if a and b and len(a) <= 14 and len(b) <= 14:
        return f"And the rest, {a} to {b}."
    return "And here's the rest of the list."


def split_long_list(st: Dict[str, Any]) -> None:
    """A list longer than one picture can hold is split over two pictures, never cut short (a Bill of Rights
    table of ten rows showed only six). A labelled diagram with too many parts becomes a two-column table."""
    v = st.get("visual")
    if not isinstance(v, dict) or st.get("check_in"):
        return
    t = v.get("type")
    if t == "labeled_diagram":
        parts = [p for p in (v.get("parts") or []) if isinstance(p, dict) and str(p.get("label") or "").strip()]
        if len(parts) <= _PIC_LIMIT:
            return
        labels = [str(p.get("label") or "").strip() for p in parts]
        head = "Name"
        firsts = {lb.split(" ", 1)[0].lower() for lb in labels}
        if len(firsts) == 1 and all(" " in lb for lb in labels):
            # "Amendment 1 … Amendment 10": the shared word heads the column, each cell keeps what differs
            # (a narrow column of "Amendment 1" wrapped into tiny print).
            head = labels[0].split(" ", 1)[0]
            labels = [lb.split(" ", 1)[1] for lb in labels]
        v = {"type": "table", "headers": [head, "What it is"],
             "rows": [[lb, str(p.get("note") or "")] for lb, p in zip(labels, parts)]}
        st["visual"] = v
        t = "table"
    if t == "table":
        rows = [r for r in (v.get("rows") or []) if isinstance(r, list)]
        if len(rows) <= _PIC_LIMIT:
            return
        rows = rows[: 2 * _PIC_LIMIT]
        half = (len(rows) + 1) // 2
        first = dict(v, rows=rows[:half])
        second = dict(v, rows=rows[half:])
        label = lambda r: str(r[0]) if r else ""  # noqa: E731
    elif t in ("steps", "timeline"):
        key = "items" if t == "steps" else "events"
        seq = list(v.get(key) or [])
        if len(seq) <= _PIC_LIMIT:
            return
        seq = seq[: 2 * _PIC_LIMIT]
        half = (len(seq) + 1) // 2
        first, second = dict(v, **{key: seq[:half]}), dict(v, **{key: seq[half:]})
        label = (lambda e: str(e.get("when") or e.get("label") or "") if isinstance(e, dict) else str(e))  # noqa: E731
        rows = seq
    else:
        return
    first["_start"], first["_total"] = 0, len(rows)
    second["_start"], second["_total"] = half, len(rows)
    before = {k: val for k, val in st.items() if k not in ("check_in", "_before")}
    before["visual"] = first
    st.setdefault("_before", []).append(before)
    st["visual"] = second
    st["lines"] = []
    st["brace"] = None
    st["narration"] = _rest_said(label(rows[half]), label(rows[-1]))
    st.pop("say", None)


def story_pictures(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    """Plain lists, tables, cycles and crowded labelled diagrams become story pictures (cards, a loop, side by
    side, a chain): colour, icons, drawn part by part as the tutor names each part, like the balance in an
    algebra lesson. Graphs, maths, drawings and anything already special stay as they are. A long set of cards
    is spread over a few pictures (each naming its cards, so the pen keeps pace with the voice)."""
    try:
        from lucidpie import story_figures as SF  # type: ignore
    except Exception:  # noqa: BLE001
        import story_figures as SF  # type: ignore
    q = str(state.get("question") or "")
    v = st.get("visual")
    if not isinstance(v, dict) or st.get("_math"):
        return
    items = SF.card_items(v)
    if items and st.get("check_in"):
        items = items[:6] if len(items) <= SF.cards_layout(items)[1] else None  # a Quick Check step is never split
    if items:
        items = items[:12]
        cols, per = SF.cards_layout(items)
        groups = SF.chunks(len(items), per)
        pics = []
        for a, b in groups:
            try:
                pics.append(SF.cards(items[a:b], start=a, total=len(items), cols=cols))
            except SF.StoryError:
                return
        if len(pics) == 1:
            if _story_place(st, pics[0], state, SF):
                return
            SF.unit_cues(pics[0], str(st.get("narration") or ""))
            st["_math"], st["visual"] = pics[0], None
            return
        # The whole set was already drawn (a recap of all ten amendments): never draw it all again over pages;
        # the words carry the recap.
        # Matched by the cards' names (a recap table often words the meanings a little differently).
        drawn = {t for r in state.get("story_reg") or [] for t in r.get("titles") or []}
        mine = [SF.norm_key(str(i["title"])) for i in items]
        if mine and all(k in drawn for k in mine):
            st["visual"] = None
            return
        # the first picture keeps the step's words and lines; each later one names its own cards
        first = {k: val for k, val in st.items() if k not in ("check_in", "_before")}
        first["visual"], first["_math"] = None, pics[0]
        SF.unit_cues(pics[0], str(first.get("narration") or ""))
        made = [first]
        for (a, b), pic in zip(groups[1:], pics[1:]):
            said = "; ".join(f"{it['title']}, {_clip_note(it.get('note'))}" if it.get("note") else str(it["title"])
                             for it in items[a:b])
            made.append({"narration": f"Next: {said}.", "lines": [], "visual": None, "_math": pic})
            SF.unit_cues(pic, made[-1]["narration"])
        for (a, b), pic in zip(groups, pics):
            pic["id"] = f"story{len(state.setdefault('story_reg', [])) + 1}"
            state["story_reg"].append({"id": pic["id"], "keys": [SF.norm_key(k) for k in pic.get("unit_keys") or []], "fig": pic,
                                       "titles": [SF.norm_key(str(i["title"])) for i in items[a:b]]})
        last = made.pop()
        st.setdefault("_before", []).extend(made)
        st["narration"], st["lines"], st["visual"], st["_math"] = last["narration"], [], None, last["_math"]
        st["brace"] = None
        st.pop("say", None)
        return
    fig = SF.upgrade(v, q)
    if fig:
        if _story_place(st, fig, state, SF):
            return
        SF.unit_cues(fig, str(st.get("narration") or ""))
        if not fig.get("unit_cues") and not st.get("check_in"):
            # The words never name the parts: the tutor tours the picture, so each part appears as it's said.
            extra = SF.tour(fig)
            if extra:
                _set_narration(st, (str(st.get("narration") or "").rstrip() + " " + extra).strip())
                SF.unit_cues(fig, str(st.get("narration") or ""))
        st["_math"], st["visual"] = fig, None


def _story_place(st: Dict[str, Any], fig: Dict[str, Any], state: Dict[str, Any], SF: Any) -> bool:
    """A story picture the lesson already drew is never drawn again: the step points back at it, circling the
    parts it names (each circle waiting for its words), or adds nothing when it names none. Returns True when
    the step now points back (or was dropped); False for a new picture, which is remembered."""
    reg = state.setdefault("story_reg", [])
    keys = [SF.norm_key(k) for k in fig.get("unit_keys") or []]
    narration = str(st.get("narration") or "")
    for r in reg:
        old = r["keys"]
        overlap = [k for k in keys if k in old]
        if not keys or len(overlap) < max(1, math.ceil(0.8 * len(keys))) or r["fig"].get("kind") != fig.get("kind"):
            continue
        named = SF.named_units(r["fig"].get("unit_keys") or [], narration)
        if not named and len(keys) < len(old):
            named = [old.index(k) for k in overlap]  # a piece of the bigger picture: circle that piece
        if not named:
            st["visual"] = None
            st.pop("_math", None)
            return True
        delta = SF.highlight(r["fig"], named)
        base = [it for it in r["fig"]["items"] if it.get("t") != "unit"]
        m = {"type": "figure", "kind": r["fig"]["kind"], "w": r["fig"]["w"], "h": r["fig"]["h"], "anchor": r["id"],
             "delta": delta, "full": base + delta,
             "unit_keys": [r["fig"]["unit_keys"][u] for u in named], "pointing": True}
        SF.unit_cues(m, narration)
        st["_math"], st["visual"] = m, None
        return True
    fig["id"] = f"story{len(reg) + 1}"
    reg.append({"id": fig["id"], "keys": keys, "fig": fig})
    return False


def _clip_note(s: Any) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip().rstrip(".")
    return t[:1].lower() + t[1:] if t and not t[:2].isupper() else t


FILLER_NOTES = {"key concept", "important", "key point", "calculate", "first step", "second step", "third step",
                "next step", "final step", "remember", "note", "definition", "example", "formula", "result",
                "answer", "key idea", "main idea", "summary", "fact", "step 1", "step 2", "step 3"}
LEADS = re.compile(r"^\s*(so|therefore|thus|hence)\s*,?\s+(.+)$", re.I)


def _note_words(s: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(s or "").lower()) if len(w) > 2}


def _tidy_notes(st: Dict[str, Any]) -> None:
    """Notes the way people write them: few, each saying something the line doesn't, shared notes braced."""
    lines = [ln for ln in (st.get("lines") or []) if isinstance(ln, dict)]
    for ln in lines:
        note = str(ln.get("note") or "").strip()
        if not note:
            continue
        words = _note_words(note)
        action = re.match(r"^(calculat|simplif|substitut|solv|plug|add|subtract|multipl|divid|comput|evaluat|work)\w*\b",
                          note.lower()) and len(note.split()) <= 4
        if note.lower().strip(".!") in FILLER_NOTES or action or (words and words <= _note_words(_text(ln))):
            ln["note"], ln["note_to"] = "", ""  # filler, names the action, or only repeats the line's own words
        elif note.endswith(".") and not note.endswith(".."):
            ln["note"] = note[:-1]  # notes are jotted, not sentences
    # "So x" / "Therefore x": the connecting word moves to the left margin
    for ln in lines:
        m = LEADS.match(_text(ln))
        if m and not str(ln.get("lead") or "").strip() and _kind(ln) != "heading":
            ln["text"], ln["lead"] = m.group(2).strip(), m.group(1).capitalize()
    # The same note on 2-3 lines in a row: one brace with that note instead
    all_lines = st.get("lines") or []
    if not st.get("brace"):
        i = 0
        while i < len(all_lines):
            n0 = str(all_lines[i].get("note") or "").strip().lower() if isinstance(all_lines[i], dict) else ""
            j = i
            while n0 and j + 1 < len(all_lines) and isinstance(all_lines[j + 1], dict) and \
                    str(all_lines[j + 1].get("note") or "").strip().lower() == n0:
                j += 1
            if n0 and j > i:
                st["brace"] = {"first": i, "last": j, "note": str(all_lines[i].get("note")).strip()}
                for k in range(i, j + 1):
                    all_lines[k]["note"], all_lines[k]["note_to"] = "", ""
                break
            i = j + 1
    # At most one side note per step (a page where every line has a note reads as clutter):
    # keep the one that points at something, else the first.
    noted = [ln for ln in lines if str(ln.get("note") or "").strip()]
    if len(noted) > 1:
        keep = next((ln for ln in noted if str(ln.get("note_to") or "").strip()), noted[0])
        for ln in noted:
            if ln is not keep:
                ln["note"], ln["note_to"] = "", ""


COLUMN = re.compile(r"^\s*\$?(\d[\d,]*(?:\.\d+)?)\s*([×x*+\-−])\s*\$?(\d[\d,]*(?:\.\d+)?)\s*(?:=.*)?$")


# ---- Worked problems paced with the voice -------------------------------------------------------------------
# A worked solution is a list of rows: the problem, then (move, result) pairs. The board writes it in "units":
# unit 0 is the problem, unit 2i-1 is the move under row i-1 (the "-7  -7" and the line), unit 2i is row i's
# result. The planner often puts the whole problem on the intro step and narrates each move on later steps, so
# the pen used to finish everything while the tutor was still introducing it. Now each step only writes the
# units its own words talk about; the rest wait for the step that says them.

_NUMWORDS = {w: str(i) for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
_NUMWORDS.update({"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80",
                  "ninety": "90", "hundred": "100", "half": "1/2"})


def _spoken(s: str) -> str:
    t = str(s or "").lower().replace("−", "-").replace("–", "-")
    t = re.sub(r"\b(" + "|".join(sorted(_NUMWORDS, key=len, reverse=True)) + r")\b", lambda m: _NUMWORDS[m.group(1)], t)
    return re.sub(r"\s+", " ", t)


def _eqkey(s: str) -> str:
    t = _spoken(s)
    t = re.sub(r"\b(?:is equal to|equals|equal to|is|gives(?: us)?|makes)\b", "=", t)
    t = t.replace("*", "×").replace("·", "×").replace("/", "÷")
    t = re.sub(r"[^a-z0-9=+\-×÷.()]+", " ", t)
    return re.sub(r"\s*([=+\-×÷()])\s*", r"\1", t).strip()


def _said_eq(eq: str, text: str) -> bool:
    k, t = _eqkey(eq), _eqkey(text)
    if not k or "=" not in k:
        return False
    left, right = k.split("=", 1)
    keys = {k, right + "=" + left}  # "7 = m" said as "m = 7"
    keys |= {re.sub(r"(\d)([a-z])(?![a-z])", r"\1 \2", x) for x in list(keys)}  # "two x equals fourteen"
    # a key that starts with a sign ("-2x=8") may follow a word ("so-2x=8" once spaces around operators go)
    return any(re.search((r"(?<![0-9.])" if x[:1] in "-+" else r"(?<![a-z0-9.])") + re.escape(x) + r"(?![0-9]|\.\d)", t)
               for x in keys)


def _said_move(mv: str, text: str) -> bool:
    return _move_pos(mv, text) is not None


def _first(pats: List[str], t: str) -> Optional[int]:
    hits = [m.start() for m in (re.search(p, t) for p in pats) if m]
    return min(hits) if hits else None


def _move_pos(mv: str, text: str) -> Optional[int]:
    """Where in the (spoken-form) words the tutor says this move, or None."""
    t = _spoken(text)
    mv = str(mv or "").strip().replace("−", "-")
    if mv == "expand":
        return _first([r"\b(expand|distribut|multiply out|multiplying out|open (?:up )?the (?:brackets|parenthes))"], t)
    if mv == "combine":
        return _first([r"\b(combine|collect)\w*\b.{0,20}\b(like terms|terms)\b"], t)
    m = re.match(r"^([-+×÷])\(?(.+?)\)?$", mv)
    if not m:
        return None
    op, val = m.group(1), m.group(2).strip().lstrip("+")
    v = re.escape(val.replace(" ", "")).replace(r"\-", r"-\s*")
    num = r"(?<![\w.])[-+]?\s*" + v + r"(?!\w|\.\d)"
    gap = r"(?:\W+\w+){0,8}?\W+"
    pats = {
        "-": [r"\bsubtract\w*" + gap + num, r"\bminus\s+" + num, r"\btak\w+\s+away" + gap + num,
              r"\btak\w+\s+" + num + r"\s+away", r"\b(?:get(?:ting)? rid of|undo\w*|cancel\w*|remov\w*|mov\w*)\s+(?:the\s+)?(?:plus\s+|\+\s*)?" + num,
              num + r"\s+(?:from|off)\s+(?:both|each)\s+sides?"],
        "+": [r"\badd\w*" + gap + num, r"\bplus\s+" + num, num + r"\s+to\s+(?:both|each)\s+sides?",
              r"\b(?:get(?:ting)? rid of|undo\w*|cancel\w*|mov\w*)\s+(?:the\s+)?(?:minus\s+|-\s*)" + num],
        "÷": [r"\bdivid\w*" + gap + num, r"\bsplit\w*" + gap + num, r"÷\s*" + num,
              r"\b(?:undo\w*|get(?:ting)? rid of|cancel\w*)\s+(?:the\s+)?(?:times|multipl\w*(?:\s+by)?)\s+" + num],
        "×": [r"\bmultipl\w*" + gap + num, r"\btimes\s+" + num, r"×\s*" + num, r"\bdoubl\w*" if val == "2" else r"$^",
              r"\b(?:undo\w*|get(?:ting)? rid of|cancel\w*)\s+(?:the\s+)?(?:divid\w*(?:\s+by)?|over)\s+" + num],
    }[op]
    return _first(pats, t)


def _eq_pos(eq: str, text: str) -> Optional[int]:
    """Where in the (spoken-form) words the tutor says this equation ("3x = 15", "3x equals 15"), or None."""
    k = _eqkey(eq)
    if "=" not in k:
        return None
    t = _spoken(text)
    sides = k.split("=", 1)
    best = None
    for a, b in (sides, sides[::-1]):
        pat = r"\s*".join(re.escape(ch) for ch in a) + r"\s*(?:=|equals|is equal to|is|gives(?: us)?|makes)\s*" + \
            r"\s*".join(re.escape(ch) for ch in b)
        m = re.search(r"(?<![a-z0-9.])" + pat + r"(?![0-9]|\.\d)", t)
        if m and (best is None or m.start() < best):
            best = m.start()
    return best


def _cue_word(rows: List[Dict[str, str]], first: int, last: int, text: str) -> Optional[int]:
    """The word of the narration where the pen should start this part: the first time the tutor says one of
    units first..last-1. None when it is said at the very start (the pen just starts with the voice)."""
    t = _spoken(text)
    pos = []
    for u in range(first, last):
        i = (u + 1) // 2
        if u % 2:
            p = _move_pos(rows[i].get("move", ""), text)
        else:
            p = _eq_pos(rows[i].get("eq", ""), text)
        if p is not None:
            pos.append(p)
    if not pos:
        return None
    n = len(t[:min(pos)].split())
    return n if n >= 3 else None


def _solve_units(rows: List[Dict[str, str]]) -> int:
    return 2 * len(rows) - 1


# A sentence about what comes next ("The next step is to divide by 3", "This will give us x = 5") is a plan,
# not the move itself: the pen waits for the sentence that does it.
_PLAN = re.compile(r"\b(next step|the next|next,|then we|we(?:'ll| will| need to| have to| want to| can| could| should)|"
                   r"you(?:'ll| will| can| could| should)|will (?:give|let|help|leave|get|tell|show)|in order to|is to|"
                   r"goal|try to|going to)\b", re.I)


def _units_in(rows: List[Dict[str, str]], text: str) -> set:
    out = set()
    for i, r in enumerate(rows):
        if i > 0 and r.get("move") and _said_move(r["move"], text):
            out.add(2 * i - 1)
        if _said_eq(r.get("eq", ""), text):
            out.add(2 * i if i else 0)
    return out


def _units_said(rows: List[Dict[str, str]], text: str, lines: List[Any], var: str) -> set:
    """Which units of this worked problem the step talks about. What the tutor says it is doing now comes
    first; then the step's own board lines; then what it says it is about to do."""
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", str(text or "")) if x.strip()]
    # A question ("How do we get rid of the 7?") comes before the pen moves, like a plan: it never writes.
    asks = lambda x: x.rstrip().endswith("?")  # noqa: E731
    action = set().union(*[_units_in(rows, x) for x in sentences if not _PLAN.search(x) and not asks(x)] or [set()])
    plan = set().union(*[_units_in(rows, x) for x in sentences if _PLAN.search(x) or asks(x)] or [set()])
    out = set()
    try:
        try:
            from lucidpie import math_work as mw  # type: ignore
        except Exception:  # noqa: BLE001
            import math_work as mw  # type: ignore
    except Exception:  # noqa: BLE001
        mw = None
    keys = [_eqkey(r.get("eq", "")) for r in rows]
    for ln in lines:
        t = _text(ln).strip().strip("*=_").strip()
        if "=" not in t:
            continue
        k = _eqkey(t)
        if k in keys:
            j = keys.index(k)
            out.add(2 * j if j else 0)
            continue
        er = mw.solve_steps(t) if mw else None
        # "3x + 7 - 7 = 22 - 7": the move written out on both sides; it simplifies to a row of ours
        if er and len(er) >= 2 and er[1].get("move") in ("combine", "expand") and _eqkey(er[1]["eq"]) in keys[1:]:
            out.add(2 * keys.index(_eqkey(er[1]["eq"])) - 1)
    if action:
        # the step's own board lines may add the line right after what is said (the result of the move)
        return action | {u for u in out if u <= max(action) + 1}
    return out or plan


def _is_this_problem(line: Any, rows: List[Dict[str, str]], var: str) -> bool:
    """A board line that is part of this worked problem (the block writes it, so the line is dropped)."""
    t = _text(line).strip().strip("*=_").strip()
    if "=" not in t or not re.search(rf"(?<![A-Za-z]){re.escape(var)}(?![A-Za-z])", t):
        return False
    if _eqkey(t) in [_eqkey(r.get("eq", "")) for r in rows]:
        return True
    try:
        try:
            from lucidpie import math_work as mw  # type: ignore
        except Exception:  # noqa: BLE001
            import math_work as mw  # type: ignore
        er = mw.solve_steps(t)
    except Exception:  # noqa: BLE001
        er = None
    return bool(er and _canon(er[-1]["eq"]) == _canon(rows[-1]["eq"]))


def _step_words(st: Dict[str, Any]) -> str:
    return " ".join(str(st.get(k) or "") for k in ("narration", "say"))


def _with_result(upto: int, total: int, st: Dict[str, Any]) -> int:
    """A move ("-7 on both sides") is written together with what it leaves ("3x = 15"), the way a person writes
    it: the pen never stops under a half-done move to wait for the next step. Not on a Quick Check step."""
    if upto % 2 == 0 and upto < total and not st.get("check_in"):
        return upto + 1
    return upto


def _start_paced(st: Dict[str, Any], state: Dict[str, Any], rows: List[Dict[str, str]], var: str) -> None:
    """A new worked problem: write the units this step talks about; hold the rest for the steps that say them."""
    total = _solve_units(rows)
    said = _units_said(rows, _step_words(st), st.get("lines") or [], var)
    upto = _with_result(max(said | {0}) + 1, total, st)
    state["solve_n"] = state.get("solve_n", 0) + 1
    if upto >= total:
        st["_math"] = {"type": "solve", "rows": rows}
        state.pop("pending_solve", None)
        state.setdefault("solved_keys", set()).update(_eqkey(r.get("eq", "")) for r in rows[1:])
        return
    sid = f"solve{state['solve_n']}"
    st["_math"] = {"type": "solve", "rows": rows, "id": sid, "upto": upto}
    state["pending_solve"] = {"id": sid, "rows": rows, "shown": upto, "var": var, "waits": 0, "origin": st}


def _continue_paced(st: Dict[str, Any], state: Dict[str, Any], force: bool = False) -> bool:
    """Write the next units of the held worked problem if this step talks about them. True if it wrote some."""
    p = state.get("pending_solve")
    if not p:
        return False
    rows, var, shown, total = p["rows"], p["var"], p["shown"], _solve_units(p["rows"])
    said = {u for u in _units_said(rows, _step_words(st), st.get("lines") or [], var) if u >= shown}
    if not said and not force:
        return False
    upto = total if force else _with_result(max(said) + 1, total, st)
    st["lines"] = [ln for ln in (st.get("lines") or []) if not _is_this_problem(ln, rows, var)]
    st["_math"] = {"type": "solve", "rows": rows, "anchor": p["id"], "from": shown, "upto": upto}
    cue = None if force else _cue_word(rows, shown, upto, str(st.get("narration") or ""))
    if cue is not None:
        st["_math"]["cue_word"] = cue  # the board waits for this word of the narration before writing
        st["_math"]["cue_of"] = len(_spoken(str(st.get("narration") or "")).split())
    p["shown"] = upto
    p["last"] = st
    if upto >= total:
        state.pop("pending_solve", None)
        state.setdefault("solved_keys", set()).update(_eqkey(r.get("eq", "")) for r in rows[1:])
    return True


_EQ_IN_WORDS = re.compile(r"((?:\d+(?:\.\d+)?\s*[a-z]?\b|\b[a-z]\b|[()+\-−*/×÷·]|[ \t])+)=((?:\s|\d+(?:\.\d+)?\s*[a-z]?\b|\b[a-z]\b|[()+\-−*/×÷·])+)")


def _eqs_in_words(text: str) -> List[str]:
    """Equations the tutor says out loud ("Let's solve x/3 + 2 = 7."), as board text."""
    out = []
    for m in _EQ_IN_WORDS.finditer(str(text or "")):
        left, right = m.group(1).strip(), m.group(2).strip().rstrip(".")
        if left and right and re.search(r"\d|[a-z]", left) and re.search(r"\d|[a-z]", right):
            out.append(f"{left} = {right}")
    return out


def _mw():
    try:
        from lucidpie import math_work as mw  # type: ignore
    except Exception:  # noqa: BLE001
        import math_work as mw  # type: ignore
    return mw


def _num(s: str) -> Optional[float]:
    m = re.search(r"-?\d+(?:\.\d+)?(?:/\d+)?", str(s or "").replace("−", "-"))
    if not m:
        return None
    t = m.group(0)
    try:
        if "/" in t:
            a, b = t.split("/")
            return float(a) / float(b)
        return float(t)
    except Exception:  # noqa: BLE001
        return None


def _fix_check_answer(st: Dict[str, Any]) -> bool:
    """A Quick Check that asks to solve an equation gets its answer from the math code, not the model
    (a real lesson marked x = 1 right for 3(2x + 2) - 5 = 4x + 1, whose answer is x = 0)."""
    ci = st.get("check_in")
    if not isinstance(ci, dict):
        return False
    prompt = str(ci.get("prompt") or ci.get("question") or "")
    ans = str(ci.get("answer") or "")
    if not re.search(r"\b(solve|what is|find|value of)\b", prompt, re.I) or _num(ans) is None:
        return False
    mw = _mw()
    sols = []
    for e in _eqs_in_words(prompt):
        rows = mw.solve_steps(e)
        if rows and len(rows) >= 2:
            sols.append(_canon(rows[-1]["eq"]))
    if len(sols) != 1:
        return False
    var, val = sols[0].split(" = ")
    right = _num(val)
    if right is None or abs(_num(ans) - right) < 1e-9:
        return False
    choices = [str(c) for c in (ci.get("choices") or [])]
    good = next((c for c in choices if _num(c) is not None and abs(_num(c) - right) < 1e-9), None)
    if good is not None:
        ci["answer"] = good
    else:
        fixed = re.sub(r"-?\d+(?:\.\d+)?(?:/\d+)?", val, ans.replace("−", "-"), count=1)
        if choices:
            ci["choices"] = [fixed if c == ans else c for c in choices]
        ci["answer"] = fixed
    return True


# ---- Margin glosses: a quick note for a word the student may not know, erased when the tutor moves on ----------
# Kid-friendly, short, and true. (term pattern, label, meaning, what to point at)
GLOSSARY = [
    (r"constants?", "constant", "just a number", "constant"),
    (r"coefficients?", "coefficient", "the number in front", "coefficient"),
    (r"variables?", "variable", "the unknown", "variable"),
    (r"isolat(?:e|es|ed|ing)", "isolate", "get it alone", "variable"),
    (r"inverse operations?", "inverse operation", "the undo move", None),
    (r"like terms", "like terms", "same letter", None),
    (r"distribut(?:e|es|ed|ing)", "distribute", "multiply each part", None),
    (r"numerators?", "numerator", "the top number", None),
    (r"denominators?", "denominator", "the bottom number", None),
    (r"reciprocals?", "reciprocal", "the flipped fraction", None),
    (r"quotients?", "quotient", "a division answer", None),
    (r"exponents?", "exponent", "times it multiplies", None),
    (r"slope", "slope", "rise over run", None),
    (r"y-intercept", "y-intercept", "where it crosses y", None),
    (r"acceleration", "acceleration", "how fast speed changes", None),
    (r"net force", "net force", "all forces added up", None),
    (r"chlorophyll", "chlorophyll", "catches the light", None),
    (r"wavelengths?", "wavelength", "peak to peak", None),
]


def _gloss_target(kind: Optional[str], state: Dict[str, Any]) -> str:
    """The thing on the board a gloss points at ("7" for constant in 3x + 7), or ""."""
    p = state.get("pending_solve") or {}
    rows = p.get("rows") or state.get("last_rows") or []
    if not rows or not kind:
        return ""
    # The row this step's moves act on: the one just above the first unit it writes (a "constant" said while
    # subtracting 7 is the 7 in 3x + 7 = 22, not the 3x = 15 that the step ends on).
    first = state.get("_step_from")
    if first is None:
        first = p.get("shown", 2 * len(rows) - 1)
    i = max(0, min(len(rows) - 1, (int(first) - 1) // 2))
    eq = rows[i].get("eq", "")
    left = eq.split("=")[0]
    var = (re.findall(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", eq) or [""])[0]
    if kind == "variable":
        return var
    if kind == "coefficient":
        m = re.search(r"(\d+(?:\.\d+)?)\s*" + re.escape(var), left) if var else None
        return m.group(1) if m else ""
    if kind == "constant":
        for side in (left, eq.split("=")[-1]):
            m = re.search(r"[+\-−]\s*(\d+(?:\.\d+)?)\s*$", side.strip()) or re.search(r"^\s*(\d+(?:\.\d+)?)\s*[+\-−]", side.strip())
            if m and not re.search(re.escape(m.group(1)) + r"\s*" + re.escape(var or "@"), side):
                return m.group(1)
    return ""


def _parts_of(eq: str) -> List[Dict[str, str]]:
    """The parts of "3x + 7 = 22" a tutor labels when introducing it: coefficient 3, variable x, constant 7."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([a-zA-Z])\s*([+\-−])\s*(\d+(?:\.\d+)?)\s*=\s*-?\d+(?:\.\d+)?\s*$", eq or "")
    if not m:
        return []
    return [{"to": m.group(1), "text": "coefficient"}, {"to": m.group(2), "text": "variable"},
            {"to": m.group(4), "text": "constant"}]


def attach_gloss(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    """At most one margin gloss per step, each word once per lesson, never on a Quick Check step."""
    if st.get("check_in"):
        return
    words = str(st.get("narration") or "")
    used = state.setdefault("glossed", set())
    m = st.get("_math") or {}
    if m.get("id") and not state.get("parts_done") and "parts" not in (state.get("familiar") or ()):
        # Introducing the problem: label its parts under it (erased when the tutor moves on).
        parts = _parts_of((m.get("rows") or [{}])[0].get("eq", ""))
        if parts:
            state["parts_done"] = True
            used.update(p["text"] for p in parts)
            st["_gloss"] = {"parts": parts, "text": "parts"}
            return
    for pat, label, meaning, kind in GLOSSARY:
        if label in used:
            continue
        m = re.search(r"\b" + pat + r"\b", words, re.I)
        if not m:
            continue
        used.add(label)
        g: Dict[str, Any] = {"text": f"{label}: {meaning}", "to": _gloss_target(kind, state)}
        n = len(words[:m.start()].split())
        if n >= 3:
            g["cue_word"] = n
            g["cue_of"] = len(words.split())
        st["_gloss"] = g
        return


# ---- Talk like a tutor at the table, not a textbook ------------------------------------------------------------
# Real tutors (worked-example videos: Khan Academy, etc.) say the move, the reason and the arithmetic aloud; they
# don't pad with "This step is crucial" or repeat the same reminder every step. Those sentences are dropped.
_FILLER = re.compile(
    r"^(?:this|that|it)(?:\s+\w+){0,3}\s+is\s+(?:a\s+|an\s+|very\s+|so\s+|really\s+)?(?:crucial|important|essential|key|"
    r"fundamental|vital|critical)\b|"
    r"\b(?:is|are) (?:a )?fundamental (?:skill|concept)|practice (?:will|makes)|"
    r"^this (?:verification )?step (?:is|helps|allows)|^this (?:process|method) (?:is|allows|helps)|"
    r"^(?:this|that) confirms that our steps|"
    r"^understanding this (?:concept|step|process)|"
    r"^this is where we (?:find|get|see)\b|\bwill help us understand\b|^the next step is to isolate\b", re.I)


def _sentences(text: str) -> List[str]:
    return [x for x in re.split(r"(?<=[.!?])\s+", str(text or "").strip()) if x.strip()]


def trim_talk(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    sents = _sentences(st.get("narration") or "")
    if len(sents) < 2:
        return
    said = state.setdefault("said_keys", [])
    keep = []
    for x in sents:
        k = set(re.findall(r"[a-z0-9]+", x.lower()))
        repeat = len(k) >= 5 and any(len(k & old) / max(1, len(k | old)) >= 0.7 for old in said)
        if (_FILLER.search(x.strip()) or repeat) and len(sents) - (len(sents) - len(keep)) >= 0:
            continue
        keep.append(x)
    if keep and len(keep) < len(sents):
        st["narration"] = " ".join(keep)
    for x in keep:
        said.append(set(re.findall(r"[a-z0-9]+", x.lower())))


def _hide_check_answer(st: Dict[str, Any]) -> int:
    """A Quick Check never shows its own answer on the board while it asks: "3(5) + 7 = 22" becomes
    "3(5) + 7 = ?", and any other line that gives the answer away waits (it is dropped from this step)."""
    ci = st.get("check_in")
    if not isinstance(ci, dict):
        return 0
    ans = str(ci.get("answer") or ci.get("correct") or "").strip()
    ans = re.sub(r"^\s*(?:[A-Da-d][).:]|\(?[A-Da-d]\))\s+", "", ans)
    key = _eqkey(ans)
    prompt = _eqkey(str(ci.get("prompt") or ci.get("question") or ""))
    if not key or len(key) > 40:
        return 0
    pat = re.compile(r"(?<![a-z0-9.])" + re.escape(key) + r"(?![a-z0-9]|\.\d)")
    if pat.search(prompt):
        return 0  # the question itself names it ("Is 22 right?")
    keep, n = [], 0
    for ln in st.get("lines") or []:
        t = _text(ln)
        if not pat.search(_eqkey(t)):
            keep.append(ln)
            continue
        n += 1
        m = re.match(r"^(.*=)\s*([^=]+)$", t)
        if m and _eqkey(m.group(2)) == key and pat.search(_eqkey(m.group(1))) is None:
            q = m.group(1).rstrip() + " ?"
            keep.append(dict(ln, text=q, mark="none") if isinstance(ln, dict) else q)
    st["lines"] = keep
    return n


def _continue_on_check(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    """A Quick Check step still writes the moves it says, but never the line that gives its answer away."""
    p = state.get("pending_solve")
    if not p:
        return
    rows, shown = p["rows"], p["shown"]
    said = {u for u in _units_said(rows, _step_words(st), st.get("lines") or [], p["var"]) if u >= shown}
    if not said:
        return
    probe = dict(st, lines=[{"text": rows[(u + 1) // 2]["eq"] if u % 2 == 0 else rows[(u + 1) // 2].get("move", "")}
                            for u in range(shown, max(said) + 1)])
    before = len(probe["lines"])
    _hide_check_answer(probe)
    upto = max(said) + 1
    if len(probe["lines"]) != before or any(str(x.get("text", "")).endswith("?") for x in probe["lines"]):
        # stop just before the first unit that would show the answer
        for k, u in enumerate(range(shown, max(said) + 1)):
            one = dict(st, lines=[{"text": rows[(u + 1) // 2]["eq"] if u % 2 == 0 else rows[(u + 1) // 2].get("move", "")}])
            _hide_check_answer(one)
            if not one["lines"] or str(one["lines"][0].get("text", "")).endswith("?"):
                upto = u
                break
    if upto <= shown:
        return
    st["lines"] = [ln for ln in (st.get("lines") or []) if not _is_this_problem(ln, rows, p["var"])]
    st["_math"] = {"type": "solve", "rows": rows, "anchor": p["id"], "from": shown, "upto": upto}
    cue = _cue_word(rows, shown, upto, str(st.get("narration") or ""))
    if cue is not None:
        st["_math"]["cue_word"] = cue
        st["_math"]["cue_of"] = len(_spoken(str(st.get("narration") or "")).split())
    p["shown"] = upto
    p["last"] = st
    if upto >= _solve_units(rows):
        state.pop("pending_solve", None)


def flush_paced(state: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """End of a streamed lesson with part of a worked problem still unwritten: a short closing step for it."""
    p = state.get("pending_solve")
    if not p:
        return None
    last = p["rows"][-1]["eq"]
    m = re.match(r"^\s*(\S+)\s*=\s*([A-Za-z])\s*$", last)
    if m:
        last = f"{m.group(2)} = {m.group(1)}"
    st: Dict[str, Any] = {"lines": [], "narration": "So " + last.replace("=", "equals") + "."}
    _continue_paced(st, state, force=True)
    return st


def _attach_math(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    p = state.get("pending_solve")
    if p:
        if _continue_paced(st, state):
            return
        # A new problem (or the lesson moved on twice): the rest of the held one is written now, so the
        # board never keeps half a solution.
        # A line of the held problem itself ("3x = 15", already written with its move) is not a new problem.
        st["lines"] = [ln for ln in (st.get("lines") or []) if not _is_this_problem(ln, p["rows"], p["var"])]
        new_eq = any("=" in _text(ln) and re.search(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", _text(ln))
                     for ln in (st.get("lines") or []))
        p["waits"] += 1
        if new_eq or p["waits"] >= 2:
            _continue_paced(st, state, force=True)
            return
    _attach_math_new(st, state)


def _canon(eq: str) -> str:
    """"7 = m" and "m = 7" are the same result."""
    m = re.match(r"^\s*(\S+)\s*=\s*([A-Za-z])\s*$", eq or "")
    return f"{m.group(2)} = {m.group(1)}" if m else (eq or "")


def _start_from_words(st: Dict[str, Any], state: Dict[str, Any]) -> bool:
    """"Let's solve x/3 + 2 = 7" with nothing written: the problem goes on the board as it is said."""
    words = str(st.get("narration") or "")
    qr = state.get("qc_rows")
    if qr and not any("=" in _text(ln) for ln in (st.get("lines") or [])):
        var = re.findall(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", qr[0]["eq"])[0]
        if {u for u in _units_said(qr, words, [], var) if u > 0}:
            state.pop("qc_rows", None)
            state.setdefault("solved", {})[var] = _canon(qr[-1]["eq"])
            state.setdefault("solved_rows", {})[var] = {_eqkey(r["eq"]) for r in qr}
            _start_paced(st, state, qr, var)
            return True
    if any("=" in _text(ln) for ln in (st.get("lines") or [])) or not re.search(r"\b(solv|equation)", words, re.I):
        return False
    mw = _mw()
    for e in _eqs_in_words(words):
        rows = mw.solve_steps(e)
        if not rows or len(rows) < 2:
            continue
        var = re.findall(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", e)[0]
        if _eqkey(rows[0]["eq"]) in state.setdefault("solved_rows", {}).get(var, set()):
            return False  # a recap of a problem already worked out
        state.setdefault("solved", {})[var] = _canon(rows[-1]["eq"])
        state["solved_rows"][var] = {_eqkey(r["eq"]) for r in rows}
        for r in rows:
            state["seen"].add(_norm(r["eq"]))
        _start_paced(st, state, rows, var)
        return True
    return False


def _attach_math_new(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    if _start_from_words(st, state):
        return
    try:
        try:
            from lucidpie import math_work as mw  # type: ignore
        except Exception:  # noqa: BLE001
            import math_work as mw  # type: ignore
    except Exception:  # noqa: BLE001
        return
    lines = st.get("lines") or []
    for ln in lines:
        tt = _text(ln).strip().strip("*=_").strip()
        if "=" in tt:
            state.setdefault("eqs", []).append(tt)
    for i, ln in enumerate(lines):
        t = _text(ln).strip().strip("*=_").strip()
        rows = mw.solve_steps(t) if "=" in t else None
        solved = state.setdefault("solved", {})
        eqs = state.setdefault("eqs", [])
        am = re.match(r"^\s*([A-Za-z])\s*=\s*(.+)$", t)
        if am and am.group(1) in solved and mw.value_of(am.group(2)) is not None and \
                f"{am.group(1)} = {mw.value_of(am.group(2))}" == solved[am.group(1)]:
            # "x = 15 ÷ 3", "x = 5" after the worked solution: already on the board
            st["lines"] = [x for j, x in enumerate(lines) if j != i]
            return _attach_math_new(st, state)
        if rows and len(rows) >= 2:
            var = re.findall(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])", t)[0]
            seen_rows = state.setdefault("solved_rows", {}).get(var, set())
            if solved.get(var) == _canon(rows[-1]["eq"]) and {_eqkey(r["eq"]) for r in rows[:1] + [r for r in rows[1:2] if r.get("move") in ("combine", "expand")]} & seen_rows:
                # the same equation, a few moves later: it is already worked out on the board
                st["lines"] = [x for j, x in enumerate(lines) if j != i]
                return _attach_math_new(st, state)
            # the tutor wrote the problem earlier and is now part-way through: work it from the start
            # (only when this line really is a later line of that problem, not a new one with the same answer)
            here = {_eqkey(r["eq"]) for r in rows[:1] + [r for r in rows[1:2] if r.get("move") in ("combine", "expand")]}
            for e in eqs:
                er = mw.solve_steps(e)
                if er and _canon(er[-1]["eq"]) == _canon(rows[-1]["eq"]) and er[0]["eq"] != rows[0]["eq"] and \
                        here & {_eqkey(r["eq"]) for r in er[1:]}:
                    rows = er
                    break
            solved[var] = _canon(rows[-1]["eq"])
            state.setdefault("solved_rows", {})[var] = {_eqkey(r["eq"]) for r in rows}
            # the model's own working of the same equation on this step is replaced by the computed one
            keep = [x for j, x in enumerate(lines) if j < i or (j > i and not (
                "=" in _text(x) and re.search(rf"(?<![A-Za-z]){var}(?![A-Za-z])", _text(x))))]
            st["lines"] = keep
            for r in rows:
                state["seen"].add(_norm(r["eq"]))
            _start_paced(st, state, rows, var)
            return
        m = COLUMN.match(t)
        if m and (len(m.group(1)) >= 3 or len(m.group(3)) >= 3 or "." in m.group(1) + m.group(3)):
            work = mw.column_work(m.group(2), m.group(1), m.group(3))
            if work:
                st["lines"] = [x for j, x in enumerate(lines) if j != i]
                st["_math"] = dict(work, type="column")
                return


# ---------------------------------------------------------------------------
# The concrete picture first (concreteness fading): a balance for ax + b = c
# ---------------------------------------------------------------------------

_SCALE_TALK = re.compile(r"\b(balanc\w*|scales?|seesaw|teeter)\b", re.I)
_LEVEL_RULE = re.compile(r"whatever (?:we|you) do to one side", re.I)


def _balance_parts(eq: str) -> Optional[Tuple[int, int, int, str]]:
    m = re.match(r"^\s*(\d*)\s*([a-zA-Z])\s*(?:\+\s*(\d+))?\s*=\s*(\d+)\s*$", eq or "")
    if not m:
        return None
    a, b, c = int(m.group(1) or 1), int(m.group(3) or 0), int(m.group(4))
    if not (1 <= a <= 5 and b < c and (a > 1 or b > 0) and (c - b) % a == 0):
        return None
    return a, b, c, m.group(2)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def add_balance(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    """Before the first equation is written, sketch it as a level balance and say what is on each side; then tie
    the first moves back to it ("that's taking 7 blocks off each side"). Only for the worked example: the
    student's own turn is done with symbols alone (the picture fades)."""
    bal = state.get("balance")
    m = st.get("_math") or {}
    if bal is None and state.get("eq_lesson") and m.get("id") and "balance" in (state.get("familiar") or ()):
        # They've already been walked through the balance: straight to the symbols, with one line saying so.
        state["balance"] = {"done": True}
        _set_narration(st, "You've seen how a balance works, so let's go straight to the symbols. "
                       + str(st.get("narration") or ""))
        return
    if bal is None and state.get("eq_lesson") and m.get("id") and not state.get("balance_off"):
        eq = str((m.get("rows") or [{}])[0].get("eq", ""))
        got = _balance_parts(eq)
        state["balance"] = bal = {"done": True}
        if not got:
            return
        a, b, c, v = got
        bal.update(a=a, b=b, c=c, v=v, moves=0)
        try:
            from lucidpie import board_figures as F  # type: ignore
        except Exception:  # noqa: BLE001
            import board_figures as F  # type: ignore
        fig = F.compile_balance({"a": a, "b": b, "c": c, "var": v})
        left = _plural(a, "bag") + (", each holding the same mystery number, " + v if a > 1 else " holding a mystery number, " + v)
        if b:
            left += f", and {_plural(b, 'block')}"
        # The lesson's opening: what we're doing, then each part of the picture as the pen draws it.
        talk = (f"Let's solve {eq} together. First, a picture: a balance. On the left, {left}. "
                f"On the right, {_plural(c, 'block')}. It's level, so both sides weigh the same, and "
                f"whatever we take off one side, we take off the other.")
        st["_before"] = [{"narration": talk, "say": "Picture it as a balance", "lines": [], "_math": fig,
                          "new_page": bool(st.get("new_page"))}]
        st["new_page"] = False  # the picture and its equation share a page
        bal["named"] = True
        _set_narration(st, re.sub(r"^(?:Let's|We'll|Now,? let's)\s+(?:start\s+(?:by\s+)?)?solv\w*\s+(?:the\s+equation\s+)?",
                                  "Now let's write the same thing in math: ", str(st.get("narration") or ""), count=1))
        # The tutor said the picture; now the board draws it. Drop the spoken-only version from this step.
        sents = re.split(r"(?<=[.!?])\s+", str(st.get("narration") or "").strip())
        kept = [x for x in sents if not (_SCALE_TALK.search(x) or _LEVEL_RULE.search(x))]
        if kept and len(kept) < len(sents):
            _set_narration(st, " ".join(kept))
        return
    if bal and "a" in bal:
        sents = re.split(r"(?<=[.!?])\s+", str(st.get("narration") or "").strip())
        kept = [x for x in sents if not (_LEVEL_RULE.search(x) or (_SCALE_TALK.search(x) and "our balance" not in x
                                                                      and "On the balance" not in x))]
        if kept and len(kept) < len(sents):
            _set_narration(st, " ".join(kept))
        if m.get("id") and not bal.get("named"):
            bal["named"] = True
            _set_narration(st, re.sub(r"^(?:Let's|Let us|We'll|We will|Now,? let's)\s+(?:start\s+(?:by\s+)?)?solv\w*\s+(?:the\s+equation\s+)?",
                                      "Now let's write the same thing in math: ", str(st.get("narration") or ""), count=1))
    if not bal or "a" not in bal or bal.get("moves", 0) >= 2 or st.get("check_in"):
        return
    words = str(st.get("narration") or "")
    a, b, c = bal["a"], bal["b"], bal["c"]
    if b and bal["moves"] == 0 and re.search(r"\b(subtract|take away|minus|remove)\w*\b", words, re.I) and str(b) in words:
        _set_narration(st, words.rstrip() + f" On our balance, that's taking {b} blocks off each side. Still level.")
        bal["moves"] = 1
    elif a > 1 and re.search(r"\bdivid\w*\b|\bsplit\b", words, re.I) and str(a) in words:
        each = (c - b) // a
        _set_narration(st, words.rstrip() + f" On the balance, {c - b} blocks shared by {_plural(a, 'bag')}: "
                                            f"{each} in each bag.")
        bal["moves"] = 2


# Tutors talk, they don't read a textbook aloud (Mayer's personalization principle: conversational words teach
# better than formal ones). Only swaps that keep the meaning exactly.
_CONVERSATIONAL = [
    (r"\bLet us\b", "Let's"), (r"\blet us\b", "let's"),
    (r"\b([Ww]e|[Yy]ou|[Tt]hey) will\b", r"\1'll"), (r"\b([Ww]e|[Yy]ou|[Tt]hey) are\b", r"\1're"),
    (r"\b([Ww]e|[Yy]ou|[Tt]hey) have (found|got|seen|shown|learned)\b", r"\1've \2"),
    (r"\b([Ii]t|[Tt]hat|[Tt]here|[Ww]hat|[Hh]ere) is\b(?!\s*[,.!?])", r"\1's"),
    (r"\b(do|does|is|are|can|did|was|were) not\b", r"\1n't"), (r"\bcann't\b", "can't"),
    (r"\b[Ii]n order to\b", lambda m: "To" if m.group(0)[0] == "I" else "to"),
    (r"\bTo ensure (?:that )?our (?:solution|answer) is correct\b", "To check our answer"),
    (r"\b([Ee])liminate\b", lambda m: "Get rid of" if m.group(1) == "E" else "get rid of"),
    (r"\b([Uu])tiliz(e|es|ing)\b", lambda m: m.group(1).replace("U", "U").replace("u", "u") + "s" + {"e": "e", "es": "es", "ing": "ing"}[m.group(2)]),
    (r"\bIt is important to (?:note|remember) that\s+(\w)", lambda m: m.group(1).upper()),
]


def conversational(text: str) -> str:
    out = text
    for pat, rep in _CONVERSATIONAL:
        out = re.sub(pat, rep, out)
    return out


_ASKED = re.compile(r"\?")


def _ask_first(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    """Expert tutors ask before they tell (the Socratic move in Lepper's INSPIRE study; math tutoring is mostly
    leading questions). Before each move of the worked example, Graham asks what's in the way, then answers it.
    The student's own turn is left alone."""
    rows = state.get("eq_rows") or []
    asked = state.setdefault("asked_moves", 0)
    if st.get("check_in") or asked >= len(rows) - 1 or state.get("qc_rows_used"):
        return
    words = str(st.get("narration") or "")
    if _ASKED.search(words.split(".")[0] if words else ""):
        return
    row = rows[asked + 1] if asked + 1 < len(rows) else {}
    mv = str(row.get("move") or "").strip()
    prev = str(rows[asked].get("eq") or "")
    m = re.match(r"^([-+−÷×*/])\s*(\d+(?:\.\d+)?)$", mv)
    if not m:
        return
    op, n = m.group(1), m.group(2)
    if not re.search(r"(?<![0-9.])" + re.escape(n) + r"(?![0-9])", words):
        return
    var = (re.search(r"[a-zA-Z]", prev) or [None])[0] if prev else None
    if not var:
        return
    verb = {"-": "subtract", "−": "subtract", "+": "add", "÷": "divid", "/": "divid"}.get(op, "multipl")
    answered = re.search(r"\b" + verb, words, re.I)
    if op in "-−":
        q = f"What's in the way of getting {var} alone? The plus {n}."
    elif op == "+":
        q = f"What's in the way of getting {var} alone? The minus {n}."
    elif op in "÷/":
        q = f"{n}{var} means {n} times {var}. How do we undo times {n}?" + ("" if answered else f" We divide by {n}.")
    else:
        q = f"Right now {var} is divided by {n}. How do we undo that?" + ("" if answered else f" We multiply by {n}.")
    sents = _sentences(words)
    lead = []
    if sents and re.match(r"^(?:Now|So)?,?\s*(?:we (?:now )?have|we're left with|that leaves)\b", sents[0], re.I):
        lead, sents = [sents[0]], sents[1:]  # "Now we have 3x = 15." says where we are: it goes before the question
    if sents and re.match(r"^(?:First|Next|Now|Then)\b", sents[0]) and \
            not re.search(r"(?<![0-9.])" + re.escape(n) + r"(?![0-9])", sents[0]):
        sents = sents[1:]  # "First, we need to get rid of the constant." is what the question just asked
    ING = {"subtracting": "subtract", "adding": "add", "dividing": "divide", "multiplying": "multiply",
           "taking": "take", "removing": "remove"}
    if sents:
        sents[0] = re.sub(r"^(?:We|we) can do (?:this|that) by (\w+ing)\b",
                          lambda mm: "So we " + ING.get(mm.group(1).lower(), mm.group(1)), sents[0])
        sents[0] = re.sub(r"^To do (?:this|that), we (?:need to|have to|can|will|'ll)\s+", "So we ", sents[0])
    if sents and q.endswith("?"):
        sents[0] = re.sub(r"^So we ", "We ", sents[0])  # the answer to the question just asked
    _set_narration(st, " ".join(lead + [q] + sents))
    state["asked_moves"] = asked + 1


def _set_narration(st: Dict[str, Any], new: str) -> None:
    """Change what the tutor says after the board was already told which word to wait for: move each cue to the
    same words in the new sentence (or drop it, so the pen simply starts with the voice)."""
    old = str(st.get("narration") or "")
    for key, tok in (("_math", _spoken), ("_gloss", lambda t: t)):
        h = st.get(key)
        if not isinstance(h, dict) or not isinstance(h.get("cue_word"), int):
            continue
        ow, nw = tok(old).split(), tok(new).split()
        k, idx = h["cue_word"], None
        for n in (3, 2, 1):
            ph = [w.lower() for w in ow[k:k + n]]
            if len(ph) < n:
                continue
            hits = [i for i in range(len(nw) - n + 1) if [w.lower() for w in nw[i:i + n]] == ph]
            if hits:
                want = k + (len(nw) - len(ow))
                idx = min(hits, key=lambda i: abs(i - want))
                break
        if idx is None:
            h.pop("cue_word", None)
            h.pop("cue_of", None)
        else:
            h["cue_word"], h["cue_of"] = idx, len(nw)
    st["narration"] = new


# ---------------------------------------------------------------------------
# Say it before, while, or after writing it
# ---------------------------------------------------------------------------
# How tutors time talk and ink (Mayer's temporal contiguity: words and the marks they describe together):
#   BEFORE the pen moves: the question ("What's in the way of x?") and where we are ("Now we have 3x = 15").
#   WHILE it writes: the move as it goes down ("subtract 7 from both sides") and the result as it is written
#     ("that leaves 3x = 15"). Each part of the working waits for its own words.
#   AFTER, with the pen at rest: the why, the picture link ("that's 7 blocks off each side"), the sense check.

_RESULT_SAID = r"(?:is|equals|=|gives(?: us)?|leaves(?: us)?(?: with)?|makes|we get|get|left with)\s+"


def _result_pos(row: Dict[str, str], text: str, after: int) -> Optional[int]:
    """Where the tutor says what a move leaves: "3x = 15" itself, or the arithmetic ("22 minus 7 is 15")."""
    p = _eq_pos(row.get("eq", ""), text)
    if p is not None:
        return p
    rhs = str(row.get("eq", "")).split("=")[-1].strip()
    if not re.fullmatch(r"-?\d+(?:\.\d+)?", rhs):
        return None
    t = _spoken(text)
    m = re.compile(_RESULT_SAID + re.escape(rhs) + r"(?![0-9]|\.\d)").search(t, after)
    return m.start() if m else None


def pace_solve_talk(st: Dict[str, Any]) -> None:
    m = st.get("_math")
    if not isinstance(m, dict) or m.get("type") != "solve" or st.get("check_in"):
        return
    rows = m.get("rows") or []
    lo = int(m.get("from") or 0)
    hi = int(m["upto"]) if m.get("upto") is not None else 2 * len(rows) - 1
    # Questions are asked before the pen moves: their words never cue ink (masked, word count kept).
    mask = lambda x: re.sub(r"[^\s.!?]*[^.!?]*\?", lambda q: re.sub(r"[^\s?]", "_", q.group(0)), x)  # noqa: E731
    text = mask(str(st.get("narration") or ""))
    # The result of a move this step writes is said as it goes down: add "That leaves 3x = 15." right after the
    # sentence that makes the move, when the tutor never says it.
    for u in range(max(lo, 1), hi):
        if u % 2 or u == 0:
            continue
        row = rows[u // 2]
        mp = _move_pos(row.get("move", ""), text) if (u - 1) >= lo else None
        if _result_pos(row, text, mp or 0) is not None or mp is None:
            continue
        t = _spoken(text)
        cut = re.search(r"[.!?](?:\s|$)", t[mp:])
        sents = re.split(r"(?<=[.!?])\s+", text.strip())
        # the sentence holding the move, counted in the original text
        acc, k = 0, 0
        for k, x in enumerate(sents):
            acc += len(_spoken(x)) + 1
            if acc > mp:
                break
        # "Subtract 5, then divide by 3." says two moves in one breath: no result squeezed in between.
        others = [_move_pos(rows[(v + 1) // 2].get("move", ""), sents[k]) for v in range(lo, hi) if v % 2 and v != u - 1]
        if any(o is not None for o in others):
            continue
        eq = str(row.get("eq", "")).strip()
        real = re.split(r"(?<=[.!?])\s+", str(st.get("narration") or "").strip())
        if len(real) == len(sents):
            real.insert(k + 1, f"That leaves {eq}.")
            _set_narration(st, " ".join(real))
        text = mask(str(st.get("narration") or ""))
    # Each part waits for its own words.
    t = _spoken(text)
    cues: Dict[str, int] = {}
    last = 0
    for u in range(lo, hi):
        i = (u + 1) // 2
        if u % 2:
            p = _move_pos(rows[i].get("move", ""), text)
        else:
            p = _result_pos(rows[i], text, last) if u else _eq_pos(rows[0].get("eq", ""), text)
        if p is None:
            continue
        w = len(t[:p].split())
        if cues and w < max(cues.values()):
            continue  # said before the part ahead of it: it just follows that part (the pen writes in order)
        last = p
        if w >= 3:
            cues[str(u)] = w
    if cues:
        m["unit_cues"] = cues
        m["cue_of"] = len(t.split())
        m.pop("cue_word", None)  # the parts carry their own cues now


# ---------------------------------------------------------------------------
# A beat between ideas
# ---------------------------------------------------------------------------
# Tutors don't rush from one thing to the next: they let an answer land, and pause before something new
# (the student's turn, a check, a recap, a fresh page). "beat" is the quiet, in seconds, before the step's voice
# and pen start. Within a step, a question gets its own think time in the voice itself (deepinfra_tts).

_NEW_PART = re.compile(r"^\s*(?:your turn|now (?:it's )?your turn|let's check|to check|now,? let's check|quick check|"
                       r"let's try (?:one|another|a)|now let's try|try this|to recap|let's recap|in summary|so,? to sum up|"
                       r"here's the big idea|the big idea|now,? let's (?:look at|move on|see what)|next,? let's look)", re.I)


def set_beat(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    words = str(st.get("narration") or "")
    beat = 0.0
    prev = state.get("_prev_end") or ""
    if _NEW_PART.search(words) or st.get("new_page"):
        beat = 1.2            # something new starts: a breath first
    elif prev == "answer":
        beat = 1.0            # the answer was just circled: let it land
    elif prev == "question":
        beat = 0.8            # the last step ended on a question: a moment to think
    else:
        beat = 0.4            # a breath between sentences of thought, never a run-on
    if beat and state.get("_steps_seen"):
        st["beat"] = beat
    m = st.get("_math") or {}
    rows = m.get("rows") or []
    hi = int(m["upto"]) if m.get("upto") is not None else (2 * len(rows) - 1 if rows else 0)
    wrote_answer = bool(rows) and hi >= 2 * len(rows) - 1 and any(r.get("answer") for r in rows[-1:])
    # After a Quick Check the student has already stopped to answer: no extra wait for that.
    state["_prev_end"] = "answer" if wrote_answer else ("question" if words.rstrip().endswith("?")
                                                         and not st.get("check_in") else "")
    state["_steps_seen"] = state.get("_steps_seen", 0) + 1


# ---------------------------------------------------------------------------
# A recap says it once, short
# ---------------------------------------------------------------------------
# A tutor's recap points back at the work already on the board ("subtract, divide, check"); it doesn't copy the
# working out again, and it doesn't write the same list twice (as lines and again as boxes).

_RECAP = re.compile(r"\b(recap|summar\w*|to review|let's review|review the steps|the steps (?:we|were|are)|"
                    r"in short|remember the steps|what we did|steps we took)\b", re.I)
_NUMBERED = re.compile(r"^\s*(?:\d+[.)]|step\s*\d+\s*[:.)-])\s*", re.I)


def _eq_keys_in(text: str) -> List[str]:
    out = []
    for part in re.split(r"[:;]", str(text or "")):
        part = re.sub(r"^\s*(?:\d+[.)]|step\s*\d+\s*[:.)-])", "", part, flags=re.I).strip().strip("*_✓✔ ")
        if "=" in part and re.search(r"\d|[a-z]", part, re.I):
            out.append(_eqkey(part))
    return out


def recap_once(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    lines = st.get("lines") or []
    for ln in lines:  # every equation on the board so far, so a later recap can tell what it repeats
        state.setdefault("board_eqs", set()).update(_eq_keys_in(_text(ln)))
    words = str(st.get("narration") or "") + " " + str(st.get("say") or "")
    numbered = sum(1 for ln in lines if _NUMBERED.match(_text(ln)))
    if not (_RECAP.search(words) or numbered >= 2):
        _remember_board(st, state)
        return
    seen = set(state.get("board_eqs_before") or set()) | set(state.get("solved_keys") or set())
    for rows in (state.get("solved_rows") or {}).values():
        seen |= set(rows)
    for key in ("eq_rows", "last_rows"):
        seen |= {_eqkey(r.get("eq", "")) for r in (state.get(key) or []) if isinstance(r, dict)}
    keep = []
    for ln in lines:
        keys = _eq_keys_in(_text(ln))
        # a line that only copies working already written ("2. Subtract 7: 3x = 15") goes
        if keys and all(k in seen for k in keys):
            continue
        keep.append(ln)
    vis = st.get("visual")
    boxes = []
    if isinstance(vis, dict) and vis.get("type") in ("flow", "steps", "process", "chain"):
        boxes = [str(b.get("text") if isinstance(b, dict) else b) for b in (vis.get("boxes") or vis.get("steps") or [])]
    if boxes:
        # One representation: the boxes repeat the list (or the working) when most of them say what is already
        # written or already said in a line here.
        written = " ".join(_text(ln) for ln in keep).lower()
        dup = sum(1 for b in boxes if (all(k in seen for k in _eq_keys_in(b)) and _eq_keys_in(b))
                  or re.sub(r"[^a-z]", "", b.lower().split(":")[0]) in re.sub(r"[^a-z]", "", written))
        if keep and dup * 2 >= len(boxes):
            st["visual"] = None
    st["lines"] = keep
    _remember_board(st, state)


def _remember_board(st: Dict[str, Any], state: Dict[str, Any]) -> None:
    state["board_eqs_before"] = set(state.get("board_eqs") or set())
    m = st.get("_math") or {}
    for r in (m.get("rows") or []):
        state["board_eqs_before"].add(_eqkey(r.get("eq", "")))


# ---------------------------------------------------------------------------
# Never point at a picture that isn't there
# ---------------------------------------------------------------------------
# A comparison in words is good teaching ("think of it like a highway"). Telling the student to look at a drawing
# the board doesn't have is not: "as you can see in the diagram" goes, and "picture a ..." becomes "think of a ...".

_LOOK = re.compile(r"[^.!?]*\b(?:as you can see|you can see (?:here|on the board|in the (?:diagram|picture|drawing))|"
                   r"(?:look|looking) at (?:the|this|our) (?:diagram|picture|drawing|sketch|image)|"
                   r"in (?:the|this|our) (?:diagram|picture|drawing|sketch|image)(?: (?:here|above|below))?)\b[^.!?]*[.!?]\s*", re.I)


def no_phantom_picture(text: str, drop_looks: bool = True) -> str:
    out = re.sub(r"\b([Pp])icture (?=(?:a|an|this|it|yourself|that)\b)", lambda m: "Think of " if m.group(1) == "P" else "think of ", text)
    out = re.sub(r"\b([Vv])isuali[sz]e (?=(?:a|an|this|it|yourself|that)\b)", lambda m: "Imagine " if m.group(1) == "V" else "imagine ", out)
    if not drop_looks:
        return out
    dropped = re.sub(r"([.!?])(?=[A-Z])", r"\1 ", _LOOK.sub("", out)).strip()
    return dropped if len(dropped) >= 20 else out
