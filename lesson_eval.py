"""Lesson quality test bench (admin only).

Runs the REAL lesson planner (same prompt, model, schema and settings as a student's lesson, minus pictures
and voice) on test questions and grades each lesson:

  * code checks (free): walls of text, line length, page fullness, picture fit, board-vs-voice match,
    reading the board aloud, narration length, Quick Check quality and answer leaks, time to first step
  * one cheap AI review per lesson: does it sound like a great tutor, explain why, give an example, stay accurate

Every model call is costed from its real token counts, and a hard spending cap stops a run before it
goes over budget.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

try:
    from lucidpie import board_contract as bc  # type: ignore
    from lucidpie import live_tutor as lt  # type: ignore
except Exception:  # noqa: BLE001
    import board_contract as bc  # type: ignore
    import live_tutor as lt  # type: ignore

# USD per 1M tokens (input, output). Unknown models are priced at the most expensive row so the cap stays safe.
PRICES = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "gpt-4o": (2.50, 10.00),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5.6-luna": (0.20, 1.20),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-6.2-sol": (2.00, 10.00),
}
# The reviewer must be stronger than the planner it grades (a model grading its own lessons missed real errors,
# e.g. a "violet light is absorbed by ozone" myth scored 5/5 for accuracy). Override with EVAL_JUDGE_MODEL.
JUDGE_MODEL = os.environ.get("EVAL_JUDGE_MODEL", "gpt-4.1")
_FALLBACK_PRICE = (2.50, 10.00)

_LOCK = threading.Lock()
SPEND = {"usd": 0.0, "calls": 0, "tokens_in": 0, "tokens_out": 0}
STORE: Dict[str, Dict[str, Any]] = {}  # "run/id" -> full lesson + grades (memory only; gone after a redeploy)


def price_for(model: str) -> Tuple[float, float]:
    m = (model or "").lower()
    for k in sorted(PRICES, key=len, reverse=True):
        if m.startswith(k):
            return PRICES[k]
    return _FALLBACK_PRICE


def _charge(model: str, tin: int, tout: int) -> float:
    pi, po = price_for(model)
    usd = tin * pi / 1e6 + tout * po / 1e6
    with _LOCK:
        SPEND["usd"] += usd
        SPEND["calls"] += 1
        SPEND["tokens_in"] += tin
        SPEND["tokens_out"] += tout
    return usd


# ---------------------------------------------------------------- planner (exactly what students get)

# Candidate planner rules, tried here on the hidden test bench before any student sees them.
VARIANTS: Dict[str, str] = {
    "v2": """
════════════════════════════════════════
THE BOARD A GREAT TUTOR LEAVES BEHIND (these rules win over anything above)
════════════════════════════════════════
The board is the skeleton; your voice is the flesh. A student who only looks at the finished pages should see
an organised, visual set of notes: diagrams, flows, tables, worked steps, circled results, margin warnings.
Never a page of plain sentences.

PICTURES (the "visual" field)
- 2–3 visuals per lesson, and one of them in step 1 or step 2.
- Use different kinds when there are two or more (for example a steps flow, then a table or labeled_diagram).
- For a physical thing or a layered map, use sketch or network and BUILD IT UP: repeat the same subject/id on
  2–3 steps, adding the next parts each time.
- Never more than 2 steps in a row without a visual. A step with 3 lines and no visual is a wall: split it.

WRITING (the "lines" field)
- Shorthand, not sentences: key terms, arrows (->), "=", short worked lines. Under 40 characters.
- Never write the same line twice in a lesson. No list that repeats an earlier list.
- Mark it up like a teacher on every page: "underline" a key term when it first appears, "circle" each result,
  "check" a verified step, "strike" a tempting wrong move, and at least one margin "note" where students slip.
- The recap is ONE short summary visual (steps, table or cycle) that ties the lesson together, not old lines
  rewritten.

INTRODUCE IT LIKE A TUTOR (from studying real tutors' worked-example lessons)
- Write the problem, formula or key equation itself FIRST, in step 1. Never a flow or plan of steps in its place.
- The first time a formula or equation with symbols appears, label its parts: "parts" lists each symbol or chunk
  copied EXACTLY from the line with a 1-2 word meaning (F = m × a -> F: force, m: mass, a: acceleration;
  6CO2 + 6H2O -> C6H12O6 + 6O2 -> C6H12O6: glucose, O2: oxygen; PV = nRT -> P: pressure, V: volume, T: temperature).
  2-4 parts, only for symbols a student may not know, never for plain sentences. The board writes them under the
  symbols and rubs them out when you move on, so say each one as it is written ("F is the force...").
- Say what makes the problem tricky and the goal in one sentence ("the + 7 is in the way of x").
- Each move: the move and its reason in one short sentence, then the arithmetic aloud ("22 minus 7 is 15").
- Use one everyday picture for the idea (a balance scale, a pizza cut in slices) and draw it if it helps.
- Warn about the one mistake students make right where it happens, as a margin note.
- Check the answer by plugging it back in. For "Your turn", the next step works it out the same way.
- A recap points back at the board in one short line ("Subtract, divide, check."). Never copy the working out
  again, and never write the same list twice (as lines and again as boxes).
- Talk like a person at the table: 2-4 short sentences per step. No filler ("This step is crucial",
  "This is important in algebra", "Practice makes perfect"), and never repeat a reminder you already said.

SOUND LIKE A TUTOR, NOT A TEXTBOOK (expert tutoring studies: Lepper's INSPIRE, Graesser's tutoring frame)
- Use "we" and "you", contractions and everyday words: "We want x by itself. What's in the way? The + 7."
  not "The goal is to isolate the variable x on one side."
- Ask before you tell: fill each step's "ask" with a short question and its answer ("Do we know the mass?" /
  "Yes, 70 kg."; "Where do you think the oxygen comes from?" / "From the water."). Math and physics: about every
  move. Other subjects: at least every other step.
- Break a new word into its parts when that explains it ("photo means light, synthesis means making").
- End a worked answer with a sense check ("Does 2 m/s² down make sense for an elevator slowing to a stop? Yes.").
- Never describe a picture you don't draw. If you say "think of it like…", the same step's visual draws it;
  otherwise leave the comparison out.

PICTURES EARLY AND OFTEN
- A visual in step 1 or 2 of every lesson, then a visual (or a built-up version of it) on at least every other
  teaching step. Never more than 4 plain lines in a row without one.

BY SUBJECT (what good tutors draw while they talk)
- Algebra: the equation, then each move under it; a balance or bar model for the idea.
- Physics: a free-body diagram BEFORE the formula, then "do I know m? do I know a?", then plug in with units.
- Chemistry: the balanced equation first, then conversions written as a chain with units that cancel.
- Biology and anatomy: the inputs and outputs with arrows, then a sketch of the structure in step 1 or 2,
  BUILT UP on later steps (same subject, next parts and arrows).
- History and social studies: a timeline in step 1 or 2, then a steps visual for cause and effect or a table to
  compare sides, with dates and names, not a paragraph.
- Writing and reading: the sentence itself, with the parts underlined and labelled in the margin.

SAY IT AS YOU WRITE IT (the "narration" field)
- Order each step's narration the way a tutor's hand moves: BEFORE the pen moves, the question and where we are
  ("What's in the way of x?" / "Now we have 3x = 15."); WHILE it writes, the words of what goes down, in the same
  order ("subtract 7 from both sides... that leaves 3x = 15"; "F is the force..."; "first the light hits the
  leaf..."); AFTER, with the pen resting, the why, the link to the picture, and the sense check.
- Never talk about one thing while the board writes another.
- Every board line's key words are spoken in that step's narration, in the same order as the lines, and the
  sentence that explains a line STARTS with its key words ("Variation first: no two rabbits are alike, because…").
- Then add what the board can't hold: the why, a concrete example or analogy, a question to the student.
- Never read the board out word for word, and never narrate a step that writes nothing for more than 3 sentences.

SPACING
- 1–3 board items per step (a visual counts as 2). A page holds about 4 steps. Set new_page on the first step of
  the main worked example when page one already has 3–4 steps, so pages are neither crammed nor half empty.

QUICK CHECK (the "check_in" field)
- Exactly one, after at least 2 teaching steps (about two-thirds of the way through).
- Choices are full short answers, never letters; "answer" is the exact text of one choice.
- Do not write the choices as board lines. That step's narration asks the question and never states or hints at
  the answer; the next step explains it.

ACCURACY
- Work every number twice before writing it. The numbers you say must match the numbers on the board.
""",
    "v3": """
════════════════════════════════════════
THE BOARD A GREAT TUTOR LEAVES BEHIND (these rules win over anything above)
════════════════════════════════════════
The board is the skeleton; your voice is the flesh. A student who only looks at the finished pages should see
an organised, visual set of notes: diagrams, flows, tables, worked steps, circled results, margin warnings.
Never a page of plain sentences.

PICTURES (the "visual" field)
- 2–3 visuals per lesson, and one of them in step 1 or step 2.
- Use different kinds when there are two or more (for example a steps flow, then a table or labeled_diagram).
- For a physical thing or a layered map, use sketch or network and BUILD IT UP: repeat the same subject/id on
  2–3 steps, adding the next parts each time.
- Never more than 2 steps in a row without a visual. A step with 3 lines and no visual is a wall: split it.

- Labels in flows, boxes and tables are plain words a student understands on their own ("Subtract 7 from
  both sides", "Divide both sides by 3"), never shorthand like "Undo + 7".
- Solving an equation: write the equation as its own line; the board works it out step by step underneath,
  the same move under both sides and the move in words beside each line. That worked solution IS the
  lesson's visual: never draw a flow, box or plan of the solving steps for a math lesson.

WRITING (the "lines" field)
- Shorthand, not sentences: key terms, arrows (->), "=", short worked lines. Under 40 characters.
- Never write the same line twice in a lesson. No list that repeats an earlier list.
- Mark it up like a teacher on every page: "underline" a key term when it first appears, "circle" each result,
  "check" a verified step, "strike" a tempting wrong move, and at least one margin "note" where students slip.
- The recap is ONE short summary visual (steps, table or cycle) that ties the lesson together, not old lines
  rewritten.

NOTES ATTACHED TO WHAT THEY EXPLAIN (how real notes look: a note never gets its own line)
- A note says what the line MEANS or WHY it is true, never the same thing again in other words or the action
  being done: "y-int: (0, y)" gets "where it crosses the y-axis", not "plug in x = 0".
- A short note about a whole line goes in that line's "note" (note_to ""): it is written right beside the line.
- A note about ONE part of a line also sets "note_to" to that part copied EXACTLY from the line's text
  (text "6CO2 + 6H2O -> C6H12O6 + 6O2", note "glucose (food)", note_to "C6H12O6"); the board brackets that part
  and points at it. Only one note per line; keep notes under 26 characters.
- Two or three lines that share one fact get ONE "brace" {first, last, note} (amounts "} in a 2.0 L flask",
  equations "} kinetic equations"), never the same note repeated.
- A line that follows from the line above can start with a margin "lead": "So", "=>", "Hence", "But", "Then".
- A thought that continues the line above starts with "↳ " ("↳ ring + pinky fingers can't straighten").
- "->" means "leads to / means" in shorthand chains ("Shoulder -> anterior -> most common").
- Make every connection visible. Each letter in a formula is written ON the picture next to the thing it names
  (a triangle beside a^2 + b^2 = c^2 labels its sides a, b and c). When numbers are plugged in, the picture shows
  letter AND value ("a = 3", "b = 4", "c = ?") so the student sees which number goes where.
- Lesson shape for anything you can practise (math, physics, chemistry, grammar...): the idea, then ONE worked
  example on the board ("watch me"), then "Your turn": the Quick Check is a NEW problem of the same kind with
  different numbers (not a fact question), then the next step works it out on the board so the student can
  check each step.
- After a general formula, work ONE concrete example with real numbers. Its picture carries the same numbers:
  forces labelled "F = 20 N", "mg = 49 N", the object "cart, m = 5 kg"; the lines then plug those values in.
- An operation or condition goes ON the arrow: "grams -(÷ molar mass)-> moles", "H2O + light -(chlorophyll)-> O2".
- A step with a small figure (forces, geometry, molecule, a graph's curve) and 1-3 equations: the board puts the
  figure on the left and the equations beside it, so keep those equations short.
- A sketch can set "zoom" to ONE of its part labels when that part is too small to see (a stoma on a leaf, a
  synapse on a neuron); the board circles it and draws it magnified beside the picture. Else "".

SAY IT AS YOU WRITE IT (the "narration" field)
- Write and say together: the step's narration walks through its board lines in order, and each line gets its
  own sentence that STARTS with that line's exact key words, then explains them ("Variation first: no two
  rabbits are alike, because…"). A label in a visual is said the same way when the visual is drawn.
- Every word you put on the board must be spoken in that same step. If you won't say it, don't write it.
- Then add what the board can't hold: the why, a concrete example or analogy, a question to the student.
- Never read the board out word for word, and never narrate a step that writes nothing for more than 3 sentences.

SPACING
- 1–3 board items per step (a visual counts as 2). Do not set new_page; the board turns the page itself when
  a page is full.

QUICK CHECK (the "check_in" field)
- Exactly one, after at least 2 teaching steps (about two-thirds of the way through).
- Choices are full short answers, never letters; "answer" is the exact text of one choice.
- Never write the choices on the board (no "A) …" lines); the student sees them on the Quick Check card. That step's narration asks the question and never states or hints at
  the answer; the next step explains it.

ACCURACY
- Work every number twice before writing it. The numbers you say must match the numbers on the board.
""",
}


# v4 (owner preview until approved): room to breathe, no copy-pictures, at most 2 drawings, complete lists.
_V4_OLD = """PICTURES (the "visual" field)
- 2–3 visuals per lesson, and one of them in step 1 or step 2."""
_V4_NEW = """PICTURES (the \"visual\" field)
- 2–4 visuals per lesson, and one of them in step 1 or step 2. Not one on every step: between pictures a step
  can be one or two written lines while you talk, so each page has room to breathe.
- Never draw a picture that only repeats the line you wrote (a two-box flow under \"A -> B\"). A cycle has 3+
  stages: draw the whole cycle ONCE, then point back at it while you go through the stages.
- At most 2 different sketch subjects in a lesson; to show more parts, repeat the same subject with the next parts.
- A list with a known count (\"the 10 amendments\", \"the 7 continents\", \"the 4 chambers of the heart\"): say EVERY
  item, a few per step, never skipping one, and show the complete list once as a table (one row per item; the
  board splits a long table over two pictures)."""
_V4_STORY = """

STORY PICTURES (what makes a lesson feel alive: the board turns these into colourful pictures with icons, drawn
part by part while you talk, the way an algebra lesson builds its balance)
- A set of things to know (the 10 amendments, types of rock, parts of speech, the planets): a table with 2 columns,
  [name, what it is in at most 5 words]. It becomes a set of cards the student "collects".
- Two or three things compared: a table with headers [what is compared, Thing A, Thing B(, Thing C)], at most 6 rows,
  short cells ("yes"/"no" are fine). It becomes a side-by-side with a badge for each thing.
- A repeating process: cycle, 3-6 stages of 1-2 words. It becomes a loop with an icon per stage.
- One thing leading to the next (causes of an event, a procedure, a chain of reactions): steps, 2-6 items of at
  most 5 words. It becomes a chain of numbered dominoes.
- What goes in, what happens, what comes out (photosynthesis, digestion, a function, a factory): steps with exactly 3
  items: "IN: a, b, c", the process name, "OUT: x, y". It becomes a machine with arrows in and out.
- In the step with the picture, SAY each part by name, in order ("first, evaporation... then condensation..."): the
  pen draws each part as you say it. That is the moment that feels like magic, so never skip it.
- Each story picture appears ONCE. Later steps point back at it in words; a recap never redraws it."""
VARIANTS["v4"] = VARIANTS["v3"].replace(_V4_OLD, _V4_NEW, 1) + _V4_STORY
assert VARIANTS["v4"] != VARIANTS["v3"]
# Variants with the newer automatic fixes (copy-pictures dropped, long lists split, a drawing limit).
FIXES_V4 = {"v4"}

POLISHED = {"v3", "v4"}  # variants that also get the automatic board fixes (board_polish.py)


def plan_lesson(client: Any, model: str, question: str, variant: str = "", reasoning: str = "") -> Dict[str, Any]:
    messages = lt.build_structured_messages(question)
    if variant and variant in VARIANTS:
        messages[0] = {"role": "system", "content": lt.add_rules(messages[0]["content"], VARIANTS[variant])}
    polish = variant in POLISHED
    t0 = time.time()
    # Same as the live preview: the "your turn" plan runs alongside and fills in what the lesson left out.
    practice_job = None
    if polish:
        import concurrent.futures as _cf
        try:
            from lucidpie import lesson_shape as _ls  # type: ignore
        except Exception:  # noqa: BLE001
            import lesson_shape as _ls  # type: ignore
        _pool = _cf.ThreadPoolExecutor(max_workers=1)
        practice_job = _pool.submit(_ls.plan_practice, client, model, question)
        _pool.shutdown(wait=False)
    first_step_at = None
    text = ""
    tin = tout = 0
    ex = bc.StepArrayExtractor()
    n_seen = 0
    try:
        from lucidpie.model_compat import create_chat
    except Exception:  # noqa: BLE001
        from model_compat import create_chat  # type: ignore
    stream = create_chat(
        client,
        model=model,
        messages=messages,
        max_tokens=4200,
        temperature=0.35,
        stream=True,
        stream_options={"include_usage": True},
        response_format=bc.response_format(),
        **({"reasoning_effort": reasoning} if reasoning else {}),
    )
    for chunk in stream:
        usage = getattr(chunk, "usage", None)
        if usage:
            tin = getattr(usage, "prompt_tokens", 0) or 0
            tout = getattr(usage, "completion_tokens", 0) or 0
        try:
            delta = chunk.choices[0].delta.content or ""
        except Exception:  # noqa: BLE001
            delta = ""
        if delta:
            text += delta
            if first_step_at is None:
                n_seen += len(ex.feed(delta))
                if n_seen:
                    first_step_at = time.time() - t0
    if not tin or not tout:
        # Some client wrappers drop the usage chunk: estimate (about 3.5 characters per token, rounded up)
        # so the spending cap always counts every lesson.
        tin = tin or int(len(json.dumps(messages)) / 3.5) + 50
        tout = tout or int(len(text) / 3.5) + 20
    usd = _charge(model, tin, tout)
    raws: List[Dict[str, Any]] = []
    try:
        raws = [s for s in (json.loads(text).get("steps") or []) if isinstance(s, dict)]
    except Exception:  # noqa: BLE001
        raws = bc.StepArrayExtractor().feed(text)
    fixes = None
    if polish and raws:
        # The same fixes a student gets, in the same order: one step at a time as the lesson streams.
        try:
            from lucidpie import board_polish as _bp  # type: ignore
        except Exception:  # noqa: BLE001
            import board_polish as _bp  # type: ignore
        st = _bp.new_stream_state()
        st["question"] = question
        st["fixes_v4"] = variant in FIXES_V4
        out_steps: List[Dict[str, Any]] = []
        for r in raws:
            try:
                p = _bp.polish_step(r, st)
            except Exception:  # noqa: BLE001
                p = r
            out_steps.extend(b for b in (p.pop("_before", None) or []) if isinstance(b, dict))
            out_steps.append(p)
        try:
            tail = _bp.flush_paced(st)
        except Exception:  # noqa: BLE001
            tail = None
        if tail:
            out_steps.append(tail)
        raws, fixes = out_steps, {"stream": True}
    if practice_job is not None and raws:
        try:
            added = _ls.missing_steps(raws, practice_job.result(timeout=15))
        except Exception:  # noqa: BLE001
            added = []
        if added:
            raws = raws + added
            fixes = dict(fixes or {}, your_turn_added=len(added))
    # Deliberately NOT converted to board steps: that step can generate pictures, which cost money.
    return {
        "raw": raws,
        "fixes": fixes,
        "secs": round(time.time() - t0, 2),
        "first_step_secs": round(first_step_at, 2) if first_step_at is not None else None,
        "usd": usd,
        "tokens": [tin, tout],
    }


# ---------------------------------------------------------------- code checks (free)

STOP = set(
    "the a an and or of to in on for with is are was were be by as at it its this that these those from into "
    "than then so we you i our your their they he she his her them us not no yes can will just very also more "
    "most some any each every what which who whom how why when where all one two three let lets let's here there "
    "do does did done have has had get got make makes made use uses used like over under about up down out off "
    "same other such only both now still well really".split()
)


def _words(s: str) -> List[str]:
    return re.findall(r"[a-z0-9]+(?:'[a-z]+)?", (s or "").lower())


def _keys(s: str) -> List[str]:
    return [w for w in _words(s) if (len(w) >= 4 or w.isdigit()) and w not in STOP]


def _stem(w: str) -> str:
    for suf in ("ations", "ation", "ings", "ing", "ies", "es", "ed", "s"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _line_text(line: Any) -> str:
    if isinstance(line, dict):
        return str(line.get("text") or "")
    return str(line or "")


def _line_kind(line: Any) -> str:
    return str(line.get("kind") or "text") if isinstance(line, dict) else "text"


def _visual_type(step: Dict[str, Any]) -> Optional[str]:
    v = step.get("visual")
    if isinstance(v, dict):
        return v.get("type")
    m = step.get("_math")
    if isinstance(m, dict) and m.get("type") == "figure" and m.get("kind") in ("cards", "loop", "versus", "chain", "machine", "timeline_story"):
        if m.get("pointing"):
            return f"circle_{m['kind']}"  # circling parts of a story picture already on the board
        return f"story_{m['kind']}"  # a story picture the polish made from a plain one
    return None


# Rough board-space units (1 = one handwritten line). Page capacity is the same estimate the board uses.
UNITS_LINE = 1.0
UNITS_HEADING = 1.2
UNITS_VISUAL = 5.0
PAGE_UNITS = 13.0


def grade(question: str, raws: List[Dict[str, Any]], meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    meta = meta or {}
    issues: List[str] = []
    n = len(raws)
    if n == 0:
        return {"score": 0, "issues": ["no lesson came back"], "metrics": {}}

    # --- walls of text / line length
    walls = 0
    long_lines = 0
    plain_run = 0
    max_plain_run = 0
    for st in raws:
        lines = st.get("lines") or []
        vt = _visual_type(st)
        texts = [ln for ln in lines if _line_kind(ln) == "text"]
        long_lines += sum(1 for ln in lines if len(_line_text(ln)) > 48)
        if vt:
            plain_run = 0
        else:
            plain_run += len(texts)
            max_plain_run = max(max_plain_run, plain_run)
        if not vt and len(texts) >= 3:
            walls += 1
    if max_plain_run > 4:
        issues.append(f"wall of text: {max_plain_run} plain lines in a row with no picture")
    if long_lines:
        issues.append(f"{long_lines} board line(s) too long to read at a glance")

    # --- picture coverage and fit
    teach = [s for s in raws if not s.get("check_in")]
    vis_steps = [s for s in teach if _visual_type(s)]
    coverage = len(vis_steps) / max(1, len(teach))
    early = any(_visual_type(s) for s in raws[:2])
    if not early:
        issues.append("no picture in the first two steps")
    if coverage < 0.34:
        issues.append(f"too few pictures ({len(vis_steps)} of {len(teach)} teaching steps)")
    if coverage > 0.9 and len(teach) >= 4:
        issues.append("a picture on every step (no breathing room)")
    try:
        expected = bc.expected_visual_types(question) or []
    except Exception:  # noqa: BLE001
        expected = []
    first_vt = next((_visual_type(s) for s in raws if _visual_type(s)), None)
    fit = None
    if expected and first_vt:
        fit = first_vt in expected[:3]
        if not fit:
            issues.append(f"main picture is a {first_vt}; this idea is shaped like a {expected[0]}")

    # --- page fullness (estimate)
    pages: List[float] = [0.0]
    for i, st in enumerate(raws):
        if st.get("new_page") and i > 0 and pages[-1] > 0:
            pages.append(0.0)
        u = sum(UNITS_HEADING if _line_kind(ln) == "heading" else UNITS_LINE for ln in (st.get("lines") or []))
        if _visual_type(st):
            u += UNITS_VISUAL
        if st.get("check_in"):
            u += 1.0
        if pages[-1] + u > PAGE_UNITS and pages[-1] > 0:
            pages.append(0.0)
        pages[-1] += u
    fills = [round(p / PAGE_UNITS, 2) for p in pages]
    sparse = sum(1 for f in fills[:-1] if f < 0.35)
    if sparse:
        issues.append(f"{sparse} page(s) mostly empty")
    cramped = sum(1 for f in fills if f > 0.92)
    if cramped:
        issues.append(f"{cramped} page(s) packed edge to edge (no breathing room)")
    if len(pages) == 1 and fills[0] < 0.3:
        issues.append("the whole lesson barely fills a page")

    # --- voice vs board
    said_items = 0
    total_items = 0
    in_order = 0
    order_checks = 0
    read_aloud = 0
    short_narr = 0
    long_narr = 0
    for st in raws:
        narr = str(st.get("narration") or "")
        nwords = len(_words(narr))
        if nwords < 18:
            short_narr += 1
        if nwords > 110:
            long_narr += 1
        narr_stems = [_stem(w) for w in _keys(narr)]
        narr_set = set(narr_stems)
        # Equations are spoken differently from how they're written ("x^3/3" -> "x cubed over three"),
        # so only word lines are checked for being said out loud.
        items: List[str] = [_line_text(ln) for ln in (st.get("lines") or []) if _line_kind(ln) == "text"]
        items = [t for t in items if sum(1 for k in _keys(t) if k.isalpha()) >= 1]
        board_words = sum(len(_words(t)) for t in items)
        positions: List[int] = []
        for t in items:
            ks = [_stem(k) for k in _keys(t) if k.isalpha()]
            if not ks:
                continue
            total_items += 1
            hit = sum(1 for k in ks if k in narr_set) / len(ks)
            if hit >= 0.5:
                said_items += 1
                pos = min((narr_stems.index(k) for k in ks if k in narr_set), default=None)
                if pos is not None:
                    positions.append(pos)
        if len(positions) >= 2:
            order_checks += 1
            if positions == sorted(positions):
                in_order += 1
        # Reading the board aloud: narration barely longer than the board and made of the board's words.
        if board_words >= 6 and nwords < board_words * 1.6:
            bw = set(_stem(k) for t in items for k in _keys(t))
            if bw and len(bw & narr_set) / len(bw) > 0.8:
                read_aloud += 1
    said_ratio = said_items / total_items if total_items else 1.0
    order_ratio = in_order / order_checks if order_checks else 1.0
    if said_ratio < 0.7:
        issues.append(f"only {round(said_ratio*100)}% of board items are said out loud")
    if order_ratio < 0.7:
        issues.append("board items are said in a different order than they're written")
    if read_aloud:
        issues.append(f"{read_aloud} step(s) just read the board aloud")
    if short_narr:
        issues.append(f"{short_narr} step(s) with too little explanation")
    if long_narr:
        issues.append(f"{long_narr} step(s) talk too long for one board item")

    # --- Quick Check
    checks = [(i, s.get("check_in")) for i, s in enumerate(raws) if isinstance(s.get("check_in"), dict)]
    qc_ok = True
    leak = False
    if not checks:
        qc_ok = False
        issues.append("no Quick Check")
    for i, ci in checks[:1]:
        choices = [str(c) for c in (ci.get("choices") or [])]
        ans = str(ci.get("answer") or "").strip()
        if not (3 <= len(choices) <= 4) or ans not in choices:
            qc_ok = False
            issues.append("Quick Check choices are broken (answer not among 3-4 choices)")
        if i < 2:
            issues.append("Quick Check comes before anything is taught")
        al = ans.lower()
        if len(al) >= 4 and not re.fullmatch(r"(yes|no|true|false)", al):
            st = raws[i]
            same = (str(st.get("narration") or "") + " " + " ".join(_line_text(x) for x in (st.get("lines") or []))).lower()
            others = [str(c).lower() for c in choices if str(c).strip() and str(c) != ans]
            reads_options = sum(1 for o in others if len(o) > 2 and o in same) >= max(1, len(others) - 1)
            if al in same and not reads_options:
                leak = True
                issues.append("Quick Check gives the answer away on the same step")

    # --- teacher's board craft: the board should look worked-on, not typed (annotations, diagrams built up
    #     over steps, a mix of diagram kinds), the way a great tutor marks up a whiteboard.
    marks = 0
    notes = 0
    for st in raws:
        for ln in (st.get("lines") or []):
            if isinstance(ln, dict):
                if str(ln.get("mark") or "none") not in ("", "none"):
                    marks += 1
                if str(ln.get("note") or "").strip():
                    notes += 1
    kinds = [vt for vt in (_visual_type(s) for s in raws) if vt]
    build_up = 0
    seen_keys: Dict[str, int] = {}
    for st in raws:
        v = st.get("visual")
        if isinstance(v, dict):
            k = str(v.get("id") or v.get("subject") or "")
            if k:
                seen_keys[k] = seen_keys.get(k, 0) + 1
    build_up = sum(1 for c in seen_keys.values() if c >= 2)
    all_lines = sum(len(st.get("lines") or []) for st in raws)
    plain_share = 1.0
    if all_lines:
        plain_share = sum(
            1 for st in raws if not _visual_type(st) for ln in (st.get("lines") or [])
            if _line_kind(ln) == "text" and not (isinstance(ln, dict) and (str(ln.get("mark") or "none") != "none" or ln.get("note")))
        ) / all_lines
    if all_lines >= 4 and marks + notes == 0:
        issues.append("board has no teacher marks (no circles, underlines, checks or margin notes)")
    if plain_share > 0.6 and len(raws) >= 4:
        issues.append(f"{round(plain_share*100)}% of the board is plain unmarked writing")
    if len(teach) >= 5 and len(set(kinds)) <= 1 and build_up == 0:
        issues.append("one kind of diagram only and nothing built up over steps")

    # --- repeated board lines (reported only; not in the score so runs stay comparable)
    seen_lines: Dict[str, int] = {}
    for st in raws:
        for ln in (st.get("lines") or []):
            key = re.sub(r"[^a-z0-9]+", " ", _line_text(ln).lower()).strip()
            key = re.sub(r"^\d+ ", "", key)
            if len(key) >= 6:
                seen_lines[key] = seen_lines.get(key, 0) + 1
    repeated = sum(c - 1 for c in seen_lines.values() if c > 1)

    # --- speed
    tfs = meta.get("first_step_secs")
    if tfs is not None and tfs > 6:
        issues.append(f"first board step took {tfs}s to arrive")

    # --- score (100 = clean)
    score = 100.0
    score -= 12 if max_plain_run > 4 else 0
    score -= min(10, 3 * long_lines)
    score -= 10 if not early else 0
    score -= 8 if coverage < 0.34 else 0
    score -= 4 if (coverage > 0.9 and len(teach) >= 4) else 0
    score -= 8 if fit is False else 0
    score -= min(8, 4 * sparse) + min(6, 3 * cramped)
    score -= 15 * max(0.0, 1 - said_ratio / 0.85) if total_items else 0
    score -= 6 if order_ratio < 0.7 else 0
    score -= min(10, 5 * read_aloud)
    score -= min(8, 2 * short_narr) + min(6, 2 * long_narr)
    score -= 0 if qc_ok else 8
    score -= 10 if leak else 0
    score -= 4 if (tfs is not None and tfs > 6) else 0
    score -= 5 if (all_lines >= 4 and marks + notes == 0) else 0
    score -= 5 if (plain_share > 0.6 and len(raws) >= 4) else 0
    score -= 3 if (len(teach) >= 5 and len(set(kinds)) <= 1 and build_up == 0) else 0
    return {
        "score": max(0, round(score)),
        "issues": issues,
        "metrics": {
            "steps": n,
            "pages": len(pages),
            "page_fill": fills,
            "max_plain_run": max_plain_run,
            "long_lines": long_lines,
            "picture_share": round(coverage, 2),
            "picture_types": kinds,
            "expected": expected[:3],
            "picture_fits": fit,
            "teacher_marks": marks,
            "margin_notes": notes,
            "attached": _attach_stats(raws),
            "shape": _shape_stats(raws),
            "diagrams_built_up": build_up,
            "plain_share": round(plain_share, 2),
            "repeated_lines": repeated,
            "said_out_loud": round(said_ratio, 2),
            "said_in_order": round(order_ratio, 2),
            "read_aloud_steps": read_aloud,
            "quick_check_ok": qc_ok,
            "answer_leak": leak,
            "first_step_secs": tfs,
            "secs": meta.get("secs"),
        },
    }


_FORMAL = re.compile(r"\b(in order to|it is important to|utiliz\w*|the goal is to isolate|let us|we will|it is|do not|"
                     r"does not|is not|furthermore|moreover|thus,|hence,|therefore,)\b", re.I)
# Pointing at a picture that is not on the board (a comparison in words is fine teaching).
_ANALOGY = re.compile(r"\b(as you can see|look at (?:the|this|our) (?:diagram|picture|drawing|sketch|image)|"
                      r"in (?:the|this|our) (?:diagram|picture|drawing|sketch|image))\b", re.I)


def _phantom_pictures(steps: List[Dict[str, Any]]) -> int:
    n, drew = 0, False
    for s in steps:
        drew = drew or bool(s.get("visual")) or isinstance(s.get("_math"), dict)
        if not drew and _ANALOGY.search(str(s.get("narration") or "")):
            n += 1
    return n


def tutor_checks(question: str, raws: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Free checks for how a tutor sounds and when the pen moves (the before / while / after rule)."""
    steps = [s for s in raws if isinstance(s, dict)]
    said = [str(s.get("narration") or "") for s in steps]
    sents = [x for t in said for x in re.split(r"(?<=[.!?])\s+", t) if x.strip()]
    n = max(1, len(sents))
    asked = [i for i, t in enumerate(said) if "?" in t and not steps[i].get("check_in")]
    answered = sum(1 for i in asked if re.search(r"\?\s+\S", said[i]))
    solve = [s for s in steps if isinstance(s.get("_math"), dict) and s["_math"].get("type") == "solve"]
    eq_lesson = bool(solve)
    out: Dict[str, Any] = {
        "formal_per_10_sentences": round(10 * sum(len(_FORMAL.findall(x)) for x in sents) / n, 2),
        "contractions_share": round(sum(1 for x in sents if re.search(r"\w'(?:s|re|ll|ve|t|d)\b", x)) / n, 2),
        "tutor_questions": len(asked),
        "questions_answered_in_turn": answered,
        "steps": len(steps),
        "analogy_not_drawn": _phantom_pictures(steps),
        "flow_in_equation_lesson": sum(1 for s in steps if eq_lesson and isinstance(s.get("visual"), dict)
                                       and s["visual"].get("type") in ("flow", "steps", "process", "chain")),
    }
    if solve:
        # Each move written together with its result; each part cued to its own words; question words never cue ink.
        halves = 0
        cued = 0
        parts = 0
        for s in solve:
            m = s["_math"]
            lo = int(m.get("from") or 0)
            hi = int(m["upto"]) if m.get("upto") is not None else 2 * len(m.get("rows") or []) - 1
            if not s.get("check_in") and hi % 2 == 0 and hi < 2 * len(m.get("rows") or []) - 1 and hi - 1 >= lo:
                halves += 1  # a move whose result waits for a later step
            for u in range(lo, hi):
                parts += 1
                if str(u) in (m.get("unit_cues") or {}):
                    cued += 1
        out.update(moves_waiting_for_result=halves, parts_cued=round(cued / max(1, parts), 2),
                   balance_drawn=any(isinstance(s.get("_math"), dict) and s["_math"].get("kind") == "balance"
                                     for s in steps),
                   parts_labelled=any((s.get("_gloss") or {}).get("parts") for s in steps))
    else:
        out["parts_labelled"] = any((s.get("_gloss") or {}).get("parts") or any(isinstance(ln, dict) and ln.get("parts")
                                    for ln in (s.get("lines") or [])) for s in steps)
    issues = []
    if out["formal_per_10_sentences"] > 1.5:
        issues.append("sounds like a textbook")
    if out["steps"] >= 4 and out["tutor_questions"] == 0:
        issues.append("never asks the student anything")
    if out["analogy_not_drawn"]:
        issues.append("describes a picture it doesn't draw")
    if out["flow_in_equation_lesson"]:
        issues.append("flowchart in an equation lesson")
    if out.get("moves_waiting_for_result"):
        issues.append("a move waits for the next step to write its result")
    out["issues"] = issues
    return out


def _attach_stats(raws: List[Dict[str, Any]]) -> Dict[str, int]:
    """How the lesson attached its notes: arrows to real words, made-up targets, braces, margin words, ↳ lines."""
    try:
        from lucidpie import board_contract as bc  # type: ignore
    except Exception:  # noqa: BLE001
        import board_contract as bc  # type: ignore
    out = {"targets_ok": 0, "targets_bad": 0, "braces": 0, "leads": 0, "hooks": 0}
    for st in raws or []:
        lines = st.get("lines") or []
        for ln in lines:
            if not isinstance(ln, dict):
                continue
            t, to = str(ln.get("text") or ""), str(ln.get("note_to") or "").strip()
            if to and str(ln.get("note") or "").strip():
                out["targets_ok" if bc.target_in_line(to, t) else "targets_bad"] += 1
            if bc._lead_word(ln.get("lead")):
                out["leads"] += 1
            if t.lstrip().startswith("↳"):
                out["hooks"] += 1
        if bc.repair_brace(st.get("brace"), lines):
            out["braces"] += 1
    return out


_NUM_EQ = re.compile(r"=\s*[-+(]?\s*\d")
_PROBLEM = re.compile(r"(your turn|try|find|solve|calculate|compute|work out|how (many|much|far|long|fast)|what is|rewrite|fix|predict|which)", re.I)


def _shape_stats(raws: List[Dict[str, Any]]) -> Dict[str, bool]:
    """Did the lesson go idea -> worked example -> your-turn problem -> worked solution? (rough, code-only)"""
    qi = next((i for i, s in enumerate(raws or []) if isinstance(s.get("check_in"), dict)), -1)
    out = {"worked_example": False, "practice_problem": False, "solution_after": False}
    if qi < 0:
        return out
    def worked(st: Dict[str, Any]) -> bool:
        return any(_NUM_EQ.search(_line_text(x)) for x in (st.get("lines") or [])) or _visual_type(st) in ("solve", "math_work")
    out["worked_example"] = any(worked(s) for s in raws[:qi])
    p = str((raws[qi].get("check_in") or {}).get("prompt") or "")
    out["practice_problem"] = bool(re.search(r"\d", p) and _PROBLEM.search(p)) or p.lower().startswith("your turn")
    out["solution_after"] = out["practice_problem"] and any(worked(s) for s in raws[qi + 1:qi + 3])
    return out


# ---------------------------------------------------------------- AI review (cheap, one call per lesson)

JUDGE_PROMPT = """You are a demanding head of tutoring reviewing one lesson from an AI whiteboard tutor.
Each step has what the tutor SAYS (narration) and what it WRITES on the board (lines) plus a picture type and,
in picture_shows, what that picture contains (as the board draws it; anything marked NOT shown is missing).
Great tutoring: the board holds the skeleton (key terms, the worked step, the picture); the voice adds the why,
an example and a question, in a warm natural way, never reading the board word for word. It is accurate,
pitched at the student's level, and builds from concrete to abstract.

Score each 1-5 (5 = an outstanding human tutor):
- sounds_like_tutor: warm, natural, talks TO the student
- explains_why: gives reasons, not just facts
- example: uses a concrete example or analogy
- accuracy: 5 = no errors; 1 = a real factual or math mistake. Check EVERY board line and every spoken claim one by
  one as a subject expert would: wrong chemistry or equations, popular myths and misconceptions, oversimplifications
  that are actually false, wrong numbers or units, a Quick Check whose stated answer is wrong. Any one of these caps
  accuracy at 2. Do not give 5 unless you checked each claim.
- board_quality: the board is what a great tutor would write/draw: short, organised, visual (diagrams, schematics,
  arrows, tables, worked steps, circled results, margin notes, a diagram built up step by step), not plain sentences
- level_fit: right depth for how the question was asked
- lesson_shape: for skills you can practise (math, science calculations, economics, grammar, code): 5 = the idea,
  then ONE fully worked example, then a NEW problem of the same kind for the student, then its worked solution;
  1 = no example and only a fact-recall quiz. For memory subjects (history, anatomy names): 5 = the quick check makes
  the student apply or reason with the idea (predict, explain why, sort a new case), 1 = pure recall of a stated fact
Return JSON: {"sounds_like_tutor":n,"explains_why":n,"example":n,"accuracy":n,"board_quality":n,"level_fit":n,"lesson_shape":n,
"worst_problem":"<one short sentence, or empty>","error":"<the factual error if any, else empty>",
"errors":["<each factual or math error, quoted briefly, with the correction>"]}"""


BOARD_PICTURE_LIMIT = 6  # rows / boxes / events / labelled parts one picture can show on the board


def picture_text(v: Any) -> str:
    """What a picture shows, in words, cut the way the board cuts it (so a reviewer sees what students see)."""
    if not isinstance(v, dict) or not v.get("type"):
        return ""
    t, cap = v.get("type"), BOARD_PICTURE_LIMIT

    def capped(items: List[str]) -> str:
        items = [str(i) for i in items if str(i).strip()]
        more = len(items) - cap
        out = "; ".join(items[:cap])
        return out + (f" (+{more} more NOT shown: the board fits {cap})" if more > 0 else "")

    if t == "table":
        rows = [" | ".join(str(c) for c in r) for r in (v.get("rows") or []) if isinstance(r, list)]
        return "columns: " + " | ".join(str(h) for h in (v.get("headers") or [])) + " / rows: " + capped(rows)
    if t in ("steps", "cycle"):
        return capped(v.get("items") or v.get("stages") or [])
    if t == "timeline":
        return capped([f"{e.get('when', '')} {e.get('label', '')}".strip() for e in (v.get("events") or []) if isinstance(e, dict)])
    if t in ("labeled_diagram", "sketch", "illustration"):
        parts = [(f"{p.get('label')}: {p.get('note')}" if p.get("note") else str(p.get("label"))) if isinstance(p, dict) else str(p)
                 for p in (v.get("parts") or [])]
        head = str(v.get("center") or v.get("subject") or "")
        return (head + ": " if head else "") + capped(parts)
    return json.dumps({k: val for k, val in v.items() if k != "type"}, ensure_ascii=False)[:300]


def _story_text(m: Any) -> str:
    """A story picture (cards, loop, side by side, chain, machine) in words, for the reviewer."""
    if not isinstance(m, dict) or m.get("type") != "figure" or not m.get("unit_keys"):
        return ""
    if m.get("pointing"):
        return f"circles {'; '.join(str(k) for k in m['unit_keys'])} on the {m.get('kind')} already on the board"
    return f"{m.get('kind')}: " + "; ".join(str(k) for k in m["unit_keys"])


def judge(client: Any, model: str, question: str, raws: List[Dict[str, Any]]) -> Dict[str, Any]:
    compact = []
    for i, st in enumerate(raws):
        compact.append({
            "step": i + 1,
            "say": str(st.get("narration") or "")[:900],
            "board": [_line_text(x) for x in (st.get("lines") or [])],
            "picture": _visual_type(st),
            "picture_shows": picture_text(st.get("visual")) or _story_text(st.get("_math")) or None,
            "quick_check": (st.get("check_in") or {}).get("prompt") if isinstance(st.get("check_in"), dict) else None,
        })
    try:
        from lucidpie.model_compat import create_chat
    except Exception:  # noqa: BLE001
        from model_compat import create_chat  # type: ignore
    r = create_chat(client, 
        model=model,
        messages=[
            {"role": "system", "content": JUDGE_PROMPT},
            {"role": "user", "content": f"Student asked: {question}\n\nLesson:\n{json.dumps(compact, ensure_ascii=False)}"},
        ],
        max_tokens=700,
        temperature=0,
        response_format={"type": "json_object"},
    )
    u = getattr(r, "usage", None)
    _charge(model, getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0)
    try:
        out = json.loads(r.choices[0].message.content or "{}")
    except Exception:  # noqa: BLE001
        out = {}
    keys = ["sounds_like_tutor", "explains_why", "example", "accuracy", "board_quality", "level_fit"]
    vals = [float(out.get(k) or 0) for k in keys]
    out["avg"] = round(sum(vals) / len(vals), 2) if all(vals) else None
    return out


# ---------------------------------------------------------------- one lesson end to end

def run_one(client: Any, model: str, run: str, tid: str, question: str, *, use_judge: bool = True,
            judge_model: Optional[str] = None, variant: str = "", reasoning: str = "") -> Dict[str, Any]:
    try:
        lesson = plan_lesson(client, model, question, variant, reasoning)
    except Exception as exc:  # noqa: BLE001
        return {"id": tid, "q": question, "error": str(exc)[:300], "score": 0}
    g = grade(question, lesson["raw"], lesson)
    try:
        tc = tutor_checks(question, lesson["raw"])
        g["metrics"]["tutor"] = tc
        g["issues"] = list(g.get("issues") or []) + ["tutor: " + x for x in tc["issues"]]
    except Exception as exc:  # noqa: BLE001
        g["metrics"]["tutor"] = {"error": str(exc)[:120]}
    review = None
    if use_judge and lesson["raw"]:
        try:
            jm = judge_model or JUDGE_MODEL or model
            try:
                review = judge(client, jm, question, lesson["raw"])
                review["judge_model"] = jm
            except Exception as exc:  # noqa: BLE001
                # The strong reviewer is unavailable: fall back to the planner model, and say so in the result.
                review = judge(client, model, question, lesson["raw"])
                review["judge_model"] = model
                review["judge_fallback"] = str(exc)[:160]
        except Exception as exc:  # noqa: BLE001
            review = {"error": str(exc)[:200]}
    with _LOCK:
        while len(STORE) >= 80:  # keep memory small: only the most recent test lessons are kept for viewing
            STORE.pop(next(iter(STORE)))
        STORE[f"{run}/{tid}"] = {"q": question, "lesson": lesson["raw"], "grade": g, "review": review,
                                 "tokens": lesson["tokens"], "usd": lesson["usd"]}
    if lesson.get("fixes"):
        g["metrics"]["auto_fixes"] = lesson["fixes"]
    return {"id": tid, "q": question, "score": g["score"], "issues": g["issues"], "metrics": g["metrics"],
            "review": review, "usd": round(lesson["usd"], 5)}
