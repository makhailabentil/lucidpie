from __future__ import annotations

import re
from typing import Optional


_LUCIDNOTES_TITLE_LINE_RE = re.compile(r"^\s*#{1,6}\s*LucidNotes\s*$", re.IGNORECASE)
_NOTES_FOR_LUCIDNOTES_TITLE_LINE_RE = re.compile(
    r"^\s*#{1,6}\s*Notes\s+for\s+LucidNotes\s*$", re.IGNORECASE
)
_H1_LINE_RE = re.compile(r"^(\s*)#\s+(.+?)\s*$")


def _split_lines(md: str) -> list[str]:
    return (md or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")


def strip_leading_lucidnotes_title(md: str) -> str:
    """
    Remove a leading '# LucidNotes' (or '# Notes for LucidNotes') heading if present.
    Leaves all other headings intact.
    """
    lines = _split_lines(md)
    i = 0
    while i < len(lines) and not (lines[i] or "").strip():
        i += 1
    if i >= len(lines):
        return ""

    first = lines[i]
    if _LUCIDNOTES_TITLE_LINE_RE.match(first) or _NOTES_FOR_LUCIDNOTES_TITLE_LINE_RE.match(first):
        i += 1
        while i < len(lines) and not (lines[i] or "").strip():
            i += 1
        return "\n".join(lines[i:]).strip()
    return "\n".join(lines).strip()


def demote_leading_h1(md: str) -> str:
    """
    If the first non-empty line is an H1 ('# ...'), demote it to an H2 ('## ...').
    This keeps the section title but avoids resetting the document-level heading when appending.
    """
    lines = _split_lines(md)
    i = 0
    while i < len(lines) and not (lines[i] or "").strip():
        i += 1
    if i >= len(lines):
        return ""

    m = _H1_LINE_RE.match(lines[i])
    if m:
        indent, text = m.group(1), m.group(2)
        lines[i] = f"{indent}## {text}"
    return "\n".join(lines).strip()


def _has_trailing_divider(md: str) -> bool:
    lines = _split_lines(md)
    i = len(lines) - 1
    while i >= 0 and not (lines[i] or "").strip():
        i -= 1
    if i < 0:
        return False
    return (lines[i] or "").strip() == "---"


def _has_leading_divider(md: str) -> bool:
    lines = _split_lines(md)
    i = 0
    while i < len(lines) and not (lines[i] or "").strip():
        i += 1
    if i >= len(lines):
        return False
    return (lines[i] or "").strip() == "---"


def join_note_batches(existing_notes: str, new_notes: str) -> str:
    """
    Join `existing_notes` and `new_notes` with a single horizontal rule divider.
    Avoids inserting duplicate '---' if either side already has it.
    """
    existing = (existing_notes or "").strip()
    new = (new_notes or "").strip()
    if not existing:
        return new
    if not new:
        return existing

    if _has_trailing_divider(existing) or _has_leading_divider(new):
        return existing.rstrip() + "\n\n" + new.lstrip()
    return existing.rstrip() + "\n\n---\n\n" + new.lstrip()


def prepare_new_generation_markdown(md: str, *, title: Optional[str], appending: bool) -> str:
    """
    Normalize a freshly generated markdown batch before storing/appending.
    - Never keep a leading '# LucidNotes' title line
    - When appending to an existing doc, demote the leading H1 to H2 so it reads like a section
    """
    out = strip_leading_lucidnotes_title(md)
    if appending:
        out = demote_leading_h1(out)
    return out.strip()

