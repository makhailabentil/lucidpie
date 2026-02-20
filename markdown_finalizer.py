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


def collapse_newlines_in_math(md: str) -> str:
    """
    Collapse newlines inside math and adjacent to math so equations don't stack vertically.
    Handles $...$, $$...$$, and \\[...\\]. Does not modify content inside fenced code (```...```).
    """
    if not md:
        return md
    out: list[str] = []
    i = 0
    n = len(md)
    in_inline = False
    in_display_double = False
    in_display_bracket = False
    in_code_fence = False
    last_closed_math = False

    while i < n:
        if in_code_fence:
            if i + 3 <= n and md[i : i + 3] == "```":
                out.append("```")
                i += 3
                in_code_fence = False
                continue
            out.append(md[i])
            i += 1
            continue

        if in_display_bracket:
            if i + 1 < n and md[i : i + 2] == "\\]":
                out.append("\\]")
                i += 2
                in_display_bracket = False
                last_closed_math = True
                continue
            if md[i] == "\n":
                out.append(" ")
                i += 1
                continue
            out.append(md[i])
            i += 1
            continue

        if in_display_double:
            if i + 1 < n and md[i : i + 2] == "$$":
                out.append("$$")
                i += 2
                in_display_double = False
                last_closed_math = True
                continue
            if md[i] == "\n":
                out.append(" ")
                i += 1
                continue
            out.append(md[i])
            i += 1
            continue

        if in_inline:
            if md[i] == "\\" and i + 1 < n:
                out.append(md[i])
                out.append(md[i + 1])
                i += 2
                continue
            if md[i] == "$":
                out.append("$")
                i += 1
                in_inline = False
                last_closed_math = True
                continue
            if md[i] == "\n":
                out.append(" ")
                i += 1
                continue
            out.append(md[i])
            i += 1
            continue

        # Normal state
        if md[i] == "\n":
            nl_count = 0
            j = i
            while j < n and md[j] in "\n \r":
                if md[j] == "\n":
                    nl_count += 1
                j += 1
            is_para_break = nl_count >= 2
            if is_para_break:
                out.append("\n\n")
                i = j
                last_closed_math = False
                continue
            if last_closed_math:
                out.append(" ")
                last_closed_math = False
                i = j
                continue
            if j < n and md[j] == "\\" and j + 1 < n and md[j + 1] == "[":
                out.append(" ")
                i = j
                continue
            if j + 1 < n and md[j] == "$" and md[j + 1] == "$" and (j == 0 or md[j - 1] != "\\"):
                out.append(" ")
                i = j
                continue
            if j < n and md[j] == "$" and (j == 0 or md[j - 1] != "\\"):
                out.append(" ")
                i = j
                continue
            out.append(md[i])
            i += 1
            last_closed_math = False
            continue

        last_closed_math = False
        if i + 3 <= n and md[i : i + 3] == "```":
            out.append("```")
            i += 3
            in_code_fence = True
            continue
        if i + 1 < n and md[i : i + 2] == "\\[":
            out.append("\\[")
            i += 2
            in_display_bracket = True
            continue
        if i + 1 < n and md[i : i + 2] == "$$":
            out.append("$$")
            i += 2
            in_display_double = True
            continue
        if md[i] == "\\" and i + 1 < n:
            out.append(md[i])
            out.append(md[i + 1])
            i += 2
            continue
        if md[i] == "$":
            out.append("$")
            i += 1
            in_inline = True
            continue
        out.append(md[i])
        i += 1

    return "".join(out)


def _is_math_only_line(line: str) -> bool:
    """
    True when the (non-list) line is exactly a single-$ math span: $...$
    This is the most reliable signal for "standalone equation" from the model.
    """
    if not line:
        return False
    s = line.strip()
    if not (s.startswith("$") and s.endswith("$") and len(s) >= 2):
        return False
    inner = s[1:-1].strip()
    # Require some LaTeX-ish signal so we don't treat currency as math.
    if not _looks_like_latex(inner) and "=" not in inner:
        return False
    return True


def _to_aligned_display(math_lines: list[str]) -> str:
    """
    Convert multiple standalone $...$ lines into a single display-math aligned block.
    Output uses double-backslash delimiters so Markdown keeps the backslash for KaTeX auto-render:
      \\[
      \\begin{aligned}
      ...
      \\end{aligned}
      \\]
    """
    exprs: list[str] = []
    for ln in math_lines:
        s = (ln or "").strip()
        if s.startswith("$") and s.endswith("$") and len(s) >= 2:
            exprs.append(s[1:-1].strip())
        else:
            exprs.append(s.strip())

    aligned_rows: list[str] = []
    for idx, expr in enumerate(exprs):
        e = (expr or "").strip()
        if not e:
            continue
        # Avoid double-processing if the model already produced alignment.
        if "&" in e or "\\begin{aligned}" in e or "\\end{aligned}" in e:
            aligned_rows.append(e)
            continue

        # Align at the first '=' if present.
        if "=" in e:
            left, right = e.split("=", 1)
            left = left.strip()
            right = right.strip()
            if idx == 0 and left:
                aligned_rows.append(f"{left} &= {right}")
            else:
                # Subsequent lines usually omit the left side; keep alignment column.
                if left:
                    aligned_rows.append(f"{left} &= {right}")
                else:
                    aligned_rows.append(f"&= {right}")
        else:
            # No '=': keep as-is but align subsequent lines under the alignment column.
            if idx == 0:
                aligned_rows.append(e)
            else:
                aligned_rows.append(f"&\\quad {e}")

    # Use '\\\\' in LaTeX for line breaks; in Markdown we need '\\\\\\\\' so the rendered text contains '\\\\'.
    joiner = " \\\\\\\\\n"
    body = joiner.join(aligned_rows).strip()
    return "\n".join(
        [
            "\\\\[",
            "\\\\begin{aligned}",
            body,
            "\\\\end{aligned}",
            "\\\\]",
        ]
    ).strip()


def _upgrade_derivation_blocks(md: str) -> str:
    """
    Upgrade consecutive standalone math lines like:
      $a=b$
      $=c$
    into a single aligned display block.

    We only do this outside code fences.
    """
    if not md:
        return md
    text = md.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    out: list[str] = []
    in_fence = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = (line or "").strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            out.append(line)
            i += 1
            continue
        if in_fence:
            out.append(line)
            i += 1
            continue

        if _is_math_only_line(line):
            block = [line]
            j = i + 1
            while j < len(lines) and _is_math_only_line(lines[j]):
                block.append(lines[j])
                j += 1
            if len(block) >= 2:
                out.append(_to_aligned_display(block))
                i = j
                continue
        out.append(line)
        i += 1

    return "\n".join(out).strip()


def _looks_like_latex(expr: str) -> bool:
    return bool(_LATEX_HINT_RE.search(expr or ""))


def _is_escaped(s: str, idx: int) -> bool:
    return idx > 0 and s[idx - 1] == "\\"


def _unescaped_dollar_positions(s: str) -> list[int]:
    pos: list[int] = []
    for i, ch in enumerate(s or ""):
        if ch == "$" and not _is_escaped(s, i):
            pos.append(i)
    return pos


def _remove_unescaped_dollars(s: str) -> str:
    if not s:
        return s
    out = []
    for i, ch in enumerate(s):
        if ch == "$" and not _is_escaped(s, i):
            continue
        out.append(ch)
    return "".join(out)


def _brace_balance(s: str) -> int:
    """
    Rough heuristic for "math chunk looks truncated".
    Counts '{' minus '}' while ignoring escaped braces like '\\{'.
    """
    if not s:
        return 0
    bal = 0
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "\\" and i + 1 < len(s) and s[i + 1] in "{}$":
            i += 2
            continue
        if ch == "{":
            bal += 1
        elif ch == "}":
            bal -= 1
        i += 1
    return bal


def _outermost_dollar_fix(line: str, start: int, end: int) -> str:
    """
    If a line contains too many '$' (e.g. '$\\frac{a$}{b}$'),
    keep the outermost pair and remove unescaped '$' inside.
    """
    inner = _remove_unescaped_dollars(line[start + 1 : end])
    return line[: start + 1] + inner + line[end:]


def _sanitize_dollar_math_line(line: str) -> str:
    """
    Best-effort repair for common malformed single-$ math:
    - '$\\frac{a$}{b}$' -> '$\\frac{a}{b}$'
    - '$$...$$' should already be handled before calling this
    This is intentionally conservative to avoid touching currency like '$5'.
    """
    if not line or "$" not in line:
        return line

    pos = _unescaped_dollar_positions(line)
    if len(pos) < 3:
        return line

    # Odd counts often come from a stray '$' inside a formula; outermost fix usually repairs it.
    if len(pos) % 2 == 1:
        return _outermost_dollar_fix(line, pos[0], pos[-1])

    # Even counts > 2: could be multiple math segments, or one segment with stray '$'.
    # Try sequential pairing; if any segment looks "broken", fall back to outermost fix.
    suspicious = False
    pairs = list(zip(pos[0::2], pos[1::2]))
    for a, b in pairs:
        seg = line[a + 1 : b]
        if not seg.strip():
            suspicious = True
            break
        bal = _brace_balance(seg)
        # Many LaTeX-heavy segments should have balanced braces.
        if bal != 0 and (_looks_like_latex(seg) or "\\frac" in seg):
            suspicious = True
            break

    if suspicious:
        return _outermost_dollar_fix(line, pos[0], pos[-1])

    return line


def _tighten_single_dollar_math_spacing(line: str) -> str:
    """
    Normalize '$ ... $' -> '$...$' for single-$ math spans.
    Safe for our environment because we render math using single-$ delimiters.
    """
    if not line or "$" not in line:
        return line
    pos = _unescaped_dollar_positions(line)
    if len(pos) < 2 or (len(pos) % 2 == 1):
        return line
    out = []
    last = 0
    for a, b in zip(pos[0::2], pos[1::2]):
        out.append(line[last:a])
        seg = line[a + 1 : b].strip()
        out.append("$" + seg + "$")
        last = b + 1
    out.append(line[last:])
    return "".join(out)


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


_NUMERIC_LIKE_CELL_RE = re.compile(
    r"""^[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+\-]?\d+)?%?$"""
)


def _strip_md_cell(s: str) -> str:
    # Conservative: used only for heuristics when selecting a header row.
    return (s or "").replace("**", "").replace("*", "").replace("`", "").strip()


def _count_numeric_like_cells(row) -> int:
    if not row:
        return 0
    n = 0
    for c in row:
        t = _strip_md_cell(str(c or ""))
        if not t:
            continue
        t = t.replace(" ", "")
        if _NUMERIC_LIKE_CELL_RE.fullmatch(t):
            n += 1
    return n


def _count_letter_cells(row) -> int:
    if not row:
        return 0
    n = 0
    for c in row:
        t = _strip_md_cell(str(c or ""))
        if t and re.search(r"[A-Za-z]", t):
            n += 1
    return n


def _looks_like_data_row(row) -> bool:
    nonempty = [(c or "").strip() for c in (row or []) if (c or "").strip()]
    if not nonempty:
        return False
    num = _count_numeric_like_cells(nonempty)
    letters = _count_letter_cells(nonempty)
    # Data rows often have many numeric cells (odds ratios, counts, etc.)
    return num >= max(2, (len(nonempty) + 1) // 2) and letters <= max(1, len(nonempty) - num)


def _looks_like_header_row(row) -> bool:
    nonempty = [(c or "").strip() for c in (row or []) if (c or "").strip()]
    if not nonempty:
        return False
    num = _count_numeric_like_cells(nonempty)
    letters = _count_letter_cells(nonempty)
    # Headers usually contain mostly words/phrases and few numeric-only cells.
    return letters >= 2 and num <= 1


def _is_placeholder_row(r) -> bool:
    """Row that is empty or only dashes/em-dashes (bogus placeholder from LLMs)."""
    if not r:
        return True
    nonempty = [(c or "").strip() for c in r if (c or "").strip()]
    if not nonempty:
        return True
    return all(re.fullmatch(r"[—–-]+", c) is not None for c in nonempty)


def _looks_like_title_cell(cell) -> bool:
    """True if cell looks like a table title merged into the header row (e.g. 'Congressional Data Example')."""
    if not cell:
        return False
    c = (cell or "").strip()
    if len(c) < 5:
        return False
    # Title often contains these words; column headers like 'Word', 'Odds-Ratio' do not.
    return bool(re.search(r"\b(example|table|figure|congressional|data)\b", c, re.IGNORECASE))


def _header_likeness_score(row) -> tuple:
    """
    Score how much a row looks like a table header (higher = more header-like).
    Used to pick the best header row among many when the model puts headers in any row.
    """
    if not row:
        return (False, True, 0, 0)  # (looks_header, not_data, letters, -nums)
    looks_header = _looks_like_header_row(row)
    looks_data = _looks_like_data_row(row)
    letters = _count_letter_cells(row)
    nums = _count_numeric_like_cells(row)
    # Prefer: header-like, not data-like, more letters, fewer numerics.
    return (looks_header, not looks_data, letters, -nums)


def _pick_best_header_row(parsed_rows, delim_idx: int) -> int:
    """
    Pick the row index that best looks like the table header, from any row.
    Never picks the delimiter row. Excludes placeholder (dash-only) rows.
    """
    candidates = []
    for i, r in enumerate(parsed_rows):
        if _is_table_delimiter_row(r):
            continue
        if _is_placeholder_row(r):
            continue
        candidates.append(i)
    if not candidates:
        return 0
    # Best = highest header-likeness score; tie-break by earlier index.
    return max(candidates, key=lambda i: (_header_likeness_score(parsed_rows[i]), -i))


def _rebuild_table(rows, header_idx: int, delim_idx: int):
    """
    Rebuild a GFM table with:
    - single header row
    - single delimiter row
    - consistent column counts (pad with '—')
    """
    header = rows[header_idx] if 0 <= header_idx < len(rows) else []
    body_rows = []
    for i, r in enumerate(rows):
        if i == header_idx:
            continue
        if i == delim_idx:
            continue
        if _is_table_delimiter_row(r):
            continue
        if _is_placeholder_row(r):
            continue
        body_rows.append(r)

    # If the model merged a title into the first header cell (e.g. "Congressional Data Example| Word | ..."),
    # strip that column from the header only; body rows already have one column per real header (Word, Odds-Ratio, ...).
    if len(header) >= 2 and _looks_like_title_cell(header[0]) and _looks_like_header_row(header[1:]):
        header = header[1:]

    # Use header as source of truth for column count so body rows never force extra/misaligned columns.
    max_cols = max(len(header), 1)

    def norm_row(r):
        r = list(r) if r else []
        r = [(c.strip() if isinstance(c, str) else "") for c in r]
        while len(r) < max_cols:
            r.append("—")
        r = [c if c else "—" for c in r[:max_cols]]
        return r

    header = norm_row(header)
    body_rows = [norm_row(r) for r in body_rows]

    # Normalize columns that are entirely zeros or empty to "—" so they don't look like real data (e.g. model filled with 0).
    _ZERO_OR_EMPTY = frozenset({"0", "0.0", ""})
    for col in range(max_cols):
        if col >= len(header):
            continue
        vals = [(r[col] or "").strip().lower() for r in body_rows if col < len(r)]
        if not vals:
            continue
        if all(v in _ZERO_OR_EMPTY for v in vals):
            for r in body_rows:
                if col < len(r):
                    r[col] = "—"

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
    Deterministic finalization for AI-generated markdown (safety net for OpenAI table generation):
    - Normalize math to single-$ delimiters (repairs $$...$$, \\( ... \\), \\[ ... \\], and some stray-$ cases)
    - Repair common malformed GFM tables (mismatched column counts / delimiter rows)
    - Attempt to unroll single-line tables into multi-line GFM tables
    - Header safety net: scan all table rows and pick the one that best looks like a header (by header-likeness
      score), so the correct header is used whether it is in row 1, row 2, or any later row; never assumes
      header is only in the first or second row.
    """
    if not md:
        return md

    md = md.replace("\r\n", "\n").replace("\r", "\n")
    # Collapse newlines inside $...$, $$...$$, \[...\] so equations don't stack vertically
    md = collapse_newlines_in_math(md)
    # First pass: upgrade multi-line derivations into aligned display blocks
    md = _upgrade_derivation_blocks(md)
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
            # Normalize $$...$$ blocks (single or multi-line) to single-$
            if "$$" in line:
                start = line.find("$$")
                end = line.find("$$", start + 2)
                if end != -1:
                    inner = line[start + 2 : end]
                    inner = _remove_unescaped_dollars(inner)
                    inner = re.sub(r"\s+", " ", inner).strip()
                    line = line[:start] + "$" + inner + "$" + line[end + 2 :]
                    stripped = (line or "").strip()
                else:
                    # Multi-line $$ block: consume until closing $$
                    prefix = line[:start]
                    inner_parts = [line[start + 2 :]]
                    j = i + 1
                    found_end = False
                    while j < len(lines):
                        ln = lines[j]
                        e = ln.find("$$")
                        if e != -1:
                            inner_parts.append(ln[:e])
                            suffix = ln[e + 2 :]
                            found_end = True
                            break
                        inner_parts.append(ln)
                        j += 1
                    if found_end:
                        inner = "\n".join(inner_parts)
                        inner = _remove_unescaped_dollars(inner)
                        inner = re.sub(r"\s+", " ", inner).strip()
                        line = prefix + "$" + inner + "$" + suffix
                        stripped = (line or "").strip()
                        i = j  # we'll advance once at bottom

            # Normalize LaTeX-style inline delimiters to single-$.
            # IMPORTANT: keep '\\[' '\\]' intact because we use it for display math (doc-like layout).
            if "\\(" in line or "\\)" in line:
                line = line.replace("\\(", "$").replace("\\)", "$")
                stripped = (line or "").strip()

            # Standalone bracketed LaTeX -> single-$
            if stripped.startswith("[") and stripped.endswith("]") and "](" not in stripped:
                inner = stripped[1:-1].strip()
                if _looks_like_latex(inner):
                    inner = _remove_unescaped_dollars(inner)
                    inner = re.sub(r"\s+", " ", inner).strip()
                    out_lines.append("$" + inner + "$")
                    i += 1
                    continue

            # Fix common stray-$ patterns within single-$ math spans
            line = _sanitize_dollar_math_line(line)
            line = _tighten_single_dollar_math_spacing(line)

            # Table blocks (including lines with a prefix before the first pipe, e.g. "AND: | a | b |")
            # Support both:
            # - Leading-pipe rows: "| a | b |"
            # - GFM rows without outer pipes: "a | b"
            if "|" in line and line.count("|") >= 2:

                def table_part(l: str):
                    if "|" not in l:
                        return None, None
                    s = (l or "").rstrip("\n")
                    t = s.strip()
                    if not t:
                        return None, None

                    idx = s.find("|")

                    # Case 1: already starts with a pipe (may still have a label prefix like "AND: | ... |").
                    if t.startswith("|"):
                        prefix = s[:idx].rstrip()
                        part = s[idx:]
                        if part.strip().startswith("|") and part.count("|") >= 2:
                            return prefix, part
                        return None, None

                    # Case 2: GFM style without outer pipes: "a | b | c"
                    if s.count("|") < 2:
                        return None, None
                    left = s[:idx].rstrip()
                    right = s[idx + 1 :]
                    # Treat a leading "LABEL:" as a real prefix; otherwise left is the first cell.
                    if left.endswith(":"):
                        norm = "|" + right
                        norm = norm.strip()
                        if not norm.startswith("|"):
                            norm = "|" + norm
                        if not norm.endswith("|"):
                            norm = norm + "|"
                        return left, norm

                    norm = "| " + left.strip() + " | " + right.strip()
                    if not norm.strip().endswith("|"):
                        norm = norm.rstrip() + " |"
                    return "", norm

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
                            # Robust: pick the row that best looks like a header from *any* row (not just 1st or 2nd).
                            header_idx = _pick_best_header_row(parsed_rows, best_delim)
                            # Final guard: never use delimiter row as header.
                            if header_idx < len(parsed_rows) and _is_table_delimiter_row(parsed_rows[header_idx]):
                                header_idx = best_delim + 1 if best_delim + 1 < len(parsed_rows) else max(0, best_delim - 1)
                            rebuilt = _rebuild_table(parsed_rows, header_idx=header_idx, delim_idx=best_delim)
                            out_lines.extend(rebuilt)
                        else:
                            # No delimiter row: pick the row that best looks like a header from any row.
                            header_idx = _pick_best_header_row(parsed_rows, delim_idx=-1)
                            rebuilt = _rebuild_table(parsed_rows, header_idx=header_idx, delim_idx=-1)
                            out_lines.extend(rebuilt)
                    else:
                        # Not enough rows to be a real table; emit original parts
                        out_lines.extend(expanded_parts)

                    i = j
                    continue

        out_lines.append(line)
        i += 1

    return "\n".join(out_lines).strip()

