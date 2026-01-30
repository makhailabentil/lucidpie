from __future__ import annotations

import re
from typing import Optional, Tuple, Dict


_LUCIDNOTES_TITLE_LINE_RE = re.compile(r"^\s*#{1,6}\s*LucidNotes\s*$", re.IGNORECASE)
_NOTES_FOR_LUCIDNOTES_TITLE_LINE_RE = re.compile(
    r"^\s*#{1,6}\s*Notes\s+for\s+LucidNotes\s*$", re.IGNORECASE
)
_H1_LINE_RE = re.compile(r"^(\s*)#\s+(.+?)\s*$")
_FILE_SECTION_HEADING_RE = re.compile(r"^\s*##\s*FILE:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)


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


def split_markdown_by_file_sections(md: str) -> Tuple[Dict[str, str], str]:
    """
    Split a markdown doc into file-scoped sections using headings of the form:
      ## FILE: <filename>

    Returns:
      (notes_by_file, remainder)

    Where `notes_by_file[filename]` is the markdown content under that file heading
    (excluding the heading line itself), and `remainder` is any markdown before the
    first file heading (or the entire doc if no file headings were found).
    """
    text = (md or "").replace("\r\n", "\n").replace("\r", "\n")
    matches = list(_FILE_SECTION_HEADING_RE.finditer(text))
    if not matches:
        return ({}, text.strip())

    out: Dict[str, str] = {}
    remainder = text[: matches[0].start()].strip()
    for idx, m in enumerate(matches):
        name = (m.group(1) or "").strip()
        if not name:
            continue
        start = m.end()
        end = matches[idx + 1].start() if (idx + 1) < len(matches) else len(text)
        body = text[start:end].strip()
        if not body:
            # Keep an empty entry so the caller can still "account for" the file.
            out.setdefault(name, "")
            continue
        if name in out and out[name].strip():
            out[name] = join_note_batches(out[name], body)
        else:
            out[name] = body
    return (out, remainder)


def extract_file_section_order(md: str) -> list[str]:
    """Return file section names in the order they appear (deduped)."""
    text = (md or "").replace("\r\n", "\n").replace("\r", "\n")
    names: list[str] = []
    try:
        for m in _FILE_SECTION_HEADING_RE.finditer(text):
            n = (m.group(1) or "").strip()
            if n:
                names.append(n)
    except Exception:
        names = []
    seen = set()
    return [n for n in names if not (n in seen or seen.add(n))]


def build_combined_markdown_from_notes_by_file(
    notes_by_file: Dict[str, str],
    file_order: list[str],
    *,
    include_empty_files: bool = False,
) -> str:
    """
    Render a full LucidNotes markdown doc from per-file notes.

    Output format uses stable, parseable section headings:
      ## FILE: <filename>
      <notes...>
    """
    parts: list[str] = []
    order = list(file_order or [])
    if not order:
        order = list(notes_by_file.keys())

    for name in order:
        body = (notes_by_file.get(name) or "").strip()
        if not body and not include_empty_files:
            continue
        parts.append(f"## FILE: {name}\n\n{body}".rstrip())

    return "\n\n---\n\n".join([p for p in parts if p.strip()]).strip()

