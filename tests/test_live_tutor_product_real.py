"""Real Live Tutor persistence, equation lines, and search/Drive guards."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARENT = ROOT.parent
if str(PARENT) not in sys.path:
    sys.path.insert(0, str(PARENT))

from lucidpie.live_tutor import (  # noqa: E402
    build_messages,
    looks_like_equation,
    merge_equation_lines,
    normalize_check_in,
    normalize_step,
)
from lucidpie.live_tutor_fetch import html_to_text, is_public_http_url  # noqa: E402
from lucidpie import live_tutor_store as store  # noqa: E402


def test_equation_is_not_split_or_truncated():
    expr = "f'(x) = lim_{h→0} (f(x+h) - f(x)) / h"
    assert looks_like_equation(expr)
    step = normalize_step(
        {
            "narration": "The derivative is the limit of the difference quotient as h goes to zero.",
            "say": "Derivative definition",
            "lines": ["f'(x) = lim_{h→0} (f(x+h) -", "f(x)) / h"],
        }
    )
    assert step is not None
    board = step["lines"][0]
    text = board if isinstance(board, str) else board["text"]
    assert "f(x+h)" in text and "f(x)) / h" in text
    assert "…" not in text


def test_merge_equation_lines_keeps_one_expression():
    merged = merge_equation_lines(["dy/dx = (f(x+h) -", "f(x))/h"])
    assert len(merged) == 1
    assert "f(x))/h" in merged[0]


def test_check_in_answer_snaps_to_choice():
    ci = normalize_check_in(
        {
            "prompt": "Which is the derivative?",
            "choices": ["slope of the tangent", "area under the curve", "the y-intercept"],
            "answer": "A",
        }
    )
    assert ci["answer"] == "slope of the tangent"


def test_med_school_prompt_and_web_search_wording():
    messages = build_messages(
        "Walk through a clinical vignette for brachial plexus injury",
        course_label="Anatomy",
        web_search=True,
    )
    system = messages[0]["content"]
    assert "MED-SCHOOL" in system
    assert "WEB SEARCH RESULTS" in system
    assert "clinical vignette" in system.lower() or "vignette" in system.lower()


def test_med_school_stemi_safety_wording():
    messages = build_messages(
        "A 58-year-old man with crushing chest pain, ST elevation in II/III/aVF, and hypotension — "
        "walk me through the acute management and why right-sided MI matters.",
        course_label="Med school",
    )
    system = messages[0]["content"]
    assert "MED-SCHOOL" in system
    assert "nitroglycerin" in system.lower() or "nitrates" in system.lower()
    assert "V4R" in system or "right" in system.lower()
    assert "do NOT reveal the check_in answer" in system or "NEVER state the answer" in system or "CRITICAL" in system


def test_store_courses_brownie_and_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "live_tutor.json")
    uid = "user-test"
    state = store.save_profile(
        uid,
        courses=[{"id": "c1", "label": "Calculus · Derivatives"}],
        styles={"c1": ["steps", "quiz"]},
        active_course_id="c1",
    )
    assert state["active_course_id"] == "c1"
    assert state["styles"]["c1"] == ["steps", "quiz"]
    brownie = store.award_brownie(uid, 25, "Quick check nailed")
    assert brownie["score"] == 25
    again = store.award_brownie(uid, 25, "Quick check nailed")
    assert again["score"] == 25  # duplicate tap inside the window does not double
    saved = store.save_session(
        uid,
        {
            "id": "lt_demo",
            "course_id": "c1",
            "title": "Calculus · Derivatives",
            "messages": [{"role": "user", "content": "teach me derivatives"}],
            "steps": [{"say": "Definition", "narration": "The limit definition.", "lines": ["f'(x)"]}],
            "notes_text": "# Calculus · Derivatives\n\nThe limit definition.",
        },
    )
    assert saved["id"] == "lt_demo"
    loaded = store.get_session(uid, "lt_demo")
    assert "limit definition" in loaded["notes_text"]
    md = store.session_markdown(loaded)
    assert "Calculus · Derivatives" in md
    listed = store.get_state(uid)["sessions"]
    assert listed[0]["title"] == "Calculus · Derivatives"


def test_link_guards_reject_private_hosts():
    assert is_public_http_url("http://127.0.0.1/secret") is False
    assert is_public_http_url("http://localhost/admin") is False
    assert is_public_http_url("file:///etc/passwd") is False
    assert "Hello world" in html_to_text("<html><script>bad()</script><p>Hello world</p></html>")
