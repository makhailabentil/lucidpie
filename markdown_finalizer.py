"""
Deterministic markdown cleanup for LucidPie generations.

Goals:
- Make AI output render reliably in the frontend preview (GFM tables, KaTeX display math).
- Be deterministic (no additional LLM calls) and safe (never rewrite code fences).
"""

from __future__ import annotations

import re

_LATEX_HINT_RE = re.compile(r"(\\[a-zA-Z]+|\\frac|\\log|\\left|\\right|[_^])")
_TABLE_DELIM_CELL_RE = re.compile(r"^\s*:?-{3,}:?\s*$")
_INLINE_TABLE_DELIM_ROW_RE = re.compile(r"\|\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|")


def _looks_like_latex(expr: str) -> bool:
    return bool(_LATEX_HINT_RE.search(expr or ""))


def _split_table_row(line: str):
    """
    Split a markdown table row into cells.
    Expects the table part to start with '|'. Returns list[str] or None.
    """
    if not line:
        return None
    s = line.strip()
    if not s.startswith("|"):
        return None
    # remove leading/trailing pipes for splitting
    if s.endswith("|"):
        s = s[1:-1]
    else:
        s = s[1:]
    return [c.strip() for c in s.split("|")]


def _is_table_delimiter_row(cells) -> bool:
    if not cells:
        return False
    # Ignore empty cells created by '||' or leading/trailing pipes
    nonempty = [(c or "").strip() for c in cells if (c or "").strip() != ""]
    if not nonempty:
        return False
    return all(_TABLE_DELIM_CELL_RE.match(c) for c in nonempty)


def _rebuild_table(rows, header_idx: int, delim_idx: int):
    """
    Rebuild a GFM table with:
    - single header row
    - single delimiter row
    - consistent column counts (pad with '—')
    """
    header = rows[header_idx] if 0 <= header_idx < len(rows) else []
    def is_placeholder_row(r) -> bool:
        if not r:
            return True
        nonempty = [(c or "").strip() for c in r if (c or "").strip()]
        if not nonempty:
            return True
        # Rows that are only dashes/em-dashes are often bogus placeholder headers from LLMs.
        # Example: "| — | — | — |" preceding the real header.
        return all(re.fullmatch(r"[—–-]+", c) is not None for c in nonempty)

    body_rows = []
    for i, r in enumerate(rows):
        if i == header_idx:
            continue
        if i == delim_idx:
            continue
        if _is_table_delimiter_row(r):
            continue
        if is_placeholder_row(r):
            continue
        body_rows.append(r)

    max_cols = 0
    for r in [header] + body_rows:
        max_cols = max(max_cols, len(r))
    max_cols = max(max_cols, 1)

    def norm_row(r):
        r = list(r) if r else []
        r = [(c.strip() if isinstance(c, str) else "") for c in r]
        while len(r) < max_cols:
            r.append("—")
        r = [c if c else "—" for c in r[:max_cols]]
        return r

    header = norm_row(header)
    body_rows = [norm_row(r) for r in body_rows]
    delim = ["---"] * max_cols

    def fmt_row(r):
        return "| " + " | ".join(r) + " |"

    out = [fmt_row(header), fmt_row(delim)]
    out.extend(fmt_row(r) for r in body_rows)
    return out


def _unroll_inline_table(part: str):
    """
    If an LLM outputs a whole table in a single line (common when table parsing is missing),
    try to split it into header + delimiter + body rows so downstream repair can rebuild it.

    Example (single line):
      | A | B ||---|---|| 1 | 2 || 3 | 4 |
    """
    if not part:
        return None
    s = part.strip()
    if not s.startswith("|"):
        return None
    # Only attempt when it's truly single-line table markup that includes a delimiter row.
    m = _INLINE_TABLE_DELIM_ROW_RE.search(s)
    if not m:
        return None

    header_str = s[: m.start()].rstrip()
    delim_str = s[m.start() : m.end()]
    rest_str = s[m.end() :].lstrip()

    header_cells = _split_table_row(header_str if header_str.endswith("|") else (header_str + "|"))
    delim_cells = _split_table_row(delim_str)
    if not header_cells or not delim_cells:
        return None

    # Column count from delimiter row (includes empty cells if present).
    target_cols = max(len(delim_cells), len(header_cells), 1)

    out = []
    out.append("| " + " | ".join(header_cells) + " |")
    out.append("| " + " | ".join(["---"] * target_cols) + " |")

    if not rest_str:
        return out
    if not rest_str.startswith("|"):
        # Can't safely parse body rows without row starts.
        return out

    body_cells = _split_table_row(rest_str)
    if body_cells is None:
        return out

    rows = []
    cur = []
    for c in body_cells:
        # When rows are concatenated, end-of-row + next-row-start becomes '||',
        # which manifests as an empty cell when splitting.
        if c == "" and len(cur) >= target_cols:
            if cur:
                rows.append(cur)
            cur = []
            continue
        if len(cur) >= target_cols:
            rows.append(cur)
            cur = []
        cur.append(c)
    if cur:
        rows.append(cur)

    for r in rows:
        out.append("| " + " | ".join(r) + " |")
    return out


def canonicalize_generated_markdown(md: str) -> str:
    """
    Deterministic finalization for AI-generated markdown:
    - Convert standalone bracketed LaTeX lines like `[ ... ]` -> `\\[ ... \\]` (display math)
    - Repair common malformed GFM tables (mismatched column counts / delimiter rows)
    - Attempt to unroll single-line tables into multi-line GFM tables
    """
    if not md:
        return md

    md = md.replace("\r\n", "\n").replace("\r", "\n")
    lines = md.split("\n")
    out_lines = []

    in_fence = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = (line or "").strip()

        # Code fences: never rewrite inside
        if stripped.startswith("```"):
            in_fence = not in_fence
            out_lines.append(line)
            i += 1
            continue

        if not in_fence:
            # Standalone bracketed LaTeX -> display math
            if stripped.startswith("[") and stripped.endswith("]") and "](" not in stripped:
                inner = stripped[1:-1].strip()
                if _looks_like_latex(inner):
                    out_lines.append(r"\[" + inner + r"\]")
                    i += 1
                    continue

            # Table blocks (including lines with a prefix before the first pipe, e.g. "AND: | a | b |")
            if "|" in line and line.count("|") >= 2:

                def table_part(l: str):
                    if "|" not in l:
                        return None, None
                    idx = l.find("|")
                    prefix = l[:idx].rstrip()
                    part = l[idx:]
                    if part.strip().startswith("|") and part.count("|") >= 2:
                        return prefix, part
                    return None, None

                prefix0, part0 = table_part(line)
                if part0 is not None:
                    # Collect contiguous table-ish lines
                    prefixes = []
                    parts = []
                    j = i
                    while j < len(lines):
                        pfx, part = table_part(lines[j])
                        if part is None:
                            break
                        # If a new prefixed table starts on the next line, don't merge it into the current table block.
                        # This prevents sequences like:
                        #   AND: | ... |
                        #   OR:  | ... |
                        # from being treated as one giant table.
                        if j > i and pfx:
                            break
                        prefixes.append(pfx)
                        parts.append(part)
                        j += 1

                    # Emit any prefixes as standalone lines (keeps "AND:" style markers)
                    for pfx in prefixes:
                        if pfx:
                            out_lines.append(pfx)

                    parsed_rows = []
                    expanded_parts = []
                    for part in parts:
                        unrolled = _unroll_inline_table(part)
                        if unrolled:
                            expanded_parts.extend(unrolled)
                        else:
                            expanded_parts.append(part)

                    for part in expanded_parts:
                        cells = _split_table_row(part)
                        if cells is not None:
                            parsed_rows.append(cells)

                    # If we have at least 2 rows, attempt to repair
                    if len(parsed_rows) >= 2:
                        delim_indices = [
                            idx for idx, r in enumerate(parsed_rows) if _is_table_delimiter_row(r)
                        ]
                        if delim_indices:
                            # Choose delimiter row with max columns (handles "double header" malformed output)
                            best_delim = max(delim_indices, key=lambda k: len(parsed_rows[k]))
                            header_idx = max(best_delim - 1, 0)
                            # Special case: some models emit a placeholder header row full of dashes/em-dashes,
                            # then the delimiter row, then the *real* header. Promote the real header.
                            try:
                                hdr = parsed_rows[header_idx] if 0 <= header_idx < len(parsed_rows) else []
                                hdr_nonempty = [(c or "").strip() for c in (hdr or []) if (c or "").strip()]
                                hdr_is_placeholder = bool(hdr_nonempty) and all(
                                    re.fullmatch(r"[—–-]+", c) is not None for c in hdr_nonempty
                                )
                                after_delim_idx = best_delim + 1
                                if hdr_is_placeholder and after_delim_idx < len(parsed_rows):
                                    candidate = parsed_rows[after_delim_idx]
                                    cand_nonempty = [(c or "").strip() for c in (candidate or []) if (c or "").strip()]
                                    cand_has_letters = any(re.search(r"[A-Za-z]", c or "") for c in cand_nonempty)
                                    if cand_nonempty and cand_has_letters and not _is_table_delimiter_row(candidate):
                                        header_idx = after_delim_idx
                            except Exception:
                                pass
                            rebuilt = _rebuild_table(parsed_rows, header_idx=header_idx, delim_idx=best_delim)
                            out_lines.extend(rebuilt)
                        else:
                            rebuilt = _rebuild_table(parsed_rows, header_idx=0, delim_idx=-1)
                            out_lines.extend(rebuilt)
                    else:
                        # Not enough rows to be a real table; emit original parts
                        out_lines.extend(expanded_parts)

                    i = j
                    continue

        out_lines.append(line)
        i += 1

    return "\n".join(out_lines).strip()

