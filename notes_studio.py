"""
LucidNotes study library.

LucidNotes turns a student's own material (a lecture, PDF, pasted text, or
chapter) into a durable note they can search, revisit, and quiz themselves on.
It is not a live tutor. The tutor link is a handoff: one section opens the
Live Tutor to explain just that part.

The organizer below is deterministic so notes still save when OpenAI is
unavailable. When a model is configured, its JSON is passed through the same
normalizer.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

SOURCE_KINDS = ("paste", "upload", "chapter")

_REMEMBER_RE = re.compile(
    r"\b(remember|exam|mix-?up|common mistake|do not confuse|don't confuse|"
    r"important|watch out|be able to|key point)\b",
    re.I,
)
_HEADING_NUM_RE = re.compile(r"^(\d{1,2})[\.\)]\s+([A-Z].{2,70})$")
_TERM_COLON_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 /+\-]{1,42})\s*:\s+(.{8,220})$")
_TERM_DASH_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 /+\-]{1,42})\s+[—–-]\s+(.{8,220})$")
_BULLET_RE = re.compile(r"^(?:[-*•]|\d+[\.\)])\s+(.+)$")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t]+")
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


def _clean(value: Any, limit: int) -> str:
    text = _TAG_RE.sub("", str(value or ""))
    text = text.replace("\r", " ").replace("\n", " ")
    text = _WS_RE.sub(" ", text).strip()
    text = text.strip("*-_` ")
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def _words(text: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9']+", text or "")


def _word_count(text: str) -> int:
    return len(_words(text))


def _sentences(text: str) -> List[str]:
    raw = _WS_RE.sub(" ", (text or "").replace("\n", " ")).strip()
    if not raw:
        return []
    parts = [p.strip() for p in _SENTENCE_RE.split(raw) if p.strip()]
    return parts or [raw]


def _heading_text(line: str) -> Optional[tuple]:
    """Return (heading, level) or None. Level 1 is a document title when later sections exist."""
    stripped = (line or "").strip()
    if not stripped or len(stripped) > 90:
        return None
    hashes = re.match(r"^(#{1,6})\s+(.+?)\s*$", stripped)
    if hashes:
        return (_clean(hashes.group(2), 80), len(hashes.group(1)))
    numbered = _HEADING_NUM_RE.match(stripped)
    if numbered and not stripped.endswith("."):
        return (_clean(numbered.group(2), 80), 2)
    letters = [c for c in stripped if c.isalpha()]
    if (
        letters
        and stripped.upper() == stripped
        and 4 <= len(stripped) <= 60
        and " " in stripped
    ):
        return (_clean(stripped.title(), 80), 2)
    return None


def _is_structural(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if _heading_text(stripped):
        return True
    if _BULLET_RE.match(stripped):
        return True
    if _term_pair(stripped):
        return True
    return False


def _term_pair(line: str) -> Optional[Dict[str, str]]:
    stripped = line.strip().lstrip("-*• ").strip()
    bold = re.match(r"^\*\*([^*]{2,42})\*\*\s*[:—–-]?\s*(.{8,220})$", stripped)
    if bold:
        term = _clean(bold.group(1), 42)
        definition = _clean(bold.group(2), 220)
        if term and definition and _word_count(term) <= 6:
            return {"term": term, "definition": definition}
    for pattern in (_TERM_COLON_RE, _TERM_DASH_RE):
        match = pattern.match(stripped)
        if not match:
            continue
        term = _clean(match.group(1), 42)
        definition = _clean(match.group(2), 220)
        if not term or not definition:
            continue
        # A full sentence with a colon is usually not a glossary entry.
        if _word_count(term) > 6 or term.endswith("."):
            continue
        if term.lower() in {"note", "remember", "example", "http", "https"}:
            continue
        return {"term": term, "definition": definition}
    return None


def reflow_text(text: str) -> str:
    """Join hard-wrapped lines from PDFs and transcripts without merging headings."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _TAG_RE.sub("", text)
    lines = text.split("\n")
    out: List[str] = []
    buf = ""

    def flush() -> None:
        nonlocal buf
        if buf:
            out.append(buf)
            buf = ""

    for line in lines:
        stripped = line.strip()
        if not stripped:
            flush()
            if out and out[-1] != "":
                out.append("")
            continue
        if _is_structural(stripped):
            flush()
            out.append(stripped)
            continue
        if not buf:
            buf = stripped
            continue
        if buf.endswith("-") and stripped[:1].islower():
            buf = buf[:-1] + stripped
        elif stripped[:1].islower() or buf.endswith((",", ";", ":")):
            buf = buf + " " + stripped
        else:
            flush()
            buf = stripped
    flush()
    # Collapse extra blank lines
    cleaned: List[str] = []
    for line in out:
        if line == "" and (not cleaned or cleaned[-1] == ""):
            continue
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def _split_preface_and_sections(text: str) -> tuple[List[str], List[Dict[str, Any]]]:
    preface: List[str] = []
    sections: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    for line in text.split("\n"):
        found = _heading_text(line)
        if found:
            heading, level = found
            if current:
                sections.append(current)
            current = {"heading": heading, "level": level, "lines": []}
        elif current is None:
            preface.append(line)
        else:
            current["lines"].append(line)
    if current:
        sections.append(current)
    return preface, sections


def _paragraphs(lines: List[str]) -> List[List[str]]:
    chunks: List[List[str]] = []
    buf: List[str] = []
    for line in lines:
        if not line.strip():
            if buf:
                chunks.append(buf)
                buf = []
        else:
            buf.append(line.strip())
    if buf:
        chunks.append(buf)
    return chunks


def _section_from_lines(heading: str, lines: List[str], terms: List[Dict[str, str]]) -> Dict[str, Any]:
    points: List[str] = []
    prose: List[str] = []
    seen_terms = {t["term"].lower() for t in terms}
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        pair = _term_pair(stripped)
        if pair and pair["term"].lower() not in seen_terms:
            terms.append(pair)
            seen_terms.add(pair["term"].lower())
            continue
        bullet = _BULLET_RE.match(stripped)
        if bullet:
            point = _clean(bullet.group(1), 240)
            if point:
                points.append(point)
            continue
        prose.append(stripped)
    prose_text = " ".join(prose)
    if not points:
        for sentence in _sentences(prose_text)[:5]:
            point = _clean(sentence, 240)
            if point:
                points.append(point)
        prose_text = ""
    detail = _clean(prose_text, 700) if points else ""
    if not detail and len(points) > 4:
        detail = ""
    summary_source = points[0] if points else _sentences(prose_text)[:1]
    if isinstance(summary_source, list):
        summary = _clean(summary_source[0], 180) if summary_source else ""
    else:
        summary = _clean(summary_source, 180)
    # The summary already states the first point. Don't print it twice.
    if summary and points and points[0].lower().rstrip(".") == summary.lower().rstrip("."):
        points = points[1:]
    return {
        "heading": _clean(heading, 80) or "Notes",
        "summary": summary,
        "points": points[:6],
        "detail": detail,
    }


def _remember_items(text: str) -> List[str]:
    found: List[str] = []
    seen = set()
    kept_lines = [line for line in text.split("\n") if not _heading_text(line)]
    for sentence in _sentences(" ".join(kept_lines)):
        if not _REMEMBER_RE.search(sentence):
            continue
        item = _clean(sentence, 220)
        key = item.lower()
        if item and key not in seen:
            seen.add(key)
            found.append(item)
        if len(found) >= 6:
            break
    return found


def _sections_from_prose(lines: List[str], terms: List[Dict[str, str]]) -> List[Dict[str, Any]]:
    """When the source has no headings, group paragraphs into sections."""
    chunks = _paragraphs(lines)
    if not chunks:
        blob = " ".join(line.strip() for line in lines if line.strip())
        chunks = [[blob]] if blob else []
    # A single wall of text becomes sentence groups.
    if len(chunks) == 1:
        sentences = _sentences(" ".join(chunks[0]))
        if len(sentences) > 4:
            chunks = []
            group: List[str] = []
            for sentence in sentences:
                group.append(sentence)
                if len(group) >= 3:
                    chunks.append(group)
                    group = []
            if group:
                chunks.append(group)
    sections: List[Dict[str, Any]] = []
    for index, chunk in enumerate(chunks[:8]):
        text = " ".join(chunk)
        sentences = _sentences(text)
        heading = _clean(sentences[0], 72) if sentences else f"Part {index + 1}"
        if len(heading) > 68:
            heading = heading[:67].rstrip() + "…"
        body_lines = chunk[1:] if len(chunk) > 1 else sentences[1:]
        section = _section_from_lines(heading, body_lines or chunk, terms)
        section["heading"] = heading or section["heading"]
        if not section["points"] and sentences:
            section["points"] = [_clean(s, 240) for s in sentences[:4]]
            section["summary"] = section["points"][0]
        sections.append(section)
    return [s for s in sections if s.get("heading")]


def chapter_outline(title: str) -> Dict[str, Any]:
    """Honest scaffold when the student only named a chapter."""
    name = _clean(title, 80) or "Untitled chapter"
    return {
        "title": name,
        "source_kind": "chapter",
        "source_label": "Chapter outline",
        "summary": (
            f"A study outline for {name}. This note is a place to keep the chapter "
            "before an exam. Paste the lecture or the chapter text into a new note "
            "and LucidNotes will organize your own material into sections, terms, and review questions."
        ),
        "key_terms": [
            {
                "term": name if len(name) <= 42 else "This chapter",
                "definition": "Name the idea in your own words after you read it.",
            }
        ],
        "remember": [
            f"Quiz yourself on {name} after the sections are filled in from class.",
        ],
        "sections": [
            {
                "heading": "What this chapter covers",
                "summary": "The big idea, in one or two sentences from the reading.",
                "points": [
                    "The main question this chapter answers",
                    "How it connects to the previous topic in the course",
                ],
                "detail": "Replace this prompt with a sentence from your lecture or the textbook.",
            },
            {
                "heading": "Terms to define in your own words",
                "summary": "The vocabulary the exam can ask you to use.",
                "points": [
                    "List each term as you meet it",
                    "Write a definition you could say out loud",
                ],
                "detail": "",
            },
            {
                "heading": "Processes or arguments to retell",
                "summary": "The sequence or claim you should be able to rebuild with the book closed.",
                "points": [
                    "The first step or premise",
                    "What changes in the middle",
                    "The result you are expected to name",
                ],
                "detail": "",
            },
            {
                "heading": "Mix-ups to watch on the exam",
                "summary": "Pairs of ideas that look alike in this chapter.",
                "points": [
                    "Two terms students swap",
                    "A cause that is easy to reverse",
                ],
                "detail": "",
            },
        ],
        "created_with": "organizer",
    }


def organize_source(
    text: str,
    *,
    fallback_title: str = "Study notes",
    source_kind: str = "paste",
    source_label: str = "",
) -> Dict[str, Any]:
    """Turn raw student material into a structured study note. No network calls."""
    kind = source_kind if source_kind in SOURCE_KINDS else "paste"
    raw = reflow_text(text)
    title_hint = _clean(fallback_title, 80)
    # A short chapter name has no headings. A short lecture that already has
    # headings is still the student's material, not an empty outline.
    has_heading = bool(re.search(r"(?m)^#{1,6}\s+\S", raw or ""))
    if _word_count(raw) < 40 and not has_heading:
        note = chapter_outline(title_hint or raw or "Untitled chapter")
        note["source_kind"] = kind
        if source_label:
            note["source_label"] = _clean(source_label, 80)
        return normalize_studio_note(note)

    preface, raw_sections = _split_preface_and_sections(raw)
    # A leading "# Title" is the document title, not the first study section,
    # when the note continues with more headings.
    if (
        raw_sections
        and len(raw_sections) > 1
        and raw_sections[0].get("level") == 1
    ):
        intro = raw_sections.pop(0)
        if not title_hint or title_hint.lower() in {"study notes", "untitled", "lucidnotes", "notes"}:
            title_hint = intro["heading"]
        preface = list(intro.get("lines") or []) + preface
    terms: List[Dict[str, str]] = []
    # Glossary lines in the preface count too.
    preface_kept: List[str] = []
    for line in preface:
        pair = _term_pair(line)
        if pair:
            terms.append(pair)
        else:
            preface_kept.append(line)

    sections: List[Dict[str, Any]] = []
    if raw_sections:
        for block in raw_sections[:10]:
            sections.append(_section_from_lines(block["heading"], block["lines"], terms))
    else:
        sections = _sections_from_prose(preface_kept, terms)

    preface_text = " ".join(line.strip() for line in preface_kept if line.strip())
    summary_sentences = _sentences(preface_text)[:3]
    summary = _clean(" ".join(summary_sentences), 500)
    if not summary and sections:
        summary = _clean(" ".join(s["summary"] for s in sections[:2] if s.get("summary")), 500)

    title = title_hint
    if not title or title.lower() in {"study notes", "untitled", "lucidnotes", "notes"}:
        if raw_sections:
            title = raw_sections[0]["heading"]
        elif summary_sentences:
            title = _clean(summary_sentences[0], 70)
        else:
            title = "Study notes"

    remember = _remember_items(raw)
    if not remember and sections:
        # Last point of the last section is a reasonable "keep this" if nothing was flagged.
        last_points = sections[-1].get("points") or []
        if last_points:
            remember = [_clean(last_points[-1], 220)]

    label = _clean(source_label, 80)
    if not label:
        label = {"paste": "Pasted notes", "upload": "Uploaded file", "chapter": "Chapter"}.get(kind, "Notes")

    return normalize_studio_note(
        {
            "title": title,
            "source_kind": kind,
            "source_label": label,
            "summary": summary or f"Study notes on {title}.",
            "key_terms": terms[:12],
            "remember": remember[:6],
            "sections": sections[:10],
            "created_with": "organizer",
        }
    )


def normalize_studio_note(raw: Any) -> Dict[str, Any]:
    """Clamp a model or organizer payload into the note the library renders."""
    data = raw if isinstance(raw, dict) else {}
    kind = str(data.get("source_kind") or "paste").strip().lower()
    if kind not in SOURCE_KINDS:
        kind = "paste"
    created = str(data.get("created_with") or "organizer").strip().lower()
    if created not in {"organizer", "openai"}:
        created = "organizer"

    terms: List[Dict[str, str]] = []
    seen_terms = set()
    for item in data.get("key_terms") or []:
        if isinstance(item, dict):
            term = _clean(item.get("term"), 42)
            definition = _clean(item.get("definition"), 220)
        elif isinstance(item, str) and ":" in item:
            left, right = item.split(":", 1)
            term, definition = _clean(left, 42), _clean(right, 220)
        else:
            continue
        if not term or not definition or term.lower() in seen_terms:
            continue
        seen_terms.add(term.lower())
        terms.append({"term": term, "definition": definition})
        if len(terms) >= 12:
            break

    sections: List[Dict[str, Any]] = []
    for index, item in enumerate(data.get("sections") or []):
        if not isinstance(item, dict):
            continue
        points = []
        for point in item.get("points") or []:
            cleaned = _clean(point, 240)
            if cleaned:
                points.append(cleaned)
            if len(points) >= 6:
                break
        heading = _clean(item.get("heading"), 80)
        detail = _clean(item.get("detail"), 700)
        summary = _clean(item.get("summary"), 180)
        if not heading and not points and not detail:
            continue
        sections.append(
            {
                "id": f"s{len(sections) + 1}",
                "heading": heading or f"Section {index + 1}",
                "summary": summary,
                "points": points,
                "detail": detail,
            }
        )
        if len(sections) >= 10:
            break
    if not sections:
        sections = [
            {
                "id": "s1",
                "heading": "Notes",
                "summary": _clean(data.get("summary"), 180),
                "points": [],
                "detail": "",
            }
        ]

    remember: List[str] = []
    seen_remember = set()
    for item in data.get("remember") or []:
        cleaned = _clean(item, 220)
        if cleaned and cleaned.lower() not in seen_remember:
            seen_remember.add(cleaned.lower())
            remember.append(cleaned)
        if len(remember) >= 6:
            break

    title = _clean(data.get("title"), 80) or sections[0]["heading"]
    summary = _clean(data.get("summary"), 500) or sections[0].get("summary") or f"Study notes on {title}."
    label = _clean(data.get("source_label"), 80) or {
        "paste": "Pasted notes",
        "upload": "Uploaded file",
        "chapter": "Chapter",
    }[kind]

    return {
        "title": title,
        "source_kind": kind,
        "source_label": label,
        "summary": summary,
        "key_terms": terms,
        "remember": remember,
        "sections": sections,
        "created_with": created,
    }


def note_to_markdown(note: Dict[str, Any]) -> str:
    """Plain markdown stored beside the structured note so the classic editor can open it."""
    note = normalize_studio_note(note)
    lines = [f"# {note['title']}", "", note["summary"], ""]
    if note["key_terms"]:
        lines.append("## Key terms")
        lines.append("")
        for term in note["key_terms"]:
            lines.append(f"- **{term['term']}**: {term['definition']}")
        lines.append("")
    for section in note["sections"]:
        lines.append(f"## {section['heading']}")
        lines.append("")
        if section.get("summary"):
            lines.append(section["summary"])
            lines.append("")
        for point in section.get("points") or []:
            lines.append(f"- {point}")
        if section.get("points"):
            lines.append("")
        if section.get("detail"):
            lines.append(section["detail"])
            lines.append("")
    if note["remember"]:
        lines.append("## Remember")
        lines.append("")
        for item in note["remember"]:
            lines.append(f"- {item}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def section_by_id(note: Dict[str, Any], section_id: str) -> Optional[Dict[str, Any]]:
    wanted = (section_id or "").strip()
    if not wanted:
        return None
    for section in normalize_studio_note(note)["sections"]:
        if section["id"] == wanted:
            return section
    return None


def section_context(note: Dict[str, Any], section_id: str) -> str:
    """Plain-text context for the Live Tutor: this section only, not the whole library."""
    note = normalize_studio_note(note)
    section = section_by_id(note, section_id)
    if not section:
        return ""
    lines = [
        f"From the student's LucidNotes note “{note['title']}”.",
        "Explain only this section. Do not quiz them and do not rewrite the whole note.",
        "",
        f"Section: {section['heading']}",
    ]
    if section.get("summary"):
        lines.append(f"Summary: {section['summary']}")
    if section.get("points"):
        lines.append("Points:")
        lines.extend(f"- {point}" for point in section["points"])
    if section.get("detail"):
        lines.append(section["detail"])
    related = []
    blob = " ".join(
        [section.get("heading") or "", section.get("summary") or "", section.get("detail") or ""]
        + list(section.get("points") or [])
    ).lower()
    for term in note["key_terms"]:
        if term["term"].lower() in blob:
            related.append(f"- {term['term']}: {term['definition']}")
    if related:
        lines.append("Key terms in this section:")
        lines.extend(related)
    return "\n".join(lines).strip()


def tutor_href(session_id: str, section_id: str, heading: str) -> str:
    """One tap from a section into the Live Tutor, scoped to that section."""
    question = f"Explain this part of my notes: {_clean(heading, 80) or 'this section'}"
    return "/live-tutor?" + urlencode(
        {
            "session_id": session_id,
            "section": section_id,
            "q": question,
        }
    )


def _rng(note: Dict[str, Any]) -> random.Random:
    seed_src = note.get("title") or "notes"
    digest = hashlib.sha256(seed_src.encode("utf-8")).hexdigest()[:8]
    return random.Random(int(digest, 16))


def review_from_note(note: Dict[str, Any]) -> Dict[str, Any]:
    """
    Flashcards and a short quiz derived only from the saved note.
    Stable for a given title so a refresh does not reshuffle the deck.
    """
    note = normalize_studio_note(note)
    rng = _rng(note)
    cards: List[Dict[str, str]] = []

    def add_card(front: str, back: str, section_id: str = "") -> None:
        front_c, back_c = _clean(front, 180), _clean(back, 320)
        if not front_c or not back_c:
            return
        cards.append(
            {
                "id": f"c{len(cards) + 1}",
                "front": front_c,
                "back": back_c,
                "section_id": section_id,
            }
        )

    for term in note["key_terms"]:
        add_card(term["term"], term["definition"])
    for section in note["sections"]:
        bits = []
        if section.get("summary"):
            bits.append(section["summary"])
        bits.extend(section.get("points") or [])
        back = " ".join(bits).strip()
        if back:
            add_card(f"Explain: {section['heading']}", back, section["id"])
    for item in note["remember"]:
        add_card("Before the exam", item)

    quiz: List[Dict[str, Any]] = []
    terms = note["key_terms"]
    if len(terms) >= 4:
        for term in terms[:6]:
            distractors = [other["definition"] for other in terms if other["term"] != term["term"]]
            rng.shuffle(distractors)
            choices = [term["definition"]] + distractors[:3]
            # Keep the correct text, shuffle positions with the seeded rng.
            rng.shuffle(choices)
            answer = choices.index(term["definition"])
            quiz.append(
                {
                    "id": f"q{len(quiz) + 1}",
                    "prompt": f"In your notes, what is {term['term']}?",
                    "choices": choices,
                    "answer": answer,
                    "answer_text": term["definition"],
                    "explain": f"From your notes: {term['definition']}",
                }
            )
    elif len(note["sections"]) >= 2:
        for section in note["sections"]:
            point = (section.get("points") or [None])[0]
            if not point:
                continue
            others = [s["heading"] for s in note["sections"] if s["id"] != section["id"]]
            choices = [section["heading"]] + others[:3]
            rng.shuffle(choices)
            quiz.append(
                {
                    "id": f"q{len(quiz) + 1}",
                    "prompt": f"Which section of your notes includes this? “{point}”",
                    "choices": choices,
                    "answer": choices.index(section["heading"]),
                    "answer_text": section["heading"],
                    "explain": f"From your notes, that belongs in {section['heading']}.",
                }
            )
            if len(quiz) >= 6:
                break

    return {"flashcards": cards[:18], "quiz": quiz[:6]}


def search_haystack(note: Dict[str, Any], extra: str = "") -> str:
    note = normalize_studio_note(note) if note else {}
    parts = [
        note.get("title") or "",
        note.get("summary") or "",
        note.get("source_label") or "",
        extra or "",
    ]
    for term in note.get("key_terms") or []:
        parts.append(term.get("term") or "")
        parts.append(term.get("definition") or "")
    for section in note.get("sections") or []:
        parts.append(section.get("heading") or "")
        parts.append(section.get("summary") or "")
        parts.extend(section.get("points") or [])
    return " ".join(p for p in parts if p).lower()


def matches_query(haystack: str, query: str) -> bool:
    tokens = [t for t in re.findall(r"[a-z0-9']+", (query or "").lower()) if t]
    if not tokens:
        return True
    blob = haystack or ""
    return all(token in blob for token in tokens)


def parse_json_object(raw: str) -> Optional[Dict[str, Any]]:
    text = (raw or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    return data if isinstance(data, dict) else None


def compose_note_document(
    kind: str,
    title: str,
    text: str,
    source_label: str = "",
) -> Dict[str, Any]:
    """Deterministic note. Used on its own, and as the fallback if the model fails."""
    kind = kind if kind in SOURCE_KINDS else "paste"
    label = source_label or {"paste": "Pasted notes", "upload": "Uploaded file", "chapter": "Chapter"}[kind]
    combined = (text or "").strip()
    hint = (title or "").strip()
    if hint and hint.lower() not in combined.lower()[:240]:
        combined = f"{hint}\n\n{combined}".strip() if combined else hint
    # The source label ("Pasted notes", a filename) is not a document title.
    note = organize_source(
        combined,
        fallback_title=hint or "Study notes",
        source_kind=kind,
        source_label=label,
    )
    if hint and kind != "chapter" and _word_count(text or "") >= 40:
        note["title"] = _clean(hint, 80) or note["title"]
    return note


_OPENAI_SYSTEM = """You are LucidNotes, a study librarian. You organize a student's own material into durable exam notes they will keep, search, and review. You are not a live tutor and you do not chat.

Return one JSON object only, with this shape:
{
  "title": "short specific title",
  "summary": "2-4 sentences a student can reread the night before an exam",
  "key_terms": [{"term": "...", "definition": "one sentence from the material"}],
  "remember": ["short exam callout"],
  "sections": [
    {"heading": "...", "summary": "one sentence", "points": ["scannable point"], "detail": "one short paragraph or empty"}
  ]
}

Rules:
- Use 4 to 8 sections when the source is long enough, and fewer when it is short.
- Use 5 to 12 key terms when the source contains them.
- Use 3 to 6 remember items: facts that are easy to mix up or likely to be tested.
- Stay faithful to the source. Do not invent facts, numbers, or examples that are not in the source.
- If the source is only a chapter or topic name, write a compact study outline and keep claims general. Do not pretend the student pasted a lecture.
- Plain text only inside strings. No markdown and no HTML.
- Write for rereading and self-quizzing, not as a conversation.
"""


def try_openai_note(
    client: Any,
    model: str,
    kind: str,
    title: str,
    text: str,
    source_label: str = "",
) -> Optional[Dict[str, Any]]:
    """Ask OpenAI for a study note. Returns None on any failure so the organizer can run."""
    if client is None:
        return None
    kind = kind if kind in SOURCE_KINDS else "paste"
    source = (text or "").strip()
    if title and title.strip() and title.strip().lower() not in source.lower()[:240]:
        source = f"{title.strip()}\n\n{source}".strip()
    truncated = False
    if len(source) > 14000:
        source = source[:14000]
        truncated = True
    outline_only = _word_count(text or "") < 40 and not re.search(r"(?m)^#{1,6}\s+\S", text or "")
    user = (
        f"Source type: {kind}\n"
        f"Label: {source_label or kind}\n"
        f"Outline only (chapter name, little or no source text): {'yes' if outline_only else 'no'}\n"
    )
    if truncated:
        user += "The source was truncated to the first portion. Organize only what is included.\n"
    user += "\nSTUDENT MATERIAL:\n" + source
    messages = [
        {"role": "system", "content": _OPENAI_SYSTEM},
        {"role": "user", "content": user},
    ]
    try:
        response = client.chat.completions.create(
            model=model or "gpt-4o-mini",
            messages=messages,
            temperature=0.2,
            max_tokens=2200,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or ""
    except Exception:
        try:
            response = client.chat.completions.create(
                model=model or "gpt-4o-mini",
                messages=messages,
                temperature=0.2,
                max_tokens=2200,
            )
            content = response.choices[0].message.content or ""
        except Exception:
            return None
    parsed = parse_json_object(content)
    if not parsed or not parsed.get("sections"):
        return None
    parsed["source_kind"] = kind
    parsed["source_label"] = source_label or parsed.get("source_label") or ""
    parsed["created_with"] = "openai"
    if title and title.strip() and kind != "chapter" and _word_count(text or "") >= 40:
        parsed["title"] = title.strip()
    note = normalize_studio_note(parsed)
    if not note["sections"] or (len(note["sections"]) == 1 and note["sections"][0]["heading"] == "Notes" and not note["sections"][0]["points"]):
        return None
    return note


def public_note_card(generation: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Library card for one saved generation, or None if it is not a LucidNotes document."""
    if not isinstance(generation, dict):
        return None
    session_id = generation.get("session_id")
    if not session_id:
        return None
    studio = generation.get("studio_note")
    if isinstance(studio, dict) and (studio.get("sections") or studio.get("title")):
        note = normalize_studio_note(studio)
        review = generation.get("studio_review") if isinstance(generation.get("studio_review"), dict) else {}
        card_count = len((review or {}).get("flashcards") or []) or len(review_from_note(note)["flashcards"])
        return {
            "session_id": session_id,
            "title": note["title"],
            "summary": note["summary"],
            "source_kind": note["source_kind"],
            "source_label": note["source_label"],
            "section_count": len(note["sections"]),
            "term_count": len(note["key_terms"]),
            "card_count": card_count,
            "classic": False,
            "updated_at": generation.get("updated_at") or generation.get("created_at") or "",
            "haystack": search_haystack(note),
        }
    if generation.get("source") not in (None, "editor", "studio"):
        return None
    content = generation.get("latex_content") or ""
    if not isinstance(content, str) or content.lstrip().startswith("\\"):
        return None
    plain = re.sub(r"[#>*_`\-]+", " ", content)
    plain = _WS_RE.sub(" ", plain).strip()
    if len(plain) < 40:
        return None
    title = _clean(generation.get("title"), 80) or "Classic note"
    preview = _clean(plain, 180)
    return {
        "session_id": session_id,
        "title": title,
        "summary": preview,
        "source_kind": "classic",
        "source_label": "Classic editor",
        "section_count": 0,
        "term_count": 0,
        "card_count": 0,
        "classic": True,
        "updated_at": generation.get("updated_at") or generation.get("created_at") or "",
        "haystack": f"{title} {plain[:2000]}".lower(),
    }
