"""
FastAPI web application for LucidPie.
Provides REST API and serves frontend for generating cheatsheets.
"""

import os
import re
import shutil
import tempfile
import uuid
import asyncio
import json
import zipfile
import concurrent.futures
import time
import html as html_lib
from datetime import date, datetime, timezone
from pathlib import Path
from typing import List, Optional, Dict, Any
from collections import defaultdict
import uvicorn

from fastapi import FastAPI, File, UploadFile, Form, HTTPException, Query, Depends, Header, Request
from fastapi.requests import Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from starlette.middleware.base import BaseHTTPMiddleware
from lucidpie.security_middleware import SecurityHeadersMiddleware
from lucidpie.rate_limiter import RateLimitMiddleware
from lucidpie.background_tasks import get_task_queue
from lucidpie.markdown_finalizer import canonicalize_generated_markdown
from lucidpie import title_utils
from lucidpie.note_formatting import (
    prepare_new_generation_markdown,
    join_note_batches,
    split_markdown_by_file_sections,
    build_combined_markdown_from_notes_by_file,
    extract_file_section_order,
)

from lucidpie.api import CheatsheetGenerator
from lucidpie.config import GeneratorConfig
from lucidpie import auth
# Import functions from auth module
create_user = auth.create_user
authenticate_user = auth.authenticate_user
verify_token = auth.verify_token
get_user_credits = auth.get_user_credits
use_credit = auth.use_credit
add_credits = auth.add_credits
create_token = auth.create_token
find_user_by_oauth = auth.find_user_by_oauth
find_user_by_email = auth.find_user_by_email
generate_reset_token = auth.generate_reset_token
validate_reset_token = auth.validate_reset_token
mark_reset_token_used = auth.mark_reset_token_used
update_user_password = auth.update_user_password
get_user_subscription_tier = auth.get_user_subscription_tier
has_feature_access = auth.has_feature_access
from lucidpie.oauth_flow import (
    OAuthFlowError,
    begin_oauth,
    complete_oauth,
    enabled_providers,
    oauth_error_redirect,
    render_signed_in_page,
)
from lucidpie.database import (
    create_generation, get_user_generations, get_generation_by_session_id, update_generation,
    get_conversations as db_get_conversations, get_conversation as db_get_conversation,
    get_conversation_by_session_id as db_get_conversation_by_session_id,
    create_conversation as db_create_conversation, update_conversation as db_update_conversation,
    delete_conversation as db_delete_conversation,
    acquire_stream_lock, release_stream_lock,
)
from lucidpie.payments import get_pricing_plans, create_paypal_order, process_payment
from lucidpie import usage_meter
from lucidpie import plans as lp_plans

def _spend_credits(user_id: str, kind: str) -> bool:
    """Spend the credits for one action (plans.CREDIT_COSTS): weekly credits, then extra, then old-pack credits."""
    try:
        return usage_meter.spend(user_id, lp_plans.plan_for_user(user_id), lp_plans.CREDIT_COSTS[kind], kind)
    except Exception as exc:  # noqa: BLE001
        print(f"[credits] spend failed for {user_id}: {exc}")
        return False


# Every OpenAI client made from here on records real token usage and cost per user (usage_meter.py).
try:
    usage_meter.install()
except Exception as _meter_err:  # noqa: BLE001
    print(f"[usage] metering not installed: {_meter_err}")
# Import academic_resources_service - try multiple methods for compatibility
# If import fails, create a dummy class so the app can still start
AcademicResourcesService = None
try:
    # First try: relative import (should work when inside package)
    from .academic_resources_service import AcademicResourcesService
except ImportError:
    try:
        # Second try: direct import from package
        from lucidpie.academic_resources_service import AcademicResourcesService
    except ImportError:
        try:
            # Third try: import directly from file path
            import importlib.util
            import sys
            from pathlib import Path
            current_dir = Path(__file__).parent
            file_path = current_dir / 'academic_resources_service.py'
            if file_path.exists():
                spec = importlib.util.spec_from_file_location("academic_resources_service", file_path)
                academic_resources_service = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(academic_resources_service)
                AcademicResourcesService = academic_resources_service.AcademicResourcesService
            else:
                print(f"Warning: academic_resources_service.py not found at {file_path}. Academic resources feature will be disabled.")
        except Exception as e:
            # If all else fails, log warning but don't crash
            print(f"Warning: Could not import AcademicResourcesService: {e}. Academic resources feature will be disabled.")
            AcademicResourcesService = None
from lucidpie.production_config import (
    PRODUCTION, HOST, PORT, MAX_UPLOAD_SIZE,
    UPLOAD_DIR, OUTPUT_DIR, ALLOWED_ORIGINS,
    CLEANUP_INTERVAL, FILE_RETENTION, TESSERACT_CMD,
    ADMIN_EMAILS
)
from lucidpie.database import DB_DIR  # Import DB_DIR to calculate relative paths
from lucidpie.data_export import (
    anonymize_generations, export_to_csv, get_upload_statistics,
    export_all_data
)

# In-memory tutor lecture sessions (per-process)
tutor_sessions: Dict[str, Dict[str, Any]] = {}
# No persistence; lightweight for prototype / single-instance usage

_DEFAULT_LUCIDNOTES_TITLES = {
    "",
    "lucidnotes",
    "notes",
    "untitled",
    "untitled document",
    "document",
    "new document",
}

_DEFAULT_CONVERSATION_TITLES = {
    "",
    "new chat",
    "chat",
    "conversation",
    "untitled",
}


def _is_default_conversation_title(title: Optional[str]) -> bool:
    t = (title or "").strip()
    if not t:
        return True
    norm = re.sub(r"\s+", " ", t).strip().lower()
    return norm in _DEFAULT_CONVERSATION_TITLES


def _auto_title_conversation_if_needed(user_id: str, conversation_id: str) -> Optional[str]:
    """
    Auto-title a conversation once based on its first turns if the title is still default.
    """
    try:
        conv = db_get_conversation(str(user_id), conversation_id)
        if not conv:
            return None
        if conv.get("title_auto"):
            return conv.get("title")
        if not _is_default_conversation_title(conv.get("title")):
            return conv.get("title")
        msgs = conv.get("messages") or []
        # Need at least first user message to title well
        first_user = ""
        first_assistant = ""
        for m in msgs:
            if not first_user and (m.get("role") == "user") and (m.get("content") or "").strip():
                first_user = (m.get("content") or "").strip()[:500]
            elif first_user and not first_assistant and (m.get("role") == "assistant") and (m.get("content") or "").strip():
                first_assistant = (m.get("content") or "").strip()[:300]
            if first_user and first_assistant:
                break
        if not first_user:
            return conv.get("title")

        # Gather existing titles to avoid exact duplicates.
        existing_titles: List[str] = []
        try:
            existing_titles.extend([c.get("title", "") for c in (db_get_conversations(str(user_id)) or [])])
        except Exception:
            pass
        try:
            existing_titles.extend(
                [g.get("title", "") for g in (get_user_generations(str(user_id), include_editor_sessions=True) or [])]
            )
        except Exception:
            pass
        existing_prompt_lines: List[str] = []
        try:
            seen_norm = set()
            for t in existing_titles:
                tt = (t or "").strip()
                if not tt:
                    continue
                norm = re.sub(r"\s+", " ", tt).strip().lower()
                if not norm or norm in seen_norm:
                    continue
                seen_norm.add(norm)
                existing_prompt_lines.append(tt)
                if len(existing_prompt_lines) >= 15:
                    break
        except Exception:
            existing_prompt_lines = []
        existing_part = ""
        if existing_prompt_lines:
            existing_part = (
                "Avoid these existing titles (do NOT output them exactly):\n- "
                + "\n- ".join(existing_prompt_lines)
                + "\n\n"
            )

        from lucidpie.openai_processor import OpenAIProcessor

        processor = OpenAIProcessor()
        suggested = ""
        if processor and processor.client:
            prompt = f"""You are naming a tutoring/chat conversation like ChatGPT.
Generate ONE short, specific title that reflects the topic.

Rules:
- 3–8 words
- Title Case
- No quotes
- No trailing punctuation
- Avoid generic words like Chat, Conversation, New Chat
- If a similar title already exists, choose a different angle/wording

{existing_part}User: {first_user}
{f'Assistant (start): {first_assistant}' if first_assistant else ''}"""
            try:
                r = processor.client.chat.completions.create(
                    model=processor.model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=24,
                    temperature=0.6,
                )
                suggested = (r.choices[0].message.content or "").strip()
            except Exception:
                suggested = ""

        if not suggested:
            suggested = first_user[:60]

        new_title = _dedupe_title(
            _sanitize_short_title(suggested, fallback="New chat"),
            existing_titles,
            hints=title_utils.title_hints_from_text(f"{first_user}\n{first_assistant}".strip()),
            unique_hint=conversation_id,
        )

        if _is_default_conversation_title(new_title):
            new_title = "Study Help"

        db_update_conversation(str(user_id), conversation_id, {"title": new_title, "title_auto": True})
        return new_title
    except Exception:
        return None


def _is_default_lucidnotes_title(title: Optional[str]) -> bool:
    t = (title or "").strip()
    if not t:
        return True
    norm = re.sub(r"\s+", " ", t).strip().lower()
    if norm in _DEFAULT_LUCIDNOTES_TITLES:
        return True
    if norm.startswith("notes for "):
        return True
    return False


def _sanitize_short_title(raw: str, fallback: str = "LucidNotes") -> str:
    return title_utils.sanitize_short_title(raw, fallback=fallback)


def _dedupe_title(
    candidate: str,
    existing_titles: List[str],
    *,
    hints: Optional[List[str]] = None,
    unique_hint: Optional[str] = None,
) -> str:
    return title_utils.dedupe_title(candidate, existing_titles, hints=hints, unique_hint=unique_hint)


def _auto_title_lucidnotes_session_if_needed(
    user_id: str,
    session_id: str,
    markdown_text: str,
    file_names: Optional[List[str]] = None,
) -> Optional[str]:
    """
    Auto-title a LucidNotes editor session once, if its current title is still the default.
    This is safe to call multiple times (idempotent via title_auto flag).
    """
    try:
        gen = get_generation_by_session_id(user_id, session_id)
        if not gen:
            return None
        if gen.get("title_auto"):
            return gen.get("title")
        if not _is_default_lucidnotes_title(gen.get("title")):
            return gen.get("title")
        md = (markdown_text or "").strip()
        if len(md) < 80:
            return gen.get("title")

        # Keep input short (cost + latency)
        snippet = md[:3000]
        files_part = ""
        if file_names:
            safe_names = [str(n) for n in file_names if n]
            if safe_names:
                files_part = "Files: " + ", ".join(safe_names[:6])

        # Gather a short list of existing titles to avoid exact duplicates.
        existing_titles_for_prompt: List[str] = []
        try:
            existing_titles_for_prompt.extend(
                [g.get("title", "") for g in (get_user_generations(user_id, include_editor_sessions=True) or [])]
            )
        except Exception:
            pass
        try:
            existing_titles_for_prompt.extend([c.get("title", "") for c in (db_get_conversations(str(user_id)) or [])])
        except Exception:
            pass
        existing_prompt_lines: List[str] = []
        try:
            seen_norm = set()
            for t in existing_titles_for_prompt:
                tt = (t or "").strip()
                if not tt:
                    continue
                norm = re.sub(r"\s+", " ", tt).strip().lower()
                if not norm or norm in seen_norm:
                    continue
                seen_norm.add(norm)
                existing_prompt_lines.append(tt)
                if len(existing_prompt_lines) >= 15:
                    break
        except Exception:
            existing_prompt_lines = []
        existing_part = ""
        if existing_prompt_lines:
            existing_part = (
                "Avoid these existing titles (do NOT output them exactly):\n- "
                + "\n- ".join(existing_prompt_lines)
                + "\n\n"
            )

        # AI title
        from lucidpie.openai_processor import OpenAIProcessor

        processor = OpenAIProcessor()
        suggested = ""
        if processor and processor.client:
            prompt = (
                "You are naming a study notes document.\n"
                "Given the excerpt below, propose ONE short, specific, ChatGPT-style title.\n\n"
                "Rules:\n"
                "- 3–8 words\n"
                "- Title Case\n"
                "- No quotes\n"
                "- No trailing punctuation\n"
                "- Avoid generic words like LucidNotes, Notes, Document\n"
                "- Prefer concrete topic keywords (course, concept, theorem, dataset, system, protocol, etc.)\n"
                "- If multiple files cover different topics, choose an umbrella title or combine the top 2 topics with '&'\n"
                "- If a similar title already exists, choose a different angle/wording\n\n"
                f"{files_part}\n\n"
                f"{existing_part}"
                "Excerpt:\n"
                f"{snippet}\n"
            ).strip()
            try:
                r = processor.client.chat.completions.create(
                    model=processor.model,
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=24,
                    temperature=0.6,
                )
                suggested = (r.choices[0].message.content or "").strip()
            except Exception:
                suggested = ""

        if not suggested:
            # Heuristic fallback: first markdown heading or first line
            m = re.search(r"^\s*#+\s+(.+)$", snippet, flags=re.MULTILINE)
            suggested = (m.group(1) if m else "").strip()
            if not suggested:
                suggested = (snippet.splitlines()[0] if snippet else "").strip()

        new_title = _sanitize_short_title(suggested, fallback="LucidNotes")
        if _is_default_lucidnotes_title(new_title):
            # Last fallback: try file name
            if file_names:
                base = Path(file_names[0]).stem
                new_title = _sanitize_short_title(base, fallback="LucidNotes")

        # Dedupe vs existing user-visible titles for the same user (generations + conversations)
        existing = existing_titles_for_prompt or []
        new_title = _dedupe_title(
            new_title,
            existing,
            hints=(
                title_utils.title_hints_from_file_names(file_names, max_hints=3)
                + title_utils.title_hints_from_text(snippet, max_hints=3)
            ),
            unique_hint=session_id,
        )

        update_generation(user_id, session_id, {"title": new_title, "title_auto": True})
        return new_title
    except Exception:
        return None


class LoginRequest(BaseModel):
    email: str
    password: str


class SignupRequest(BaseModel):
    name: str
    email: str
    password: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class PdfExportRequest(BaseModel):
    session_id: str
    title: Optional[str] = None
    rendered_html: str
    width_px: Optional[int] = None
    background: Optional[str] = None

# Single source of truth for math delimiter instructions (notetaking/tutoring; KaTeX uses single $)
MATH_DELIMITER_RULE = (
    "Math formulas: Use ONLY single $ as the delimiter. Output $(formula)$ for every equation; NEVER use $$. "
    "Example: $x^2 + 3x$ or $\\frac{a}{b}$. Wrap the ENTIRE equation in one $...$ pair; never put $ inside the formula. "
    "Do NOT put line breaks inside the $...$ block—one equation must be on one line so it renders horizontally (e.g. $O_{w_i} = \\frac{1}{f}\\frac{u}{w}$). "
    "Prefer inline math in the sentence (e.g. 'Defined as $O = w_r/w_d$') so equations sit in the line; use display/centered math only for long derivations or numbered equations."
)
MATH_DELIMITER_RULE_SHORT = "Math: Use ONLY single $ as the delimiter: $(formula)$; never use $$. Example: $x^2 + 3x$."

# When reproducing tables from source: copy numbers exactly; do not swap or transpose columns
TABLE_DATA_RULE = (
    "When reproducing a table from the source document, copy every number and label EXACTLY as in the source. "
    "Do NOT swap or transpose columns (e.g. keep 'Frequency in Republican Speech' and 'Frequency in Democratic Speech' in the same order as the source, and put the correct value in each column). "
    "Preserve exact numerical values; do not guess or approximate."
)

# Same quality/style as initial study notes generation—used when chat adds or expands notes
NOTES_TEACHER_DEPTH_RULES = (
    "TEACHER-LEVEL DEPTH (mirror a great classroom lecture — never thin bullet dumps):\n"
    "- Scale depth to the topic: substantive/technical material needs multi-section coverage, not a 1-page skim.\n"
    "- For each major concept include, in order when applicable:\n"
    "  1) Intuition & big picture (why it matters + a concrete analogy),\n"
    "  2) Core mechanism / labeled diagram or schematic description (piece-by-piece),\n"
    "  3) Full worked example or step-by-step derivation/trace with real numbers or states,\n"
    "  4) Common misconceptions, edge cases, and 'watch out' tips,\n"
    "  5) Recap + study/recall cues (2–4 quick check-yourself prompts a student can answer from memory).\n"
    "- Use clear callouts like **Definition**, **Worked example**, **Watch out**, and **Check yourself**.\n"
    "- Prefer thorough structured notes over terse summaries. Do NOT use jargon labels like 'Socratic' or 'stochastic' in headings."
)

NOTES_APPEND_QUALITY_RULES = (
    "When writing content inside NOTES_APPEND, produce clean, well-structured STUDY NOTES in MARKDOWN that match "
    "the SAME style, depth, and quality as the initial study notes already in the document.\n"
    "FORMAT RULES:\n"
    "- Use ## for major topic headings and ### / #### for sub-sections.\n"
    "- Use bullet lists, numbered lists, and short paragraphs. **Bold** key terms and definitions.\n"
    "- " + MATH_DELIMITER_RULE + "\n"
    "- " + TABLE_DATA_RULE + "\n"
    "- Tables must have ALL cells filled with real data (use N/A or — only if the source has no value). "
    "NEVER leave table cells empty or use placeholder dashes when real data exists.\n"
    "- Do NOT wrap output in triple-backtick code fences.\n"
    "- Be comprehensive and educational—same depth and clarity as the rest of the document.\n"
    "- When explaining a concept, include: definition, intuition, mathematical formulation (if relevant), and examples.\n"
    + NOTES_TEACHER_DEPTH_RULES
)

_LATEX_HINT_RE = re.compile(r"(\\[a-zA-Z]+|\\frac|\\log|\\left|\\right|[_^])")
_TABLE_DELIM_CELL_RE = re.compile(r"^\s*:?-{3,}:?\s*$")
_INLINE_TABLE_DELIM_ROW_RE = re.compile(r"\|\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|")


def _looks_like_latex(expr: str) -> bool:
    return bool(_LATEX_HINT_RE.search(expr or ""))


def _is_table_delimiter_row(cells) -> bool:
    if not cells:
        return False
    # Ignore empty cells created by '||' or leading/trailing pipes
    nonempty = [(c or "").strip() for c in cells if (c or "").strip() != ""]
    if not nonempty:
        return False
    return all(_TABLE_DELIM_CELL_RE.match(c) for c in nonempty)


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
        body_rows.append(r)

    max_cols = 0
    for r in [header] + body_rows:
        max_cols = max(max_cols, len(r))
    max_cols = max(max_cols, 1)

    def norm_row(r):
        r = list(r) if r else []
        r = [(c.strip() if isinstance(c, str) else "") for c in r]
        # pad
        while len(r) < max_cols:
            r.append("—")
        # fill empties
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


def _canonicalize_generated_markdown(md: str) -> str:
    """
    Legacy local finalizer (UNUSED). All note generation uses markdown_finalizer.canonicalize_generated_markdown
    for table/header safety net and math normalization. Kept only for reference; do not use in new code.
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
                # Peek if this starts a table-ish run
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

# Set Tesseract path if provided (for Docker/containerized deployments)
if TESSERACT_CMD:
    try:
        import pytesseract
        pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
    except ImportError:
        pass

# Create FastAPI app
import logging as _logging

# Live tutor drawing pipeline: show its INFO lines in the server log (which drawing route ran, image
# API calls and their results). Python's default only prints warnings, which hid why boards had no picture.
for _name in ("sketch_pipeline", "sketch_service", "board_contract", "live_tutor",
              "lucidpie.sketch_pipeline", "lucidpie.sketch_service", "lucidpie.board_contract", "lucidpie.live_tutor"):
    _lg = _logging.getLogger(_name)
    _lg.setLevel(_logging.INFO)
    if not _lg.handlers:
        _h = _logging.StreamHandler()
        _h.setFormatter(_logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        _lg.addHandler(_h)
        _lg.propagate = False

app = FastAPI(
    title="LucidPie API",
    description="Generate LaTeX cheatsheets from various file formats",
    version="1.0.0"
)

# Request logging middleware - logs EVERY request so we can verify process-document is received
class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        method = request.method
        path = request.url.path
        print(f"[RECV] {method} {path}", flush=True)
        if path == "/api/editor/process-document":
            print(f"[RECV] process-document request reached the app (method={method})", flush=True)
        response = await call_next(request)
        if path == "/api/editor/process-document":
            print(f"[RECV] process-document response status={response.status_code}", flush=True)
        return response


# Security headers middleware - must be added first to apply to all responses
app.add_middleware(SecurityHeadersMiddleware)


class _FreshStaticMiddleware(BaseHTTPMiddleware):
    """Scripts and styles: the browser must check for a newer copy on every page load (a cheap 304 when nothing
    changed). Without this a browser kept running old code for a while after an update (e.g. the old voice code
    that played the robot voice on the greeting)."""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/") and path.endswith((".js", ".css", ".html", ".mjs")):
            response.headers["Cache-Control"] = "no-cache"
        return response


app.add_middleware(_FreshStaticMiddleware)

# Rate limiting middleware - prevent abuse
app.add_middleware(RateLimitMiddleware)

# CORS middleware for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Request logging - add last so it runs first (outermost); confirms request reached the app
app.add_middleware(RequestLoggingMiddleware)

from lucidpie.notes_api import router as notes_router  # noqa: E402

app.include_router(notes_router)

# Create directories with error handling
try:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Created directories: UPLOAD_DIR={UPLOAD_DIR}, OUTPUT_DIR={OUTPUT_DIR}")
except Exception as e:
    print(f"Warning: Could not create directories: {e}")
    # Try to continue anyway - directories might already exist

# Initialize background task queue on startup
@app.on_event("startup")
async def startup_event():
    """Initialize background services on startup."""
    task_queue = get_task_queue()
    print(f"Background task queue initialized (max concurrent: {task_queue.max_concurrent})")
    _start_illustration_prewarm()
    _start_greeting_voice_prewarm()


def _start_greeting_voice_prewarm() -> None:
    """Record the board greetings in Graham's and Ginger's real voices once (kept on the disk), so the first
    words anyone hears are instant and never depend on a voice call made while the page loads."""
    import threading

    def run() -> None:
        try:
            from lucidpie import deepinfra_tts, sample_lessons as sl

            if not deepinfra_tts.available():
                return
            for line in sl.FIXED_LINES:
                voices = ["ginger"] if "Ginger" in line else (["graham"] if "Graham" in line else ["graham", "ginger"])
                for v in voices:
                    if sl.cached_audio(line, v, "natural"):
                        continue
                    got = deepinfra_tts.synthesize(line, v, 1.0, "mp3", 20.0)
                    if got:
                        sl.store_audio(line, v, "natural", got[0], got[2])
            print("[tts] greeting voices ready")
        except Exception as exc:  # noqa: BLE001
            print(f"[tts] greeting prewarm skipped: {exc}")

    threading.Thread(target=run, daemon=True).start()


def _start_illustration_prewarm() -> None:
    """Draw the reference illustrations once (plant vs animal cell, subduction and volcano) in the background,
    so they are cached on the disk and the logs prove the image pipeline works after every deploy.
    Cached subjects cost nothing; set LT_PREWARM_ILLUSTRATIONS=0 to turn it off."""
    import threading

    if os.getenv("LT_PREWARM_ILLUSTRATIONS", "1") == "0":
        return

    def run() -> None:
        log = _logging.getLogger("lucidpie.live_tutor")
        try:
            try:
                from lucidpie import sketch_pipeline as sp, sketch_service as ss  # type: ignore
            except Exception:  # noqa: BLE001
                import sketch_pipeline as sp  # type: ignore
                import sketch_service as ss  # type: ignore
            if not ss.image_gen_provider():
                log.warning("illustration prewarm skipped: no image API key")
                return
            client = None
            try:
                from openai import OpenAI

                client = OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None
            except Exception:  # noqa: BLE001
                client = None
            for subject in ("plant vs animal cell", "subduction and volcano"):
                rep: Dict[str, Any] = {}
                out = sp.resolve(subject, subject, client=client, model="gpt-4o-mini", report=rep)
                log.info("illustration prewarm: %s -> %s (models %s) %s", subject, rep.get("route"),
                         ",".join(ss.openai_image_models()), json.dumps({k: v for k, v in rep.items() if k != "subject"})[:600])
                if not out:
                    log.error("illustration prewarm FAILED for %r: %s", subject, getattr(ss, "LAST_ERROR", ""))
            # Style lab gallery: each candidate house style draws the two reference subjects once (cached).
            if os.getenv("LT_STYLE_LAB", "1") != "0":
                for sid in ss.STYLE_CANDIDATES:
                    for subject in ss.STYLE_LAB_SUBJECTS:
                        rep = {}
                        out = sp.resolve(subject, subject, client=client, model="gpt-4o-mini", report=rep, style_id=sid)
                        log.info("style lab: %s / %s -> %s", sid, subject, rep.get("route") if out else "FAILED")
            # End to end for an ordinary question (no starter topic): the real classifier decides, then draws.
            if client is not None:
                import time as _time

                try:
                    from lucidpie import board_contract as bc  # type: ignore
                except Exception:  # noqa: BLE001
                    import board_contract as bc  # type: ignore
                q = "How do bees make honey?"  # not a starter topic: exercises the real drawing classifier
                r = bc.make_resolver(client, "gpt-4o-mini", q)
                r.start()
                t0 = _time.time()
                while _time.time() - t0 < 90 and not r.ready(r.subject(), q):
                    _time.sleep(1)
                log.info("illustration self-test: %r -> wants=%s subject=%r ready=%s (%.0fs)", q, r.wants(), r.subject(),
                         r.ready(r.subject(), q), _time.time() - t0)
                r.shutdown()
        except Exception:  # noqa: BLE001
            _logging.getLogger("lucidpie.live_tutor").exception("illustration prewarm crashed")

    threading.Thread(target=run, name="illustration-prewarm", daemon=True).start()

# Security
security = HTTPBearer(auto_error=False)

# Load and cache HTML files at module import time
_html_cache = {}
_static_dir = Path(__file__).parent / "static"

def _load_html_file(filename: str) -> str:
    """Load HTML file from static directory."""
    html_path = _static_dir / filename
    if html_path.exists():
        try:
            return html_path.read_text(encoding="utf-8")
        except Exception as e:
            print(f"Error reading {filename}: {e}")
            return f"<html><body><h1>Error loading {filename}</h1></body></html>"
    return f"<html><body><h1>File {filename} not found</h1></body></html>"

# Pre-load all HTML files
_html_cache["index"] = _load_html_file("index.html")
_html_cache["login"] = _load_html_file("login.html")
_html_cache["signup"] = _load_html_file("signup.html")
_html_cache["pricing"] = _load_html_file("pricing.html")
_html_cache["dashboard"] = _load_html_file("dashboard.html")
_html_cache["about"] = _load_html_file("about.html")
_html_cache["generate"] = _load_html_file("generate.html")
print(f"Loaded {len(_html_cache)} HTML files")

# Authentication dependency
async def get_current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security)):
    """Get current user from JWT token."""
    if not credentials:
        raise HTTPException(status_code=401, detail="Not authenticated")
    
    payload = verify_token(credentials.credentials)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    return payload


# Admin authentication dependency
async def verify_admin(authorization: Optional[str] = Header(None)):
    """Verify that the authenticated user is an admin."""
    try:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Authentication required")
        
        token = authorization.replace("Bearer ", "")
        payload = verify_token(token)
        if not payload:
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        
        email = payload.get("email", "").lower()
        
        # Check if user is admin
        if not ADMIN_EMAILS:
            print(f"[Admin] ADMIN_EMAILS is empty or not set. Configured admins: {ADMIN_EMAILS}")
            raise HTTPException(
                status_code=403,
                detail="Admin access required. ADMIN_EMAILS environment variable not configured."
            )
        
        if email not in ADMIN_EMAILS:
            print(f"[Admin] Access denied for {email}. Configured admins: {ADMIN_EMAILS}")
            raise HTTPException(
                status_code=403,
                detail="Admin access required. This endpoint is restricted to administrators."
            )
        
        print(f"[Admin] Access granted for {email}")
        return payload
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin] Error in verify_admin: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Admin verification error: {str(e)}")

# Serve static files (CSS, JS) - mount after routes to avoid conflicts
# Note: Static files are served via FastAPI's StaticFiles

# HTML Routes
@app.get("/robots.txt")
async def robots_txt():
    """Serve robots.txt for search engine crawlers."""
    robots_content = """User-agent: *
Allow: /
Allow: /generate
Allow: /about
Allow: /pricing
Disallow: /api/
Disallow: /dashboard
Disallow: /login
Disallow: /signup

Sitemap: https://lucidpie.com/sitemap.xml
"""
    return Response(content=robots_content, media_type="text/plain")


@app.get("/sitemap.xml")
async def sitemap_xml():
    """Generate and serve sitemap.xml for SEO."""
    from datetime import datetime
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    sitemap = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
        xsi:schemaLocation="http://www.sitemaps.org/schemas/sitemap/0.9
        http://www.sitemaps.org/schemas/sitemap/0.9/sitemap.xsd">
    <url>
        <loc>https://lucidpie.com/</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>weekly</changefreq>
        <priority>1.0</priority>
    </url>
    <url>
        <loc>https://lucidpie.com/generate</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>weekly</changefreq>
        <priority>0.9</priority>
    </url>
    <url>
        <loc>https://lucidpie.com/live-tutor</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>weekly</changefreq>
        <priority>0.9</priority>
    </url>
    <url>
        <loc>https://lucidpie.com/about</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>monthly</changefreq>
        <priority>0.8</priority>
    </url>
    <url>
        <loc>https://lucidpie.com/pricing</loc>
        <lastmod>{current_date}</lastmod>
        <changefreq>monthly</changefreq>
        <priority>0.8</priority>
    </url>
</urlset>"""
    return Response(content=sitemap, media_type="application/xml")
    robots_content = """User-agent: *
Allow: /
Disallow: /api/
Disallow: /admin/
Sitemap: https://www.lucidpie.com/sitemap.xml
"""
    return Response(
        content=robots_content,
        media_type="text/plain",
        headers={
            "Cache-Control": "public, max-age=86400"  # Cache for 1 day
        }
    )

@app.get("/")
async def read_root():
    """The root is the app itself (like chatgpt.com): a new Live Tutor lesson.
    The old marketing page stays on disk (static/index.html) but is no longer served here."""
    # ALWAYS read file directly - never use cache (for live updates in Docker)
    html_path = _static_dir / "live-tutor.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: index.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/login")
async def login_page():
    """Serve the login page."""
    return _auth_page("login.html")

@app.get("/signup")
async def signup_page():
    """Serve the signup page."""
    return _auth_page("signup.html")

@app.get("/pricing")
async def pricing_page():
    """Serve the pricing page."""
    # ALWAYS read file directly - never use cache (so Docker mount changes are visible)
    html_path = _static_dir / "pricing.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: pricing.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/about")
async def about_page():
    """Serve the about page."""
    # ALWAYS read file directly - never use cache (for live updates in Docker)
    html_path = _static_dir / "about.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: about.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/privacy")
async def privacy_page():
    """Serve the privacy policy page."""
    # ALWAYS read file directly - never use cache
    html_path = _static_dir / "privacy.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: privacy.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/terms")
async def terms_page():
    """Serve the terms of service page."""
    # ALWAYS read file directly - never use cache
    html_path = _static_dir / "terms.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: terms.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/lucidnotes")
async def lucidnotes_page():
    """Serve the LucidNotes study library (durable notes, search, and review)."""
    html_path = _static_dir / "notes.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: notes.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate, max-age=0", "Pragma": "no-cache", "Expires": "0"},
    )


@app.get("/lucidnotes/classic")
async def lucidnotes_classic_page(session: Optional[str] = None):
    """The Classic editor is retired: old links open the note (or the library) in LucidNotes."""
    if session:
        from urllib.parse import quote as _q
        return RedirectResponse(url="/lucidnotes?note=" + _q(str(session)[:120], safe=""), status_code=307)
    return RedirectResponse(url="/lucidnotes", status_code=307)


@app.get("/live-tutor/lesson/{lesson_id}")
async def live_tutor_lesson_page(lesson_id: str):
    """A lesson's own address (like a ChatGPT conversation URL): the page reopens that lesson."""
    return await live_tutor_page()


@app.get("/live-tutor")
async def live_tutor_page():
    """Serve the Live Handwritten AI Tutor whiteboard page."""
    html_path = _static_dir / "live-tutor.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: live-tutor.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


@app.get("/generate")
async def generate_page():
    """
    Legacy route for LucidNotes.
    Keep for backwards compatibility but redirect to /lucidnotes so there is a single canonical entrypoint.
    """
    return RedirectResponse(url="/lucidnotes", status_code=307)

@app.get("/draft")
async def draft_page():
    """Legacy draft URL — prefer draft.html when present, else LucidNotes."""
    html_path = _static_dir / "draft.html"
    if not html_path.exists():
        return RedirectResponse(url="/lucidnotes", status_code=307)
    return HTMLResponse(
        content=html_path.read_text(encoding="utf-8"),
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )

@app.get("/dashboard")
async def dashboard_page():
    """Serve the dashboard page."""
    return HTMLResponse(
        content=_html_cache.get("dashboard", "<html><body><h1>Error</h1></body></html>"),
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"}
    )

@app.get("/forgot-password")
async def forgot_password_page():
    """Serve the forgot password page."""
    html_path = _static_dir / "forgot-password.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: forgot-password.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )

@app.get("/reset-password")
async def reset_password_page():
    """Serve the reset password page."""
    html_path = _static_dir / "reset-password.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: reset-password.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )


@app.get("/verify-email")
async def verify_email_page():
    """Serve the email verification page."""
    html_path = _static_dir / "verify-email.html"
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = "<html><body><h1>Error: verify-email.html not found</h1></body></html>"
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0"
        }
    )


@app.post("/api/generate")
async def generate_cheatsheet(
    files: List[UploadFile] = File(None),  # Optional - can be empty for books-only
    title: str = Form("Cheatsheet"),
    max_pages: int = Form(1),
    optimal_pages: str = Form("false"),
    selected_books: Optional[str] = Form(None),  # JSON string of selected book IDs
    authorization: Optional[str] = Header(None)
):
    """
    Generate cheatsheet from uploaded files.
    Requires authentication and credits.
    
    Args:
        files: List of uploaded files
        title: Document title
        max_pages: Maximum number of pages
        optimal_pages: If "true", generate comprehensive coverage of all topics
        authorization: Bearer token for authentication
    
    Returns:
        JSON with session_id for downloading
    """
    # Check authentication
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required. Please login or sign up.")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token. Please login again.")
    
    user_id = payload["user_id"]
    
    # Check if user has access to academic resources feature (legal OER sources)
    has_academic_resources = has_feature_access(user_id, "academic_resources_access")
    
    # Parse selected books if provided (only for users with academic resources access)
    selected_book_ids = []
    if selected_books and has_academic_resources:
        try:
            selected_book_ids = json.loads(selected_books)
        except:
            selected_book_ids = []
    
    # Check and use credit
    if not _spend_credits(user_id, "classic"):
        raise HTTPException(
            status_code=402,
            detail="You're out of credits for this week. See Plans to get more."
        )
    
    # Handle optimal pages option - calculate based on content, not hardcoded 50
    is_optimal = optimal_pages.lower() == "true"
    
    # DEBUG: Log received values
    print(f"[DEBUG] Received request:")
    print(f"  - max_pages from form: {max_pages}")
    print(f"  - optimal_pages: {optimal_pages}")
    print(f"  - is_optimal: {is_optimal}")
    
    # Validate that user has either files or books (or both)
    has_files = files and len(files) > 0
    has_books = selected_book_ids and len(selected_book_ids) > 0
    
    if not has_files and not has_books:
        raise HTTPException(
            status_code=400, 
            detail="Please upload files OR select books (or both) to generate a cheatsheet."
        )
    
    # Supported file extensions
    SUPPORTED_EXTENSIONS = {
        '.pdf', '.docx', '.pptx', '.txt', '.md', '.markdown',
        '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif'
    }
    
    # Validate file types and sizes (only if files are provided)
    total_size = 0
    invalid_files = []
    for file in (files or []):
        # Check file extension
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in SUPPORTED_EXTENSIONS:
            invalid_files.append(f"{file.filename} (unsupported type: {file_ext})")
            continue
        
        # Check file size
        file.file.seek(0, 2)  # Seek to end
        size = file.file.tell()
        file.file.seek(0)  # Reset
        total_size += size
        if size > MAX_UPLOAD_SIZE:
            raise HTTPException(
                status_code=400,
                detail=f"File {file.filename} exceeds maximum size of {MAX_UPLOAD_SIZE / 1024 / 1024:.1f}MB"
            )
    
    if invalid_files:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file types detected. Please upload only: PDF, DOCX, PPTX, Images, Text, or Markdown files.\n\nInvalid files:\n" + "\n".join(invalid_files)
        )
    
    # Create unique session ID
    session_id = str(uuid.uuid4())
    session_dir = UPLOAD_DIR / session_id
    session_dir.mkdir(exist_ok=True)
    
    try:
        # Save uploaded files and collect metadata
        saved_files = []
        file_metadata = []  # Detailed metadata for analytics/data sales
        print(f"Processing {len(files)} files for session {session_id}")
        
        for i, file in enumerate(files):
            file_path = session_dir / file.filename
            file_size = 0
            
            # Save file and get size
            with open(file_path, "wb") as f:
                shutil.copyfileobj(file.file, f)
            # Get file size after writing
            file_size = file_path.stat().st_size
            
            # Store relative path from data directory for portability
            relative_path = None
            try:
                relative_path = file_path.relative_to(DB_DIR)
                saved_files.append(str(relative_path))
            except ValueError:
                # If not relative to DB_DIR, store full path as fallback
                saved_files.append(str(file_path))
            
            # Collect detailed metadata for analytics
            file_ext = Path(file.filename).suffix.lower() if file.filename else ""
            file_metadata.append({
                "filename": file.filename,
                "file_path": str(relative_path) if relative_path else str(file_path),
                "file_size": file_size,  # Size in bytes
                "file_type": file_ext,  # .pdf, .docx, .png, etc.
                "content_type": file.content_type if hasattr(file, 'content_type') else None,
                "uploaded_at": datetime.utcnow().isoformat()
            })
            
            if (i + 1) % 10 == 0:
                print(f"Saved {i + 1}/{len(files)} files...")
        
        print(f"All files saved. Starting generation with parallel processing...")
        
        # Create generator config with defaults (no TOC by default)
        config = GeneratorConfig(
            max_pages=max_pages,
            target_chars_per_page=3000,
            paper_size="a4paper",
            font_size=11,
            title=title,
            author="",
            include_toc=False  # No table of contents by default
        )
        
        # Generate cheatsheet (LaTeX)
        generator = CheatsheetGenerator(config)
        output_file = OUTPUT_DIR / f"{session_id}.tex"
        
        try:
            # Convert relative paths to absolute paths for parsing
            # saved_files contains relative paths from DB_DIR (e.g., "uploads/{session_id}/file.pdf")
            absolute_file_paths = []
            for file_path in saved_files:
                if Path(file_path).is_absolute():
                    absolute_file_paths.append(file_path)
                else:
                    # Convert relative path to absolute path
                    absolute_path = DB_DIR / file_path
                    if absolute_path.exists():
                        absolute_file_paths.append(str(absolute_path))
                    else:
                        # Fallback: try original path
                        absolute_file_paths.append(file_path)
                        print(f"Warning: File not found at {absolute_path}, trying original path: {file_path}")
            
            print(f"Generating cheatsheet from {len(absolute_file_paths)} files...")
            print(f"Files to process: {[Path(f).name for f in absolute_file_paths]}")
            
            # For optimal pages, calculate based on content size
            actual_max_pages = max_pages
            parsed_content = None
            
            print(f"[DEBUG] Mode: {'OPTIMAL' if is_optimal else 'MANUAL'}")
            print(f"[DEBUG] Initial max_pages: {max_pages}")
            
            if is_optimal:
                # Parse files first to estimate content
                print("Calculating optimal page count...")
                parsed_content = generator.parse_files(absolute_file_paths)
                total_chars = sum(len(c.get('text', '')) for c in parsed_content)
                # ~2500 chars per page in two-column layout, max 10 pages
                estimated_pages = max(1, min(10, (total_chars // 2500) + 1))
                actual_max_pages = estimated_pages
                print(f"Content size: {total_chars} chars -> Optimal pages: {actual_max_pages}")
            else:
                print(f"[DEBUG] MANUAL MODE - Using exact page count: {max_pages}")
            
            print(f"[DEBUG] FINAL actual_max_pages being sent to generator: {actual_max_pages}")
            
            # Pass pre-parsed content to avoid double parsing
            # Note: selected_books parameter removed since book search feature was removed
            generator.generate_from_files(
                absolute_file_paths,  # Use absolute paths for parsing
                str(output_file),
                title=title,
                max_pages=actual_max_pages,
                parsed_contents=parsed_content  # None if not optimal, pre-parsed if optimal
            )
            print(f"Generation complete: {output_file}")
            
            # Verify the output file has content
            if output_file.exists():
                with open(output_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                    if 'No content available' in content or len(content) < 500:
                        print(f"Warning: Generated LaTeX file seems empty or minimal")
                        print(f"File size: {len(content)} bytes")
        except ValueError as e:
            # Re-raise ValueError as 400 (user error)
            raise HTTPException(status_code=400, detail=str(e))
        except Exception as e:
            # Clean up on error
            import traceback
            error_msg = f"Error processing files: {str(e)}"
            print(f"Generation error: {error_msg}")
            print(traceback.format_exc())
            raise HTTPException(
                status_code=500,
                detail=error_msg
            )
        
        # Read LaTeX content to store in database
        latex_content = None
        if output_file.exists():
            try:
                with open(output_file, 'r', encoding='utf-8') as f:
                    latex_content = f.read()
            except Exception as e:
                print(f"[SAVE] Warning: Could not read LaTeX content: {str(e)}")
        
        # Save generation history
        try:
            print(f"[SAVE] Attempting to save generation history for user {user_id}")
            print(f"[SAVE] Title: {title}, Files: {saved_files}, Pages: {actual_max_pages}, Session: {session_id}")
            # Store file paths (already relative to DB_DIR from above) and metadata
            generation_record = create_generation(
                user_id=user_id,
                title=title,
                files=saved_files if saved_files else [],  # Already relative paths
                max_pages=actual_max_pages,
                output_file=str(output_file),
                session_id=session_id,
                is_optimal=is_optimal,
                selected_books=selected_book_ids if selected_book_ids else None,
                latex_content=latex_content,  # Store LaTeX content for regeneration
                file_metadata=file_metadata  # Detailed upload metadata for analytics
            )
            print(f"[SAVE] Generation history saved successfully for user {user_id}")
            print(f"[SAVE] Generation ID: {generation_record.get('generation_id', 'N/A')}")
        except Exception as e:
            print(f"[SAVE] ERROR: Could not save generation history: {str(e)}")
            import traceback
            traceback.print_exc()
        
        # Send cheatsheet complete email
        try:
            from lucidpie.email_service import send_cheatsheet_complete_email
            from lucidpie.auth import find_user_by_email
            user_email = payload.get("email", "")
            user = find_user_by_email(user_email)
            if user:
                send_cheatsheet_complete_email(
                    user_email,
                    user.get("name", "User"),
                    title,
                    session_id,
                    actual_max_pages
                )
        except Exception as e:
            print(f"[Generate] Warning: Could not send completion email: {str(e)}")
        
        # Check if credits are low and send warning
        try:
            remaining_credits = get_user_credits(user_id)
            if remaining_credits <= 2 and remaining_credits > 0:
                from lucidpie.email_service import send_credit_low_warning_email
                from lucidpie.auth import find_user_by_email
                user_email = payload.get("email", "")
                user = find_user_by_email(user_email)
                if user:
                    send_credit_low_warning_email(user_email, user.get("name", "User"), remaining_credits)
        except Exception as e:
            print(f"[Generate] Warning: Could not check/send credit warning: {str(e)}")
        
        # Return session ID for downloading
        return JSONResponse({
            "session_id": session_id,
            "title": title,
            "status": "success"
        })
    
    except ValueError as e:
        # User-friendly error messages (e.g., missing tesseract)
        raise HTTPException(status_code=400, detail=str(e))
    except ImportError as e:
        # Missing dependencies
        raise HTTPException(status_code=500, detail=f"Missing dependency: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating cheatsheet: {str(e)}")
    
    finally:
        # Cleanup uploaded files after a delay (or use background task)
        # For now, we'll keep them for debugging
        pass


async def compile_latex_to_pdf(tex_file: Path) -> Optional[Path]:
    """Compile LaTeX file to PDF using pdflatex."""
    import subprocess
    import shutil
    
    # Check if pdflatex is available
    if not shutil.which('pdflatex'):
        print("pdflatex not found in PATH")
        return None
    
    # Ensure tex_file is an absolute path
    tex_file = tex_file.resolve()
    pdf_file = tex_file.with_suffix('.pdf')
    output_dir = tex_file.parent
    
    # Ensure output directory exists
    output_dir.mkdir(parents=True, exist_ok=True)
    
    try:
        # Run pdflatex twice (first pass for references, second for final output)
        # Use absolute path for tex_file and run from output directory
        for run in [1, 2]:
            result = subprocess.run(
                [
                    'pdflatex',
                    '-interaction=nonstopmode',
                    '-output-directory', str(output_dir),
                    str(tex_file)  # Use absolute path
                ],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=str(output_dir)  # Run from output directory
            )
            
            if result.returncode != 0:
                error_msg = result.stderr or result.stdout
                # Limit error message length to avoid log spam
                error_preview = error_msg[:1000] if error_msg else "Unknown error"
                print(f"PDF compilation warning (run {run}): {error_preview}")
                # Still try second run even if first fails - LaTeX often has warnings but still produces PDF
        
        # Check if PDF was created (even if pdflatex returned non-zero, PDF might still be valid)
        if pdf_file.exists() and pdf_file.stat().st_size > 0:
            print(f"PDF compiled successfully: {pdf_file.name} ({pdf_file.stat().st_size} bytes)")
            return pdf_file
        else:
            # PDF not created - check for common issues
            print(f"ERROR: PDF file not created or is empty at {pdf_file}")
            # Check if there are LaTeX error files
            log_file = tex_file.with_suffix('.log')
            if log_file.exists():
                with open(log_file, 'r', encoding='utf-8', errors='ignore') as f:
                    log_content = f.read()
                    # Look for critical errors
                    if 'Fatal' in log_content or 'Error' in log_content:
                        error_lines = [line for line in log_content.split('\n') if 'Error' in line or 'Fatal' in line][:5]
                        print(f"LaTeX errors found: {error_lines}")
            # Print more debug info
            if pdf_file.exists():
                print(f"  File exists but size is {pdf_file.stat().st_size} bytes")
            else:
                print(f"  File does not exist at {pdf_file}")
            return None
    
    except FileNotFoundError:
        print("pdflatex not found. Please install a LaTeX distribution.")
        return None
    except subprocess.TimeoutExpired:
        print("PDF compilation timed out.")
        return None
    except Exception as e:
        print(f"Error compiling PDF: {str(e)}")
        import traceback
        print(traceback.format_exc())
        return None


def generate_docx_from_tex(tex_file: Path, output_file: Path, title: str) -> Path:
    """Generate DOCX file from LaTeX content."""
    try:
        from docx import Document
        from docx.shared import Pt
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        import re
        
        # Read LaTeX file
        with open(tex_file, 'r', encoding='utf-8') as f:
            latex_content = f.read()
        
        # Create DOCX document
        doc = Document()
        
        # Add title
        title_para = doc.add_heading(title, 0)
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        
        # Remove LaTeX commands and extract content
        # Remove document class, packages, begin/end document
        content = re.sub(r'\\documentclass.*?\{.*?\}', '', latex_content)
        content = re.sub(r'\\usepackage.*?\{.*?\}', '', content)
        content = re.sub(r'\\begin\{document\}', '', content)
        content = re.sub(r'\\end\{document\}', '', content)
        content = re.sub(r'\\maketitle', '', content)
        
        # Remove LaTeX sectioning commands but keep text
        content = re.sub(r'\\section\*?\{(.*?)\}', r'\n\n\1\n', content)
        content = re.sub(r'\\subsection\*?\{(.*?)\}', r'\n\n\1\n', content)
        content = re.sub(r'\\subsubsection\*?\{(.*?)\}', r'\n\n\1\n', content)
        
        # Remove other LaTeX commands
        content = re.sub(r'\\textbf\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\textit\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\texttt\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\emph\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\url\{(.*?)\}', r'\1', content)
        content = re.sub(r'\\href\{(.*?)\}\{(.*?)\}', r'\2 (\1)', content)
        
        # Remove itemize/enumerate environments but keep items
        content = re.sub(r'\\begin\{itemize\}', '', content)
        content = re.sub(r'\\end\{itemize\}', '', content)
        content = re.sub(r'\\begin\{enumerate\}', '', content)
        content = re.sub(r'\\end\{enumerate\}', '', content)
        content = re.sub(r'\\item\s+', '• ', content)
        
        # Remove math mode (simplified)
        content = re.sub(r'\$.*?\$', '[math]', content)
        content = re.sub(r'\\\[.*?\\\]', '[math]', content)
        
        # Remove remaining LaTeX commands
        content = re.sub(r'\\[a-zA-Z]+\*?(\[.*?\])?(\{.*?\})*', '', content)
        content = re.sub(r'\{|\}', '', content)
        
        # Split into paragraphs
        paragraphs = [p.strip() for p in content.split('\n\n') if p.strip()]
        
        for para in paragraphs:
            if not para:
                continue
            
            # Check if it's a heading (all caps or starts with #)
            lines = para.split('\n')
            if len(lines) == 1 and (lines[0].isupper() or len(lines[0]) < 50):
                doc.add_heading(lines[0], level=2)
            else:
                # Regular paragraph
                p = doc.add_paragraph()
                # Handle bullet points
                if para.startswith('•'):
                    p.style = 'List Bullet'
                    para = para[1:].strip()
                
                # Split by newlines to handle line breaks
                for line in para.split('\n'):
                    if line.strip():
                        run = p.add_run(line.strip() + ' ')
                        run.font.size = Pt(11)
        
        # Save document
        doc.save(output_file)
        return output_file
    
    except ImportError:
        raise HTTPException(
            status_code=500,
            detail="python-docx is required for DOCX generation. Please install it."
        )
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error generating DOCX: {str(e)}"
        )


@app.get("/api/download/{session_id}")
async def download_cheatsheet(
    session_id: str, 
    format: str = Query("tex", regex="^(tex|pdf|docx)$"),
    authorization: Optional[str] = Header(None)
):
    """
    Download cheatsheet in specified format.
    
    Args:
        session_id: Session ID from generation
        format: Output format (tex, pdf, or docx)
        authorization: Bearer token for authentication
    
    Returns:
        File download
    """
    # Verify authentication
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database to ensure we use the correct user_id
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    # Get generation record to verify ownership and get LaTeX content
    generation = get_generation_by_session_id(db_user_id, session_id)
    
    if not generation:
        raise HTTPException(status_code=404, detail="Cheatsheet not found. Please generate it first.")
    
    # Verify ownership
    if generation.get("user_id") != db_user_id:
        raise HTTPException(status_code=403, detail="You don't have permission to download this cheatsheet.")
    
    title = generation.get("title", "Cheatsheet")
    latex_content = generation.get("latex_content")
    
    tex_file = OUTPUT_DIR / f"{session_id}.tex"
    
    # If file doesn't exist but we have LaTeX content, regenerate it
    if not tex_file.exists() and latex_content:
        print(f"[DOWNLOAD] File not found, regenerating from stored LaTeX content for session {session_id}")
        try:
            tex_file.parent.mkdir(parents=True, exist_ok=True)
            with open(tex_file, 'w', encoding='utf-8') as f:
                f.write(latex_content)
            print(f"[DOWNLOAD] Regenerated LaTeX file from database")
        except Exception as e:
            print(f"[DOWNLOAD] ERROR regenerating file: {str(e)}")
            raise HTTPException(
                status_code=500,
                detail="Could not regenerate cheatsheet. Please try generating it again."
            )
    elif not tex_file.exists():
        raise HTTPException(
            status_code=404, 
            detail="Cheatsheet file not found and cannot be regenerated. Please generate it again."
        )
    
    # Extract title from LaTeX if not already set
    if not title or title == "Cheatsheet":
        try:
            with open(tex_file, 'r', encoding='utf-8') as f:
                content = f.read()
                title_match = re.search(r'\\title\{(.*?)\}', content)
                if title_match:
                    title = title_match.group(1)
        except:
            pass
    
    title_safe = title.replace(' ', '_')
    
    if format == "tex":
        return FileResponse(
            tex_file,
            media_type="application/x-tex",
            filename=f"{title_safe}.tex"
        )
    
    elif format == "pdf":
        try:
            pdf_file = await compile_latex_to_pdf(tex_file)
            if pdf_file and pdf_file.exists():
                return FileResponse(
                    pdf_file,
                    media_type="application/pdf",
                    filename=f"{title_safe}.pdf"
                )
            else:
                # Fallback: return LaTeX file with error message
                raise HTTPException(
                    status_code=500,
                    detail="PDF compilation failed. LaTeX distribution (pdflatex) may not be installed or there was a compilation error. Please try downloading the LaTeX (.tex) file instead and compile it locally."
                )
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"PDF compilation error: {str(e)}. Please try downloading the LaTeX (.tex) file instead."
            )
    
    elif format == "docx":
        docx_file = OUTPUT_DIR / f"{session_id}.docx"
        generate_docx_from_tex(tex_file, docx_file, title)
        return FileResponse(
            docx_file,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=f"{title_safe}.docx"
        )
    
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported format: {format}. Use tex, pdf, or docx.")


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "version": "1.0.0"}


@app.get("/api/debug/ping")
async def debug_ping():
    """Debug: confirm requests reach the server. Returns immediately."""
    print("[DEBUG] ping received", flush=True)
    return {"ok": True, "message": "Server received request"}


@app.get("/api/formats")
async def get_supported_formats():
    """Get list of supported file formats."""
    return {
        "formats": [
            {"ext": ".pdf", "name": "PDF", "description": "Portable Document Format"},
            {"ext": ".docx", "name": "Word Document", "description": "Microsoft Word"},
            {"ext": ".pptx", "name": "PowerPoint", "description": "Microsoft PowerPoint"},
            {"ext": ".png", "name": "PNG Image", "description": "Image (OCR required)"},
            {"ext": ".jpg", "name": "JPEG Image", "description": "Image (OCR required)"},
            {"ext": ".jpeg", "name": "JPEG Image", "description": "Image (OCR required)"},
            {"ext": ".txt", "name": "Text File", "description": "Plain text"},
            {"ext": ".md", "name": "Markdown", "description": "Markdown format"},
        ]
    }


# Authentication endpoints
@app.post("/api/auth/login")
async def api_login(request: LoginRequest, http_request: Request):
    """Login endpoint."""
    try:
        # Normalize email (lowercase)
        email = request.email.lower().strip()
        
        user = authenticate_user(email, request.password)
        if not user:
            # Check if user exists to provide better error message
            from lucidpie.auth import find_user_by_email
            existing_user = find_user_by_email(email)
            if existing_user:
                if existing_user.get("auth_method") == "oauth":
                    raise HTTPException(
                        status_code=401,
                        detail="This account uses Google or Microsoft sign-in. Please use Continue with Google or Continue with Microsoft.",
                    )
                else:
                    raise HTTPException(status_code=401, detail="Invalid email or password")
            else:
                raise HTTPException(status_code=401, detail="Invalid email or password")
        
        token = create_token(user["user_id"], user["email"])
        
        # Send login notification email
        try:
            from lucidpie.email_service import send_login_notification_email
            from datetime import datetime
            login_time = user.get("last_login", datetime.utcnow().isoformat())
            # Try to get IP address from request if available
            ip_address = None
            try:
                # Try to get IP from various headers (for proxy/load balancer scenarios)
                forwarded_for = http_request.headers.get("X-Forwarded-For")
                real_ip = http_request.headers.get("X-Real-IP")
                if forwarded_for:
                    ip_address = forwarded_for.split(',')[0].strip()
                elif real_ip:
                    ip_address = real_ip
                elif http_request.client:
                    ip_address = http_request.client.host
            except:
                pass
            send_login_notification_email(
                user["email"],
                user.get("name", "User"),
                login_time,
                ip_address
            )
        except Exception as e:
            print(f"[Login] Warning: Could not send login notification email: {str(e)}")
        
        return JSONResponse({
            "token": token,
            "user": {
                "user_id": user["user_id"],
                "email": user["email"],
                "name": user.get("name", ""),
                "credits": get_user_credits(user["user_id"]),
                "email_verified": user.get("email_verified", False)
            }
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Login error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Login error: {str(e)}")


@app.post("/api/auth/refresh")
async def refresh_token(authorization: Optional[str] = Header(None)):
    """Refresh user token to extend expiration."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    # Create a new token with extended expiration
    user_id = payload["user_id"]
    email = payload["email"]
    new_token = create_token(user_id, email)
    
    return JSONResponse({"token": new_token})


@app.post("/api/auth/signup")
async def api_signup(request: SignupRequest):
    """Signup endpoint."""
    try:
        # Normalize email (lowercase)
        email = request.email.lower().strip()
        name = request.name.strip()
        
        print(f"[Signup] Attempting to create user: {email}")
        user = create_user(email, request.password, name)
        print(f"[Signup] User created successfully: {user.get('user_id')}")
        
        # Send welcome email
        try:
            from lucidpie.email_service import send_welcome_email
            send_welcome_email(user["email"], user.get("name", "User"))
        except Exception as e:
            print(f"[Signup] Warning: Could not send welcome email: {str(e)}")
        
        # Send email verification email
        try:
            from lucidpie.auth import generate_verification_token
            from lucidpie.email_service import send_email_verification_email
            verification_token = generate_verification_token(email)
            email_sent = send_email_verification_email(email, user.get("name", "User"), verification_token)
            if email_sent:
                print(f"[Signup] Verification email sent successfully to {email}")
            else:
                print(f"[Signup] ❌ Failed to send verification email to {email}. Check Resend configuration.")
        except Exception as e:
            import traceback
            print(f"[Signup] ❌ Error sending verification email: {str(e)}")
            print(traceback.format_exc())
        
        token = create_token(user["user_id"], user["email"])
        return JSONResponse({
            "token": token,
            "user": {
                "user_id": user["user_id"],
                "email": user["email"],
                "name": user.get("name", ""),
                "credits": get_user_credits(user["user_id"])
            }
        })
    except ValueError as e:
        print(f"[Signup] ValueError: {str(e)}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        import traceback
        print(f"[Signup] Unexpected error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Signup error: {str(e)}")


@app.post("/api/auth/forgot-password")
async def api_forgot_password(request: ForgotPasswordRequest):
    """Request password reset token."""
    try:
        # Normalize email
        email = request.email.lower().strip()
        
        token = generate_reset_token(email)
        if not token:
            # Don't reveal if user exists - always return success
            return JSONResponse({
                "message": "If an account with that email exists, a password reset link has been sent."
            })
        
        # Send password reset email
        from lucidpie.email_service import send_password_reset_email
        email_sent = send_password_reset_email(email, token)
        
        if email_sent:
            print(f"[Forgot Password] Password reset email sent successfully to {email}")
        else:
            print(f"[Forgot Password] Warning: Could not send email to {email}. Check SMTP configuration.")
            # Still return success to prevent email enumeration
        
        return JSONResponse({
            "message": "If an account with that email exists, a password reset link has been sent."
        })
    except Exception as e:
        import traceback
        print(f"[Forgot Password] Error: {str(e)}")
        print(traceback.format_exc())
        # Always return success to prevent email enumeration
        return JSONResponse({
            "message": "If an account with that email exists, a password reset link has been sent."
        })


@app.post("/api/auth/reset-password")
async def api_reset_password(request: ResetPasswordRequest):
    """Reset password using token."""
    try:
        email = validate_reset_token(request.token)
        if not email:
            raise HTTPException(status_code=400, detail="Invalid or expired reset token")
        
        if len(request.new_password) < 8:
            raise HTTPException(status_code=400, detail="Password must be at least 8 characters long")
        
        success = update_user_password(email, request.new_password)
        if not success:
            raise HTTPException(status_code=400, detail="Failed to update password")
        
        # Mark token as used
        mark_reset_token_used(request.token)
        
        # Send password changed notification email
        try:
            from lucidpie.auth import find_user_by_email
            from lucidpie.email_service import send_password_changed_email
            user = find_user_by_email(email)
            if user:
                send_password_changed_email(email, user.get("name", "User"))
        except Exception as e:
            print(f"[Reset Password] Warning: Could not send password changed email: {str(e)}")
        
        return JSONResponse({
            "message": "Password has been reset successfully. You can now login with your new password."
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error resetting password: {str(e)}")


@app.get("/api/auth/verify-email")
async def verify_email(token: str = Query(...)):
    """Verify user email address using verification token."""
    try:
        from lucidpie.auth import validate_verification_token, mark_verification_token_used, verify_user_email
        
        email = validate_verification_token(token)
        if not email:
            raise HTTPException(status_code=400, detail="Invalid or expired verification token")
        
        # Mark email as verified
        success = verify_user_email(email)
        if not success:
            raise HTTPException(status_code=400, detail="Failed to verify email")
        
        # Mark token as used
        mark_verification_token_used(token)
        
        return JSONResponse({
            "message": "Email verified successfully! You can now use all features of LucidPie."
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error verifying email: {str(e)}")


@app.post("/api/auth/resend-verification")
async def resend_verification_email(authorization: Optional[str] = Header(None)):
    """Resend email verification email to the current user."""
    try:
        print(f"[Resend Verification] Received request, authorization header: {authorization[:50] if authorization else 'None'}...")
        
        if not authorization:
            print("[Resend Verification] No authorization header provided")
            raise HTTPException(status_code=401, detail="Authentication required")
        
        if not authorization.startswith("Bearer "):
            print(f"[Resend Verification] Invalid authorization format: {authorization[:20]}...")
            raise HTTPException(status_code=401, detail="Invalid authorization format")
        
        token = authorization.replace("Bearer ", "").strip()
        print(f"[Resend Verification] Extracted token: {token[:20]}...")
        
        payload = verify_token(token)
        if not payload:
            print("[Resend Verification] Token verification failed")
            raise HTTPException(status_code=401, detail="Invalid or expired token")
        
        print(f"[Resend Verification] Token verified, payload: {payload}")
        
        email = payload["email"]
        print(f"[Resend Verification] Request from user: {email}")
        
        from lucidpie.auth import find_user_by_email, generate_verification_token
        from lucidpie.email_service import send_email_verification_email
        
        user = find_user_by_email(email)
        if not user:
            print(f"[Resend Verification] User not found: {email}")
            raise HTTPException(status_code=404, detail="User not found")
        
        # Check if already verified
        if user.get("email_verified", False):
            print(f"[Resend Verification] User already verified: {email}")
            return JSONResponse({
                "message": "Your email is already verified."
            })
        
        # Generate new verification token
        print(f"[Resend Verification] Generating verification token for: {email}")
        try:
            verification_token = generate_verification_token(email)
            print(f"[Resend Verification] Token generated successfully")
        except Exception as e:
            import traceback
            print(f"[Resend Verification] Error generating token: {str(e)}")
            print(traceback.format_exc())
            raise HTTPException(status_code=500, detail=f"Error generating verification token: {str(e)}")
        
        # Send verification email
        print(f"[Resend Verification] Sending verification email to: {email}")
        try:
            success = send_email_verification_email(email, user.get("name", "User"), verification_token)
            if success:
                print(f"[Resend Verification] Email sent successfully to {email}")
                return JSONResponse({
                    "message": "Verification email sent successfully. Please check your inbox."
                })
            else:
                print(f"[Resend Verification] ❌ Email sending returned False for {email}")
                print(f"[Resend Verification] Check Render logs above for [Email] messages to see the actual error")
                raise HTTPException(
                    status_code=500, 
                    detail="Failed to send verification email. Check Render logs for details. Common issues: RESEND_API_KEY not set, invalid API key, or domain not verified."
                )
        except HTTPException:
            raise
        except Exception as e:
            import traceback
            print(f"[Resend Verification] Exception sending email: {str(e)}")
            print(f"[Resend Verification] Exception type: {type(e).__name__}")
            print(traceback.format_exc())
            raise HTTPException(status_code=500, detail=f"Error sending verification email: {str(e)}")
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Resend Verification] Unexpected error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error sending verification email: {str(e)}")


@app.post("/api/user/cancel-subscription")
async def cancel_subscription(authorization: Optional[str] = Header(None)):
    """Cancel user subscription."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    try:
        from lucidpie.auth import find_user_by_email, load_users, save_users
        from datetime import datetime, timedelta
        
        user = find_user_by_email(email)
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        
        current_subscription = user.get("subscription", "free")
        if current_subscription == "free":
            raise HTTPException(status_code=400, detail="You don't have an active subscription to cancel")
        
        # Calculate access until date (end of current billing period - 30 days from now as placeholder)
        access_until = (datetime.utcnow() + timedelta(days=30)).isoformat()
        
        # Update subscription to free
        users = load_users()
        users[email]["subscription"] = "free"
        save_users(users)
        
        # Send cancellation email
        try:
            from lucidpie.email_service import send_subscription_cancelled_email
            from lucidpie.payments import PRICING_PLANS
            plan_name = PRICING_PLANS.get(current_subscription, {}).get("name", current_subscription.title())
            send_subscription_cancelled_email(email, user.get("name", "User"), plan_name, access_until)
        except Exception as e:
            print(f"[Cancel] Warning: Could not send cancellation email: {str(e)}")
        
        return JSONResponse({
            "message": "Subscription cancelled successfully. You will have access until the end of your billing period.",
            "access_until": access_until
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error cancelling subscription: {str(e)}")


_OAUTH_PROVIDERS_MARKER = (
    '<script id="oauth-providers" type="application/json">{"google":false,"microsoft":false}</script>'
)


def _auth_page(filename: str) -> HTMLResponse:
    """Serve login or signup HTML with the configured social providers filled in."""
    html_path = _static_dir / filename
    if html_path.exists():
        html_content = html_path.read_text(encoding="utf-8")
    else:
        html_content = f"<html><body><h1>Error: {filename} not found</h1></body></html>"
    payload = json.dumps(enabled_providers(), separators=(",", ":")).replace("<", "\\u003c")
    html_content = html_content.replace(
        _OAUTH_PROVIDERS_MARKER,
        f'<script id="oauth-providers" type="application/json">{payload}</script>',
    )
    return HTMLResponse(
        content=html_content,
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        },
    )


def _request_ip(http_request: Request) -> Optional[str]:
    try:
        forwarded_for = http_request.headers.get("X-Forwarded-For")
        real_ip = http_request.headers.get("X-Real-IP")
        if forwarded_for:
            return forwarded_for.split(",")[0].strip()
        if real_ip:
            return real_ip
        if http_request.client:
            return http_request.client.host
    except Exception:
        return None
    return None


# Social sign-in. Buttons are hidden unless the matching client id and secret are set.
@app.get("/api/auth/providers")
async def api_auth_providers():
    """Which Continue-with buttons to show. Missing credentials stay off and do not error."""
    return JSONResponse(enabled_providers())


@app.get("/auth/callback/{provider}")
async def oauth_callback(
    provider: str,
    request: Request,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
):
    """Finish Google or Microsoft sign-in and issue the same JWT as email login."""
    try:
        completed = await complete_oauth(
            provider,
            request,
            code=code,
            state=state,
            error=error,
        )
    except OAuthFlowError as exc:
        return oauth_error_redirect(request, exc.origin, exc.code)
    except Exception as exc:
        import traceback
        print(f"[OAuth] Callback failed for {provider}: {exc}")
        print(traceback.format_exc())
        return oauth_error_redirect(request, "login", "oauth_failed")

    user = completed.user
    try:
        token = create_token(user["user_id"], user["email"])
    except Exception as exc:
        print(f"[OAuth] Could not create session token: {exc}")
        return oauth_error_redirect(request, completed.origin, "oauth_failed")

    if completed.action == "created":
        try:
            from lucidpie.email_service import send_welcome_email
            send_welcome_email(user["email"], user.get("name") or "User")
        except Exception as exc:
            print(f"[OAuth] Warning: Could not send welcome email: {exc}")
        if not user.get("email_verified"):
            try:
                from lucidpie.auth import generate_verification_token
                from lucidpie.email_service import send_email_verification_email
                verification_token = generate_verification_token(user["email"])
                send_email_verification_email(
                    user["email"],
                    user.get("name") or "User",
                    verification_token,
                )
            except Exception as exc:
                print(f"[OAuth] Warning: Could not send verification email: {exc}")

    try:
        from lucidpie.email_service import send_login_notification_email
        send_login_notification_email(
            user["email"],
            user.get("name") or "User",
            user.get("last_login") or datetime.utcnow().isoformat(),
            _request_ip(request),
        )
    except Exception as exc:
        print(f"[OAuth] Warning: Could not send login notification email: {exc}")

    public_user = {
        "user_id": user["user_id"],
        "email": user["email"],
        "name": user.get("name") or "",
        "credits": get_user_credits(user["user_id"]),
        "email_verified": bool(user.get("email_verified", False)),
    }
    return render_signed_in_page(
        request,
        token=token,
        user=public_user,
        next_path=completed.next_path,
        created=completed.action == "created",
    )


@app.get("/auth/{provider}")
async def oauth_start(
    provider: str,
    request: Request,
    return_to: Optional[str] = Query(None, alias="return"),
    started_from: Optional[str] = Query(None, alias="from"),
):
    """Start Google or Microsoft sign-in. Unconfigured providers redirect instead of erroring."""
    try:
        return begin_oauth(provider, request, return_to=return_to, started_from=started_from)
    except OAuthFlowError as exc:
        return oauth_error_redirect(request, exc.origin, exc.code)
    except Exception as exc:
        print(f"[OAuth] Failed to start {provider}: {exc}")
        origin = "signup" if started_from == "signup" else "login"
        return oauth_error_redirect(request, origin, "oauth_failed")


@app.get("/api/user/me")
async def get_current_user_info(authorization: Optional[str] = Header(None)):
    """Get current user information."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Use the user_id from the database, not the token (in case they differ)
    db_user_id = user["user_id"]
    print(f"[API] /api/user/me - User: {email}, DB User ID: {db_user_id}, Token User ID: {user_id}")
    
    # Get credits
    credits = get_user_credits(db_user_id)
    
    # Get generation count
    from lucidpie.database import get_user_generations
    try:
        generations = get_user_generations(db_user_id)
        if not isinstance(generations, list):
            generations = []
        total_generated = len(generations)
        print(f"[API] /api/user/me - Found {total_generated} generations for user {db_user_id}")
    except Exception as e:
        import traceback
        print(f"Error getting generation count for user {db_user_id}: {str(e)}")
        print(traceback.format_exc())
        total_generated = 0
    
    response_data = {
        "user_id": db_user_id,
        "email": user["email"],
        "name": user.get("name", ""),
        "subscription": user.get("subscription", "free"),
        "credits": credits,
        "total_generated": total_generated,
        "email_verified": user.get("email_verified", False),  # Include verification status
    }
    try:
        _plan = lp_plans.plan_for_user_record(user)
        _lim = usage_meter.check(db_user_id, _plan)
        response_data["plan"] = {"id": _plan["id"], "name": _plan["name"], "expires_at": _plan.get("expires_at"),
                                 "source": _plan.get("source")}
        response_data["usage"] = {k: _lim.get(k) for k in ("used", "limit", "remaining", "extra", "percent", "resets_at")}
    except Exception as _e:  # noqa: BLE001
        print(f"[API] /api/user/me plan lookup failed: {_e}")
    print(f"[API] /api/user/me - Returning: {response_data}")
    return JSONResponse(response_data)


@app.get("/api/user/generations")
async def get_generations(
    include_editor_sessions: bool = Query(False),
    authorization: Optional[str] = Header(None),
):
    """Get user's cheatsheet generation history."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database to ensure we use the correct user_id
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    # Use the user_id from the database, not the token (in case they differ)
    db_user_id = user["user_id"]
    print(f"[API] /api/user/generations - User: {email}, DB User ID: {db_user_id}, Token User ID: {user_id}")
    
    try:
        generations = get_user_generations(db_user_id, include_editor_sessions=include_editor_sessions)
        # Ensure we always return a list, even if empty
        if not isinstance(generations, list):
            generations = []
        print(f"[API] /api/user/generations - Returning {len(generations)} generations for user {db_user_id}")
        return JSONResponse({"generations": generations})
    except Exception as e:
        import traceback
        print(f"Error getting generations for user {db_user_id}: {str(e)}")
        print(traceback.format_exc())
        # Return empty list on error rather than failing
        return JSONResponse({"generations": []})


@app.get("/api/review/generate-questions")
async def generate_practice_questions(
    session_ids: Optional[str] = Query(None),
    session_id: Optional[str] = Query(None),  # Backward compatibility
    authorization: Optional[str] = Header(None)
):
    """Generate practice questions from one or more LucidNotes documents."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    # Handle both single session_id (backward compat) and multiple session_ids
    if session_ids:
        session_id_list = [s.strip() for s in session_ids.split(',') if s.strip()]
    elif session_id:
        session_id_list = [session_id]
    else:
        raise HTTPException(status_code=400, detail="Please provide session_id or session_ids parameter")
    
    if not session_id_list:
        raise HTTPException(status_code=400, detail="No valid session IDs provided")
    
    try:
        # Collect content from all selected LucidNotes
        all_text_content = []
        titles = []
        
        for sid in session_id_list:
            generation = get_generation_by_session_id(db_user_id, sid)
            if not generation:
                raise HTTPException(status_code=404, detail=f"LucidNotes not found: {sid}")
            
            # Check if user owns this generation
            if generation.get("user_id") != db_user_id:
                raise HTTPException(status_code=403, detail=f"You don't have permission to access this LucidNotes: {sid}")
            
            # Get LaTeX content from generation
            latex_content = generation.get("latex_content")
            if not latex_content:
                output_file = generation.get("output_file")
                if output_file and Path(output_file).exists():
                    with open(output_file, 'r', encoding='utf-8') as f:
                        latex_content = f.read()
            
            if latex_content:
                # Extract text content from LaTeX
                import re
                text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
                text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
                text_content = re.sub(r'\{|\}', '', text_content)
                text_content = re.sub(r'\s+', ' ', text_content).strip()
                
                if len(text_content) >= 100:
                    all_text_content.append(text_content)
                    titles.append(generation.get("title", "LucidNotes"))
        
        if not all_text_content:
            raise HTTPException(status_code=400, detail="No valid content found in selected LucidNotes.")
        
        # Combine all content
        combined_content = "\n\n".join(all_text_content)
        
        # Use OpenAI processor to generate questions
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        # Generate practice questions using AI (25 questions for comprehensive coverage)
        questions = processor.generate_practice_questions(combined_content, num_questions=25)
        
        combined_title = " + ".join(titles) if len(titles) > 1 else titles[0] if titles else "LucidNotes"
        
        return JSONResponse({
            "questions": questions,
            "session_ids": session_id_list,
            "title": combined_title,
            "content": combined_content  # Include content for short answer evaluation
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating practice questions: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating practice questions: {str(e)}")


@app.post("/api/review/generate-questions-from-files")
async def generate_practice_questions_from_files(
    files: List[UploadFile] = File(...),
    authorization: Optional[str] = Header(None)
):
    """Generate practice questions directly from uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    if not files or len(files) == 0:
        raise HTTPException(status_code=400, detail="Please upload at least one file")
    
    try:
        # Parse files to extract content
        from lucidpie.parsers import PDFParser, DOCXParser, PPTXParser
        from lucidpie.openai_processor import OpenAIProcessor
        
        processor = OpenAIProcessor()
        all_text_content = []
        
        # Create temporary directory for uploaded files
        import tempfile
        import shutil
        temp_dir = tempfile.mkdtemp()
        
        try:
            for file in files:
                # Save file temporarily
                file_path = Path(temp_dir) / file.filename
                with open(file_path, 'wb') as f:
                    content = await file.read()
                    f.write(content)
                
                # Parse file based on extension
                ext = file_path.suffix.lower()
                parsed_content = None
                
                if ext == '.pdf':
                    pdf_parser = PDFParser()
                    parsed_content = pdf_parser.parse(str(file_path))
                elif ext == '.docx':
                    docx_parser = DOCXParser()
                    parsed_content = docx_parser.parse(str(file_path))
                elif ext == '.pptx':
                    pptx_parser = PPTXParser()
                    parsed_content = pptx_parser.parse(str(file_path))
                elif ext in ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif']:
                    parsed_content = processor.parse_file(str(file_path))
                elif ext in ['.txt', '.md', '.markdown']:
                    with open(file_path, 'r', encoding='utf-8') as f:
                        text = f.read()
                    parsed_content = {
                        'text': text,
                        'sections': [],
                        'metadata': {}
                    }
                else:
                    continue
                
                if parsed_content and parsed_content.get('text'):
                    text = parsed_content['text'].strip()
                    if len(text) >= 50:  # Minimum content threshold
                        all_text_content.append(text)
        
        finally:
            # Clean up temporary directory
            shutil.rmtree(temp_dir, ignore_errors=True)
        
        if not all_text_content:
            raise HTTPException(status_code=400, detail="Could not extract sufficient content from uploaded files.")
        
        # Combine all content
        combined_content = "\n\n".join(all_text_content)
        
        # Generate practice questions
        questions = processor.generate_practice_questions(combined_content, num_questions=25)
        
        return JSONResponse({
            "questions": questions,
            "title": f"Practice Questions from {len(files)} file{'s' if len(files) > 1 else ''}",
            "content": combined_content
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating practice questions from files: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating practice questions: {str(e)}")


@app.post("/api/review/evaluate-answer")
async def evaluate_short_answer(
    session_id: str = Form(...),
    question: str = Form(...),
    user_answer: str = Form(...),
    question_index: int = Form(...),
    content: Optional[str] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Evaluate a short answer response and provide AI feedback."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        # Use provided content if available (for file upload mode), otherwise get from generation
        if content:
            text_content = content
        else:
            # Get the generation by session_id
            generation = get_generation_by_session_id(db_user_id, session_id)
            if not generation:
                raise HTTPException(status_code=404, detail="LucidNotes not found")
            
            # Check if user owns this generation
            if generation.get("user_id") != db_user_id:
                raise HTTPException(status_code=403, detail="You don't have permission to access this LucidNotes")
            
            # Get LaTeX content from generation
            latex_content = generation.get("latex_content")
            if not latex_content:
                output_file = generation.get("output_file")
                if output_file and Path(output_file).exists():
                    with open(output_file, 'r', encoding='utf-8') as f:
                        latex_content = f.read()
            
            if not latex_content:
                raise HTTPException(status_code=400, detail="LucidNotes content not available.")
            
            # Extract text content from LaTeX
            import re
            text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
            text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
            text_content = re.sub(r'\{|\}', '', text_content)
            text_content = re.sub(r'\s+', ' ', text_content).strip()
        
        # Use OpenAI processor to evaluate answer
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        # Evaluate the short answer
        evaluation = processor.evaluate_short_answer(question, user_answer, text_content)
        
        return JSONResponse({
            "evaluation": evaluation,
            "question_index": question_index
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error evaluating short answer: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error evaluating answer: {str(e)}")


@app.post("/api/review/generate-fill-blank")
async def generate_fill_blank_questions(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    num_questions: int = Form(10),
    authorization: Optional[str] = Header(None)
):
    """Generate fill-in-the-blank questions from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = ""
        
        if session_ids:
            session_id_list = [s.strip() for s in session_ids.split(',') if s.strip()]
            all_text_content = []
            
            for sid in session_id_list:
                generation = get_generation_by_session_id(db_user_id, sid)
                if not generation or generation.get("user_id") != db_user_id:
                    raise HTTPException(status_code=403, detail="Access denied")
                
                latex_content = generation.get("latex_content")
                if not latex_content:
                    output_file = generation.get("output_file")
                    if output_file and Path(output_file).exists():
                        with open(output_file, 'r', encoding='utf-8') as f:
                            latex_content = f.read()
                
                if latex_content:
                    import re
                    text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
                    text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
                    text_content = re.sub(r'\{|\}', '', text_content)
                    text_content = re.sub(r'\s+', ' ', text_content).strip()
                    if len(text_content) >= 100:
                        all_text_content.append(text_content)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="No valid content found")
            content = "\n\n".join(all_text_content)
            
        elif files:
            from lucidpie.parsers import PDFParser, DOCXParser, PPTXParser
            import tempfile
            import shutil
            
            temp_dir = tempfile.mkdtemp()
            all_text_content = []
            
            try:
                for file in files:
                    file_path = Path(temp_dir) / file.filename
                    with open(file_path, 'wb') as f:
                        content_data = await file.read()
                        f.write(content_data)
                    
                    parsed = processor.parse_file(str(file_path))
                    if parsed and parsed.get("text"):
                        text = parsed["text"]
                        if len(text) >= 100:
                            all_text_content.append(text)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="Could not extract content from files")
            content = "\n\n".join(all_text_content)
        else:
            raise HTTPException(status_code=400, detail="Please provide session_ids or files")
        
        questions = processor.generate_fill_blank_questions(content, num_questions)
        return JSONResponse({"questions": questions})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating fill-in-the-blank questions: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating questions: {str(e)}")


@app.post("/api/review/generate-true-false")
async def generate_true_false_questions(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    num_questions: int = Form(10),
    authorization: Optional[str] = Header(None)
):
    """Generate true/false questions from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = ""
        
        if session_ids:
            session_id_list = [s.strip() for s in session_ids.split(',') if s.strip()]
            all_text_content = []
            
            for sid in session_id_list:
                generation = get_generation_by_session_id(db_user_id, sid)
                if not generation or generation.get("user_id") != db_user_id:
                    raise HTTPException(status_code=403, detail="Access denied")
                
                latex_content = generation.get("latex_content")
                if not latex_content:
                    output_file = generation.get("output_file")
                    if output_file and Path(output_file).exists():
                        with open(output_file, 'r', encoding='utf-8') as f:
                            latex_content = f.read()
                
                if latex_content:
                    import re
                    text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
                    text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
                    text_content = re.sub(r'\{|\}', '', text_content)
                    text_content = re.sub(r'\s+', ' ', text_content).strip()
                    if len(text_content) >= 100:
                        all_text_content.append(text_content)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="No valid content found")
            content = "\n\n".join(all_text_content)
            
        elif files:
            from lucidpie.parsers import PDFParser, DOCXParser, PPTXParser
            import tempfile
            import shutil
            
            temp_dir = tempfile.mkdtemp()
            all_text_content = []
            
            try:
                for file in files:
                    file_path = Path(temp_dir) / file.filename
                    with open(file_path, 'wb') as f:
                        content_data = await file.read()
                        f.write(content_data)
                    
                    parsed = processor.parse_file(str(file_path))
                    if parsed and parsed.get("text"):
                        text = parsed["text"]
                        if len(text) >= 100:
                            all_text_content.append(text)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="Could not extract content from files")
            content = "\n\n".join(all_text_content)
        else:
            raise HTTPException(status_code=400, detail="Please provide session_ids or files")
        
        questions = processor.generate_true_false_questions(content, num_questions)
        return JSONResponse({"questions": questions})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating true/false questions: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating questions: {str(e)}")


@app.post("/api/review/generate-matching")
async def generate_matching_questions(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    num_pairs: int = Form(5),
    authorization: Optional[str] = Header(None)
):
    """Generate matching questions from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = ""
        
        if session_ids:
            session_id_list = [s.strip() for s in session_ids.split(',') if s.strip()]
            all_text_content = []
            
            for sid in session_id_list:
                generation = get_generation_by_session_id(db_user_id, sid)
                if not generation or generation.get("user_id") != db_user_id:
                    raise HTTPException(status_code=403, detail="Access denied")
                
                latex_content = generation.get("latex_content")
                if not latex_content:
                    output_file = generation.get("output_file")
                    if output_file and Path(output_file).exists():
                        with open(output_file, 'r', encoding='utf-8') as f:
                            latex_content = f.read()
                
                if latex_content:
                    import re
                    text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
                    text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
                    text_content = re.sub(r'\{|\}', '', text_content)
                    text_content = re.sub(r'\s+', ' ', text_content).strip()
                    if len(text_content) >= 100:
                        all_text_content.append(text_content)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="No valid content found")
            content = "\n\n".join(all_text_content)
            
        elif files:
            from lucidpie.parsers import PDFParser, DOCXParser, PPTXParser
            import tempfile
            import shutil
            
            temp_dir = tempfile.mkdtemp()
            all_text_content = []
            
            try:
                for file in files:
                    file_path = Path(temp_dir) / file.filename
                    with open(file_path, 'wb') as f:
                        content_data = await file.read()
                        f.write(content_data)
                    
                    parsed = processor.parse_file(str(file_path))
                    if parsed and parsed.get("text"):
                        text = parsed["text"]
                        if len(text) >= 100:
                            all_text_content.append(text)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="Could not extract content from files")
            content = "\n\n".join(all_text_content)
        else:
            raise HTTPException(status_code=400, detail="Please provide session_ids or files")
        
        questions = processor.generate_matching_questions(content, num_pairs)
        return JSONResponse({"questions": questions})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating matching questions: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating questions: {str(e)}")


@app.post("/api/review/generate-essay-prompts")
async def generate_essay_prompts(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    num_prompts: int = Form(5),
    authorization: Optional[str] = Header(None)
):
    """Generate essay prompts from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = ""
        
        if session_ids:
            session_id_list = [s.strip() for s in session_ids.split(',') if s.strip()]
            all_text_content = []
            
            for sid in session_id_list:
                generation = get_generation_by_session_id(db_user_id, sid)
                if not generation or generation.get("user_id") != db_user_id:
                    raise HTTPException(status_code=403, detail="Access denied")
                
                latex_content = generation.get("latex_content")
                if not latex_content:
                    output_file = generation.get("output_file")
                    if output_file and Path(output_file).exists():
                        with open(output_file, 'r', encoding='utf-8') as f:
                            latex_content = f.read()
                
                if latex_content:
                    import re
                    text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
                    text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
                    text_content = re.sub(r'\{|\}', '', text_content)
                    text_content = re.sub(r'\s+', ' ', text_content).strip()
                    if len(text_content) >= 100:
                        all_text_content.append(text_content)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="No valid content found")
            content = "\n\n".join(all_text_content)
            
        elif files:
            from lucidpie.parsers import PDFParser, DOCXParser, PPTXParser
            import tempfile
            import shutil
            
            temp_dir = tempfile.mkdtemp()
            all_text_content = []
            
            try:
                for file in files:
                    file_path = Path(temp_dir) / file.filename
                    with open(file_path, 'wb') as f:
                        content_data = await file.read()
                        f.write(content_data)
                    
                    parsed = processor.parse_file(str(file_path))
                    if parsed and parsed.get("text"):
                        text = parsed["text"]
                        if len(text) >= 100:
                            all_text_content.append(text)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)
            
            if not all_text_content:
                raise HTTPException(status_code=400, detail="Could not extract content from files")
            content = "\n\n".join(all_text_content)
        else:
            raise HTTPException(status_code=400, detail="Please provide session_ids or files")
        
        prompts = processor.generate_essay_prompts(content, num_prompts)
        return JSONResponse({"prompts": prompts})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating essay prompts: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating prompts: {str(e)}")


async def _extract_content_for_review(
    session_ids: Optional[str],
    files: Optional[List[UploadFile]],
    db_user_id: str,
    processor
) -> str:
    """Helper function to extract content from session_ids or files."""
    content = ""
    
    if session_ids:
        session_id_list = [s.strip() for s in session_ids.split(',') if s.strip()]
        all_text_content = []
        
        for sid in session_id_list:
            generation = get_generation_by_session_id(db_user_id, sid)
            if not generation or generation.get("user_id") != db_user_id:
                raise HTTPException(status_code=403, detail="Access denied")
            
            latex_content = generation.get("latex_content")
            if not latex_content:
                output_file = generation.get("output_file")
                if output_file and Path(output_file).exists():
                    with open(output_file, 'r', encoding='utf-8') as f:
                        latex_content = f.read()
            
            if latex_content:
                import re
                text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
                text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
                text_content = re.sub(r'\{|\}', '', text_content)
                text_content = re.sub(r'\s+', ' ', text_content).strip()
                if len(text_content) >= 100:
                    all_text_content.append(text_content)
        
        if not all_text_content:
            raise HTTPException(status_code=400, detail="No valid content found")
        content = "\n\n".join(all_text_content)
        
    elif files:
        import tempfile
        import shutil
        
        temp_dir = tempfile.mkdtemp()
        all_text_content = []
        
        try:
            for file in files:
                file_path = Path(temp_dir) / file.filename
                with open(file_path, 'wb') as f:
                    content_data = await file.read()
                    f.write(content_data)
                
                parsed = processor.parse_file(str(file_path))
                if parsed and parsed.get("text"):
                    text = parsed["text"]
                    if len(text) >= 100:
                        all_text_content.append(text)
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
        
        if not all_text_content:
            raise HTTPException(status_code=400, detail="Could not extract content from files")
        content = "\n\n".join(all_text_content)
    else:
        raise HTTPException(status_code=400, detail="Please provide session_ids or files")
    
    return content


@app.post("/api/review/generate-concept-map")
async def generate_concept_map(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    authorization: Optional[str] = Header(None)
):
    """Generate a concept map from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        concept_map = processor.generate_concept_map(content)
        return JSONResponse(concept_map)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating concept map: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating concept map: {str(e)}")


@app.post("/api/review/generate-comparison-table")
async def generate_comparison_table(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    topics: Optional[str] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Generate a comparison table from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        topics_list = None
        if topics:
            topics_list = [t.strip() for t in topics.split(',') if t.strip()]
        
        table = processor.generate_comparison_table(content, topics_list)
        return JSONResponse(table)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating comparison table: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating comparison table: {str(e)}")


@app.post("/api/review/generate-timeline")
async def generate_timeline(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    authorization: Optional[str] = Header(None)
):
    """Generate a timeline from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        timeline = processor.generate_timeline(content)
        return JSONResponse({"events": timeline})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating timeline: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating timeline: {str(e)}")


@app.post("/api/review/generate-formula-sheet")
async def generate_formula_sheet(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    authorization: Optional[str] = Header(None)
):
    """Generate a formula sheet from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        formulas = processor.generate_formula_sheet(content)
        return JSONResponse({"formulas": formulas})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating formula sheet: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating formula sheet: {str(e)}")


@app.get("/api/review/extract-topics")
async def extract_topics(
    session_ids: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None)
):
    """Extract topics from LucidNotes."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    if not session_ids:
        raise HTTPException(status_code=400, detail="Please provide session_ids")
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        session_id_list = [s.strip() for s in session_ids.split(',') if s.strip()]
        all_text_content = []
        
        for sid in session_id_list:
            generation = get_generation_by_session_id(db_user_id, sid)
            if not generation or generation.get("user_id") != db_user_id:
                raise HTTPException(status_code=403, detail="Access denied")
            
            latex_content = generation.get("latex_content")
            if not latex_content:
                output_file = generation.get("output_file")
                if output_file and Path(output_file).exists():
                    with open(output_file, 'r', encoding='utf-8') as f:
                        latex_content = f.read()
            
            if latex_content:
                import re
                text_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', latex_content)
                text_content = re.sub(r'\\begin\{[^\}]+\}.*?\\end\{[^\}]+\}', '', text_content, flags=re.DOTALL)
                text_content = re.sub(r'\{|\}', '', text_content)
                text_content = re.sub(r'\s+', ' ', text_content).strip()
                if len(text_content) >= 100:
                    all_text_content.append(text_content)
        
        if not all_text_content:
            raise HTTPException(status_code=400, detail="No valid content found")
        content = "\n\n".join(all_text_content)
        
        topics = processor.extract_topics(content)
        return JSONResponse({"topics": topics})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error extracting topics: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error extracting topics: {str(e)}")


@app.post("/api/review/save-review-session")
async def save_review_session(
    questions_answered: int = Form(...),
    correct_count: int = Form(...),
    topics: str = Form(...),
    question_types: str = Form(...),
    time_spent_seconds: int = Form(...),
    performance_by_topic: Optional[str] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Save a review session and award coins."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        import json
        from lucidpie.database import create_review_session, award_coins_for_activity
        
        topics_list = json.loads(topics) if topics else []
        question_types_dict = json.loads(question_types) if question_types else {}
        performance_dict = json.loads(performance_by_topic) if performance_by_topic else None
        
        session = create_review_session(
            db_user_id,
            questions_answered,
            correct_count,
            topics_list,
            question_types_dict,
            time_spent_seconds,
            performance_dict
        )
        
        # Award coins based on session performance
        accuracy = correct_count / questions_answered if questions_answered > 0 else 0
        coins_awarded = award_coins_for_activity(db_user_id, "session_completed", accuracy)
        
        # Award additional coins for each correct answer
        for _ in range(correct_count):
            award_coins_for_activity(db_user_id, "question_correct")
        
        return JSONResponse({
            "session_id": session.get("session_id"),
            "coins_awarded": coins_awarded + (correct_count * 10),
            "message": f"Session saved! Earned {coins_awarded + (correct_count * 10)} coins!"
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error saving review session: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error saving review session: {str(e)}")


@app.get("/api/review/analytics")
async def get_review_analytics(
    date_range: str = Query("all"),
    authorization: Optional[str] = Header(None)
):
    """Get review analytics for the authenticated user."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.database import get_review_analytics, get_user_review_sessions
        
        analytics = get_review_analytics(db_user_id)
        
        # Filter by date range if needed
        if date_range != "all":
            sessions = get_user_review_sessions(db_user_id)
            now = datetime.utcnow()
            filtered_sessions = []
            
            for session in sessions:
                session_date = datetime.fromisoformat(session.get("timestamp", "").replace('Z', '+00:00'))
                days_diff = (now - session_date.replace(tzinfo=None)).days
                
                if date_range == "week" and days_diff <= 7:
                    filtered_sessions.append(session)
                elif date_range == "month" and days_diff <= 30:
                    filtered_sessions.append(session)
            
            # Recalculate analytics for filtered sessions
            if filtered_sessions:
                total_questions = sum(s.get("questions_answered", 0) for s in filtered_sessions)
                total_correct = sum(s.get("correct_count", 0) for s in filtered_sessions)
                analytics["total_sessions"] = len(filtered_sessions)
                analytics["total_questions"] = total_questions
                analytics["average_accuracy"] = round((total_correct / total_questions * 100) if total_questions > 0 else 0, 2)
        
        # Add study streak (placeholder - will be implemented with gamification)
        analytics["study_streak"] = 0
        
        return JSONResponse(analytics)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error getting analytics: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting analytics: {str(e)}")


@app.get("/api/review/due-questions")
async def get_due_questions(
    authorization: Optional[str] = Header(None)
):
    """Get questions due for spaced repetition review."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.database import get_due_questions
        due = get_due_questions(db_user_id)
        return JSONResponse({"due_questions": due})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error getting due questions: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting due questions: {str(e)}")


@app.post("/api/review/update-mastery")
async def update_mastery(
    question_id: str = Form(...),
    performance_rating: int = Form(...),
    authorization: Optional[str] = Header(None)
):
    """Update question mastery after review."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    if not 0 <= performance_rating <= 5:
        raise HTTPException(status_code=400, detail="Performance rating must be between 0 and 5")
    
    try:
        from lucidpie.database import update_question_mastery
        mastery = update_question_mastery(db_user_id, question_id, performance_rating)
        return JSONResponse({"mastery": mastery})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error updating mastery: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error updating mastery: {str(e)}")


@app.post("/api/review/chat")
async def chat_with_documents(
    message: str = Form(...),
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    current_topic: Optional[str] = Form(None),
    current_question: Optional[str] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Chat with AI about study materials."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        response = processor.chat_with_documents(
            user_question=message,
            document_content=content,
            context_aware=True,
            current_topic=current_topic,
            current_question=current_question
        )
        
        return JSONResponse(response)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error in chat: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error in chat: {str(e)}")


@app.post("/api/review/generate-hints")
async def generate_hints(
    question: str = Form(...),
    answer: str = Form(...),
    num_hints: int = Form(3),
    authorization: Optional[str] = Header(None)
):
    """Generate progressive hints for a question."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        hints = processor.generate_progressive_hints(question, answer, num_hints)
        return JSONResponse({"hints": hints})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating hints: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating hints: {str(e)}")


@app.post("/api/review/related-concepts")
async def get_related_concepts(
    concept: str = Form(...),
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    authorization: Optional[str] = Header(None)
):
    """Get related concepts for a given concept."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        related = processor.get_related_concepts(concept, content)
        return JSONResponse({"related_concepts": related})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error getting related concepts: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting related concepts: {str(e)}")


@app.post("/api/review/explain-concept")
async def explain_concept(
    concept: str = Form(...),
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    difficulty_level: str = Form("intermediate"),
    authorization: Optional[str] = Header(None)
):
    """Explain a concept at a specific difficulty level."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        explanation = processor.explain_concept(concept, content, difficulty_level)
        return JSONResponse(explanation)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error explaining concept: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error explaining concept: {str(e)}")


@app.post("/api/review/generate-summary")
async def generate_summary(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    max_length: str = Form("medium"),
    authorization: Optional[str] = Header(None)
):
    """Generate a summary from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        if not content or len(content.strip()) < 50:
            raise HTTPException(status_code=400, detail="No content found. Please select documents or upload files first.")
        
        summary = processor.generate_document_summary(content, max_length)
        return JSONResponse({"summary": summary})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating summary: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating summary: {str(e)}")


@app.post("/api/review/generate-key-points")
async def generate_key_points(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    num_points: int = Form(5),
    authorization: Optional[str] = Header(None)
):
    """Generate key points from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        if not content or len(content.strip()) < 50:
            raise HTTPException(status_code=400, detail="No content found. Please select documents or upload files first.")
        
        key_points = processor.generate_key_points(content, num_points)
        return JSONResponse({"key_points": key_points})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating key points: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating key points: {str(e)}")


@app.post("/api/review/generate-flashcards")
async def generate_flashcards(
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    num_cards: int = Form(10),
    authorization: Optional[str] = Header(None)
):
    """Generate flashcards from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        if not content or len(content.strip()) < 50:
            raise HTTPException(status_code=400, detail="No content found. Please select documents or upload files first.")
        
        flashcards = processor.generate_flashcards(content, num_cards)
        return JSONResponse({"flashcards": flashcards})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating flashcards: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating flashcards: {str(e)}")


@app.post("/api/review/generate-game")
async def generate_game(
    game_type: str = Form(...),
    session_ids: Optional[str] = Form(None),
    files: Optional[List[UploadFile]] = File(None),
    theme: Optional[str] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Generate an educational game from LucidNotes or uploaded files."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        content = await _extract_content_for_review(session_ids, files, db_user_id, processor)
        
        if game_type == 'story':
            game = processor.generate_interactive_story(content, genre=theme or 'adventure')
        else:
            game = processor.generate_educational_game(content, game_type, theme)
        
        return JSONResponse(game)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating game: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating game: {str(e)}")


@app.post("/api/editor/generate-stream")
async def start_editor_generation(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Start streaming generation for the editor."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    # Check and use credit
    if not _spend_credits(user_id, "classic"):
        raise HTTPException(
            status_code=402,
            detail="You're out of credits for this week. See Plans to get more."
        )
    
    try:
        body = await request.json()
        file_ids = body.get("file_ids", [])
        title = body.get("title", "LucidNotes")
        
        # Create session ID
        session_id = str(uuid.uuid4())
        
        # Store generation metadata (will be updated as content streams); source=editor so dashboard Generation History excludes it
        create_generation(
            user_id=user_id,
            title=title,
            files=file_ids,
            max_pages=10,  # Default for editor
            output_file="",  # Will be set when complete
            session_id=session_id,
            is_optimal=True,
            latex_content="",  # Will be streamed
            file_metadata=[],
            source="editor",
        )
        
        return JSONResponse({
            "session_id": session_id,
            "status": "started"
        })
        
    except Exception as e:
        import traceback
        print(f"Error starting editor generation: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.get("/api/editor/stream/{session_id}")
async def stream_editor_generation(
    session_id: str,
    token: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None)
):
    """Stream AI-generated content for the editor using Server-Sent Events."""
    print(f"[STREAM API] Stream request received for session: {session_id}")
    
    # Get token from query param or header
    auth_token = token or (authorization.replace("Bearer ", "") if authorization and authorization.startswith("Bearer ") else None)
    
    if not auth_token:
        print(f"[STREAM API] No auth token provided")
        raise HTTPException(status_code=401, detail="Authentication required")
    
    payload = verify_token(auth_token)
    if not payload:
        print(f"[STREAM API] Invalid token")
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    print(f"[STREAM API] Authenticated user: {user_id}")
    
    # Verify session belongs to user; wait for record (process-document now creates it before 200, so usually first try)
    loop = asyncio.get_event_loop()
    generation = None
    for attempt in range(25):
        generation = await loop.run_in_executor(
            None,
            get_generation_by_session_id,
            user_id,
            session_id
        )
        if generation:
            break
        await asyncio.sleep(0.2)
        if attempt < 3 or attempt % 5 == 0:
            print(f"[STREAM API] Session not yet in DB, retry {attempt + 1}/25", flush=True)
    if not generation:
        print(f"[STREAM API] Session not found after 5s: {session_id}")
        raise HTTPException(status_code=404, detail="Session not found")

    print(f"[STREAM API] Session found, files: {len(generation.get('files', []))}")
    
    async def generate_stream():
        print(f"[STREAM] ========== STARTING STREAM FOR SESSION {session_id} ==========")
        detailed_errors = []  # Track all errors for detailed reporting
        stream_run_id = str(uuid.uuid4())
        lock_owner_id = f"{user_id}:{stream_run_id}"
        lock_acquired = False
        # Send immediate status so user sees activity right away (ChatGPT-like)
        yield f"data: {json.dumps({'type': 'status', 'message': 'Opening document...', 'debug': {'run_id': stream_run_id}})}\n\n"
        try:
            from lucidpie.openai_processor import OpenAIProcessor
            processor = OpenAIProcessor()
            print(f"[STREAM] OpenAI client available: {processor and processor.client is not None}")

            if not processor:
                error_msg = "Failed to initialize OpenAI processor"
                detailed_errors.append(error_msg)
                print(f"[STREAM ERROR] {error_msg}")
                yield f"data: {json.dumps({'type': 'error', 'message': error_msg, 'details': detailed_errors})}\n\n"
                return
            
            # Get event loop for async operations
            stream_loop = asyncio.get_event_loop()
            
            # Reload generation from database (it may have been updated by background tasks)
            print(f"[STREAM] Step 1: Reloading generation from database...")
            try:
                current_generation = await stream_loop.run_in_executor(
                    None,
                    get_generation_by_session_id,
                    user_id,
                    session_id
                )
            except Exception as e:
                error_msg = f"Database error loading generation: {str(e)}"
                detailed_errors.append(error_msg)
                print(f"[STREAM ERROR] {error_msg}")
                import traceback
                print(traceback.format_exc())
                yield f"data: {json.dumps({'type': 'error', 'message': error_msg, 'details': detailed_errors})}\n\n"
                return
            
            if not current_generation:
                error_msg = f"Session {session_id} not found in database"
                detailed_errors.append(error_msg)
                print(f"[STREAM ERROR] {error_msg}")
                yield f"data: {json.dumps({'type': 'error', 'message': error_msg, 'details': detailed_errors})}\n\n"
                return
            
            print(f"[STREAM] Step 1 SUCCESS: Generation loaded, files: {len(current_generation.get('files', []))}")
            
            # Get file paths from generation (record is created before 200, so files usually present)
            print(f"[STREAM] Step 2: Waiting for files to be available...")
            files = current_generation.get("files", [])
            max_wait_time = 5  # Maximum seconds to wait for files
            wait_interval = 0.2  # Check every 0.2 seconds
            waited = 0
            
            while not files and waited < max_wait_time:
                await asyncio.sleep(wait_interval)
                waited += wait_interval
                try:
                    current_generation = await stream_loop.run_in_executor(
                        None,
                        get_generation_by_session_id,
                        user_id,
                        session_id
                    )
                    files = current_generation.get("files", []) if current_generation else []
                    if files:
                        print(f"[STREAM] Step 2 SUCCESS: Found {len(files)} file(s) after {waited:.1f}s")
                        break
                except Exception as e:
                    error_msg = f"Error checking for files: {str(e)}"
                    detailed_errors.append(error_msg)
                    print(f"[STREAM ERROR] {error_msg}")
            
            if not files:
                error_msg = f"No files found after waiting {max_wait_time}s. Files in generation: {current_generation.get('files', [])}"
                detailed_errors.append(error_msg)
                print(f"[STREAM ERROR] {error_msg}")
                yield f"data: {json.dumps({'type': 'error', 'message': 'No files found. Please upload files first.', 'details': detailed_errors})}\n\n"
                return
            
            print(f"[STREAM] Step 2 SUCCESS: Found {len(files)} file(s)")
            
            # Acquire stream lock to prevent concurrent duplicate generations/appends
            try:
                lock_acquired = await stream_loop.run_in_executor(
                    None,
                    acquire_stream_lock,
                    user_id,
                    session_id,
                    lock_owner_id,
                )
            except Exception as e:
                print(f"[STREAM] Failed to acquire stream lock (continuing): {e}")
                lock_acquired = True  # best-effort; don't dead-end users if lock fails

            if not lock_acquired:
                # Another stream is already generating; follow along instead of generating again.
                yield f"data: {json.dumps({'type': 'status', 'message': 'Generation already running. Waiting for existing notes...', 'debug': {'run_id': stream_run_id, 'follower': True}})}\n\n"
                start_wait = time.time()
                while time.time() - start_wait < 10 * 60:
                    await asyncio.sleep(1.0)
                    current_generation = await stream_loop.run_in_executor(
                        None,
                        get_generation_by_session_id,
                        user_id,
                        session_id
                    )
                    if not current_generation:
                        break
                    lock = (current_generation.get("_stream_lock") or {})
                    # If lock is gone, generation finished
                    if not lock:
                        break
                current_generation = await stream_loop.run_in_executor(
                    None,
                    get_generation_by_session_id,
                    user_id,
                    session_id
                )
                existing_notes = (current_generation or {}).get("latex_content", "") or ""
                yield f"data: {json.dumps({'type': 'complete', 'content': existing_notes, 'session_id': session_id, 'debug': {'run_id': stream_run_id, 'follower_complete': True}})}\n\n"
                return

            # Send initial status message
            yield f"data: {json.dumps({'type': 'status', 'message': f'Found {len(files)} file(s). Processing...', 'debug': {'run_id': stream_run_id}})}\n\n"
            
            # Convert relative paths to absolute
            print(f"[STREAM] Step 3: Resolving file paths...")
            absolute_file_paths = []
            missing_files = []
            
            for file_path in files:
                try:
                    if Path(file_path).is_absolute():
                        if Path(file_path).exists():
                            absolute_file_paths.append(file_path)
                            print(f"[STREAM] Found absolute file: {file_path}")
                        else:
                            missing_files.append(f"Absolute path does not exist: {file_path}")
                    else:
                        absolute_path = DB_DIR / file_path
                        if absolute_path.exists():
                            absolute_file_paths.append(str(absolute_path))
                            print(f"[STREAM] Found relative file: {file_path} -> {absolute_path}")
                        else:
                            missing_files.append(f"Relative path does not exist: {file_path} (resolved to {absolute_path})")
                except Exception as e:
                    error_msg = f"Error resolving file path {file_path}: {str(e)}"
                    detailed_errors.append(error_msg)
                    missing_files.append(error_msg)
                    print(f"[STREAM ERROR] {error_msg}")
            
            # If no files found, wait and retry (files might still be saving)
            if not absolute_file_paths:
                yield f"data: {json.dumps({'type': 'status', 'message': 'Waiting for files to be saved...'})}\n\n"
                max_retries = 15
                retry_count = 0
                
                while not absolute_file_paths and retry_count < max_retries:
                    await asyncio.sleep(1.0)
                    retry_count += 1
                    print(f"[STREAM] Retry {retry_count}/{max_retries}: Checking for files...")
                    
                    try:
                        # Refresh generation and retry (run in executor)
                        current_generation = await stream_loop.run_in_executor(
                            None,
                            get_generation_by_session_id,
                            user_id,
                            session_id
                        )
                        files = current_generation.get("files", []) if current_generation else []
                        
                        for file_path in files:
                            try:
                                if Path(file_path).is_absolute():
                                    if Path(file_path).exists():
                                        absolute_file_paths.append(file_path)
                                        print(f"[STREAM] Found file on retry: {file_path}")
                                else:
                                    absolute_path = DB_DIR / file_path
                                    if absolute_path.exists():
                                        absolute_file_paths.append(str(absolute_path))
                                        print(f"[STREAM] Found file on retry: {file_path} -> {absolute_path}")
                            except Exception as e:
                                print(f"[STREAM ERROR] Error checking file {file_path}: {e}")
                    except Exception as e:
                        error_msg = f"Error refreshing generation during retry: {str(e)}"
                        detailed_errors.append(error_msg)
                        print(f"[STREAM ERROR] {error_msg}")
                
                if not absolute_file_paths:
                    error_msg = f"Files not found after {max_retries} retries. Missing files: {missing_files}. Files in DB: {files}"
                    detailed_errors.append(error_msg)
                    print(f"[STREAM ERROR] {error_msg}")
                    yield f"data: {json.dumps({'type': 'error', 'message': 'Files not found after waiting. Please try uploading again.', 'details': detailed_errors})}\n\n"
                    return
                
                yield f"data: {json.dumps({'type': 'status', 'message': f'Found {len(absolute_file_paths)} file(s). Starting analysis...'})}\n\n"
            
            print(f"[STREAM] Step 3 SUCCESS: Resolved {len(absolute_file_paths)} file path(s)")

            # Prevent duplicate note blocks:
            # Only generate notes for files that have not been processed yet.
            # This protects against (a) multi-upload sessions where a new file is added later and
            # (b) multiple stream connections/retries that would otherwise append again.
            processed_files = (current_generation or {}).get("processed_files") or []
            processed_set = {str(n) for n in processed_files if n}
            all_file_names = [Path(fp).name for fp in absolute_file_paths]
            new_file_names = [n for n in all_file_names if n and n not in processed_set]
            absolute_file_paths_all = list(absolute_file_paths)
            absolute_file_paths = [fp for fp in absolute_file_paths_all if Path(fp).name in set(new_file_names)]

            # Reload existing notes after any background updates
            current_generation = await stream_loop.run_in_executor(
                None,
                get_generation_by_session_id,
                user_id,
                session_id
            )
            existing_notes = (current_generation or {}).get("latex_content", "") or ""

            if not absolute_file_paths:
                if existing_notes.strip():
                    yield f"data: {json.dumps({'type': 'status', 'message': 'No new files to process. Using existing notes.', 'debug': {'run_id': stream_run_id, 'processed_files': list(processed_set), 'new_files': []}})}\n\n"
                    yield f"data: {json.dumps({'type': 'complete', 'content': existing_notes, 'session_id': session_id})}\n\n"
                    return
                # Edge case: processed_files says done but notes empty — fall back to regenerating from all files.
                absolute_file_paths = absolute_file_paths_all
                new_file_names = all_file_names
            
            # Use cached parsed content from background task when available to start notes sooner
            parsed_contents = []
            parse_errors = []
            cached_list = (current_generation or {}).get("parsed_content") or []
            # Give background task a moment to write cache (it parses right after upload)
            if not cached_list and absolute_file_paths:
                for _ in range(3):
                    await asyncio.sleep(1.0)
                    current_generation = await stream_loop.run_in_executor(
                        None,
                        get_generation_by_session_id,
                        user_id,
                        session_id
                    )
                    cached_list = (current_generation or {}).get("parsed_content") or []
                    if cached_list:
                        break
            cached_by_name = {e.get("file_name"): e for e in cached_list if e.get("file_name")}
            file_names_needed = [Path(fp).name for fp in absolute_file_paths]
            if file_names_needed and all(n in cached_by_name for n in file_names_needed):
                for fp in absolute_file_paths:
                    name = Path(fp).name
                    e = cached_by_name[name]
                    parsed_contents.append({
                        "text": e.get("text", ""),
                        "sections": e.get("sections", []),
                        "metadata": {"file_name": name}
                    })
                print(f"[STREAM] Using cached parsed content for {len(parsed_contents)} file(s) (skip re-parse)")
                yield f"data: {json.dumps({'type': 'status', 'message': f'Using cached content for {len(parsed_contents)} file(s). Starting AI...', 'debug': {'run_id': stream_run_id, 'processed_files': list(processed_set), 'new_files': new_file_names}})}\n\n"
            
            if not parsed_contents:
                # Parse files in parallel using executor to avoid blocking
                print(f"[STREAM] Step 4: Parsing {len(absolute_file_paths)} file(s)...")
                yield f"data: {json.dumps({'type': 'status', 'message': f'Parsing {len(absolute_file_paths)} file(s)...'})}\n\n"
                import concurrent.futures
                
                def parse_single_file(file_path):
                    """Parse a single file (runs in thread pool)."""
                    file_name = Path(file_path).name
                    try:
                        print(f"[STREAM] Parsing file: {file_name} ({file_path})")
                        # Fast local parsing for common formats (avoid extra OpenAI parsing pass).
                        # This significantly reduces time-to-first-note-chunk; OpenAI is used later for note generation.
                        ext = Path(file_path).suffix.lower()
                        parsed = None
                        if ext == ".pdf":
                            from lucidpie.parsers import PDFParser
                            parsed = PDFParser().parse(file_path)
                        elif ext == ".docx":
                            from lucidpie.parsers import DOCXParser
                            parsed = DOCXParser().parse(file_path)
                        elif ext == ".pptx":
                            from lucidpie.parsers import PPTXParser
                            parsed = PPTXParser().parse(file_path)
                        elif ext in [".txt", ".md", ".markdown"]:
                            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                                text = f.read()
                            parsed = {"text": text, "sections": [], "metadata": {"file_name": file_name}}
                        elif ext in [".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".tif"]:
                            # Images require OCR/vision; keep using the processor for this case.
                            parsed = processor.parse_file(file_path)
                        else:
                            raise ValueError(f"Unsupported file type for parsing: {ext}")
                        
                        text_len = len(parsed.get('text', ''))
                        sections_count = len(parsed.get('sections', []))
                        
                        print(f"[STREAM] Parsed {file_name}: text_length={text_len}, sections={sections_count}")
                        
                        if parsed.get('text') or parsed.get('sections'):
                            return (parsed, file_name, None)
                        else:
                            error_msg = f"No content extracted from {file_name} (text_length={text_len}, sections={sections_count})"
                            print(f"[STREAM ERROR] {error_msg}")
                            return (None, file_name, error_msg)
                    except Exception as e:
                        error_msg = f"Error parsing {file_name}: {str(e)}"
                        print(f"[STREAM ERROR] {error_msg}")
                        import traceback
                        traceback.print_exc()
                        return (None, file_name, error_msg)
                
                # Use thread pool executor for I/O-bound file parsing
                print(f"[STREAM] Starting parallel parsing with ThreadPoolExecutor...")
                with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(absolute_file_paths), 5)) as executor:
                    futures = [stream_loop.run_in_executor(executor, parse_single_file, fp) for fp in absolute_file_paths]
                    completed = 0
                    
                    for future in asyncio.as_completed(futures):
                        try:
                            result = await future
                            completed += 1
                            
                            if result:
                                parsed, file_name, error = result
                                if parsed and not error:
                                    parsed_contents.append(parsed)
                                    print(f"[STREAM] Successfully parsed {file_name} ({completed}/{len(absolute_file_paths)})")
                                    yield f"data: {json.dumps({'type': 'status', 'message': f'Parsed {file_name} ({completed}/{len(absolute_file_paths)})...'})}\n\n"
                                else:
                                    if error:
                                        parse_errors.append(error)
                                        detailed_errors.append(error)
                                        print(f"[STREAM ERROR] Parse failed for {file_name}: {error}")
                            elif isinstance(result, Exception):
                                error_msg = f"Exception parsing file: {result}"
                                parse_errors.append(error_msg)
                                detailed_errors.append(error_msg)
                                print(f"[STREAM ERROR] {error_msg}")
                                import traceback
                                traceback.print_exc()
                        except Exception as e:
                            error_msg = f"Exception awaiting parse future: {str(e)}"
                            parse_errors.append(error_msg)
                            detailed_errors.append(error_msg)
                            print(f"[STREAM ERROR] {error_msg}")
                            import traceback
                            traceback.print_exc()
                
                print(f"[STREAM] Step 4 COMPLETE: Parsed {len(parsed_contents)}/{len(absolute_file_paths)} files successfully")
                
                if not parsed_contents:
                    error_msg = f"No content extracted from any files. Parse errors: {parse_errors}"
                    detailed_errors.append(error_msg)
                    print(f"[STREAM ERROR] {error_msg}")
                    yield f"data: {json.dumps({'type': 'error', 'message': 'No content extracted from files. Please ensure files are valid and readable.', 'details': detailed_errors})}\n\n"
                    return
                
                if parse_errors:
                    yield f"data: {json.dumps({'type': 'status', 'message': f'Warning: Some files had errors: {len(parse_errors)} file(s) failed to parse completely.'})}\n\n"
            
            yield f"data: {json.dumps({'type': 'status', 'message': 'Analyzing content... Thinking about key concepts...'})}\n\n"
            
            # Generate content with streaming
            # Use the saved session title for persistence checks, but provide a helpful
            # title hint in the LLM prompt even when the saved title is still default/blank.
            title = current_generation.get("title", "LucidNotes")
            title_for_prompt = title
            try:
                if _is_default_lucidnotes_title(title_for_prompt):
                    name_hints = title_utils.title_hints_from_file_names(
                        [Path(fp).name for fp in (absolute_file_paths or [])],
                        max_hints=2,
                    )
                    if name_hints:
                        title_for_prompt = " & ".join(name_hints[:2])
                    else:
                        title_for_prompt = "Study Notes"
            except Exception:
                title_for_prompt = title or "Study Notes"
            max_pages = current_generation.get("max_pages", 10)
            
            yield f"data: {json.dumps({'type': 'status', 'message': 'AI is working... Organizing information into notes...'})}\n\n"
            
            # Use OpenAI to generate with streaming
            print(f"[STREAM] Step 5: Preparing AI generation...")
            
            if not processor.client:
                error_msg = "OpenAI client not initialized. Check API key configuration."
                detailed_errors.append(error_msg)
                print(f"[STREAM ERROR] {error_msg}")
                
                # Fallback: generate placeholder content
                placeholder_content = f"# Notes for {', '.join([Path(f).name for f in absolute_file_paths])}\n\n*Note generation is temporarily unavailable. Please check your API configuration.*"
                yield f"data: {json.dumps({'type': 'chunk', 'content': placeholder_content})}\n\n"
                yield f"data: {json.dumps({'type': 'complete', 'content': placeholder_content, 'session_id': session_id})}\n\n"
                yield f"data: {json.dumps({'type': 'error', 'message': error_msg, 'details': detailed_errors})}\n\n"
                return
            
            # Send immediate "starting" message for instant feedback
            yield f"data: {json.dumps({'type': 'chunk', 'content': ''})}\n\n"  # Empty chunk to trigger UI update
            
            # Use OpenAI streaming API for real-time generation
            # For the Live Editor, we want **Markdown notes**, not LaTeX.
            import re
            accumulated_output = ""
            accumulated_markdown = ""
            title_future = None
            file_names_for_title = []
            try:
                file_names_for_title = [
                    (c.get("metadata") or {}).get("file_name")
                    for c in (parsed_contents or [])
                    if (c.get("metadata") or {}).get("file_name")
                ]
            except Exception:
                file_names_for_title = []
            
            yield f"data: {json.dumps({'type': 'status', 'message': 'AI is writing notes... Generating content...'})}\n\n"
            
            # Build a file-scoped prompt so we can persist notes per file (append-safe across runs).
            print(f"[STREAM] Building file-scoped text from {len(parsed_contents)} parsed files...")
            try:
                file_blocks: List[str] = []
                for content in (parsed_contents or []):
                    meta = content.get("metadata") or {}
                    file_name = (meta.get("file_name") or "Unknown").strip()
                    text_part = (content.get("text") or "").strip()
                    sections_part = ""
                    try:
                        sections_part = "\n\n".join([
                            f"[SECTION] {s.get('title', '')}\n{s.get('content', '')}"
                            for s in (content.get("sections") or [])
                            if isinstance(s, dict)
                        ]).strip()
                    except Exception:
                        sections_part = ""
                    block = "\n\n".join([p for p in [
                        f"=== FILE: {file_name} ===",
                        text_part,
                        sections_part,
                        f"=== END FILE: {file_name} ===",
                    ] if p and p.strip()])
                    file_blocks.append(block)

                combined_text = "\n\n".join([b for b in file_blocks if b.strip()]).strip()
                combined_text_len = len(combined_text)
                print(f"[STREAM] Combined text length: {combined_text_len} characters")
                
                if combined_text_len == 0:
                    error_msg = "Combined text is empty after parsing. Parsed contents may be invalid."
                    detailed_errors.append(error_msg)
                    print(f"[STREAM ERROR] {error_msg}")
                    yield f"data: {json.dumps({'type': 'error', 'message': 'No content extracted from files after parsing.', 'details': detailed_errors})}\n\n"
                    return
            except Exception as e:
                error_msg = f"Error building combined text: {str(e)}"
                detailed_errors.append(error_msg)
                print(f"[STREAM ERROR] {error_msg}")
                import traceback
                traceback.print_exc()
                yield f"data: {json.dumps({'type': 'error', 'message': 'Error processing file content.', 'details': detailed_errors})}\n\n"
                return

            # Success path: we have combined_text — call OpenAI to generate notes (was unreachable before)
            # Use OpenAI streaming API
            max_tokens_for_generation = min(16384, max_pages * 2000)
            max_content_tokens = 12000
            max_content_chars = max_content_tokens * 4
            combined_text_limited = combined_text[:max_content_chars]

            print(f"[STREAM] Step 6: Calling OpenAI API with streaming...")
            print(f"[STREAM] Model: {processor.model}, Max tokens: {max_tokens_for_generation}, Combined text length: {len(combined_text_limited)}")
            print(f"[STREAM] OpenAI API request starting — prompt will be sent to {getattr(processor.client, '__class__', type(processor.client)).__name__}")

            # LaTeX example with braces; keep as plain string to avoid f-string brace escaping
            _latex_wrong_correct = r"(wrong: $\frac{a$}{b}$; correct: $\frac{a}{b}$)"
            try:
                response_stream = processor.client.chat.completions.create(
                    model=processor.model,
                    messages=[
                            {
                                "role": "system",
                                "content": (
                                    "You are an expert classroom note-taker who writes teacher-grade STUDY NOTES in MARKDOWN. "
                                    "Match the depth a great professor would expect students to leave lecture with — "
                                    "structured sections, key definitions, worked examples, labeled diagram/schematic descriptions, "
                                    "misconceptions, and study/recall cues. "
                                    "Use headings, subheadings, bullet lists, numbered lists, and short paragraphs. "
                                    f"{MATH_DELIMITER_RULE} "
                                    "When creating tables, ALWAYS fill out ALL columns and rows completely - never leave cells empty. "
                                    f"{TABLE_DATA_RULE} "
                                    "Do NOT wrap output in triple-backtick code fences. "
                                    "Never use jargon labels like 'Socratic' or 'stochastic' in headings or callouts."
                                )
                            },
                            {
                                "role": "user",
                                "content": f"""Create comprehensive, teacher-depth study notes in Markdown.

TITLE (hint only): {title_for_prompt}
TARGET DEPTH: {max_pages} page(s) worth of dense, readable notes — scale thoroughness UP for technical topics (do not artificially thin the notes).

SOURCE FILES (each file is delimited exactly; DO NOT mix files):
{combined_text_limited}

ABSOLUTE OUTPUT FORMAT (MUST FOLLOW EXACTLY):
- For EACH file in SOURCE FILES, output a section headed by:
  ## FILE: <exact filename>
- Under that heading, write notes ONLY about that file.
- Preserve file order as given in SOURCE FILES.
- Do NOT add any text before the first file heading.
- Do NOT use any other H2 headings besides the file headings. Use ### / #### under each file.

GENERAL REQUIREMENTS:
- Output MARKDOWN format.
- Do NOT add a document-level title heading like "# LucidNotes" or "# {title}". Start with "## FILE: ...".
- Use bullet/numbered lists for details; keep paragraphs short but the overall coverage thorough.
- Use **bold** for key terms, and inline code for variable names/symbols where helpful.
- For ALL mathematical equations, use ONLY single $ as the delimiter (never $$):
  * Output every formula as $(formula)$ — e.g. $O_w = f_w / (1 - f_w)$ or $\\frac{{a}}{{b}}$.
  * Wrap the ENTIRE equation in exactly one pair of $ ... $. Never put a $ inside the equation {_latex_wrong_correct}.
  * (Render environment uses only single $; never output $$.)
- When creating tables, you MUST fill out ALL columns and rows completely:
  * Every cell must have a value - never leave cells empty.
  * If data is missing, use "N/A", "—", or "Not available" but always provide something.
  * All table rows must have the same number of columns as the header.
  * When reproducing a table from the source, copy every number EXACTLY as in the source. Do NOT swap or transpose columns (e.g. keep "Frequency in Republican Speech" and "Frequency in Democratic Speech" in the same order as the source; put the correct value in each column).
- Do NOT use triple backticks at all.
- {NOTES_TEACHER_DEPTH_RULES}

If a file has little/no extractable content, still include its "## FILE: ..." heading and write "(Not enough content extracted)". """
                            }
                    ],
                    max_tokens=max_tokens_for_generation,
                    temperature=0.1,
                    stream=True  # Enable streaming!
                )

                print(f"[STREAM] OpenAI API call initiated, streaming response...")
                chunk_count = 0

                # Stream chunks as they arrive from OpenAI
                for chunk in response_stream:
                    try:
                        if chunk.choices and chunk.choices[0].delta.content:
                            content_chunk = chunk.choices[0].delta.content
                            accumulated_output += content_chunk
                            chunk_count += 1

                            # We asked for Markdown, but models sometimes still wrap output in fences.
                            markdown_chunk = content_chunk.replace("```markdown", "").replace("```md", "").replace("```", "")

                            # Normalize math delimiters: render env uses only single $ (never $$)
                            markdown_chunk = markdown_chunk.replace("\\(", "").replace("\\)", "")
                            markdown_chunk = markdown_chunk.replace("$$", "$")

                            accumulated_markdown += markdown_chunk

                            # Kick off auto-title in parallel once we have enough signal.
                            if (
                                title_future is None
                                and processor.client
                                and _is_default_lucidnotes_title(title)
                                and len(accumulated_markdown) >= 500
                            ):
                                seed = accumulated_markdown[:2500]
                                title_future = stream_loop.run_in_executor(
                                    None,
                                    _auto_title_lucidnotes_session_if_needed,
                                    user_id,
                                    session_id,
                                    seed,
                                    file_names_for_title,
                                )

                            # Stream immediately to frontend
                            if markdown_chunk.strip():
                                yield f"data: {json.dumps({'type': 'chunk', 'content': markdown_chunk})}\n\n"
                    except Exception as e:
                        error_msg = f"Error processing stream chunk: {str(e)}"
                        detailed_errors.append(error_msg)
                        print(f"[STREAM ERROR] {error_msg}")
                        import traceback
                        traceback.print_exc()
                        # Continue streaming despite chunk errors

                print(f"[STREAM] Step 6 SUCCESS: Received {chunk_count} chunks, accumulated length: {len(accumulated_markdown)}")

                if len(accumulated_markdown.strip()) == 0:
                    error_msg = "OpenAI returned empty response. No content generated."
                    detailed_errors.append(error_msg)
                    print(f"[STREAM ERROR] {error_msg}")
                    # Fallback placeholder
                    accumulated_markdown = f"# Notes for {title}\n\n*Note generation completed but no content was returned. Please try again.*"
                    yield f"data: {json.dumps({'type': 'chunk', 'content': accumulated_markdown})}\n\n"

            except Exception as e:
                error_msg = f"OpenAI API error: {str(e)}"
                detailed_errors.append(error_msg)
                print(f"[STREAM ERROR] {error_msg}")
                import traceback
                traceback.print_exc()

                # Fallback: generate placeholder content
                placeholder_content = f"# Notes for {title}\n\n*Error generating notes: {str(e)}*\n\n*Please check your API configuration and try again.*"
                accumulated_markdown = placeholder_content
                yield f"data: {json.dumps({'type': 'chunk', 'content': placeholder_content})}\n\n"
                yield f"data: {json.dumps({'type': 'error', 'message': error_msg, 'details': detailed_errors})}\n\n"

            # Final cleanup of accumulated markdown (runs after success or API error)
            markdown_doc = accumulated_markdown
            markdown_doc = markdown_doc.replace("```markdown", "").replace("```md", "").replace("```", "")
            markdown_doc = markdown_doc.replace("\\(", "").replace("\\)", "").replace("$$", "$")
            markdown_doc = re.sub(r'\n{3,}', '\n\n', markdown_doc).strip()
            # Deterministic finalization: fix common AI formatting issues (tables, bracket-math) for clean rendering
            markdown_doc = canonicalize_generated_markdown(markdown_doc)

            # Normalize a freshly generated batch before persisting.
            # (We do NOT rely on document-level appending here; we persist per-file and then rebuild the full doc.)
            markdown_doc = prepare_new_generation_markdown(markdown_doc, title=title, appending=False)

            # File-scoped persistence: ensure every file has a stable notes bucket that we can append to,
            # regardless of upload timing (before/after).
            existing_notes_by_file = (current_generation or {}).get("notes_by_file") or {}
            if not isinstance(existing_notes_by_file, dict):
                existing_notes_by_file = {}

            file_order = (current_generation or {}).get("file_order") or []
            if not isinstance(file_order, list):
                file_order = []

            # Back-compat: if this session has legacy notes but no structured notes yet, preserve them.
            if (not existing_notes_by_file) and isinstance(existing_notes, str) and existing_notes.strip():
                existing_notes_by_file["General"] = existing_notes.strip()
                if "General" not in file_order:
                    file_order = ["General"] + list(file_order)

            # Ensure file_order includes all known files for the session (preserve existing order, append new).
            try:
                for n in (all_file_names or []):
                    if n and n not in file_order:
                        file_order.append(n)
            except Exception:
                pass

            # Parse the model output into per-file sections.
            new_notes_by_file, remainder = split_markdown_by_file_sections(markdown_doc)
            if remainder and remainder.strip():
                prev = (existing_notes_by_file.get("General") or "").strip()
                existing_notes_by_file["General"] = join_note_batches(prev, remainder) if prev else remainder.strip()
                if "General" not in file_order:
                    file_order = ["General"] + list(file_order)

            if new_notes_by_file:
                for fname, body in new_notes_by_file.items():
                    fname = (fname or "").strip()
                    if not fname:
                        continue
                    prev = (existing_notes_by_file.get(fname) or "").strip()
                    body = (body or "").strip()
                    if not body and fname not in existing_notes_by_file:
                        existing_notes_by_file[fname] = ""
                    elif prev:
                        existing_notes_by_file[fname] = join_note_batches(prev, body) if body else prev
                    else:
                        existing_notes_by_file[fname] = body
                    if fname not in file_order:
                        file_order.append(fname)
            else:
                # If the model didn't follow the required file format, preserve the batch rather than dropping it.
                prev = (existing_notes_by_file.get("General") or "").strip()
                existing_notes_by_file["General"] = join_note_batches(prev, markdown_doc) if prev else markdown_doc
                if "General" not in file_order:
                    file_order = ["General"] + list(file_order)

            final_markdown = build_combined_markdown_from_notes_by_file(
                existing_notes_by_file,
                file_order,
                include_empty_files=True,
            )

            # Track which files have been processed
            updated_processed_files = list(set(processed_set.union(set(new_file_names))))

            # Finalize auto-title (best effort). This also updates DB via helper.
            auto_title = None
            if title_future is not None:
                try:
                    auto_title = await asyncio.wait_for(title_future, timeout=2.5)
                except Exception:
                    auto_title = None

            # Send completion with full markdown (including existing if any) and session_id
            complete_payload = {"type": "complete", "content": final_markdown, "session_id": session_id}
            if auto_title:
                complete_payload["title"] = auto_title
            yield f"data: {json.dumps(complete_payload)}\n\n"

            # Update generation record (async file write)
            output_file = OUTPUT_DIR / f"{session_id}.tex"
            output_file.parent.mkdir(parents=True, exist_ok=True)
            await stream_loop.run_in_executor(
                None,
                lambda: output_file.write_text(final_markdown, encoding='utf-8')
            )

            # Update database (runs in executor to avoid blocking)
            await stream_loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {
                    "latex_content": final_markdown,
                    "output_file": str(output_file),
                    "processed_files": updated_processed_files,
                    "file_order": file_order,
                    "_merge_notes_by_file": existing_notes_by_file,
                }
            )

            # If title wasn't computed during streaming, try once quickly after persistence.
            if not auto_title and _is_default_lucidnotes_title(title):
                try:
                    await stream_loop.run_in_executor(
                        None,
                        _auto_title_lucidnotes_session_if_needed,
                        user_id,
                        session_id,
                        final_markdown[:2500],
                        file_names_for_title,
                    )
                except Exception:
                    pass
                
        except Exception as e:
            import traceback
            error_msg = str(e)
            error_trace = traceback.format_exc()
            print(f"[STREAM ERROR] ========== FATAL ERROR IN STREAM ==========")
            print(f"[STREAM ERROR] Error: {error_msg}")
            print(f"[STREAM ERROR] Traceback:\n{error_trace}")
            print(f"[STREAM ERROR] Detailed errors collected: {detailed_errors}")
            print(f"[STREAM ERROR] ===========================================")
            
            # Add to detailed errors
            detailed_errors.append(f"Fatal stream error: {error_msg}")
            
            # Send user-friendly error message with details
            # Escape any braces in error message to prevent f-string evaluation issues
            safe_error_msg = error_msg.replace('{', '{{').replace('}', '}}')
            safe_details = [d.replace('{', '{{').replace('}', '}}') for d in detailed_errors]
            yield f"data: {json.dumps({'type': 'error', 'message': f'Error generating notes: {safe_error_msg}', 'details': safe_details})}\n\n"
        finally:
            if lock_acquired:
                try:
                    await stream_loop.run_in_executor(
                        None,
                        release_stream_lock,
                        user_id,
                        session_id,
                        lock_owner_id,
                    )
                except Exception as e:
                    print(f"[STREAM] Failed to release stream lock: {e}")
    
    return StreamingResponse(
        generate_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )


async def _process_document_background(user_id: str, session_id: str, file_path: Path, file_name: str):
    """Background task to process document and update notes - fully async to avoid blocking."""
    print(f"[BACKGROUND TASK] ========== STARTING BACKGROUND TASK ==========")
    print(f"[BACKGROUND TASK] File: {file_name}, Session: {session_id}, Path: {file_path}")
    loop = asyncio.get_event_loop()
    task_errors = []
    
    try:
        # Verify file exists
        if not file_path.exists():
            error_msg = f"File does not exist: {file_path}"
            task_errors.append(error_msg)
            print(f"[BACKGROUND TASK ERROR] {error_msg}")
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": f"Error: File {file_name} not found"}
            )
            return
        
        # Update status: Starting
        print(f"[BACKGROUND TASK] Step 1: Updating status to 'Reading {file_name}...'")
        try:
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": f"Reading {file_name}..."}
            )
        except Exception as e:
            error_msg = f"Error updating status: {str(e)}"
            task_errors.append(error_msg)
            print(f"[BACKGROUND TASK ERROR] {error_msg}")
        
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        if not processor:
            error_msg = "Failed to initialize OpenAI processor"
            task_errors.append(error_msg)
            print(f"[BACKGROUND TASK ERROR] {error_msg}")
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": f"Error: Failed to initialize processor for {file_name}"}
            )
            return
        
        print(f"[BACKGROUND TASK] Step 2: Starting file parsing for {file_name}...")
        
        # Update status: Parsing
        try:
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": f"Extracting text from {file_name}..."}
            )
        except Exception as e:
            error_msg = f"Error updating parsing status: {str(e)}"
            task_errors.append(error_msg)
            print(f"[BACKGROUND TASK ERROR] {error_msg}")
        
        # Run file parsing in executor to avoid blocking event loop
        print(f"[BACKGROUND TASK] Calling parse_file({file_path})...")
        try:
            def _parse_for_stream(fp: Path):
                ext = fp.suffix.lower()
                # Use fast local parsers for common formats; reserve OpenAI/Vision for images.
                if ext == ".pdf":
                    from lucidpie.parsers import PDFParser
                    return PDFParser().parse(str(fp))
                if ext == ".docx":
                    from lucidpie.parsers import DOCXParser
                    return DOCXParser().parse(str(fp))
                if ext == ".pptx":
                    from lucidpie.parsers import PPTXParser
                    return PPTXParser().parse(str(fp))
                if ext in [".txt", ".md", ".markdown"]:
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        text = f.read()
                    return {"text": text, "sections": [], "metadata": {"file_name": fp.name}}
                # Images (OCR/vision)
                return processor.parse_file(str(fp))

            parsed = await loop.run_in_executor(None, _parse_for_stream, file_path)
            print(f"[BACKGROUND TASK] Parse completed. Result keys: {parsed.keys() if parsed else 'None'}")
        except Exception as e:
            error_msg = f"Error parsing file {file_name}: {str(e)}"
            task_errors.append(error_msg)
            print(f"[BACKGROUND TASK ERROR] {error_msg}")
            import traceback
            traceback.print_exc()
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": f"Error parsing {file_name}: {str(e)}"}
            )
            return
        
        extracted_text = parsed.get('text', '') if parsed else ''
        sections = parsed.get('sections', []) if parsed else []
        
        text_len = len(extracted_text) if extracted_text else 0
        sections_count = len(sections) if sections else 0
        
        print(f"[BACKGROUND TASK] Step 2 COMPLETE: Extracted text length: {text_len}, Sections: {sections_count}")
        
        if not extracted_text and sections_count == 0:
            error_msg = f"Could not extract content from {file_name} (text_length={text_len}, sections={sections_count})"
            task_errors.append(error_msg)
            print(f"[BACKGROUND TASK ERROR] {error_msg}")
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": f"Error: Could not extract content from {file_name}"}
            )
            return
        
        # Cache parsed content so the stream can skip re-parsing and start notes sooner (atomic append)
        try:
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"_append_parsed_content": {"file_name": file_name, "text": extracted_text, "sections": sections}}
            )
            print(f"[BACKGROUND TASK] Cached parsed content for stream")
        except Exception as e:
            print(f"[BACKGROUND TASK] Failed to cache parsed content: {e}")

        # IMPORTANT:
        # Do NOT generate notes here. Notes are generated by the streaming endpoint
        # (`/api/editor/stream/{session_id}`) to avoid duplicate/competing writers
        # appending into `latex_content` (which caused repeated notes in the editor).
        #
        # Background task responsibility is parsing + caching only.
        try:
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": None}
            )
        except Exception as e:
            print(f"[BACKGROUND TASK] Failed to clear status after caching: {e}")
        return
        
    except Exception as e:
        import traceback
        error_msg = f"Fatal error in background task: {str(e)}"
        task_errors.append(error_msg)
        error_details = traceback.format_exc()
        print(f"[BACKGROUND TASK ERROR] ========== FATAL ERROR ==========")
        print(f"[BACKGROUND TASK ERROR] {error_msg}")
        print(f"[BACKGROUND TASK ERROR] Traceback:\n{error_details}")
        print(f"[BACKGROUND TASK ERROR] ==================================")
        # Update status with error
        try:
            await loop.run_in_executor(
                None,
                update_generation,
                user_id,
                session_id,
                {"processing_status": f"Error processing {file_name}: {str(e)}"}
            )
        except:
            pass  # Ignore errors updating status if we're already in error state


@app.post("/api/editor/process-document")
async def process_document(
    file: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Process a document - returns immediately, processes in background."""
    print("[API] process-document ENTRY - request received (before auth)", flush=True)
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    print(f"[API] process-document auth OK user_id={user_id}", flush=True)

    # Get event loop for async operations
    loop = asyncio.get_event_loop()

    # Check and use credit (run in executor to avoid blocking)
    credit_used = await loop.run_in_executor(
        None,
        use_credit,
        user_id
    )
    if not credit_used:
        print("[API] process-document credit denied", flush=True)
        raise HTTPException(
            status_code=402,
            detail="Insufficient credits. Please purchase more credits."
        )

    print("[API] process-document credit OK, reading request body (file)...", flush=True)
    try:
        # Save uploaded file
        if not session_id:
            session_id = str(uuid.uuid4())
        
        session_dir = UPLOAD_DIR / session_id
        session_dir.mkdir(exist_ok=True)
        
        file_path = session_dir / file.filename
        print(f"[DEBUG] Saving file: {file.filename}, size: {file.size}")
        
        # Use async file write to avoid blocking
        file_content = await file.read()
        await loop.run_in_executor(
            None,
            lambda: file_path.write_bytes(file_content)
        )
        
        print(f"[DEBUG] File saved to: {file_path}", flush=True)

        # Create/update generation record and enqueue background task BEFORE returning 200,
        # so the client's stream finds the record immediately (ChatGPT-like instant start).
        relative_path = file_path.relative_to(DB_DIR) if file_path.is_relative_to(DB_DIR) else str(file_path)
        try:
            generation = await loop.run_in_executor(
                None,
                get_generation_by_session_id,
                user_id,
                session_id
            )
            if generation:
                files = list(generation.get("files", []))
                if str(relative_path) not in files:
                    files.append(str(relative_path))
                    await asyncio.wait_for(
                        loop.run_in_executor(
                            None,
                            lambda: update_generation(
                                user_id,
                                session_id,
                                {
                                    "files": files,
                                    # Preserve upload order for per-file notes rendering
                                    "_append_file_order": [file.filename],
                                },
                            ),
                        ),
                        timeout=30.0,
                    )
            else:
                await asyncio.wait_for(
                    loop.run_in_executor(
                        None,
                        lambda: create_generation(
                            user_id=user_id,
                            title="LucidNotes",
                            files=[str(relative_path)],
                            max_pages=10,
                            output_file="",
                            session_id=session_id,
                            is_optimal=True,
                            selected_books=None,
                            latex_content="",
                            file_metadata=[{"filename": file.filename, "file_size": int(file.size or 0)}],
                            source="editor",
                        ),
                    ),
                    timeout=30.0,
                )
            task_queue = get_task_queue()
            task_id = f"{user_id}_{session_id}_{file.filename}"
            await task_queue.add_task(
                task_id,
                _process_document_background,
                user_id,
                session_id,
                file_path,
                file.filename
            )
        except Exception as e:
            print(f"[API] process-document DB/task ERROR: {e}", flush=True)
            import traceback
            traceback.print_exc()
            raise HTTPException(status_code=500, detail=f"Error creating session: {str(e)}")

        print(f"[API] process-document returning 200 with session_id={session_id}", flush=True)
        return JSONResponse({
            "session_id": session_id,
            "status": "accepted",
            "message": "File uploaded successfully. Processing in background..."
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        error_msg = f"Error processing document: {str(e)}"
        print(f"[ERROR] {error_msg}")
        print(f"[ERROR] Traceback:\n{error_details}")
        raise HTTPException(status_code=500, detail=f"Error processing document: {str(e)}")


@app.get("/api/editor/document/{session_id}/{filename}")
async def get_document_content(
    session_id: str,
    filename: str,
    authorization: Optional[str] = Header(None)
):
    """Get document content for viewing."""
    print(f"[DOC API DEBUG] Request received: session_id={session_id}, filename={filename}")
    
    if not authorization or not authorization.startswith("Bearer "):
        print(f"[DOC API DEBUG] Authentication failed: no authorization header")
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        print(f"[DOC API DEBUG] Authentication failed: invalid token")
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    print(f"[DOC API DEBUG] Authenticated user: {user_id}")
    
    # Verify user owns this session
    generation = get_generation_by_session_id(user_id, session_id)
    if not generation:
        print(f"[DOC API DEBUG] Session not found: {session_id}")
        raise HTTPException(status_code=404, detail="Session not found")
    
    print(f"[DOC API DEBUG] Session found, files in generation: {len(generation.get('files', []))}")
    
    try:
        # Find the file in the generation's files list by matching filename
        files = generation.get("files", [])
        print(f"[DOC API DEBUG] Looking for file in {len(files)} files")
        file_path = None
        
        # First try direct path
        direct_path = UPLOAD_DIR / session_id / filename
        print(f"[DOC API DEBUG] Checking direct path: {direct_path}")
        if direct_path.exists():
            file_path = direct_path
            print(f"[DOC API DEBUG] Found file at direct path")
        else:
            # Look for file in the files list that matches the filename
            for file_entry in files:
                # file_entry could be relative path or full path
                if isinstance(file_entry, str):
                    # Check if it ends with the filename
                    if file_entry.endswith(filename) or file_entry.endswith(f"/{filename}"):
                        # Try to resolve the path
                        if Path(file_entry).is_absolute():
                            test_path = Path(file_entry)
                        else:
                            # Try relative to DB_DIR
                            test_path = DB_DIR / file_entry
                            if not test_path.exists():
                                # Try relative to UPLOAD_DIR
                                test_path = UPLOAD_DIR / file_entry
                        if test_path.exists():
                            file_path = test_path
                            break
        
        if not file_path or not file_path.exists():
            # Last attempt: check session directory for any file matching the name
            session_dir = UPLOAD_DIR / session_id
            if session_dir.exists():
                for f in session_dir.iterdir():
                    if f.name == filename or f.name.endswith(filename):
                        file_path = f
                        break
            
            if not file_path or not file_path.exists():
                print(f"[DOC API DEBUG] File not found after all attempts: {filename}")
                raise HTTPException(status_code=404, detail=f"File not found: {filename}")
        
        print(f"[DOC API DEBUG] File found: {file_path}, extension: {file_path.suffix}")
        
        # Parse file based on extension
        ext = file_path.suffix.lower()
        
        if ext == '.pdf':
            print(f"[DOC API DEBUG] Parsing PDF file")
            from lucidpie.parsers import PDFParser
            parser = PDFParser()
            parsed = parser.parse(str(file_path))
            content_length = len(parsed.get("text", ""))
            sections_count = len(parsed.get("sections", []))
            print(f"[DOC API DEBUG] PDF parsed: content_length={content_length}, sections={sections_count}")
            return JSONResponse({
                "type": "pdf",
                "content": parsed.get("text", ""),
                "sections": parsed.get("sections", []),
                "metadata": parsed.get("metadata", {})
            })
        elif ext == '.docx':
            from lucidpie.parsers import DOCXParser
            parser = DOCXParser()
            parsed = parser.parse(str(file_path))
            return JSONResponse({
                "type": "docx",
                "content": parsed.get("text", ""),
                "sections": parsed.get("sections", []),
                "metadata": parsed.get("metadata", {})
            })
        elif ext == '.pptx':
            from lucidpie.parsers import PPTXParser
            parser = PPTXParser()
            parsed = parser.parse(str(file_path))
            return JSONResponse({
                "type": "pptx",
                "content": parsed.get("text", ""),
                "sections": parsed.get("sections", []),
                "metadata": parsed.get("metadata", {})
            })
        elif ext in ['.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tiff', '.tif']:
            # Return image as base64
            import base64
            with open(file_path, 'rb') as f:
                image_data = f.read()
                image_base64 = base64.b64encode(image_data).decode('utf-8')
            return JSONResponse({
                "type": "image",
                "content": f"data:image/{ext[1:]};base64,{image_base64}",
                "filename": filename
            })
        elif ext in ['.txt', '.md', '.markdown']:
            with open(file_path, 'r', encoding='utf-8') as f:
                text = f.read()
            return JSONResponse({
                "type": "text",
                "content": text,
                "filename": filename
            })
        else:
            raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")
            
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        print(f"[DOC API DEBUG] Error fetching document: {str(e)}")
        print(f"[DOC API DEBUG] Error type: {type(e).__name__}")
        print(f"[DOC API DEBUG] Traceback:\n{error_details}")
        raise HTTPException(status_code=500, detail=f"Error fetching document: {str(e)}")


# Media types for raw file preview
_DOCUMENT_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def _resolve_document_path(session_id: str, filename: str, user_id: int) -> Optional[Path]:
    """Resolve the physical file path for a document in a session (same logic as get_document_content)."""
    generation = get_generation_by_session_id(user_id, session_id)
    if not generation:
        return None
    direct_path = UPLOAD_DIR / session_id / filename
    if direct_path.exists():
        return direct_path
    for file_entry in generation.get("files", []):
        if not isinstance(file_entry, str):
            continue
        if file_entry.endswith(filename) or file_entry.endswith(f"/{filename}"):
            if Path(file_entry).is_absolute():
                test_path = Path(file_entry)
            else:
                test_path = DB_DIR / file_entry
                if not test_path.exists():
                    test_path = UPLOAD_DIR / file_entry
            if test_path.exists():
                return test_path
    session_dir = UPLOAD_DIR / session_id
    if session_dir.exists():
        for f in session_dir.iterdir():
            if f.name == filename or f.name.endswith(filename):
                return f
    return None


@app.get("/api/editor/document/file/{session_id}/{filename}")
async def get_document_file(
    session_id: str,
    filename: str,
    authorization: Optional[str] = Header(None)
):
    """Serve the raw document file for preview (PDF, DOCX, PPTX, images, etc.)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["user_id"]
    file_path = _resolve_document_path(session_id, filename, user_id)
    if not file_path or not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    ext = file_path.suffix.lower()
    media_type = _DOCUMENT_MEDIA_TYPES.get(ext)
    if not media_type and ext in [".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tiff", ".tif"]:
        media_type = f"image/{ext[1:]}"
    if not media_type and ext in [".txt", ".md", ".markdown"]:
        media_type = "text/plain; charset=utf-8"
    return FileResponse(
        path=str(file_path),
        filename=filename,
        media_type=media_type or "application/octet-stream",
    )


@app.post("/api/editor/chat")
async def editor_chat(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Chat with AI about documents and notes."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        body = await request.json()
        message = body.get("message", "")
        session_id = body.get("session_id")
        mode = body.get("mode", "notetaking")  # "tutor" | "notetaking"
        conversation_history = body.get("conversation_history") or []  # list of {role, content}
        current_notes = (body.get("current_notes") or "").strip()  # markdown from live editor
        
        if not message:
            raise HTTPException(status_code=400, detail="Message is required")

        # Persist last-used mode on the session so resume restores it.
        if session_id:
            try:
                update_generation(user_id, session_id, {"mode": mode})
            except Exception:
                pass
        
        # Fallback: get notes from DB if current_notes not provided
        if not current_notes and session_id:
            generation = get_generation_by_session_id(user_id, session_id)
            if generation:
                current_notes = generation.get("latex_content", "") or ""
                if current_notes:
                    current_notes = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', current_notes)
                    current_notes = re.sub(r'\{|\}', '', current_notes)
            current_notes = (current_notes or "")[:8000]
        else:
            current_notes = (current_notes or "")[:8000]
        
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        if not processor.client:
            return JSONResponse({
                "response": "I'm sorry, AI processing is not available at the moment.",
                "update_notes": False,
                "notes_append": None,
            })
        
        if mode == "tutor":
            system_prompt = """You are a patient, expert AI tutor having a real-time voice conversation with a student. Think of yourself as a warm, knowledgeable professor in a one-on-one session with a whiteboard beside you.

CONVERSATION RULES:
- Reply in a friendly, natural, conversational way. Be encouraging and thorough.
- Explain concepts step-by-step. Use analogies and real-world examples.

WHITEBOARD — CRITICAL:
You MUST include at least one WHITEBOARD block in EVERY response. The student has a whiteboard next to the voice conversation and expects to see content written there for every exchange. Even for greetings or simple answers, write a short summary, key term, or topic header on the board.

Format:
<!-- WHITEBOARD -->
[{"type": "text", "content": "Key concept or heading"}, {"type": "math", "content": "x = \\frac{-b \\pm \\sqrt{b^2-4ac}}{2a}"}]
<!-- /WHITEBOARD -->

Rules for WHITEBOARD segments:
- The value is a JSON array. Each item has "type" ("text" or "math") and "content".
- Use "text" for headings, labels, key terms, bullet summaries, or short explanations.
- Use "math" for TeX expressions. Write plain LaTeX with NO dollar-sign delimiters (no $...$). Example: {"type": "math", "content": "E = mc^2"}
- Keep each WHITEBOARD block focused on one concept. Use multiple blocks for multi-step work.
- For step-by-step derivations, use one WHITEBOARD per step so the board builds up progressively.

Outside WHITEBOARD blocks, write normal conversational Markdown for the spoken response.

If the user asks to add content to their notes, also include a NOTES_APPEND block:
  <!-- NOTES_APPEND -->
  (markdown content to add to notes)
  <!-- /NOTES_APPEND -->
""" + NOTES_APPEND_QUALITY_RULES
            system_with_notes = system_prompt + "\n\nCurrent notes (for context and style—match this quality):\n" + (current_notes[:8000] if current_notes else "(No notes yet.)")
            messages = [{"role": "system", "content": system_with_notes}]
            # Last 20 turns to stay under context
            for turn in conversation_history[-20:]:
                r = turn.get("role")
                c = (turn.get("content") or "").strip()
                if r in ("user", "assistant") and c:
                    messages.append({"role": r, "content": c})
            messages.append({"role": "user", "content": message})
            max_tokens = 4096
            temperature = 0.15
        else:
            # Notetaking: same NOTES_APPEND + same quality as initial study notes
            system_prompt = """You are a helpful AI assistant for a note-taking application. Users can ask questions about their documents or request updates to their notes. When adding to notes, match the style and depth of the existing document.

When the user asks to add or update notes (e.g. "add more about X", "include an explanation of Y"), put the exact markdown to append inside this block. Only the content inside these tags is added—do not write "Notes to Add:" or similar.
  <!-- NOTES_APPEND -->
  (markdown content to add to notes)
  <!-- /NOTES_APPEND -->
You may include a short message before or after the block (e.g. "I've added that below."). Do not write "Notes to Add:" or "Here are the notes:" as plain text.
""" + NOTES_APPEND_QUALITY_RULES
            context = (current_notes[:8000] if current_notes else "No existing notes yet.")
            messages = [{"role": "system", "content": system_prompt}]
            for turn in conversation_history[-6:]:
                r = turn.get("role")
                c = (turn.get("content") or "").strip()
                if r in ("user", "assistant") and c:
                    messages.append({"role": r, "content": c})
            messages.append({"role": "user", "content": f"Current notes (match this style and depth):\n{context}\n\nUser message: {message}\n\nIf they ask to update or add to notes, put the new content inside <!-- NOTES_APPEND -->...<!-- /NOTES_APPEND --> so it is added to the document. Be as comprehensive as the existing notes."})
            max_tokens = 4096
            temperature = 0.15
        
        response = processor.client.chat.completions.create(
            model=processor.model,
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        ai_response = (response.choices[0].message.content or "").strip()
        
        # Parse WHITEBOARD blocks (tutor mode handwritten animation segments)
        whiteboard_segments = []
        cleaned_for_whiteboard = ai_response
        print(f"[tutor-debug] Mode: {mode}")
        print(f"[tutor-debug] AI response length: {len(ai_response)}")
        print(f"[tutor-debug] AI response first 500 chars: {ai_response[:500]}")
        
        wb_pattern = r"<!--\s*WHITEBOARD\s*-->\s*([\s\S]*?)\s*<!--\s*/WHITEBOARD\s*-->"
        wb_matches = list(re.finditer(wb_pattern, ai_response, re.IGNORECASE | re.DOTALL))
        print(f"[tutor-debug] WHITEBOARD regex matches found: {len(wb_matches)}")
        
        for wb_match in wb_matches:
            raw_json = wb_match.group(1).strip()
            print(f"[tutor-debug] WHITEBOARD raw JSON: {raw_json[:300]}")
            try:
                segs = json.loads(raw_json)
                if isinstance(segs, list):
                    whiteboard_segments.append(segs)
                    print(f"[tutor-debug] Parsed {len(segs)} segments from WHITEBOARD block")
                else:
                    print(f"[tutor-debug] WHITEBOARD JSON is not a list: {type(segs)}")
            except (json.JSONDecodeError, ValueError) as e:
                print(f"[tutor-debug] WHITEBOARD JSON parse error: {e} — raw: {raw_json[:200]}")
            cleaned_for_whiteboard = cleaned_for_whiteboard.replace(wb_match.group(0), "")

        # Fallback: if tutor mode but no WHITEBOARD blocks, synthesize from response
        if mode == "tutor" and not whiteboard_segments:
            print(f"[tutor-debug] No WHITEBOARD blocks found, using fallback synthesis")
            fallback_lines = []
            for line in cleaned_for_whiteboard.split("\n"):
                stripped = line.strip().lstrip("#").strip()
                stripped = re.sub(r"\*\*(.+?)\*\*", r"\1", stripped)
                stripped = re.sub(r"\*(.+?)\*", r"\1", stripped)
                if stripped and len(stripped) > 3:
                    tex = re.findall(r"\$\$(.+?)\$\$|\$(.+?)\$", stripped)
                    if tex:
                        for t in tex:
                            expr = (t[0] or t[1]).strip()
                            if expr:
                                fallback_lines.append({"type": "math", "content": expr})
                    else:
                        fallback_lines.append({"type": "text", "content": stripped})
            if fallback_lines:
                whiteboard_segments.append(fallback_lines[:8])
                print(f"[tutor-debug] Fallback produced {len(fallback_lines[:8])} segments")
            else:
                print(f"[tutor-debug] Fallback produced NO segments either")

        # Parse NOTES_APPEND for both modes
        notes_append = None
        chat_response = cleaned_for_whiteboard
        m = re.search(
            r"<!--\s*NOTES_APPEND\s*-->\s*([\s\S]*?)\s*<!--\s*/NOTES_APPEND\s*-->",
            chat_response,
            re.IGNORECASE | re.DOTALL,
        )
        if m:
            notes_append = m.group(1).strip()
            chat_response = (chat_response[: m.start()].strip() + "\n\n" + chat_response[m.end() :].strip()).strip()
            if not chat_response:
                chat_response = "I've added that to your notes."
        else:
            add_keywords = ["update", "add", "include", "insert", "modify", "change", "expand", "explain"]
            if any(k in message.lower() for k in add_keywords):
                fallback_m = re.search(
                    r"(?i)(?:notes\s+to\s+add|here(?:'s| are)\s+(?:the\s+)?notes?|add\s+the\s+following|here\s+is\s+what\s+to\s+add)[\s:]*\n+\s*([\s\S]+)",
                    chat_response,
                )
                if fallback_m:
                    notes_append = fallback_m.group(1).strip()
                    chat_response = (chat_response[: fallback_m.start()].strip() or "I've added that to your notes.").strip()
        
        notes_content = notes_append if notes_append is not None else (ai_response if mode != "tutor" else None)
        update_notes = notes_append is not None or (mode == "notetaking" and any(k in message.lower() for k in ["update", "add", "include", "insert", "modify", "change"]))

        try:
            if isinstance(notes_append, str) and notes_append.strip():
                notes_append = canonicalize_generated_markdown(notes_append)
                notes_append = prepare_new_generation_markdown(notes_append, title=None, appending=True)
            if isinstance(notes_content, str) and notes_content.strip():
                notes_content = canonicalize_generated_markdown(notes_content)
                notes_content = prepare_new_generation_markdown(notes_content, title=None, appending=True)
        except Exception:
            pass
        
        wb_payload = whiteboard_segments if whiteboard_segments else None
        print(f"[tutor-debug] Final whiteboard payload: {wb_payload is not None}, segments count: {len(whiteboard_segments)}")
        if wb_payload:
            import json as _j
            print(f"[tutor-debug] Whiteboard JSON preview: {_j.dumps(wb_payload, default=str)[:500]}")
        
        return JSONResponse({
            "response": chat_response,
            "update_notes": update_notes,
            "content": notes_content,
            "notes_append": notes_append,
            "whiteboard": wb_payload,
        })
        
    except Exception as e:
        import traceback
        print(f"Error in chat: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


# ---------- Editor Conversations (ChatGPT-style) ----------

@app.get("/api/editor/conversations")
async def list_conversations(authorization: Optional[str] = Header(None)):
    """List user's conversations, most recent first."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["user_id"]
    convs = db_get_conversations(str(user_id))
    return JSONResponse({"conversations": convs})


@app.get("/api/editor/conversations/{conversation_id}")
async def get_conversation_route(conversation_id: str, authorization: Optional[str] = Header(None)):
    """Get one conversation (messages + metadata)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["user_id"]
    conv = db_get_conversation(str(user_id), conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return JSONResponse(conv)


@app.get("/api/editor/conversations/by-session/{session_id}")
async def get_conversation_by_session_route(session_id: str, authorization: Optional[str] = Header(None)):
    """Get the most recent conversation linked to a session_id (if any)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["user_id"]
    conv = db_get_conversation_by_session_id(str(user_id), session_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return JSONResponse(conv)


@app.post("/api/editor/conversations")
async def create_conversation_route(request: Request, authorization: Optional[str] = Header(None)):
    """Create a new conversation."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["user_id"]
    try:
        body = await request.json()
    except Exception:
        body = {}
    title = body.get("title", "New chat")
    session_id = body.get("session_id")
    conv = db_create_conversation(str(user_id), title=title, session_id=session_id)
    # If this conversation is tied to a session, persist the linkage on the session too (for reliable restore).
    if session_id:
        try:
            update_generation(user_id, session_id, {"conversation_id": conv.get("id")})
        except Exception:
            pass
    return JSONResponse(conv)


@app.patch("/api/editor/conversations/{conversation_id}")
async def update_conversation_route(conversation_id: str, request: Request, authorization: Optional[str] = Header(None)):
    """Update conversation (messages, title, session_id)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["user_id"]
    conv = db_get_conversation(str(user_id), conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    try:
        body = await request.json()
    except Exception:
        body = {}
    updates = {}
    if "messages" in body:
        updates["messages"] = body["messages"]
    if "title" in body:
        updates["title"] = body["title"]
    if "session_id" in body:
        updates["session_id"] = body["session_id"]
    if updates:
        db_update_conversation(str(user_id), conversation_id, updates)
        # Keep the session pointing at the conversation id so loadSession can restore chat reliably.
        try:
            sid = updates.get("session_id")
            if sid:
                update_generation(user_id, sid, {"conversation_id": conversation_id})
        except Exception:
            pass
        # If the client is only saving messages/session linkage and never sets a title,
        # auto-title once (ChatGPT-style) after the first real turns exist.
        if ("messages" in updates) and ("title" not in updates):
            try:
                # Fire-and-forget so we don't slow down chat saving.
                loop = asyncio.get_event_loop()
                asyncio.create_task(loop.run_in_executor(None, _auto_title_conversation_if_needed, str(user_id), conversation_id))
            except Exception:
                pass
    conv = db_get_conversation(str(user_id), conversation_id)
    return JSONResponse(conv)


@app.delete("/api/editor/conversations/{conversation_id}")
async def delete_conversation_route(conversation_id: str, authorization: Optional[str] = Header(None)):
    """Delete a conversation."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload["user_id"]
    if not db_delete_conversation(str(user_id), conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return JSONResponse({"ok": True})


@app.post("/api/editor/conversations/generate-title")
async def generate_conversation_title(request: Request, authorization: Optional[str] = Header(None)):
    """Generate a short title from the first user message (and optionally first AI reply)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = payload.get("user_id")
    try:
        body = await request.json()
    except Exception:
        body = {}
    first_user = (body.get("first_user_message") or "").strip()[:500]
    first_assistant = (body.get("first_assistant_message") or "").strip()[:300]
    if not first_user:
        return JSONResponse({"title": "New chat"})
    from lucidpie.openai_processor import OpenAIProcessor
    processor = OpenAIProcessor()
    if not processor.client:
        return JSONResponse({"title": first_user[:50] or "New chat"})
    # Gather existing titles to avoid exact duplicates (keep short for prompt).
    existing_titles: List[str] = []
    if user_id:
        try:
            existing_titles.extend([c.get("title", "") for c in (db_get_conversations(str(user_id)) or [])])
        except Exception:
            pass
        try:
            existing_titles.extend(
                [g.get("title", "") for g in (get_user_generations(str(user_id), include_editor_sessions=True) or [])]
            )
        except Exception:
            pass
    existing_prompt_lines: List[str] = []
    try:
        seen_norm = set()
        for t in existing_titles:
            tt = (t or "").strip()
            if not tt:
                continue
            norm = re.sub(r"\s+", " ", tt).strip().lower()
            if not norm or norm in seen_norm:
                continue
            seen_norm.add(norm)
            existing_prompt_lines.append(tt)
            if len(existing_prompt_lines) >= 15:
                break
    except Exception:
        existing_prompt_lines = []
    existing_part = ""
    if existing_prompt_lines:
        existing_part = (
            "Avoid these existing titles (do NOT output them exactly):\n- "
            + "\n- ".join(existing_prompt_lines)
            + "\n\n"
        )

    prompt = f"""You are naming a tutoring/chat conversation like ChatGPT.
Generate ONE short, specific title that reflects the topic.

Rules:
- 3–8 words
- Title Case
- No quotes
- No trailing punctuation
- Avoid generic words like Chat, Conversation, New Chat
- If a similar title already exists, choose a different angle/wording

{existing_part}User: {first_user}
{f'Assistant (start): {first_assistant}' if first_assistant else ''}"""
    try:
        r = processor.client.chat.completions.create(
            model=processor.model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=30,
            temperature=0.6,
        )
        raw = (r.choices[0].message.content or "").strip()
        title = _sanitize_short_title(raw, fallback=(first_user[:50] or "New chat"))
    except Exception:
        title = first_user[:50] or "New chat"
    # Dedupe against existing titles so lists look clean.
    try:
        title = _dedupe_title(
            title,
            existing_titles,
            hints=title_utils.title_hints_from_text(f"{first_user}\n{first_assistant}".strip(), max_hints=3),
        )
    except Exception:
        pass
    return JSONResponse({"title": title})


@app.post("/api/editor/save")
async def save_editor_content(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Save editor content."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        body = await request.json()
        session_id = body.get("session_id")
        content = body.get("content", "")
        text = body.get("text", "")
        title = body.get("title", "LucidNotes")
        mode = body.get("mode")
        files = body.get("files")
        file_metadata = body.get("file_metadata")

        # Canonicalize markdown on save so tables/maths are consistent even when
        # content originates from user edits or chat appends.
        try:
            if isinstance(content, str) and content.strip():
                content = canonicalize_generated_markdown(content)
        except Exception:
            pass
        
        if not session_id:
            # Create new session; source=editor so dashboard Generation History excludes it
            session_id = str(uuid.uuid4())
            create_generation(
                user_id=user_id,
                title=title,
                files=files or [],
                max_pages=1,
                output_file="",
                session_id=session_id,
                is_optimal=False,
                latex_content=content,
                file_metadata=file_metadata or [],
                source="editor",
            )
            if mode:
                try:
                    update_generation(user_id, session_id, {"mode": mode})
                except Exception:
                    pass
        else:
            # Update existing session
            # Don't let a default/blank client title overwrite a meaningful auto-title already stored.
            existing_gen: Dict[str, Any] = {}
            try:
                existing_gen = get_generation_by_session_id(user_id, session_id) or {}
            except Exception:
                existing_gen = {}
            existing_title = (existing_gen.get("title") or "").strip()

            updates: Dict[str, Any] = {
                "latex_content": content,
            }
            # If the document uses file-scoped headings ("## FILE: ..."), keep structured notes in sync
            # so future generations can append into the correct file buckets.
            try:
                existing_notes_by_file = existing_gen.get("notes_by_file") or {}
                if not isinstance(existing_notes_by_file, dict):
                    existing_notes_by_file = {}
                existing_file_order = existing_gen.get("file_order") or []
                if not isinstance(existing_file_order, list):
                    existing_file_order = []

                section_order = extract_file_section_order(content)
                notes_by_file, remainder = split_markdown_by_file_sections(content)
                if (notes_by_file and isinstance(notes_by_file, dict)) or (remainder and remainder.strip()):
                    if remainder and remainder.strip():
                        notes_by_file = dict(notes_by_file or {})
                        notes_by_file["General"] = remainder.strip()
                        if "General" not in section_order:
                            section_order = ["General"] + list(section_order or [])

                    # Saving can happen while notes are still generating; avoid clobbering already-generated
                    # per-file notes when the client sends partial content.
                    merge_notes: Dict[str, str] = {}
                    if isinstance(notes_by_file, dict):
                        for k, v in notes_by_file.items():
                            kk = (str(k) or "").strip()
                            if not kk:
                                continue
                            vv = (v or "").strip()
                            if vv:
                                merge_notes[kk] = vv
                            else:
                                if kk not in existing_notes_by_file:
                                    merge_notes[kk] = ""
                    # Ensure any uploaded file names are represented in the order list
                    if isinstance(files, list):
                        for n in files:
                            nn = (str(n) or "").strip()
                            if nn and nn not in section_order:
                                section_order.append(nn)
                    # Preserve previously-known file buckets even if they're absent from current content.
                    try:
                        for n in (existing_file_order or []):
                            nn = (str(n) or "").strip()
                            if nn and nn not in section_order:
                                section_order.append(nn)
                    except Exception:
                        pass
                    if section_order:
                        updates["file_order"] = section_order
                    if merge_notes:
                        # Append-safe upsert: prevents partial saves/autosaves from clobbering existing notes.
                        # (Full content replacements still overwrite safely.)
                        updates["_upsert_notes_by_file"] = merge_notes
            except Exception:
                pass
            if not (_is_default_lucidnotes_title(title) and existing_title and not _is_default_lucidnotes_title(existing_title)):
                updates["title"] = title
            if mode:
                updates["mode"] = mode
            if isinstance(files, list):
                updates["files"] = files
            if isinstance(file_metadata, list):
                updates["file_metadata"] = file_metadata
            update_generation(user_id, session_id, updates)

        # If request links a conversation, persist the linkage too.
        conversation_id = body.get("conversation_id")
        if conversation_id:
            try:
                db_update_conversation(str(user_id), str(conversation_id), {"session_id": session_id})
            except Exception:
                pass
            # Also store the conversation id on the session for reliable restore.
            try:
                update_generation(user_id, session_id, {"conversation_id": str(conversation_id)})
            except Exception:
                pass

        # Auto-title once if user hasn't set a real title yet.
        auto_title = None
        try:
            auto_title = await asyncio.get_event_loop().run_in_executor(
                None,
                _auto_title_lucidnotes_session_if_needed,
                user_id,
                session_id,
                content[:2500] if isinstance(content, str) else "",
                (files if isinstance(files, list) else None),
            )
        except Exception:
            auto_title = None
        # Reload to reflect any updates (title, etc.)
        try:
            updated_gen = get_generation_by_session_id(user_id, session_id) or {}
        except Exception:
            updated_gen = {}
        
        return JSONResponse({
            "session_id": session_id,
            "status": "saved",
            "title": (updated_gen.get("title") if updated_gen else None) or (auto_title if auto_title else None),
            "title_auto": bool((updated_gen.get("title_auto") if updated_gen else False) or bool(auto_title)),
        })
        
    except Exception as e:
        import traceback
        print(f"Error saving editor content: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


def _sanitize_pdf_filename(title: str, fallback: str = "LucidNotes") -> str:
    t = (title or "").strip()
    if not t:
        t = fallback
    # Keep it filesystem-friendly across OSes
    t = re.sub(r"[^\w\s.\-()]+", "", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        t = fallback
    # Avoid trailing dots/spaces (Windows)
    t = t.rstrip(" .")
    return (t[:120] or fallback).strip()


def _load_tutor_inline_css_for_pdf() -> str:
    """
    Reuse the main inline <style> block from tutor.html so the PDF matches the live editor preview.
    """
    try:
        tutor_path = Path(__file__).parent / "static" / "tutor.html"
        raw = tutor_path.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r"<style>([\s\S]*?)</style>", raw, flags=re.IGNORECASE)
        if not m:
            return ""
        return m.group(1)
    except Exception:
        return ""


def _load_styles_css_for_pdf() -> str:
    try:
        styles_path = Path(__file__).parent / "static" / "styles.css"
        return styles_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def _build_pdf_html(*, rendered_html: str, width_px: int, background: str) -> str:
    # The HTML comes from our own preview renderer; still treat it as untrusted and avoid injecting into attributes.
    safe_bg = (background or "").strip() or "#ffffff"
    try:
        # Basic guard: keep it a single token, prevent breaking out of CSS
        safe_bg = safe_bg.replace(";", "").replace("\n", " ").strip()[:64] or "#ffffff"
    except Exception:
        safe_bg = "#ffffff"

    # Pull the same CSS used by the live preview.
    styles_css = _load_styles_css_for_pdf()
    tutor_css = _load_tutor_inline_css_for_pdf()

    # Ensure we don't inherit layout rules (navbars, padding-top, overflow hidden, etc.)
    # but keep the editor/content styling intact.
    overrides = f"""
@page {{
  margin-top: 0.5in;
  margin-bottom: 0.5in;
  margin-left: 0;
  margin-right: 0;
  size: {max(1, width_px) / 96.0:.4f}in 11in;
}}
html, body {{
  margin: 0 !important;
  padding: 0 !important;
  background: {safe_bg} !important;
  overflow: visible !important;
  height: auto !important;
}}
body {{
  padding-top: 0 !important;
}}
.navbar, .sidebar, .sidebar-header, .sidebar-content, .sidebar-resize-handle {{
  display: none !important;
}}
.editor-wrapper {{
  display: block !important;
  height: auto !important;
}}
.editor-content-wrapper {{
  overflow: visible !important;
}}
.editor-content {{
  width: {width_px}px !important;
  max-width: {width_px}px !important;
  margin: 0 !important;
  padding: 0 20px 0 48px !important;
  background: {safe_bg} !important;
}}
"""

    # NOTE: We intentionally do NOT load marked/katex JS here. We print the already-rendered preview HTML.
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Lato:wght@300;400;700;900&display=swap" rel="stylesheet" />
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.10/dist/katex.min.css" />
  <style>
{styles_css}
  </style>
  <style>
{tutor_css}
  </style>
  <style>
{overrides}
  </style>
</head>
<body>
  <div class="editor-wrapper">
    <div class="editor-content-wrapper">
      <div class="editor-content" style="background:{safe_bg};">
        <div id="editor">{rendered_html}</div>
      </div>
    </div>
  </div>
</body>
</html>"""


@app.post("/api/editor/pdf")
async def export_editor_pdf(payload: PdfExportRequest, authorization: Optional[str] = Header(None)):
    """
    Generate a PDF that matches the live editor preview by printing the already-rendered preview HTML
    through Chromium's print-to-PDF pipeline (Playwright).
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")

    token = authorization.replace("Bearer ", "")
    user_payload = verify_token(token)
    if not user_payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user_id = user_payload["user_id"]

    session_id = (payload.session_id or "").strip()
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")

    gen = get_generation_by_session_id(user_id, session_id)
    if not gen:
        raise HTTPException(status_code=404, detail="Session not found")

    rendered_html = payload.rendered_html or ""
    if not rendered_html.strip():
        raise HTTPException(status_code=400, detail="rendered_html is required")

    width_px = int(payload.width_px or 0)
    if width_px <= 0:
        width_px = 820
    width_px = max(320, min(2200, width_px))

    bg = (payload.background or "").strip() or "#ffffff"

    title = (payload.title or "").strip() or (gen.get("title") or "LucidNotes")
    filename_base = _sanitize_pdf_filename(title, fallback="LucidNotes")
    filename = f"{filename_base}.pdf"

    html_doc = _build_pdf_html(rendered_html=rendered_html, width_px=width_px, background=bg)

    try:
        from playwright.async_api import async_playwright
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"PDF renderer unavailable (Playwright not installed): {e}",
        )

    # Render via Chromium print-to-PDF so the output matches browser preview.
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(args=["--no-sandbox"])
            context = await browser.new_context(
                viewport={"width": width_px, "height": 900},
                device_scale_factor=1,
            )
            page = await context.new_page()
            await page.set_content(html_doc, wait_until="networkidle")
            # Wait for fonts/images to settle (best-effort)
            try:
                await page.evaluate("document.fonts && document.fonts.ready")
            except Exception:
                pass
            try:
                await page.evaluate(
                    """async () => {
                      const imgs = Array.from(document.images || []);
                      await Promise.race([
                        Promise.all(imgs.map(img => img.complete ? Promise.resolve() : new Promise(res => {
                          img.addEventListener('load', res, { once: true });
                          img.addEventListener('error', res, { once: true });
                        }))),
                        new Promise(res => setTimeout(res, 2500))
                      ]);
                    }"""
                )
            except Exception:
                pass

            pdf_bytes = await page.pdf(
                print_background=True,
                prefer_css_page_size=True,
                margin={"top": "0in", "right": "0in", "bottom": "0in", "left": "0in"},
            )
            await context.close()
            await browser.close()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PDF generation failed: {str(e)}")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{html_lib.escape(filename, quote=True)}"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/editor/load/{session_id}")
async def load_editor_session(
    session_id: str,
    authorization: Optional[str] = Header(None)
):
    """Load editor session content."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        generation = get_generation_by_session_id(user_id, session_id)
        if not generation:
            raise HTTPException(status_code=404, detail="Session not found")
        
        content = generation.get("latex_content", "")

        # Canonicalize markdown on load so legacy sessions (saved before fixes) render correctly.
        # (Avoid touching LaTeX content that starts with "\" and is converted below.)
        try:
            if isinstance(content, str) and content.strip() and not content.lstrip().startswith("\\"):
                content = canonicalize_generated_markdown(content)
        except Exception:
            pass
        
        # If content is LaTeX, convert to HTML for editor
        if content and content.startswith("\\"):
            # Simple LaTeX to HTML conversion
            html_content = re.sub(r'\\section\{([^\}]+)\}', r'<h1>\1</h1>', content)
            html_content = re.sub(r'\\subsection\{([^\}]+)\}', r'<h2>\1</h2>', html_content)
            html_content = re.sub(r'\\textbf\{([^\}]+)\}', r'<strong>\1</strong>', html_content)
            html_content = re.sub(r'\\textit\{([^\}]+)\}', r'<em>\1</em>', html_content)
            html_content = re.sub(r'\\begin\{itemize\}.*?\\end\{itemize\}', '', html_content, flags=re.DOTALL)
            html_content = re.sub(r'\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*', '', html_content)
            html_content = re.sub(r'\{|\}', '', html_content)
            paragraphs = [p.strip() for p in html_content.split('\n\n') if p.strip()]
            content = '\n'.join([f'<p>{p}</p>' for p in paragraphs])
        
        return JSONResponse({
            "session_id": session_id,
            "content": content,
            "title": generation.get("title", "LucidNotes"),
            "mode": generation.get("mode"),
            "files": generation.get("files") or [],
            "file_metadata": generation.get("file_metadata") or [],
            "processed_files": generation.get("processed_files") or [],
            "conversation_id": generation.get("conversation_id"),
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error loading editor session: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.post("/api/editor/auto-title/{session_id}")
async def auto_title_editor_session(
    session_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Best-effort auto-title for a LucidNotes editor session.
    Intended for the frontend to call after generation when the SSE completion payload
    couldn't include the auto-title in time.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")

    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user_id = payload["user_id"]

    gen = get_generation_by_session_id(user_id, session_id)
    if not gen:
        raise HTTPException(status_code=404, detail="Session not found")

    # If title is already non-default, just return it.
    existing_title = gen.get("title") or ""
    if existing_title and not _is_default_lucidnotes_title(existing_title):
        return JSONResponse(
            {
                "session_id": session_id,
                "title": existing_title,
                "title_auto": bool(gen.get("title_auto")),
            }
        )

    body: Dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:
        body = {}

    seed = (body.get("seed") or "").strip()
    files = body.get("files")

    # Prefer explicit file list, then saved generation files/metadata.
    file_names: List[str] = []
    try:
        if isinstance(files, list):
            file_names = [str(x) for x in files if x]
        elif isinstance(gen.get("files"), list):
            file_names = [str(x) for x in (gen.get("files") or []) if x]
        else:
            meta = gen.get("file_metadata") or []
            if isinstance(meta, list):
                for m in meta:
                    name = (m or {}).get("filename") or (m or {}).get("file_name") or (m or {}).get("name")
                    if name:
                        file_names.append(str(name))
    except Exception:
        file_names = []

    md_for_title = seed or (gen.get("latex_content") or "")
    if not isinstance(md_for_title, str):
        md_for_title = ""

    # Trigger auto-title (may call OpenAI; run off-thread).
    auto_title = None
    try:
        auto_title = await asyncio.get_event_loop().run_in_executor(
            None,
            _auto_title_lucidnotes_session_if_needed,
            user_id,
            session_id,
            md_for_title[:3000],
            (file_names if file_names else None),
        )
    except Exception:
        auto_title = None

    # Reload to return the persisted title.
    try:
        gen2 = get_generation_by_session_id(user_id, session_id) or {}
    except Exception:
        gen2 = {}

    title = (gen2.get("title") if gen2 else None) or (auto_title if auto_title else None) or existing_title or "LucidNotes"
    return JSONResponse(
        {
            "session_id": session_id,
            "title": title,
            "title_auto": bool((gen2.get("title_auto") if gen2 else False) or bool(auto_title)),
        }
    )


@app.get("/api/editor/processing-status/{session_id}")
async def get_processing_status(
    session_id: str,
    authorization: Optional[str] = Header(None)
):
    """Get current processing status for a session. Optimized for frequent polling - returns immediately."""
    # Fast path: return immediately without blocking
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    # Run database query in executor to avoid blocking, but with timeout
    try:
        loop = asyncio.get_event_loop()
        generation = await asyncio.wait_for(
            loop.run_in_executor(None, get_generation_by_session_id, user_id, session_id),
            timeout=2.0  # 2 second max for DB query
        )
        
        if not generation:
            return JSONResponse({
                "status": None,
                "has_status": False
            })
        
        processing_status = generation.get("processing_status")
        return JSONResponse({
            "status": processing_status,
            "has_status": processing_status is not None
        })
        
    except asyncio.TimeoutError:
        # Database query took too long - return empty status rather than hanging
        return JSONResponse({
            "status": None,
            "has_status": False
        })
    except HTTPException:
        raise
    except Exception as e:
        # Any other error - return empty status rather than failing
        return JSONResponse({
            "status": None,
            "has_status": False
        })


@app.post("/api/editor/cancel/{session_id}")
async def cancel_editor_processing(
    session_id: str,
    authorization: Optional[str] = Header(None)
):
    """
    Cancel any active/background processing for a given editor session.
    
    This is best-effort:
    - Clears processing_status on the generation so the UI stops polling
    - Asks the BackgroundTaskQueue to cancel any running/pending tasks for this session
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        generation = get_generation_by_session_id(user_id, session_id)
        if not generation:
            raise HTTPException(status_code=404, detail="Session not found")
        
        # Clear processing status and mark as cancelled
        updates = {
            "processing_status": None,
            "cancelled": True,
            "cancelled_at": datetime.utcnow().isoformat()
        }
        update_generation(user_id, session_id, updates)
        
        # Best-effort cancel of background tasks for this session
        from lucidpie.background_tasks import get_task_queue
        task_queue = get_task_queue()
        cancelled_count = task_queue.cancel_tasks_for_session(user_id, session_id)
        
        return JSONResponse({
            "status": "cancelled",
            "cancelled_tasks": cancelled_count
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error cancelling processing for session {session_id}: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")

@app.get("/api/editor/sessions")
async def list_editor_sessions(
    authorization: Optional[str] = Header(None)
):
    """List all editor sessions for the current user."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        from lucidpie.database import get_user_generations
        generations = get_user_generations(user_id, limit=100, include_editor_sessions=True)
        
        # Filter to only editor sessions (those with session_id and latex_content)
        sessions = []
        for gen in generations:
            if gen.get("session_id") and gen.get("latex_content"):
                sessions.append({
                    "session_id": gen.get("session_id"),
                    "title": gen.get("title", "Untitled"),
                    "created_at": gen.get("created_at"),
                    "updated_at": gen.get("updated_at", gen.get("created_at")),
                    "file_count": gen.get("file_count", 0),
                    "preview": (gen.get("latex_content", "")[:200] + "...") if len(gen.get("latex_content", "")) > 200 else gen.get("latex_content", "")
                })
        
        # Sort by updated_at (most recent first)
        sessions.sort(key=lambda x: x.get("updated_at", ""), reverse=True)
        
        return JSONResponse({"sessions": sessions})
        
    except Exception as e:
        import traceback
        print(f"Error listing sessions: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.delete("/api/editor/sessions/{session_id}")
async def delete_editor_session(
    session_id: str,
    authorization: Optional[str] = Header(None)
):
    """Delete an editor session."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        from lucidpie.database import load_generations, save_generations, _generations_lock
        
        with _generations_lock:
            generations = load_generations()
            
            if user_id not in generations:
                raise HTTPException(status_code=404, detail="Session not found")
            
            # Find and remove the session
            user_generations = generations[user_id]
            original_count = len(user_generations)
            user_generations = [g for g in user_generations if g.get("session_id") != session_id]
            
            if len(user_generations) == original_count:
                raise HTTPException(status_code=404, detail="Session not found")
            
            generations[user_id] = user_generations
            save_generations(generations)
        
        return JSONResponse({"status": "deleted", "session_id": session_id})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error deleting session: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.patch("/api/editor/sessions/{session_id}/rename")
async def rename_editor_session(
    session_id: str,
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Rename an editor session."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        body = await request.json()
        new_title = body.get("title", "").strip()
        
        if not new_title:
            raise HTTPException(status_code=400, detail="Title is required")
        
        update_generation(user_id, session_id, {"title": new_title})
        
        return JSONResponse({"status": "renamed", "session_id": session_id, "title": new_title})
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error renaming session: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@app.post("/api/review/enhance-flashcards")
async def enhance_flashcards(
    flashcards: str = Form(...),
    authorization: Optional[str] = Header(None)
):
    """Enhance student-created flashcards with AI."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    try:
        import json
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        student_flashcards = json.loads(flashcards)
        
        # Generate enhanced version
        enhanced = []
        feedback_items = []
        
        for card in student_flashcards:
            prompt = f"""Enhance this flashcard to make it more educational and effective:

Question: {card.get('question', '')}
Answer: {card.get('answer', '')}

Provide an improved version that:
1. Is clearer and more precise
2. Tests deeper understanding
3. Is more educational
4. Maintains the original intent

Output format (JSON):
{{
  "question": "Enhanced question",
  "answer": "Enhanced answer",
  "improvements": ["Improvement 1", "Improvement 2"]
}}

Return ONLY valid JSON, no other text."""
            
            response = processor.client.chat.completions.create(
                model=processor.model,
                messages=[
                    {"role": "system", "content": "You are an expert educator improving student-created flashcards."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            
            enhanced_card = json.loads(response_text)
            enhanced.append(enhanced_card)
            if enhanced_card.get("improvements"):
                feedback_items.extend(enhanced_card["improvements"])
        
        return JSONResponse({
            "enhanced": enhanced,
            "feedback": "Key improvements: " + "; ".join(feedback_items[:5])
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error enhancing flashcards: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error enhancing flashcards: {str(e)}")


@app.post("/api/review/enhance-questions")
async def enhance_questions(
    questions: str = Form(...),
    authorization: Optional[str] = Header(None)
):
    """Enhance student-created questions with AI."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    try:
        import json
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        student_questions = json.loads(questions)
        
        enhanced = []
        for q in student_questions:
            prompt = f"""Enhance this question to make it more educational:

Question: {q.get('question', '')}
Answer: {q.get('answer', '')}

Provide an improved version.

Output format (JSON):
{{
  "question": "Enhanced question",
  "answer": "Enhanced answer",
  "improvements": ["Improvement 1"]
}}

Return ONLY valid JSON, no other text."""
            
            response = processor.client.chat.completions.create(
                model=processor.model,
                messages=[
                    {"role": "system", "content": "You are an expert educator improving student-created questions."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=500,
                temperature=0.7
            )
            
            response_text = response.choices[0].message.content.strip()
            if response_text.startswith("```json"):
                response_text = response_text[7:]
            if response_text.startswith("```"):
                response_text = response_text[3:]
            if response_text.endswith("```"):
                response_text = response_text[:-3]
            
            enhanced_q = json.loads(response_text)
            enhanced.append(enhanced_q)
        
        return JSONResponse({
            "enhanced": enhanced,
            "feedback": "Questions enhanced with improved clarity and educational value."
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error enhancing questions: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error enhancing questions: {str(e)}")


@app.post("/api/review/enhance-summary")
async def enhance_summary(
    summary: str = Form(...),
    authorization: Optional[str] = Header(None)
):
    """Enhance student-created summary with AI."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        prompt = f"""Enhance this student summary to make it more comprehensive and educational:

Student Summary:
{summary}

Provide:
1. An enhanced version
2. Feedback on what was improved

Output format (JSON):
{{
  "enhanced": "Enhanced summary text",
  "feedback": "Feedback on improvements made"
}}

Return ONLY valid JSON, no other text."""
        
        response = processor.client.chat.completions.create(
            model=processor.model,
            messages=[
                {"role": "system", "content": "You are an expert educator improving student summaries."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=2000,
            temperature=0.7
        )
        
        response_text = response.choices[0].message.content.strip()
        if response_text.startswith("```json"):
            response_text = response_text[7:]
        if response_text.startswith("```"):
            response_text = response_text[3:]
        if response_text.endswith("```"):
            response_text = response_text[:-3]
        
        result = json.loads(response_text)
        return JSONResponse(result)
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error enhancing summary: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error enhancing summary: {str(e)}")


@app.get("/api/review/export-quizlet")
async def export_quizlet(
    session_id: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None)
):
    """Export questions to Quizlet CSV format."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        # Generate CSV content (placeholder - would need actual questions from session)
        csv_content = "Term,Definition\n"
        csv_content += "Sample Term,Sample Definition\n"
        
        return Response(
            content=csv_content,
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=quizlet_export.csv"}
        )
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error exporting to Quizlet: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error exporting: {str(e)}")


@app.get("/api/review/export-pdf")
async def export_pdf(
    session_id: Optional[str] = Query(None),
    include_answers: bool = Query(False),
    authorization: Optional[str] = Header(None)
):
    """Export questions to PDF format."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    try:
        # Generate PDF (using reportlab if available, otherwise return text)
        try:
            from reportlab.lib.pagesizes import letter
            from reportlab.pdfgen import canvas
            from reportlab.lib.units import inch
            import io
            
            buffer = io.BytesIO()
            p = canvas.Canvas(buffer, pagesize=letter)
            width, height = letter
            
            p.setFont("Helvetica-Bold", 16)
            p.drawString(100, height - 100, "Practice Questions")
            
            p.setFont("Helvetica", 12)
            y = height - 150
            
            # Add questions (placeholder - would need actual questions)
            p.drawString(100, y, "Question 1: Sample question?")
            y -= 30
            if include_answers:
                p.drawString(100, y, "Answer: Sample answer")
                y -= 30
            
            p.showPage()
            p.save()
            
            buffer.seek(0)
            return Response(
                content=buffer.read(),
                media_type="application/pdf",
                headers={"Content-Disposition": f"attachment; filename=questions.pdf"}
            )
        except ImportError:
            # Fallback to text if reportlab not available
            text_content = "Practice Questions\n\n"
            text_content += "Question 1: Sample question?\n"
            if include_answers:
                text_content += "Answer: Sample answer\n"
            
            return Response(
                content=text_content,
                media_type="text/plain",
                headers={"Content-Disposition": f"attachment; filename=questions.txt"}
            )
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error exporting to PDF: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error exporting: {str(e)}")


@app.post("/api/draft/generate")
async def generate_draft(
    paper_type: str = Form(...),
    topic: str = Form(...),
    prompt: str = Form(...),
    length: str = Form(...),
    academic_level: str = Form(...),
    additional_context: Optional[str] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Generate a first draft of an academic document."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    email = payload["email"]
    
    # Get user from database
    user = find_user_by_email(email)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    db_user_id = user["user_id"]
    
    # Check and use credit
    if not _spend_credits(db_user_id, "classic"):
        raise HTTPException(
            status_code=402,
            detail="You're out of credits for this week. See Plans to get more."
        )
    
    try:
        # Use OpenAI processor to generate draft
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
        
        # Generate the academic draft
        draft_content = processor.generate_academic_draft(
            paper_type=paper_type,
            topic=topic,
            prompt=prompt,
            length=length,
            academic_level=academic_level,
            additional_context=additional_context
        )
        
        # Generate draft ID
        draft_id = str(uuid.uuid4())
        
        # Store draft content (LaTeX) in a file for download
        draft_file = OUTPUT_DIR / f"draft_{draft_id}.tex"
        draft_file.parent.mkdir(parents=True, exist_ok=True)
        with open(draft_file, 'w', encoding='utf-8') as f:
            f.write(draft_content)
        
        # Extract text from LaTeX for display
        text_content = draft_content
        # Remove document structure
        text_content = re.sub(r'\\documentclass.*?\\begin\{document\}', '', text_content, flags=re.DOTALL)
        text_content = re.sub(r'\\end\{document\}.*', '', text_content, flags=re.DOTALL)
        # Remove LaTeX commands but keep content
        text_content = re.sub(r'\\[a-zA-Z]+\{([^}]*)\}', r'\1', text_content)
        text_content = re.sub(r'\\[a-zA-Z]+', '', text_content)
        text_content = re.sub(r'\{|\}', '', text_content)
        text_content = re.sub(r'\\\\', '\n', text_content)
        # Clean up extra whitespace
        text_content = re.sub(r'\n{3,}', '\n\n', text_content)
        text_content = text_content.strip()
        
        return JSONResponse({
            "draft_id": draft_id,
            "content": text_content,  # Plain text for display
            "latex_content": draft_content,  # LaTeX for download
            "paper_type": paper_type,
            "topic": topic
        })
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error generating draft: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error generating draft: {str(e)}")


@app.get("/api/draft/download/{draft_id}")
async def download_draft(
    draft_id: str,
    format: str = Query("pdf", regex="^(docx|pdf|txt|latex|tex)$"),
    authorization: Optional[str] = Header(None)
):
    """Download a generated draft in specified format."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        # Read draft LaTeX content from file
        draft_file = OUTPUT_DIR / f"draft_{draft_id}.tex"
        if not draft_file.exists():
            raise HTTPException(status_code=404, detail="Draft not found")
        
        with open(draft_file, 'r', encoding='utf-8') as f:
            latex_content = f.read()
        
        # Extract title from LaTeX document
        title_match = re.search(r'\\title\{([^}]+)\}', latex_content)
        title = title_match.group(1) if title_match else f"Draft_{draft_id[:8]}"
        title_safe = re.sub(r'[^\w\s-]', '', title).strip().replace(' ', '_')
        
        if format == "txt":
            # Extract text content from LaTeX for plain text
            import re
            text_content = latex_content
            # Remove document structure
            text_content = re.sub(r'\\documentclass.*?\\begin\{document\}', '', text_content, flags=re.DOTALL)
            text_content = re.sub(r'\\end\{document\}.*', '', text_content, flags=re.DOTALL)
            # Remove LaTeX commands but keep content
            text_content = re.sub(r'\\[a-zA-Z]+\{([^}]*)\}', r'\1', text_content)
            text_content = re.sub(r'\\[a-zA-Z]+', '', text_content)
            text_content = re.sub(r'\{|\}', '', text_content)
            text_content = re.sub(r'\\\\', '\n', text_content)
            
            return Response(
                content=text_content,
                media_type="text/plain",
                headers={"Content-Disposition": f'attachment; filename="{title_safe}.txt"'}
            )
        
        elif format == "latex" or format == "tex":
            # Return LaTeX file directly
            return Response(
                content=latex_content,
                media_type="application/x-latex",
                headers={"Content-Disposition": f'attachment; filename="{title_safe}.tex"'}
            )
        
        elif format == "docx":
            try:
                from docx import Document
                from docx.shared import Pt
                import re
                
                doc = Document()
                
                # Parse LaTeX and convert to DOCX
                # Extract content between \begin{document} and \end{document}
                doc_match = re.search(r'\\begin\{document\}(.*?)\\end\{document\}', latex_content, re.DOTALL)
                if doc_match:
                    content = doc_match.group(1)
                    
                    # Extract title
                    title_match = re.search(r'\\title\{([^}]+)\}', latex_content)
                    if title_match:
                        doc.add_heading(title_match.group(1), 0)
                    
                    # Process sections and content
                    lines = content.split('\n')
                    current_para = []
                    
                    for line in lines:
                        line = line.strip()
                        if not line or line.startswith('%'):
                            continue
                        
                        # Check for section
                        section_match = re.match(r'\\section\{([^}]+)\}', line)
                        if section_match:
                            if current_para:
                                doc.add_paragraph(' '.join(current_para))
                                current_para = []
                            doc.add_heading(section_match.group(1), level=1)
                            continue
                        
                        # Check for subsection
                        subsection_match = re.match(r'\\subsection\{([^}]+)\}', line)
                        if subsection_match:
                            if current_para:
                                doc.add_paragraph(' '.join(current_para))
                                current_para = []
                            doc.add_heading(subsection_match.group(1), level=2)
                            continue
                        
                        # Remove LaTeX commands and add text
                        clean_line = re.sub(r'\\[a-zA-Z]+\{([^}]*)\}', r'\1', line)
                        clean_line = re.sub(r'\\[a-zA-Z]+', '', clean_line)
                        clean_line = re.sub(r'\{|\}', '', clean_line)
                        clean_line = re.sub(r'\\\\', '\n', clean_line)
                        
                        if clean_line.strip():
                            current_para.append(clean_line.strip())
                    
                    if current_para:
                        doc.add_paragraph(' '.join(current_para))
                
                # Save to temp file
                docx_file = OUTPUT_DIR / f"draft_{draft_id}.docx"
                doc.save(docx_file)
                
                return FileResponse(
                    docx_file,
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    filename=f"{title_safe}.docx"
                )
            except ImportError:
                raise HTTPException(status_code=500, detail="DOCX generation requires python-docx library")
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Error generating DOCX: {str(e)}")
        
        elif format == "pdf":
            # Compile LaTeX to PDF
            try:
                tex_file = draft_file
                pdf_file = await compile_latex_to_pdf(tex_file)
                if pdf_file and pdf_file.exists():
                    return FileResponse(
                        pdf_file,
                        media_type="application/pdf",
                        filename=f"{title_safe}.pdf"
                    )
                else:
                    raise HTTPException(
                        status_code=500,
                        detail="PDF compilation failed. LaTeX distribution (pdflatex) may not be installed or there was a compilation error. Please try downloading the LaTeX (.tex) file instead and compile it locally."
                    )
            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(
                    status_code=500,
                    detail=f"Error compiling PDF: {str(e)}"
                )
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error downloading draft: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error downloading draft: {str(e)}")


@app.get("/api/review/coins")
async def get_user_coins_endpoint(
    authorization: Optional[str] = Header(None)
):
    """Get user's current coin balance."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        from lucidpie.database import get_user_coins
        coins = get_user_coins(user_id)
        return JSONResponse({"coins": coins})
    except Exception as e:
        import traceback
        print(f"Error getting user coins: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting user coins: {str(e)}")


@app.get("/api/review/shop")
async def get_shop_items_endpoint(
    authorization: Optional[str] = Header(None)
):
    """Get available shop items."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        from lucidpie.database import get_shop_items, get_unlocked_items
        shop_items = get_shop_items()
        unlocked = get_unlocked_items(user_id)
        
        # Mark which items are unlocked
        for item in shop_items:
            item["unlocked"] = item["id"] in unlocked
        
        return JSONResponse({"items": shop_items})
    except Exception as e:
        import traceback
        print(f"Error getting shop items: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting shop items: {str(e)}")


@app.post("/api/review/purchase")
async def purchase_item_endpoint(
    item_id: str = Form(...),
    authorization: Optional[str] = Header(None)
):
    """Purchase an item from the shop."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        from lucidpie.database import purchase_item, get_user_coins
        success = purchase_item(user_id, item_id)
        
        if not success:
            raise HTTPException(status_code=400, detail="Purchase failed. Item may already be unlocked or insufficient coins.")
        
        new_balance = get_user_coins(user_id)
        return JSONResponse({
            "success": True,
            "coins": new_balance,
            "message": "Item purchased successfully!"
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"Error purchasing item: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error purchasing item: {str(e)}")


@app.get("/api/review/unlocked")
async def get_unlocked_items_endpoint(
    authorization: Optional[str] = Header(None)
):
    """Get list of unlocked items for the user."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        from lucidpie.database import get_unlocked_items
        unlocked = get_unlocked_items(user_id)
        return JSONResponse({"unlocked_items": unlocked})
    except Exception as e:
        import traceback
        print(f"Error getting unlocked items: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting unlocked items: {str(e)}")


@app.post("/api/review/award-coins")
async def award_coins_endpoint(
    activity_type: str = Form(...),
    performance: Optional[float] = Form(None),
    authorization: Optional[str] = Header(None)
):
    """Award coins to user for completing an activity."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    try:
        from lucidpie.database import award_coins_for_activity, get_user_coins
        coins_awarded = award_coins_for_activity(user_id, activity_type, performance)
        new_balance = get_user_coins(user_id)
        
        return JSONResponse({
            "coins_awarded": coins_awarded,
            "coins": new_balance,
            "message": f"Earned {coins_awarded} coins!"
        })
    except Exception as e:
        import traceback
        print(f"Error awarding coins: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error awarding coins: {str(e)}")


@app.get("/api/books/search")
async def search_books(
    q: str,
    subject: Optional[str] = None,
    authorization: Optional[str] = Header(None)
):
    """
    Search for academic books and textbooks.
    Requires Pro or Unlimited subscription.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    # Check if user has access to academic resources (legal OER sources)
    if not has_feature_access(user_id, "academic_resources_access"):
        raise HTTPException(
            status_code=403,
            detail="Academic resources access requires Pro or Unlimited plan. Upgrade to access legal textbooks and academic publications from Internet Archive, Google Books, and OpenStax."
        )
    
    # Check if AcademicResourcesService is available
    if AcademicResourcesService is None:
        raise HTTPException(
            status_code=503,
            detail="Academic resources service is currently unavailable. Please try again later."
        )
    
    # Search all sources
    service = AcademicResourcesService()
    results = service.get_best_matches(q, subject=subject, max_results=20)
    
    return JSONResponse({
        "books": results,
        "count": len(results)
    })


# ============================================================================
# Admin Endpoints - Data Export and Analytics
# ============================================================================

@app.get("/api/admin/export/generations")
async def export_generations(
    format: str = Query("json", regex="^(json|csv)$"),
    anonymize: bool = Query(True),
    authorization: Optional[str] = Header(None)
):
    """
    Export all generation data for analytics/sales.
    Requires admin authentication.
    
    Args:
        format: Export format (json or csv)
        anonymize: Whether to anonymize user data (default: True)
        authorization: Bearer token for admin authentication
    """
    try:
        # Verify admin access
        await verify_admin(authorization)
        
        # Load generations
        from lucidpie.database import load_generations
        generations = load_generations()
        
        print(f"[Admin Export] Loaded {len(generations)} user entries")
        
        # Ensure generations is a dict
        if not isinstance(generations, dict):
            print(f"[Admin Export] Warning: generations is not a dict, type: {type(generations)}")
            generations = {}
        
        # Anonymize if requested
        if anonymize:
            print(f"[Admin Export] Anonymizing data...")
            generations = anonymize_generations(generations)
            print(f"[Admin Export] Anonymized to {len(generations)} user entries")
        
        # Export based on format
        if format == "csv":
            # Create temporary CSV file
            import tempfile
            temp_file = tempfile.NamedTemporaryFile(mode='w', delete=False, suffix='.csv', encoding='utf-8')
            temp_path = Path(temp_file.name)
            temp_file.close()
            
            try:
                print(f"[Admin Export] Exporting to CSV: {temp_path}")
                export_to_csv(generations, temp_path)
                return FileResponse(
                    str(temp_path),
                    media_type="text/csv",
                    filename=f"{'anonymized_' if anonymize else ''}generations_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
                )
            except Exception as e:
                import traceback
                print(f"[Admin Export] CSV export error: {str(e)}")
                print(traceback.format_exc())
                if temp_path.exists():
                    temp_path.unlink()
                raise HTTPException(status_code=500, detail=f"Error exporting CSV: {str(e)}")
        else:
            # JSON format
            total_generations = sum(len(gens) if isinstance(gens, list) else 0 for gens in generations.values())
            print(f"[Admin Export] Returning JSON: {len(generations)} users, {total_generations} generations")
            return JSONResponse({
                "data": generations,
                "anonymized": anonymize,
                "total_users": len(generations),
                "total_generations": total_generations,
                "exported_at": datetime.utcnow().isoformat()
            })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin Export] Unexpected error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error exporting generations: {str(e)}")


@app.get("/api/admin/analytics/upload-stats")
async def get_upload_statistics_endpoint(
    anonymize: bool = Query(True),
    authorization: Optional[str] = Header(None)
):
    """
    Get aggregated statistics about uploads.
    Requires admin authentication.
    
    Returns anonymized statistics suitable for market research.
    """
    try:
        # Verify admin access
        await verify_admin(authorization)
        
        # Load generations
        from lucidpie.database import load_generations
        generations = load_generations()
        
        print(f"[Admin Stats] Loaded {len(generations)} user entries")
        
        # Ensure generations is a dict
        if not isinstance(generations, dict):
            print(f"[Admin Stats] Warning: generations is not a dict, type: {type(generations)}")
            generations = {}
        
        # Anonymize if requested
        if anonymize:
            print(f"[Admin Stats] Anonymizing data...")
            generations = anonymize_generations(generations)
        
        # Get statistics
        print(f"[Admin Stats] Calculating statistics...")
        stats = get_upload_statistics(generations, anonymize=anonymize)
        
        return JSONResponse({
            "statistics": stats,
            "anonymized": anonymize,
            "generated_at": datetime.utcnow().isoformat()
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin Stats] Unexpected error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting statistics: {str(e)}")


@app.get("/api/admin/export/all")
async def export_all_data_endpoint(
    anonymize: bool = Query(True),
    formats: str = Query("json,csv", description="Comma-separated list: json,csv"),
    authorization: Optional[str] = Header(None)
):
    """
    Export all data in multiple formats (JSON, CSV, statistics).
    Requires admin authentication.
    
    Returns a zip file containing all exports.
    """
    try:
        # Verify admin access
        await verify_admin(authorization)
        
        # Parse formats
        format_list = [f.strip() for f in formats.split(",") if f.strip() in ["json", "csv"]]
        if not format_list:
            format_list = ["json"]
        
        print(f"[Admin Export All] Formats: {format_list}, Anonymize: {anonymize}")
        
        # Create export directory
        export_dir = DB_DIR / "exports"
        export_dir.mkdir(exist_ok=True)
        print(f"[Admin Export All] Export directory: {export_dir}")
        
        # Export all data
        output_files = export_all_data(
            output_dir=export_dir,
            anonymize=anonymize,
            formats=format_list
        )
        
        print(f"[Admin Export All] Created {len(output_files)} files")
        
        # Create zip file
        import tempfile
        
        zip_file = tempfile.NamedTemporaryFile(mode='wb', delete=False, suffix='.zip')
        zip_path = Path(zip_file.name)
        zip_file.close()
        
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for format_type, file_path in output_files.items():
                if file_path.exists():
                    zipf.write(file_path, file_path.name)
                    # Clean up individual files after adding to zip
                    file_path.unlink()
        
        print(f"[Admin Export All] Created ZIP: {zip_path}")
        return FileResponse(
            str(zip_path),
            media_type="application/zip",
            filename=f"{'anonymized_' if anonymize else ''}data_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.zip"
        )
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin Export All] Error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error exporting data: {str(e)}")


@app.get("/api/admin/analytics/file-types")
async def get_file_type_analytics(
    authorization: Optional[str] = Header(None)
):
    """
    Get detailed analytics about file types uploaded.
    Requires admin authentication.
    """
    try:
        # Verify admin access
        await verify_admin(authorization)
        
        # Load generations
        from lucidpie.database import load_generations
        generations = load_generations()
        
        print(f"[Admin File Types] Loaded {len(generations)} user entries")
        
        # Ensure generations is a dict
        if not isinstance(generations, dict):
            print(f"[Admin File Types] Warning: generations is not a dict, type: {type(generations)}")
            generations = {}
        
        # Aggregate file type data
        file_type_stats = defaultdict(lambda: {
            "count": 0,
            "total_size": 0,
            "average_size": 0,
            "min_size": float('inf'),
            "max_size": 0
        })
        
        for user_id, user_generations in generations.items():
            if not isinstance(user_generations, list):
                print(f"[Admin File Types] Warning: user_generations for {user_id} is not a list")
                continue
                
            for gen in user_generations:
                if not isinstance(gen, dict):
                    continue
                    
                if gen.get("file_metadata"):
                    for file_meta in gen["file_metadata"]:
                        if not isinstance(file_meta, dict):
                            continue
                            
                        file_type = file_meta.get("file_type", "").lower()
                        file_size = file_meta.get("file_size", 0)
                        
                        if file_type:
                            stats = file_type_stats[file_type]
                            stats["count"] += 1
                            stats["total_size"] += file_size
                            stats["min_size"] = min(stats["min_size"], file_size)
                            stats["max_size"] = max(stats["max_size"], file_size)
        
        # Calculate averages
        for file_type, stats in file_type_stats.items():
            if stats["count"] > 0:
                stats["average_size"] = stats["total_size"] / stats["count"]
            if stats["min_size"] == float('inf'):
                stats["min_size"] = 0
        
        print(f"[Admin File Types] Found {len(file_type_stats)} file types")
        return JSONResponse({
            "file_types": dict(file_type_stats),
            "generated_at": datetime.utcnow().isoformat()
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin File Types] Error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error getting file type analytics: {str(e)}")


@app.post("/api/admin/send-inactive-reminders")
async def send_inactive_user_reminders(
    days_threshold: int = Query(30, description="Number of days of inactivity"),
    authorization: Optional[str] = Header(None)
):
    """
    Send reminder emails to inactive users.
    Requires admin authentication.
    """
    # Verify admin access
    await verify_admin(authorization)
    
    try:
        from lucidpie.auth import get_inactive_users
        from lucidpie.email_service import send_inactive_user_reminder_email
        
        inactive_users = get_inactive_users(days_threshold)
        
        results = {
            "total_inactive": len(inactive_users),
            "emails_sent": 0,
            "emails_failed": 0,
            "details": []
        }
        
        for user_info in inactive_users:
            try:
                success = send_inactive_user_reminder_email(
                    user_info["email"],
                    user_info["name"],
                    user_info["days_inactive"]
                )
                if success:
                    results["emails_sent"] += 1
                    results["details"].append({
                        "email": user_info["email"],
                        "status": "sent",
                        "days_inactive": user_info["days_inactive"]
                    })
                else:
                    results["emails_failed"] += 1
                    results["details"].append({
                        "email": user_info["email"],
                        "status": "failed",
                        "days_inactive": user_info["days_inactive"]
                    })
            except Exception as e:
                results["emails_failed"] += 1
                results["details"].append({
                    "email": user_info["email"],
                    "status": "error",
                    "error": str(e),
                    "days_inactive": user_info["days_inactive"]
                })
        
        return JSONResponse({
            "message": f"Processed {len(inactive_users)} inactive users",
            "results": results
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin Inactive] Error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error sending inactive reminders: {str(e)}")


@app.post("/api/admin/cleanup-all-users")
async def cleanup_all_users(
    authorization: Optional[str] = Header(None)
):
    """
    Delete all users except bentilintelligentsystems@gmail.com (admin only).
    This is a destructive operation - use with caution!
    """
    # Verify admin access
    await verify_admin(authorization)
    
    try:
        from lucidpie.auth import load_users, save_users, load_credits, save_credits
        
        users = load_users()
        credits = load_credits()
        
        deleted_users = []
        deleted_user_ids = []
        kept_users = []
        
        for email, user in list(users.items()):
            # Keep bentilintelligentsystems@gmail.com
            if email.lower() == "bentilintelligentsystems@gmail.com":
                kept_users.append(email)
                continue
            
            # Delete all other users
            user_id = user.get("user_id")
            deleted_users.append(email)
            if user_id:
                deleted_user_ids.append(user_id)
            
            # Remove from users
            del users[email]
            
            # Remove credits if exists
            if user_id and user_id in credits:
                del credits[user_id]
        
        # Save changes
        if deleted_users:
            save_users(users)
            save_credits(credits)
            print(f"[Admin] Cleaned up {len(deleted_users)} users. Kept: {kept_users}")
        
        return JSONResponse({
            "message": f"Cleaned up {len(deleted_users)} users. Kept: {kept_users}",
            "deleted_users": deleted_users,
            "deleted_count": len(deleted_users),
            "kept_users": kept_users
        })
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        print(f"[Admin Cleanup All] Error: {str(e)}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Error cleaning up users: {str(e)}")


@app.get("/api/admin/test-emails")
async def test_all_emails(
    test_email: str = Query(..., description="Email address to send test emails to"),
    authorization: Optional[str] = Header(None)
):
    """
    Test endpoint to send all email types for testing.
    Requires admin authentication.
    """
    # Verify admin access
    await verify_admin(authorization)
    
    from lucidpie.email_service import (
        send_password_reset_email,
        send_welcome_email,
        send_email_verification_email,
        send_cheatsheet_complete_email,
        send_credit_low_warning_email,
        send_password_changed_email,
        send_upgrade_confirmation_email,
        send_subscription_cancelled_email,
        send_inactive_user_reminder_email
    )
    import secrets
    
    results = {}
    
    # Test 1: Welcome Email
    try:
        result = send_welcome_email(test_email, "Test User")
        results["welcome_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["welcome_email"] = f"Error: {str(e)}"
    
    # Test 2: Password Reset Email
    try:
        test_token = secrets.token_urlsafe(32)
        result = send_password_reset_email(test_email, test_token)
        results["password_reset_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["password_reset_email"] = f"Error: {str(e)}"
    
    # Test 3: Email Verification Email
    try:
        test_token = secrets.token_urlsafe(32)
        result = send_email_verification_email(test_email, "Test User", test_token)
        results["email_verification_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["email_verification_email"] = f"Error: {str(e)}"
    
    # Test 4: Cheatsheet Complete Email
    try:
        test_session_id = str(uuid.uuid4())
        result = send_cheatsheet_complete_email(test_email, "Test User", "Test Cheatsheet", test_session_id, 5)
        results["cheatsheet_complete_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["cheatsheet_complete_email"] = f"Error: {str(e)}"
    
    # Test 5: Credit Low Warning Email
    try:
        result = send_credit_low_warning_email(test_email, "Test User", 2)
        results["credit_low_warning_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["credit_low_warning_email"] = f"Error: {str(e)}"
    
    # Test 6: Password Changed Email
    try:
        result = send_password_changed_email(test_email, "Test User")
        results["password_changed_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["password_changed_email"] = f"Error: {str(e)}"
    
    # Test 7: Upgrade Confirmation Email
    try:
        result = send_upgrade_confirmation_email(test_email, "Test User", "Pro Plan", 19.99, 20, "TEST_ORDER_123")
        results["upgrade_confirmation_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["upgrade_confirmation_email"] = f"Error: {str(e)}"
    
    # Test 8: Subscription Cancelled Email
    try:
        from datetime import datetime, timedelta
        access_until = (datetime.utcnow() + timedelta(days=30)).isoformat()
        result = send_subscription_cancelled_email(test_email, "Test User", "Pro Plan", access_until)
        results["subscription_cancelled_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["subscription_cancelled_email"] = f"Error: {str(e)}"
    
    # Test 9: Inactive User Reminder Email
    try:
        result = send_inactive_user_reminder_email(test_email, "Test User", 35)
        results["inactive_user_reminder_email"] = "Sent" if result else "Failed"
    except Exception as e:
        results["inactive_user_reminder_email"] = f"Error: {str(e)}"
    
    return JSONResponse({
        "message": f"Test emails sent to {test_email}",
        "results": results,
        "note": "Check your email inbox (and spam folder) to verify all emails were received."
    })


@app.get("/api/books/find-relevant")
async def find_relevant_books(
    topic: str,
    course_code: Optional[str] = None,
    authorization: Optional[str] = Header(None)
):
    """
    Find relevant textbooks for a topic/course.
    Requires Pro or Unlimited subscription.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    # Check if user has access to academic resources (legal OER sources)
    if not has_feature_access(user_id, "academic_resources_access"):
        raise HTTPException(
            status_code=403,
            detail="Academic resources access requires Pro or Unlimited plan. Upgrade to access legal textbooks and academic publications from Internet Archive, Google Books, and OpenStax."
        )
    
    # Check if AcademicResourcesService is available
    if AcademicResourcesService is None:
        raise HTTPException(
            status_code=503,
            detail="Academic resources service is currently unavailable. Please try again later."
        )
    
    # Find relevant books
    service = AcademicResourcesService()
    results = service.find_relevant_books(topic, course_code)
    
    return JSONResponse({
        "books": results,
        "count": len(results)
    })


@app.post("/api/payment/create-order")
async def create_payment_order(
    request: Request,
    plan_id: str = Form(...),
    authorization: Optional[str] = Header(None)
):
    """Create a PayPal order for a pricing plan."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    # Build return URLs
    base_url = str(request.base_url).rstrip('/')
    # PayPal will automatically append 'token' parameter to return_url
    return_url = f"{base_url}/payment/success"
    cancel_url = f"{base_url}/pricing?cancelled=true"
    
    # New plans (Plus / Pro by month or year) and extra-question packs
    if plan_id in lp_plans.PURCHASES:
        from lucidpie.payments import create_plan_order

        order = create_plan_order(plan_id, user_id, return_url, cancel_url)
        if not order:
            raise HTTPException(status_code=502, detail="PayPal is not responding right now. Please try again.")
        return JSONResponse({"order_id": order["order_id"], "approval_url": order["approval_url"]})

    # Create PayPal order (old credit packs)
    order = create_paypal_order(plan_id, user_id, return_url, cancel_url)
    
    if not order:
        raise HTTPException(status_code=500, detail="Failed to create PayPal order")
    
    return JSONResponse({
        "order_id": order["order_id"],
        "approval_url": order["approval_url"]
    })


@app.post("/api/payment/capture")
async def capture_payment(
    order_id: str = Form(...),
    authorization: Optional[str] = Header(None)
):
    """Capture a PayPal order after user approval."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    
    user_id = payload["user_id"]
    
    # Get order details to find plan_id
    from lucidpie.payments import capture_paypal_order, PAYPAL_ORDERS_URL, get_paypal_access_token
    import httpx
    
    from lucidpie.payments import apply_plan_order, get_paypal_order, parse_plan_reference

    capture_result = capture_paypal_order(order_id)
    if not capture_result:
        # Already captured (page refreshed, or captured on a previous try): read the order instead.
        fetched = get_paypal_order(order_id)
        if fetched and parse_plan_reference(fetched) and fetched.get("status") == "COMPLETED":
            capture_result = fetched
    if capture_result and parse_plan_reference(capture_result):
        out = apply_plan_order(user_id, order_id, capture_result)
        if not out.get("ok"):
            raise HTTPException(status_code=400, detail=out.get("message") or "Failed to apply payment")
        return JSONResponse(dict(out, success=True, order_id=order_id))
    if not capture_result:
        raise HTTPException(status_code=400, detail="Failed to capture order")
    
    # Extract plan_id from reference_id
    purchase_units = capture_result.get("purchase_units", [])
    if not purchase_units:
        raise HTTPException(status_code=400, detail="Invalid order")
    
    reference_id = purchase_units[0].get("reference_id", "")
    # reference_id format: "plan_{plan_id}_{user_id}"
    if not reference_id.startswith("plan_"):
        raise HTTPException(status_code=400, detail="Invalid order reference")
    
    plan_id = reference_id.split("_")[1]
    
    # Process payment and add credits
    success = process_payment(user_id, plan_id, order_id)
    
    if not success:
        raise HTTPException(status_code=400, detail="Failed to process payment")
    
    return JSONResponse({
        "success": True,
        "order_id": order_id,
        "plan_id": plan_id,
        "message": "Payment processed successfully"
    })


@app.get("/payment/success")
async def payment_success(
    request: Request,
    order_id: Optional[str] = None,
    token: Optional[str] = None,
    PayerID: Optional[str] = None
):
    """Handle PayPal payment success callback."""
    # This page will be shown after user approves payment on PayPal
    # The actual capture happens via /api/payment/capture endpoint
    html_content = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Payment Processing - LucidPie</title>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body {
                font-family: Arial, sans-serif;
                display: flex;
                justify-content: center;
                align-items: center;
                min-height: 100vh;
                margin: 0;
                background: #f5f2ef;
            }
            .container {
                text-align: center;
                padding: 2rem;
                background: white;
                border-radius: 8px;
                box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            }
            .spinner {
                border: 4px solid #f3f3f3;
                border-top: 4px solid #22c55e;
                border-radius: 50%;
                width: 40px;
                height: 40px;
                animation: spin 1s linear infinite;
                margin: 0 auto 1rem;
            }
            @keyframes spin {
                0% { transform: rotate(0deg); }
                100% { transform: rotate(360deg); }
            }
        </style>
    </head>
    <body>
        <div class="container">
            <div class="spinner"></div>
            <h2>Processing your payment...</h2>
            <p>Please wait while we confirm your payment.</p>
        </div>
        <script>
            const orderId = new URLSearchParams(window.location.search).get('order_id') || new URLSearchParams(window.location.search).get('token');
            const token = localStorage.getItem('token');
            
            if (orderId && token) {
                // Capture the payment
                fetch('/api/payment/capture', {
                    method: 'POST',
                    headers: {
                        'Authorization': 'Bearer ' + token,
                        'Content-Type': 'application/x-www-form-urlencoded'
                    },
                    body: 'order_id=' + encodeURIComponent(orderId)
                })
                .then(response => response.json())
                .then(data => {
                    if (data.success) {
                        window.location.href = '/dashboard?payment=success';
                    } else {
                        window.location.href = '/pricing?payment=failed';
                    }
                })
                .catch(error => {
                    console.error('Payment capture error:', error);
                    window.location.href = '/pricing?payment=error';
                });
            } else {
                window.location.href = '/pricing?payment=error';
            }
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)


# ---------- Tutor (Lecture + Quiz + Interrupt) ----------

def _safe_openai_chat(processor, messages, max_tokens=900, temperature=0.3) -> str:
    """Small helper to call OpenAI/Anthropic client safely."""
    if not processor or (not processor.client and not getattr(processor, "anthropic_client", None)):
        return ""
    try:
        if processor.client:
            resp = processor.client.chat.completions.create(
                model=processor.model,
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
            )
            return resp.choices[0].message.content.strip()
        # Anthropic fallback
        if getattr(processor, "anthropic_client", None):
            resp = processor.anthropic_client.messages.create(
                model=processor.model or "claude-3-opus-20240229",
                max_tokens=max_tokens,
                temperature=temperature,
                messages=[{"role": m["role"], "content": m["content"]} for m in messages],
            )
            return resp.content[0].text.strip()
    except Exception as e:
        print(f"[Tutor] OpenAI/Anthropic call failed: {e}")
    return ""


def _split_markdown_chunks(text: str, max_chars: int = 420) -> List[str]:
    """Split markdown into modest chunks for streaming."""
    if not text:
        return []
    parts = re.split(r"\n\s*\n", text.strip())
    chunks = []
    buf = ""
    for p in parts:
        if len(buf) + len(p) + 2 <= max_chars:
            buf = f"{buf}\n\n{p}".strip()
        else:
            if buf:
                chunks.append(buf)
            buf = p
    if buf:
        chunks.append(buf)
    return chunks


def _generate_quiz(processor, topic: str, context: str) -> Dict[str, Any]:
    """Generate a single short quiz based on recent context."""
    quiz_id = str(uuid.uuid4())
    question = ""
    answer = ""
    if processor and (processor.client or getattr(processor, "anthropic_client", None)):
        question = _safe_openai_chat(
            processor,
            [
                {"role": "system", "content": "Create ONE short quiz question based on the supplied notes. Return Markdown. Keep it concise."},
                {"role": "user", "content": f"Topic: {topic}\nContext:\n{context}\n\nGenerate ONE question."}
            ],
            max_tokens=200,
            temperature=0.4,
        )
        answer = _safe_openai_chat(
            processor,
            [
                {"role": "system", "content": "Provide a brief model answer for the question. One or two sentences."},
                {"role": "user", "content": f"Context: {context}\nQuestion: {question}\n\nAnswer briefly."}
            ],
            max_tokens=120,
            temperature=0.2,
        )
    else:
        # Fallback heuristic
        question = f"What is a key point about: {topic}?"
        answer = f"A key point is: {context[:180]}..."
    return {
        "quiz_id": quiz_id,
        "prompt_markdown": question,
        "answer": answer,
    }


@app.post("/api/tutor/lecture/start")
async def start_tutor_lecture(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Start a tutor lecture; pre-generate markdown and quiz checkpoints."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user = find_user_by_email(payload["email"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user_id = user["user_id"]

    body = await request.json()
    topic = body.get("topic", "General overview")
    difficulty = body.get("difficulty", "exam")
    quiz_every = max(1, int(body.get("quiz_every", 3)))
    session_id = body.get("session_id") or str(uuid.uuid4())

    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
    except Exception:
        processor = None

    # Heavy LLM calls: run in executor so we don't block the event loop
    loop = asyncio.get_event_loop()
    lecture_markdown = await loop.run_in_executor(
        None,
        lambda: _safe_openai_chat(
            processor,
            [
                {
                    "role": "system",
                    "content": (
                        "You are an expert tutor. Produce clear, concise STUDY NOTES in Markdown. "
                        "Use headings, bullets, short paragraphs. Include brief explanations and examples. "
                        f"{MATH_DELIMITER_RULE_SHORT} "
                        "Do NOT output full LaTeX documents."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Create a lecture in Markdown on: {topic}\n"
                        f"Difficulty: {difficulty}\n\n"
                        "Use sections, bullets, and occasional equations in $...$ form where helpful."
                    ),
                },
            ],
            max_tokens=900,
            temperature=0.35,
        ),
    )
    if not lecture_markdown:
        lecture_markdown = f"# {topic}\n\n- Overview\n- Key points\n- Summary"

    chunks = _split_markdown_chunks(lecture_markdown, max_chars=420)
    if not chunks:
        chunks = [lecture_markdown]

    quizzes: List[Dict[str, Any]] = []
    for idx, ch in enumerate(chunks):
        if (idx + 1) % quiz_every == 0:
            ctx = "\n\n".join(chunks[max(0, idx - 2): idx + 1])
            # Generate quiz in executor as well
            quiz = await loop.run_in_executor(None, lambda t=topic, c=ctx: _generate_quiz(processor, t, c))
            quizzes.append(quiz)

    lecture_id = str(uuid.uuid4())
    tutor_sessions[lecture_id] = {
        "user_id": user_id,
        "topic": topic,
        "difficulty": difficulty,
        "chunks": chunks,
        "quizzes": quizzes,
        "quiz_every": quiz_every,
        "session_id": session_id,
    }

    return JSONResponse({"lecture_id": lecture_id, "session_id": session_id})


@app.get("/api/tutor/lecture/stream/{lecture_id}")
async def stream_tutor_lecture(
    lecture_id: str,
    token: Optional[str] = Query(None),
    authorization: Optional[str] = Header(None)
):
    """Stream pre-generated lecture chunks + quiz checkpoints via SSE."""
    auth_token = token or (authorization.replace("Bearer ", "") if authorization and authorization.startswith("Bearer ") else None)
    if not auth_token:
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(auth_token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    lecture = tutor_sessions.get(lecture_id)
    if not lecture or lecture.get("user_id") != payload.get("user_id"):
        raise HTTPException(status_code=404, detail="Lecture not found")

    async def event_stream():
        try:
            quizzes = {q["quiz_id"]: q for q in lecture["quizzes"]}
            quiz_index_map = {}
            if lecture["quiz_every"] > 0 and lecture["quizzes"]:
                idx = 0
                for i, ch in enumerate(lecture["chunks"]):
                    if (i + 1) % lecture["quiz_every"] == 0 and idx < len(lecture["quizzes"]):
                        quiz_index_map[i] = lecture["quizzes"][idx]
                        idx += 1

            for i, ch in enumerate(lecture["chunks"]):
                yield f"data: {json.dumps({'type': 'lecture_chunk', 'content_markdown': ch})}\n\n"
                await asyncio.sleep(0.15)
                if i in quiz_index_map:
                    quiz = quiz_index_map[i]
                    yield f"data: {json.dumps({'type': 'quiz', **quiz})}\n\n"
            yield f"data: {json.dumps({'type': 'status', 'message': 'Lecture complete'})}\n\n"
        except Exception as e:
            print(f"[Tutor] stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'message': 'Stream error'})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/tutor/lecture/answer")
async def tutor_quiz_answer(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Submit quiz answer; returns correctness + feedback."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    body = await request.json()
    lecture_id = body.get("lecture_id")
    quiz_id = body.get("quiz_id")
    answer = (body.get("answer") or "").strip()

    lecture = tutor_sessions.get(lecture_id or "")
    if not lecture or lecture.get("user_id") != payload.get("user_id"):
        raise HTTPException(status_code=404, detail="Lecture not found")

    quiz = next((q for q in lecture.get("quizzes", []) if q.get("quiz_id") == quiz_id), None)
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")

    correct = False
    feedback = ""
    expected = quiz.get("answer", "")

    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
    except Exception:
        processor = None

    if processor and (processor.client or getattr(processor, "anthropic_client", None)):
        loop = asyncio.get_event_loop()
        grade = await loop.run_in_executor(
            None,
            lambda: _safe_openai_chat(
                processor,
                [
                    {"role": "system", "content": "Grade the student's answer. Reply JSON with keys correct (true/false) and feedback_markdown."},
                    {"role": "user", "content": f"Question: {quiz.get('prompt_markdown','')}\nExpected answer: {expected}\nStudent answer: {answer}"}
                ],
                max_tokens=180,
                temperature=0.2,
            ),
        )
        try:
            parsed = json.loads(grade)
            correct = bool(parsed.get("correct"))
            feedback = parsed.get("feedback_markdown", "")
        except Exception:
            correct = answer.lower() in expected.lower()
    else:
        correct = answer.lower() in expected.lower()
    if not feedback:
        feedback = f"Expected: {expected}\n\nYour answer: {answer}"

    return JSONResponse({"correct": correct, "feedback_markdown": feedback})


@app.post("/api/tutor/lecture/interrupt")
async def tutor_interrupt(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Interrupt the tutor with a question; returns an answer."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    body = await request.json()
    lecture_id = body.get("lecture_id")
    question = (body.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question required")

    lecture = tutor_sessions.get(lecture_id or "")
    if not lecture or lecture.get("user_id") != payload.get("user_id"):
        raise HTTPException(status_code=404, detail="Lecture not found")

    combined_notes = "\n\n".join(lecture.get("chunks", []))

    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
    except Exception:
        processor = None

    answer = ""
    if processor and (processor.client or getattr(processor, "anthropic_client", None)):
        loop = asyncio.get_event_loop()
        answer = await loop.run_in_executor(
            None,
            lambda: _safe_openai_chat(
                processor,
                [
                    {"role": "system", "content": "You are a concise tutor. Answer using the provided notes. Keep it short."},
                    {"role": "user", "content": f"Notes:\n{combined_notes}\n\nQuestion: {question}"}
                ],
                max_tokens=220,
                temperature=0.25,
            ),
        )
    if not answer:
        answer = "I couldn't generate an answer right now. Please try again."

    return JSONResponse({"answer": answer})


# --------------- Whiteboard animation (handanim) ----------------

@app.post("/api/tutor/whiteboard")
async def tutor_whiteboard(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Generate progressive SVG frames for live whiteboard drawing.
    Body: { "segments": [{"type": "text"|"math", "content": "..."}] }
    Returns: { "available": true, "format": "svg-frames",
               "frames": [...svg strings], "duration": float,
               "frame_interval": float }
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    try:
        from lucidpie.tutor_animator import is_available, generate_whiteboard_frames
        print(f"[whiteboard-debug] tutor_animator imported OK, is_available={is_available()}")
    except ImportError as ie:
        print(f"[whiteboard-debug] tutor_animator import FAILED: {ie}")
        return JSONResponse({"available": False, "error": f"Import failed: {ie}"})

    if not is_available():
        print("[whiteboard-debug] handanim not available")
        return JSONResponse({"available": False, "error": "handanim not installed"})

    body = await request.json()
    segments = body.get("segments", [])
    print(f"[whiteboard-debug] Received {len(segments)} segments: {segments}")
    if not segments:
        raise HTTPException(status_code=400, detail="segments required")

    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lambda: generate_whiteboard_frames(segments),
        )
        print(f"[whiteboard-debug] generate_whiteboard_frames returned: frames={len(result.get('frames', []))} duration={result.get('duration')}")
    except Exception as render_err:
        import traceback
        print(f"[whiteboard-debug] generate_whiteboard_frames EXCEPTION: {render_err}")
        traceback.print_exc()
        return JSONResponse({"available": True, "frames": [], "error": str(render_err)})

    if not result or not result.get("frames"):
        print(f"[whiteboard-debug] No frames produced. result={result}")
        return JSONResponse({"available": True, "frames": [], "error": "Render produced no frames"})

    return JSONResponse({
        "available": True,
        "format": "svg-frames",
        "frames": result["frames"],
        "duration": result["duration"],
        "frame_interval": result["frame_interval"],
    })


@app.post("/api/tutor/whiteboard/download")
async def tutor_whiteboard_download(
    request: Request,
    authorization: Optional[str] = Header(None)
):
    """Render a whiteboard animation as downloadable MP4 (for recorded sessions).
    Body: { "segments": [{"type": "text"|"math", "content": "..."}] }
    Returns the MP4 file.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    try:
        from lucidpie.tutor_animator import is_available, generate_whiteboard_video
    except ImportError:
        raise HTTPException(status_code=503, detail="Animation service unavailable")

    if not is_available():
        raise HTTPException(status_code=503, detail="Animation service unavailable")

    body = await request.json()
    segments = body.get("segments", [])
    if not segments:
        raise HTTPException(status_code=400, detail="segments required")

    loop = asyncio.get_event_loop()
    out_path = await loop.run_in_executor(
        None,
        lambda: generate_whiteboard_video(segments, output_format="mp4"),
    )
    if not out_path:
        raise HTTPException(status_code=500, detail="Render failed")

    return FileResponse(
        out_path,
        media_type="video/mp4",
        headers={"Content-Disposition": 'attachment; filename="whiteboard_recording.mp4"'},
    )


@app.get("/api/tutor/whiteboard/status")
async def whiteboard_status():
    """Check if handanim whiteboard rendering is available."""
    try:
        from lucidpie.tutor_animator import is_available
        return JSONResponse({"available": is_available()})
    except ImportError:
        return JSONResponse({"available": False})


# ---------- Live Handwritten AI Tutor (LLM → stroke canvas) ----------

_LIVE_TUTOR_MATERIAL_SUFFIXES = {
    ".pdf",
    ".ppt",
    ".pptx",
    ".doc",
    ".docx",
    ".txt",
    ".md",
    ".markdown",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".bmp",
    ".tiff",
    ".tif",
}


def _live_tutor_parse_uploaded_material(file_path: Path) -> tuple[str, Dict[str, Any]]:
    """Extract text + metadata from one class-material file."""
    ext = file_path.suffix.lower()
    meta: Dict[str, Any] = {}
    if ext in (".txt", ".md", ".markdown"):
        try:
            return file_path.read_text(encoding="utf-8", errors="replace"), meta
        except OSError:
            return "", meta
    try:
        try:
            from lucidpie.parsers import parse_file as parsers_parse_file
        except ImportError:
            from parsers import parse_file as parsers_parse_file  # type: ignore

        parsed = parsers_parse_file(str(file_path))
        if isinstance(parsed, dict):
            text = (parsed.get("text") or "").strip()
            meta = dict(parsed.get("metadata") or {})
            pages = parsed.get("pages")
            if isinstance(pages, list) and pages:
                meta["pages"] = pages
                meta.setdefault("num_pages", len(pages))
            return text, meta
    except Exception as exc:  # noqa: BLE001
        print(f"[live-tutor] material parse failed for {file_path.name}: {exc}")
    return "", meta


def _live_tutor_material_record(
    *,
    name: str,
    kind: Optional[str],
    text: str,
    meta: Optional[Dict[str, Any]] = None,
    material_id: Optional[str] = None,
) -> Dict[str, Any]:
    try:
        from lucidpie.live_tutor import (
            MATERIAL_EXCERPT_CHARS,
            infer_material_kind,
            material_badge_for_kind,
        )
    except ImportError:
        from live_tutor import (  # type: ignore
            MATERIAL_EXCERPT_CHARS,
            infer_material_kind,
            material_badge_for_kind,
        )

    kind_id = infer_material_kind(name, kind)
    badge = material_badge_for_kind(kind_id)
    excerpt = text[:MATERIAL_EXCERPT_CHARS]
    if len(text) > MATERIAL_EXCERPT_CHARS:
        excerpt = excerpt.rstrip() + "…"
    rec: Dict[str, Any] = {
        "id": material_id or str(uuid.uuid4()),
        "name": name,
        "kind": kind_id,
        "badge": badge,
        "text": text,
        "text_excerpt": excerpt,
        "chars": len(text),
    }
    if meta:
        rec["metadata"] = meta
        if meta.get("num_pages"):
            rec["page_count"] = meta.get("num_pages")
    return rec


def _live_tutor_merge_materials_context(
    context: str,
    materials: Optional[List[Dict[str, Any]]],
) -> str:
    if not materials:
        return context
    try:
        from lucidpie.live_tutor import build_materials_context
    except ImportError:
        from live_tutor import build_materials_context  # type: ignore
    mat_ctx = build_materials_context(materials)
    if not mat_ctx:
        return context
    base = (context or "").strip()
    if not base:
        return mat_ctx
    return f"{base}\n\n{mat_ctx}"[:8000]


def _live_tutor_session_notes_context(user_id: str, session_id: str) -> str:
    try:
        generation = get_generation_by_session_id(user_id, session_id)
        if not generation:
            return ""
        notes = generation.get("latex_content") or generation.get("markdown_content") or ""
        if not notes:
            return ""
        notes = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^\}]*\})*", "", notes)
        notes = re.sub(r"\{|\}", "", notes)
        return notes[:8000]
    except Exception as exc:  # noqa: BLE001
        print(f"[live-tutor] failed to load session context: {exc}")
        return ""


@app.post("/api/live-tutor/materials")
async def live_tutor_materials(
    request: Request,
    authorization: Optional[str] = Header(None),
    files: Optional[List[UploadFile]] = File(None),
):
    """
    Upload class materials for Live Tutor (multipart files and/or JSON links/text).

    Multipart: one or more files (PDF/PPTX/DOCX/TXT/MD/images).
    JSON body: { "links": [{url, title?}|str, ...], "text"?: str, "lucidnotes_session_id"?: str }
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user_id = payload["user_id"]
    upload_id = str(uuid.uuid4())
    base_dir = UPLOAD_DIR / "live_tutor_materials" / user_id / upload_id
    base_dir.mkdir(parents=True, exist_ok=True)
    loop = asyncio.get_event_loop()

    internal_materials: List[Dict[str, Any]] = []
    content_type = (request.headers.get("content-type") or "").lower()

    if "multipart/form-data" in content_type:
        form = await request.form()
        upload_files = list(files or [])
        if not upload_files:
            upload_files = [
                f
                for f in form.getlist("files")
                if hasattr(f, "filename") and getattr(f, "filename", None)
            ]
            if not upload_files and form.get("file") is not None:
                upload_files = [form.get("file")]  # type: ignore[list-item]
        links_json = form.get("links")
        if links_json:
            try:
                parsed_links = json.loads(links_json) if isinstance(links_json, str) else links_json
                if isinstance(parsed_links, list):
                    for entry in parsed_links:
                        internal_materials.extend(
                            await _live_tutor_link_materials(entry, base_dir)
                        )
            except json.JSONDecodeError:
                raise HTTPException(status_code=400, detail="Invalid links JSON in form")
        for upload in upload_files:
            if not upload or not upload.filename:
                continue
            safe_name = Path(upload.filename).name
            ext = Path(safe_name).suffix.lower()
            if ext and ext not in _LIVE_TUTOR_MATERIAL_SUFFIXES:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported material type: {ext or safe_name}",
                )
            dest = base_dir / safe_name
            data = await upload.read()
            if len(data) > MAX_UPLOAD_SIZE:
                raise HTTPException(status_code=413, detail="File too large")
            await loop.run_in_executor(None, lambda p=dest, b=data: p.write_bytes(b))
            text, meta = await loop.run_in_executor(None, _live_tutor_parse_uploaded_material, dest)
            internal_materials.append(
                _live_tutor_material_record(name=safe_name, kind=None, text=text, meta=meta)
            )
    else:
        try:
            body = await request.json()
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid JSON body")
        if not isinstance(body, dict):
            raise HTTPException(status_code=400, detail="JSON body must be an object")
        for entry in body.get("links") or []:
            internal_materials.extend(await _live_tutor_link_materials(entry, base_dir))
        free_text = (body.get("text") or body.get("notes") or "").strip()
        if free_text:
            note_path = base_dir / "pasted-notes.txt"
            await loop.run_in_executor(
                None, lambda p=note_path, t=free_text: p.write_text(t, encoding="utf-8")
            )
            internal_materials.append(
                _live_tutor_material_record(name="pasted-notes.txt", kind="note", text=free_text)
            )
        session_id = (body.get("lucidnotes_session_id") or body.get("session_id") or "").strip()
        if session_id:
            notes_ctx = _live_tutor_session_notes_context(user_id, session_id)
            if notes_ctx:
                fname = f"lucidnotes-{session_id[:8]}.txt"
                note_path = base_dir / fname
                await loop.run_in_executor(
                    None, lambda p=note_path, t=notes_ctx: p.write_text(t, encoding="utf-8")
                )
                internal_materials.append(
                    _live_tutor_material_record(name=fname, kind="note", text=notes_ctx)
                )

    if not internal_materials:
        raise HTTPException(status_code=400, detail="No materials provided")

    try:
        from lucidpie.live_tutor import build_materials_context
    except ImportError:
        from live_tutor import build_materials_context  # type: ignore

    context = build_materials_context(internal_materials)
    public_materials = [
        {
            "id": m["id"],
            "name": m["name"],
            "kind": m["kind"],
            "badge": m["badge"],
            "text_excerpt": m["text_excerpt"],
            "chars": m["chars"],
        }
        for m in internal_materials
    ]
    return JSONResponse({"materials": public_materials, "context": context})


async def _live_tutor_link_materials(entry: Any, base_dir: Path) -> List[Dict[str, Any]]:
    """Fetch a public link and store its readable text as a class material."""
    if isinstance(entry, str):
        url = entry.strip()
        title = ""
    elif isinstance(entry, dict):
        url = (entry.get("url") or entry.get("href") or entry.get("link") or "").strip()
        title = (entry.get("title") or entry.get("name") or "").strip()
    else:
        return []
    if not url:
        return []
    fetched_title, fetched_text = "", ""
    try:
        from lucidpie.live_tutor_fetch import fetch_link_text

        fetched_title, fetched_text = await fetch_link_text(url)
    except Exception as exc:  # noqa: BLE001
        print(f"[live-tutor] link fetch failed: {exc}")
    display = title or fetched_title or url
    body = fetched_text or f"Reference link: {display}\nURL: {url}\n"
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (display or "link"))[:40].strip("-") or "link"
    link_id = str(uuid.uuid4())[:8]
    fname = f"link-{safe_slug}-{link_id}.url.txt"
    try:
        (base_dir / fname).write_text(body, encoding="utf-8")
    except OSError:
        pass
    return [_live_tutor_material_record(name=display[:120], kind="link", text=body)]


@app.post("/api/live-tutor/stream")
async def live_tutor_stream(
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Stream structured handwritten tutoring steps as Server-Sent Events.

    Body JSON:
      {
        "question": str,
        "conversation_history": [{"role":"user"|"assistant","content":str}, ...],
        "context": str | null,          # optional study notes / cheatsheet excerpt
        "materials": [                  # optional parsed class materials (from POST /api/live-tutor/materials)
          {"name": str, "kind"?: str, "text": str}
        ],
        "session_id": str | null        # optional LucidNotes session to load notes from
      }

    SSE events: status | step | done | error  (see docs/LIVE_TUTOR_API.md)
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user_id = payload["user_id"]
    body = await request.json()
    question = (body.get("question") or body.get("message") or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="question is required")

    # Credits: 10 per message (+5 per attached file or link); weekly allowance first, then extra credits.
    _att = body.get("materials") if isinstance(body.get("materials"), list) else []
    _need = lp_plans.question_cost(len(_att))
    plan = lp_plans.plan_for_user(user_id)
    limit_state = usage_meter.check(user_id, plan, need=_need)
    if not limit_state["allowed"] or not usage_meter.spend(user_id, plan, _need, "question"):
        return JSONResponse(dict(usage_meter.check(user_id, plan, need=_need), error="limit_reached"), status_code=429)

    history = body.get("conversation_history") or body.get("history") or []
    context = (body.get("context") or body.get("notes") or "").strip()
    session_id = body.get("session_id")
    # Ideas this student has already been walked through on this device (the balance picture, part labels):
    # a repeat lesson skips the slow introduction it no longer needs.
    _seen_ideas = [str(x)[:20] for x in (body.get("seen") or []) if isinstance(x, str)][:10] \
        if isinstance(body.get("seen"), list) else []
    section_id = (body.get("section") or "").strip()

    # A section handoff from LucidNotes explains only that part of a saved note.
    if session_id and section_id:
        try:
            from lucidpie.notes_studio import section_context as _section_context

            generation = get_generation_by_session_id(user_id, session_id)
            studio = (generation or {}).get("studio_note")
            if isinstance(studio, dict):
                focused = _section_context(studio, section_id)
                if focused:
                    context = focused
        except Exception as e:  # noqa: BLE001
            print(f"[live-tutor] failed to load section context: {e}")
    web_search = bool(body.get("web_search") or body.get("webSearch"))
    # Owner-only preview of candidate lesson rules (never for students): honoured only for ADMIN_EMAILS.
    preview_variant = ""
    try:
        _pv = str(body.get("preview") or "")[:20]
        if _pv and authorization and authorization.startswith("Bearer "):
            _pl = verify_token(authorization.replace("Bearer ", "")) or {}
            _admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
            if str(_pl.get("email", "")).lower() in _admins:
                preview_variant = _pv
                print(f"[live-tutor] owner preview {preview_variant}")
    except Exception:  # noqa: BLE001
        preview_variant = ""
    # The newer board rules (v3: worked problems paced with the voice, Quick Checks that never show their
    # answer, the human-style math) are the default for everyone. The owner can still compare with
    # ?preview=classic; LUCIDPIE_BOARD_STYLE="" in Render turns them off for everyone.
    if preview_variant == "classic":
        preview_variant = ""
    elif not preview_variant:
        preview_variant = os.getenv("LUCIDPIE_BOARD_STYLE", "v3").strip()[:20]
    course_label = str(body.get("course_label") or body.get("courseLabel") or "").strip()[:80]
    learning_style_raw = body.get("learning_style") or body.get("learningStyle") or []
    learning_style: List[str] = []
    if isinstance(learning_style_raw, str) and learning_style_raw.strip():
        learning_style = [learning_style_raw.strip()]
    elif isinstance(learning_style_raw, list):
        learning_style = [str(s).strip() for s in learning_style_raw if str(s).strip()]
    materials_raw = body.get("materials") or []
    stream_materials: List[Dict[str, Any]] = []
    if isinstance(materials_raw, list):
        for item in materials_raw:
            if not isinstance(item, dict):
                continue
            name = (item.get("name") or item.get("file") or "").strip()
            text = (item.get("text") or item.get("content") or "").strip()
            if not name and not text:
                continue
            stream_materials.append(
                _live_tutor_material_record(
                    name=name or "material",
                    kind=item.get("kind"),
                    text=text,
                    material_id=item.get("id"),
                )
            )

    # Optionally preload study notes from an existing generation/session
    if not context and session_id:
        context = _live_tutor_session_notes_context(user_id, session_id)

    context = _live_tutor_merge_materials_context(context, stream_materials or None)

    try:
        from lucidpie.openai_processor import OpenAIProcessor
        processor = OpenAIProcessor()
    except Exception:
        processor = None

    try:
        from lucidpie.live_tutor import stream_live_tutor_events
    except ImportError:
        from live_tutor import stream_live_tutor_events  # type: ignore

    async def event_stream():
        usage_meter.set_user(user_id)  # every model call in this lesson is metered to this user
        tutor_context = context
        if web_search:
            yield f"data: {json.dumps({'type': 'status', 'message': 'Searching the web…'}, ensure_ascii=False)}\n\n"
            try:
                from lucidpie.live_tutor_fetch import search_web

                snippets = await search_web(question)
            except Exception as exc:  # noqa: BLE001
                print(f"[live-tutor] web search failed: {exc}")
                snippets = ""
            if snippets:
                tutor_context = (tutor_context + "\n\nWEB SEARCH RESULTS (live):\n" + snippets).strip()[:12000]
            else:
                tutor_context = (tutor_context + "\n\nWEB SEARCH: no public snippets came back for this question.").strip()
        async for event in stream_live_tutor_events(
            question=question,
            history=history if isinstance(history, list) else [],
            context=tutor_context,
            materials=stream_materials or None,
            processor=processor,
            learning_style=learning_style or None,
            web_search=web_search,
            course_label=course_label,
            variant=preview_variant,
            seen=_seen_ideas,
        ):
            yield event

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _live_tutor_user_id(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return payload["user_id"]


@app.get("/api/plans")
async def list_plans():
    """Free / Plus / Pro and the extra-question pack, for the pricing page."""
    return JSONResponse(lp_plans.public_plans())


@app.get("/api/usage/me")
async def my_usage(authorization: Optional[str] = Header(None)):
    """This week's Live Tutor questions: used, limit, extra questions left, when it resets."""
    user_id = _live_tutor_user_id(authorization)
    plan = lp_plans.plan_for_user(user_id)
    state = usage_meter.check(user_id, plan)
    state["expires_at"] = plan.get("expires_at")
    state["source"] = plan.get("source")
    return JSONResponse(state)


@app.get("/api/admin/usage")
async def admin_usage(days: int = 30, authorization: Optional[str] = Header(None)):
    """Owner view of real metered usage: questions, active users, API cost, cost per question (last N days).
    Allowed for emails listed in the ADMIN_EMAILS environment variable (comma separated)."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    if not payload or str(payload.get("email", "")).lower() not in admins:
        raise HTTPException(status_code=403, detail="Not allowed")
    return JSONResponse(usage_meter.site_summary(max(1, min(120, int(days)))))


@app.get("/api/admin/storage")
async def admin_storage(authorization: Optional[str] = Header(None)):
    """Owner-only: how full the server's disk is and what's using it."""
    _eval_admin(authorization)
    try:
        from lucidpie.disk_usage import storage_report  # type: ignore
    except Exception:  # noqa: BLE001
        from disk_usage import storage_report  # type: ignore
    loop = asyncio.get_running_loop()
    return JSONResponse(await loop.run_in_executor(None, storage_report))


@app.post("/api/admin/storage/compact-pictures")
async def admin_compact_pictures(limit: int = 200, authorization: Optional[str] = Header(None)):
    """Owner-only: re-save older PNG pictures as WebP (each PNG removed only after its WebP opens)."""
    _eval_admin(authorization)
    try:
        from lucidpie.sketch_service import compact_images  # type: ignore
    except Exception:  # noqa: BLE001
        from sketch_service import compact_images  # type: ignore
    loop = asyncio.get_running_loop()
    return JSONResponse(await loop.run_in_executor(None, lambda: compact_images(max(1, min(int(limit), 2000)))))


def _eval_admin(authorization: Optional[str]) -> None:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", ""))
    admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
    if not payload or str(payload.get("email", "")).lower() not in admins:
        raise HTTPException(status_code=403, detail="Not allowed")


@app.post("/api/admin/eval/batch")
async def admin_eval_batch(request: Request, authorization: Optional[str] = Header(None)):
    """Owner-only lesson test bench: plan + grade up to 12 golden-set lessons per call (no pictures, no voice).
    Body: {"run": "golden1", "ids": ["m01", ...], "judge": true, "cap_usd": 3.0}. Stops at the spending cap."""
    _eval_admin(authorization)
    body = await request.json()
    from lucidpie import lesson_eval as le
    from lucidpie.lesson_eval_topics import TOPICS

    run = str(body.get("run") or "run")[:40]
    ids = [str(i) for i in (body.get("ids") or [])][:12]
    by_id = {t[0]: t for t in TOPICS}
    picked = [by_id[i] for i in ids if i in by_id]
    cap = max(0.05, min(30.0, float(body.get("cap_usd") or 3.0)))
    if le.SPEND["usd"] >= cap:
        return JSONResponse({"stopped": "spending cap reached", "spend": le.SPEND, "results": []})
    try:
        from lucidpie.openai_processor import OpenAIProcessor
        proc = OpenAIProcessor()
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"planner unavailable: {exc}")
    if not getattr(proc, "client", None):
        raise HTTPException(status_code=500, detail="OpenAI client not configured")
    model = str(body.get("model") or proc.model)
    use_judge = bool(body.get("judge", True))
    variant = str(body.get("variant") or "")[:20]
    import concurrent.futures as _cf

    def work():
        with _cf.ThreadPoolExecutor(max_workers=6) as ex:
            futs = [ex.submit(le.run_one, proc.client, model, run, tid, q, use_judge=use_judge,
                              judge_model=str(body.get("judge_model") or le.JUDGE_MODEL), variant=variant,
                              reasoning=str(body.get("reasoning") or "")[:12])
                    for tid, _cat, q in picked]
            return [f.result() for f in futs]

    from starlette.concurrency import run_in_threadpool

    results = await run_in_threadpool(work)
    cats = {t[0]: t[1] for t in TOPICS}
    for r in results:
        r["cat"] = cats.get(r.get("id"), "")
    return JSONResponse({"run": run, "model": model, "spend": le.SPEND, "results": results})


@app.get("/api/admin/eval/lesson")
async def admin_eval_lesson(run: str, id: str, authorization: Optional[str] = Header(None)):
    """Owner-only: the full test lesson (what was said and written) plus its grades."""
    _eval_admin(authorization)
    from lucidpie import lesson_eval as le

    item = le.STORE.get(f"{run}/{id}")
    if not item:
        raise HTTPException(status_code=404, detail="not found (results reset on redeploy)")
    return JSONResponse(item)


@app.get("/api/admin/eval/spend")
async def admin_eval_spend(authorization: Optional[str] = Header(None)):
    _eval_admin(authorization)
    from lucidpie import lesson_eval as le

    return JSONResponse(le.SPEND)


@app.get("/api/live-tutor/state")
async def live_tutor_state(authorization: Optional[str] = Header(None)):
    """Courses, learning styles, Brownie Points, and saved lesson notebooks."""
    user_id = _live_tutor_user_id(authorization)
    from lucidpie.live_tutor_store import get_state

    return JSONResponse(get_state(user_id))


@app.put("/api/live-tutor/profile")
async def live_tutor_save_profile(request: Request, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    from lucidpie.live_tutor_store import save_profile

    state = save_profile(
        user_id,
        courses=body.get("courses"),
        styles=body.get("styles"),
        active_course_id=body.get("active_course_id", body.get("activeCourseId")),
    )
    return JSONResponse(state)


@app.post("/api/live-tutor/brownie")
async def live_tutor_award_brownie(request: Request, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    from lucidpie.live_tutor_store import award_brownie

    brownie = award_brownie(user_id, body.get("amount") or 0, str(body.get("label") or "Brownie Points"))
    return JSONResponse({"brownie": brownie})


@app.get("/api/live-tutor/sessions")
async def live_tutor_list_sessions(authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie.live_tutor_store import list_sessions

    return JSONResponse({"sessions": list_sessions(user_id)})


@app.put("/api/live-tutor/sessions")
async def live_tutor_save_session(request: Request, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    from lucidpie.live_tutor_store import save_session, _session_summary

    saved = save_session(user_id, body)
    return JSONResponse({"session": _session_summary(saved), "id": saved.get("id")})


@app.get("/api/live-tutor/sessions/{session_id}")
async def live_tutor_get_session(session_id: str, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie.live_tutor_store import get_session

    session = get_session(user_id, session_id)
    if not session:
        from lucidpie.live_tutor_store import is_session_deleted

        if is_session_deleted(user_id, session_id):
            raise HTTPException(status_code=410, detail="This lesson is in Recently deleted")
        raise HTTPException(status_code=404, detail="Lesson notes not found")
    return JSONResponse({"session": session})


@app.patch("/api/live-tutor/sessions/{session_id}")
async def live_tutor_update_session(session_id: str, request: Request, authorization: Optional[str] = Header(None)):
    """Rename a lesson ({"title"}) or move it to a subject ({"course_id": id or null})."""
    user_id = _live_tutor_user_id(authorization)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="JSON body must be an object")
    from lucidpie import live_tutor_store as lts

    kw: Dict[str, Any] = {}
    if "title" in body:
        kw["title"] = body.get("title")
    if "course_id" in body:
        kw["course_id"] = body.get("course_id")
    out = lts.update_session_meta(user_id, session_id, **kw)
    if not out:
        raise HTTPException(status_code=404, detail="Lesson not found")
    return JSONResponse({"session": out})


@app.delete("/api/live-tutor/sessions/{session_id}")
async def live_tutor_delete_session(session_id: str, permanent: int = 0, authorization: Optional[str] = Header(None)):
    """Move a lesson to Recently deleted (restorable for 30 days); ?permanent=1 deletes it for good."""
    user_id = _live_tutor_user_id(authorization)
    from lucidpie import live_tutor_store as lts

    if not lts.delete_session(user_id, session_id, permanent=bool(permanent)):
        raise HTTPException(status_code=404, detail="Lesson not found")
    return JSONResponse({"ok": True, "trash": lts.get_trash(user_id)})


@app.post("/api/live-tutor/sessions/{session_id}/restore")
async def live_tutor_restore_session(session_id: str, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie import live_tutor_store as lts

    out = lts.restore_session(user_id, session_id)
    if not out:
        raise HTTPException(status_code=404, detail="Lesson not in Recently deleted")
    return JSONResponse({"session": out, "trash": lts.get_trash(user_id)})


@app.post("/api/live-tutor/courses/{course_id}/delete")
async def live_tutor_delete_course(course_id: str, request: Request, authorization: Optional[str] = Header(None)):
    """Move a subject to Recently deleted; {"lessons": "keep"} (default) or {"lessons": "delete"}."""
    user_id = _live_tutor_user_id(authorization)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    from lucidpie import live_tutor_store as lts

    out = lts.delete_course(user_id, course_id, with_lessons=(isinstance(body, dict) and body.get("lessons") == "delete"))
    if not out:
        raise HTTPException(status_code=404, detail="Subject not found")
    return JSONResponse({"course": out, "state": lts.get_state(user_id)})


@app.post("/api/live-tutor/courses/{course_id}/restore")
async def live_tutor_restore_course(course_id: str, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie import live_tutor_store as lts

    out = lts.restore_course(user_id, course_id)
    if not out:
        raise HTTPException(status_code=404, detail="Subject not in Recently deleted")
    return JSONResponse({"course": out, "state": lts.get_state(user_id)})


@app.delete("/api/live-tutor/courses/{course_id}")
async def live_tutor_purge_course(course_id: str, authorization: Optional[str] = Header(None)):
    """Delete a subject from Recently deleted for good."""
    user_id = _live_tutor_user_id(authorization)
    from lucidpie import live_tutor_store as lts

    if not lts.purge_course(user_id, course_id):
        raise HTTPException(status_code=404, detail="Subject not in Recently deleted")
    return JSONResponse({"ok": True, "state": lts.get_state(user_id)})


@app.post("/api/live-tutor/trash/empty")
async def live_tutor_empty_trash(authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie import live_tutor_store as lts

    n = lts.empty_trash(user_id)
    return JSONResponse({"removed": n, "state": lts.get_state(user_id)})


@app.get("/api/live-tutor/sessions/{session_id}/export")
async def live_tutor_export_session(session_id: str, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie.live_tutor_store import get_session, session_markdown

    session = get_session(user_id, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Lesson notes not found")
    body = session_markdown(session)
    filename = re.sub(r"[^\w\-]+", "_", session.get("title") or "notes")[:48] or "notes"
    return Response(
        content=body,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.md"'},
    )


@app.get("/api/live-tutor/drive/status")
async def live_tutor_drive_status(authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie.live_tutor_fetch import drive_env_status
    from lucidpie.live_tutor_store import get_drive

    cfg = drive_env_status()
    drive = get_drive(user_id)
    connected = bool(cfg["configured"] and isinstance(drive, dict) and drive.get("refresh_token"))
    return JSONResponse(
        {
            "configured": cfg["configured"],
            "connected": connected,
            "missing": cfg["missing"],
            "redirect_uri": cfg["redirect_uri"],
        }
    )


@app.get("/api/live-tutor/drive/connect")
async def live_tutor_drive_connect(authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie.live_tutor_fetch import drive_auth_url, drive_env_status

    cfg = drive_env_status()
    url = drive_auth_url(user_id)
    if not url:
        return JSONResponse(
            {
                "configured": False,
                "missing": cfg["missing"],
                "detail": "Set " + ", ".join(cfg["missing"]) + " and register the Drive redirect URI.",
            },
            status_code=503,
        )
    return JSONResponse({"configured": True, "url": url})


@app.get("/api/live-tutor/drive/callback")
async def live_tutor_drive_callback(code: str = Query(""), state: str = Query("")):
    from lucidpie.live_tutor_fetch import exchange_drive_code, read_drive_state
    from lucidpie.live_tutor_store import get_drive, set_drive

    user_id = read_drive_state(state)
    if not user_id:
        raise HTTPException(status_code=400, detail="Drive sign-in expired. Try connecting again.")
    token = await exchange_drive_code(code)
    if not token:
        raise HTTPException(status_code=400, detail="Google did not return a Drive token.")
    existing = get_drive(user_id) or {}
    if not token.get("refresh_token") and existing.get("refresh_token"):
        token["refresh_token"] = existing["refresh_token"]
    set_drive(user_id, token)
    return RedirectResponse(url="/live-tutor?drive=connected", status_code=302)


@app.get("/api/live-tutor/drive/files")
async def live_tutor_drive_files(authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    from lucidpie.live_tutor_fetch import drive_env_status, list_drive_files, refresh_drive_access
    from lucidpie.live_tutor_store import get_drive, set_drive

    cfg = drive_env_status()
    if not cfg["configured"]:
        raise HTTPException(status_code=503, detail="Google Drive is not configured")
    token = get_drive(user_id)
    if not token or not token.get("refresh_token"):
        raise HTTPException(status_code=401, detail="Connect Google Drive first")
    fresh = await refresh_drive_access(token)
    if not fresh or not fresh.get("access_token"):
        raise HTTPException(status_code=401, detail="Drive session expired. Connect again.")
    set_drive(user_id, fresh)
    files = await list_drive_files(fresh["access_token"])
    return JSONResponse({"files": files})


@app.post("/api/live-tutor/drive/import")
async def live_tutor_drive_import(request: Request, authorization: Optional[str] = Header(None)):
    user_id = _live_tutor_user_id(authorization)
    body = await request.json()
    file_id = ""
    if isinstance(body, dict):
        file_id = str(body.get("file_id") or body.get("fileId") or "").strip()
    if not file_id:
        raise HTTPException(status_code=400, detail="file_id is required")
    from lucidpie.live_tutor_fetch import download_drive_file, refresh_drive_access
    from lucidpie.live_tutor_store import get_drive, set_drive

    token = get_drive(user_id)
    if not token or not token.get("refresh_token"):
        raise HTTPException(status_code=401, detail="Connect Google Drive first")
    fresh = await refresh_drive_access(token)
    if not fresh or not fresh.get("access_token"):
        raise HTTPException(status_code=401, detail="Drive session expired. Connect again.")
    set_drive(user_id, fresh)
    downloaded = await download_drive_file(fresh["access_token"], file_id)
    if not downloaded:
        raise HTTPException(status_code=502, detail="Could not download that Drive file")
    record = _live_tutor_material_record(
        name=downloaded["name"],
        kind="drive",
        text=downloaded["text"],
    )
    try:
        from lucidpie.live_tutor import build_materials_context
    except ImportError:
        from live_tutor import build_materials_context  # type: ignore
    context = build_materials_context([record])
    return JSONResponse(
        {
            "materials": [
                {
                    "id": record["id"],
                    "name": record["name"],
                    "kind": record["kind"],
                    "badge": record["badge"],
                    "text_excerpt": record["text_excerpt"],
                    "chars": record["chars"],
                }
            ],
            "context": context,
        }
    )


def _openai_tts_available() -> bool:
    try:
        from lucidpie.production_config import OPENAI_API_KEY
    except Exception:
        OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    return bool(OPENAI_API_KEY)


def _kokoro_status() -> dict:
    """Safe status probe — never loads Kokoro weights at import/boot."""
    try:
        from lucidpie.kokoro_tts import status as kokoro_status

        return kokoro_status()
    except Exception as exc:  # noqa: BLE001
        return {
            "requested": False,
            "available": False,
            "detail": f"unavailable:{exc}",
            "voices": [],
            "tutors": {"graham": "am_puck", "ginger": "af_heart"},
        }


def _map_tutor_to_openai_voice(voice: str) -> str:
    """Map Graham/Ginger (or Kokoro ids) onto OpenAI neural voices when Kokoro is off."""
    v = (voice or "").strip().lower()
    if v in ("graham", "am_puck", "onyx", "echo"):
        return "onyx"
    if v in ("ginger", "af_heart", "nova", "shimmer"):
        return "nova"
    allowed = {"nova", "shimmer", "echo", "onyx", "fable", "alloy", "coral", "sage"}
    return v if v in allowed else "nova"


@app.get("/api/live-tutor/tts/status")
async def live_tutor_tts_status():
    """Discover neural TTS (Kokoro-82M optional, else OpenAI). Clients fall back to speechSynthesis."""
    kokoro = _kokoro_status()
    openai_ok = _openai_tts_available()
    try:
        from lucidpie import deepinfra_tts as _di
        deepinfra_ok = _di.available()
    except Exception:  # noqa: BLE001
        deepinfra_ok = False
    if deepinfra_ok:
        return {
            "backend": "kokoro-deepinfra",
            "provider": "kokoro-deepinfra",
            "available": True,
            "voices": ["am_puck", "af_heart"],
            "tutors": {"graham": "am_puck", "ginger": "af_heart"},
            "backup": "openai" if openai_ok else "browser",
        }
    if kokoro.get("available"):
        provider = "kokoro"
        available = True
        voices = kokoro.get("voices") or ["am_puck", "af_heart"]
        model = "kokoro-82m"
    elif openai_ok:
        provider = "openai"
        available = True
        voices = ["nova", "shimmer", "echo", "onyx", "fable", "alloy", "graham", "ginger"]
        model = "gpt-4o-mini-tts"
    else:
        provider = "none"
        available = False
        voices = []
        model = None
    return JSONResponse(
        {
            "available": available,
            "provider": provider,
            "fallback": "browser_speech_synthesis",
            "voices": voices,
            "tutors": {"graham": "am_puck", "ginger": "af_heart"},
            "model": model,
            "kokoro": kokoro,
            "openai": {"available": openai_ok},
        }
    )


async def _sample_tts(request: Request):
    """Voice for a sample lesson played by a visitor: recorded once, then served from disk."""
    from lucidpie import sample_lessons as sl

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        raise HTTPException(status_code=401, detail="Authentication required")
    text = str(body.get("text") or "").strip()[:1200]
    if not text or not sl.text_is_sample(text):
        raise HTTPException(status_code=401, detail="Authentication required")
    voice = "ginger" if str(body.get("voice") or body.get("tutor") or "").lower().startswith("ginger") else "graham"
    pace = str(body.get("pace") or "natural").strip().lower()
    if pace not in ("slow", "natural", "fast"):
        pace = "natural"
    hit = sl.cached_audio(text, voice, pace)
    if not hit:
        from lucidpie import deepinfra_tts

        if not deepinfra_tts.available() or not sl.may_record_new():
            raise HTTPException(status_code=503, detail="Voice busy, try again soon")
        speed = {"slow": 0.86, "natural": 1.0, "fast": 1.14}[pace]
        got = await asyncio.to_thread(deepinfra_tts.synthesize, text, voice, speed, "mp3", min(20.0, 8.0 + len(text) / 60.0))
        if not got:
            got = await asyncio.to_thread(deepinfra_tts.synthesize, text, voice, speed, "mp3", 24.0, True)
        if not got:
            raise HTTPException(status_code=503, detail="Voice busy, try again soon")
        audio, _media, words = got
        sl.store_audio(text, voice, pace, audio, words)
        hit = (audio, "audio/mpeg", words)
    audio, media, words = hit
    headers = {
        "Cache-Control": "no-store",
        "X-LucidPie-TTS-Provider": "kokoro-deepinfra",
        "Access-Control-Expose-Headers": "X-LucidPie-Words, X-LucidPie-TTS-Provider",
    }
    if words:
        from lucidpie import deepinfra_tts

        headers["X-LucidPie-Words"] = deepinfra_tts.words_header(words)
    return Response(content=audio, media_type=media, headers=headers)


@app.get("/api/live-tutor/samples")
async def live_tutor_samples():
    """Example lessons a visitor can watch without an account."""
    from lucidpie import sample_lessons as sl

    return {"samples": [s for s in sl.listing() if s["ready"]]}


@app.post("/api/live-tutor/samples/{sample_id}/stream")
async def live_tutor_sample_stream(sample_id: str):
    """Replays a saved sample lesson as the same events the live tutor streams (no account, no AI cost)."""
    from lucidpie import sample_lessons as sl

    evs = sl.frames(sample_id)
    if not evs:
        raise HTTPException(status_code=404, detail="No such sample")

    async def gen():
        for ev in evs:
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            await asyncio.sleep(0.12)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.post("/api/admin/samples/{sample_id}")
async def admin_save_sample(sample_id: str, request: Request, authorization: Optional[str] = Header(None)):
    """Owner only: save a lesson the live tutor just taught as the sample visitors can watch."""
    _eval_admin(authorization)
    from lucidpie import sample_lessons as sl

    body = await request.json()
    try:
        return sl.save(sample_id, body.get("steps") or [], title=str(body.get("title") or "")[:120])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/live-tutor/tts")
async def live_tutor_tts(
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Synthesize spoken lecture narration audio.

    Prefers optional Kokoro-82M when LUCIDPIE_TTS_BACKEND=kokoro and weights are
    installed; otherwise OpenAI TTS when keyed. Clients fall back to
    speechSynthesis when neither is available.

    Body JSON: { "text": str, "voice"?: "graham"|"ginger"|openai-voice, "speed"?: float, "tutor"?: str }
    Speaks the conversational `narration` script — not board shorthand.
    """
    # The greeting lines and sample lessons are recorded once and served from disk to everyone (instant, and
    # never at the mercy of a slow voice call on page load). Visitors without an account get only these.
    try:
        _peek = await request.json()
    except Exception:  # noqa: BLE001
        _peek = {}
    from lucidpie import sample_lessons as _sl

    if _sl.is_fixed_line(str((_peek or {}).get("text") or "")):
        return await _sample_tts(request)
    if not authorization or not authorization.startswith("Bearer "):
        return await _sample_tts(request)
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    usage_meter.set_user(payload["user_id"])  # voice minutes are metered to this user
    # Voice is the biggest cost: stop it once the account is past its weekly cost safety cap.
    _tts_state = usage_meter.check(payload["user_id"], lp_plans.plan_for_user(payload["user_id"]))
    if _tts_state.get("reason") == "cost":
        return JSONResponse(dict(_tts_state, error="limit_reached"), status_code=429)

    body = await request.json()
    text = (body.get("text") or body.get("narration") or body.get("say") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="text is required")
    # Keep requests lecture-beat sized
    text = text[:1200]
    voice_raw = (body.get("voice") or body.get("tutor") or "graham").strip().lower()
    try:
        speed = float(body.get("speed") or 1.0)
    except (TypeError, ValueError):
        speed = 1.0
    speed = max(0.5, min(2.0, speed))
    # Pace is made by the voice itself (the browser plays at 1.0x; stretching speech made it warble).
    pace = str(body.get("pace") or "natural").strip().lower()
    if pace not in ("slow", "natural", "fast"):
        pace = "natural"
    tts1_speed = {"slow": 0.86, "natural": 1.0, "fast": 1.14}[pace] * speed
    tutor_name = "Ginger" if voice_raw.startswith("ginger") else "Graham"
    pace_line = {
        "slow": "Speak slowly and deliberately, with a short pause between ideas.",
        "natural": "Speak at a relaxed, natural teaching pace, never rushed.",
        "fast": "Speak briskly but clearly, without dropping words.",
    }[pace]
    tts_instructions = (
        f"You are {tutor_name}, a warm, encouraging tutor explaining at a whiteboard. "
        "Sound like a real person talking to one student: clear, friendly and steady. "
        + pace_line
    )

    # --- Optional Kokoro-82M (lazy; never crashes startup) ---
    kokoro = _kokoro_status()
    if kokoro.get("requested"):
        try:
            from lucidpie.kokoro_tts import synthesize as kokoro_synthesize

            def _kokoro() -> Optional[bytes]:
                return kokoro_synthesize(text, voice=voice_raw, speed=tts1_speed)

            audio = await asyncio.to_thread(_kokoro)
            if audio:
                return Response(
                    content=audio,
                    media_type="audio/wav",
                    headers={
                        "Cache-Control": "no-store",
                        "X-LucidPie-TTS-Provider": "kokoro",
                        "X-LucidPie-TTS-Voice": voice_raw,
                    },
                )
        except Exception as exc:  # noqa: BLE001
            print(f"[tts] Kokoro unavailable, falling back: {exc}")

    # --- Graham (Puck) / Ginger (Heart) through DeepInfra's hosted Kokoro: real word timings ---
    try:
        from lucidpie import deepinfra_tts

        if deepinfra_tts.available():
            # Graham/Ginger's own voice first, every time: a slow or dropped DeepInfra call is retried
            # once (with more time for long sentences) before the different-sounding backup voice is used.
            di_timeout = min(20.0, 8.0 + len(text) / 60.0)
            # Owner only: try a pitch (semitones) before choosing it for a tutor.
            _pitch = None
            _pauses = None
            _fx = None
            _lift = None
            _mirror = None
            _express = None
            if any(body.get(k) is not None for k in ("pitch", "pauses", "fx", "lift", "mirror", "express")):
                _admins = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}
                if str(payload.get("email") or "").lower() in _admins:
                    try:
                        if body.get("pitch") is not None:
                            _pitch = max(-6.0, min(6.0, float(body.get("pitch"))))
                        if body.get("express") is not None:
                            _express = max(1.0, min(2.5, float(body.get("express"))))
                        if body.get("mirror") is not None:
                            _mv = str(body.get("mirror_voice") or "af_heart")
                            _mirror = (_mv, max(0.0, min(1.5, float(body.get("mirror")))))
                        if body.get("lift") is not None:
                            _lift = max(0.0, min(5.0, float(body.get("lift"))))
                        if body.get("fx") is not None:
                            _fx = [str(x) for x in list(body.get("fx"))[:4]]
                        if body.get("pauses") is not None:
                            _pa = list(body.get("pauses"))[:2]
                            _pauses = (max(0, min(1500, int(_pa[0]))), max(0, min(800, int(_pa[1]))))
                    except (TypeError, ValueError, IndexError):
                        _pitch, _pauses, _fx, _lift, _mirror, _express = None, None, None, None, None, None
            got = await asyncio.to_thread(
                deepinfra_tts.synthesize, text, voice_raw, tts1_speed, "mp3", di_timeout, False, _pitch, _pauses, _fx, _lift, _mirror, _express
            )
            if not got:
                print("[tts] DeepInfra attempt 1 failed; retrying once")
                got = await asyncio.to_thread(
                    deepinfra_tts.synthesize, text, voice_raw, tts1_speed, "mp3", di_timeout + 4.0, True, _pitch, _pauses, _fx, _lift, _mirror, _express
                )
            if got:
                audio, media, words = got
                headers = {
                    "Cache-Control": "no-store",
                    "X-LucidPie-TTS-Provider": "kokoro-deepinfra",
                    "X-LucidPie-TTS-Voice": deepinfra_tts.voice_for(voice_raw),
                    "Access-Control-Expose-Headers": "X-LucidPie-Words, X-LucidPie-TTS-Provider",
                }
                if words:
                    headers["X-LucidPie-Words"] = deepinfra_tts.words_header(words)
                return Response(content=audio, media_type=media, headers=headers)
            print("[tts] DeepInfra voice unavailable for this sentence; using the backup voice")
    except Exception as exc:  # noqa: BLE001
        print(f"[tts] DeepInfra error, using the backup voice: {exc}")

    # --- Same voices from a second host (Kokoro on Together AI), when configured ---
    try:
        from lucidpie import deepinfra_tts as _dt

        if _dt.backup_available():
            got = await asyncio.to_thread(_dt.synthesize_backup, text, voice_raw, tts1_speed)
            if got:
                return Response(content=got[0], media_type=got[1], headers={
                    "Cache-Control": "no-store",
                    "X-LucidPie-TTS-Provider": "kokoro-together",
                    "X-LucidPie-TTS-Voice": _dt.voice_for(voice_raw),
                    "Access-Control-Expose-Headers": "X-LucidPie-Words, X-LucidPie-TTS-Provider",
                })
    except Exception as exc:  # noqa: BLE001
        print(f"[tts] backup Kokoro host error: {exc}")

    # --- OpenAI neural TTS fallback (OpenAI retires these speech models on January 6, 2027) ---
    if datetime.now(timezone.utc).date() >= date(2027, 1, 6):
        return JSONResponse(status_code=503, content={"detail": "Voice busy, try again soon"})
    if not _openai_tts_available():
        return JSONResponse(
            status_code=503,
            content={
                "detail": "Neural TTS not configured",
                "fallback": "browser_speech_synthesis",
                "kokoro": kokoro,
            },
        )

    openai_voice = _map_tutor_to_openai_voice(voice_raw)

    try:
        from openai import OpenAI
        from lucidpie.production_config import OPENAI_API_KEY
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"TTS unavailable: {e}")

    def _synthesize() -> bytes:
        client = OpenAI(api_key=OPENAI_API_KEY)
        # Prefer mini TTS when available; fall back to tts-1
        last_err = None
        for model in ("gpt-4o-mini-tts", "tts-1"):
            try:
                kwargs: Dict[str, Any] = {
                    "model": model,
                    "voice": openai_voice,
                    "input": text,
                }
                # tts-1 takes a speed; gpt-4o-mini-tts ignores speed but follows spoken instructions.
                if model.startswith("tts-"):
                    kwargs["speed"] = tts1_speed
                else:
                    kwargs["instructions"] = tts_instructions
                result = client.audio.speech.create(**kwargs)
                if hasattr(result, "content") and isinstance(result.content, (bytes, bytearray)):
                    return bytes(result.content)
                if hasattr(result, "read"):
                    return result.read()
                # SDK may return a stream-like object
                if hasattr(result, "iter_bytes"):
                    return b"".join(result.iter_bytes())
                return bytes(result)
            except Exception as err:  # noqa: BLE001
                last_err = err
                continue
        raise RuntimeError(str(last_err) if last_err else "TTS failed")

    try:
        audio = await asyncio.to_thread(_synthesize)
    except Exception as e:
        return JSONResponse(
            status_code=503,
            content={
                "detail": f"TTS failed: {e}",
                "fallback": "browser_speech_synthesis",
            },
        )

    return Response(
        content=audio,
        media_type="audio/mpeg",
        headers={
            "Cache-Control": "no-store",
            "X-LucidPie-TTS-Provider": "openai",
            "X-LucidPie-TTS-Voice": openai_voice,
        },
    )


@app.get("/api/live-tutor/illustration-status")
async def live_tutor_illustration_status():
    """Is the live tutor able to make real illustrations? (provider name only; never a key)."""
    try:
        from lucidpie import sketch_service as ss, sketch_pipeline as sp, sketch_trace as st  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_service as ss, sketch_pipeline as sp, sketch_trace as st  # type: ignore
    d = ss._ensure_cache_dir()
    writable = False
    try:
        probe = d / ".write_probe"
        probe.write_text("ok")
        probe.unlink()
        writable = True
    except Exception:  # noqa: BLE001
        pass
    return {
        "image_provider": ss.image_gen_provider(),
        "image_model": (ss.openai_image_models() or [None])[0] if ss.image_gen_provider() == "openai" else None,
        "image_models_tried": ss.openai_image_models() if ss.image_gen_provider() == "openai" else [],
        "image_models_refused": sorted(getattr(ss, "_REFUSED_MODELS", {}).keys()),
        "last_image_error": getattr(ss, "LAST_ERROR", ""),
        "cache_dir": str(d),
        "cache_dir_from_env": bool(os.getenv("LUCIDPIE_SKETCH_CACHE_DIR")),
        "cache_writable": writable,
        "cached_images": len([f for f in d.glob("img_*.*") if f.stem.count("_") == 1]),
        "reveal_tracer": st.available(),
        "style_version": ss.style_version(),
        "recent_attempts": sp.RECENT[:10],
    }


_STYLE_LAB_USES: Dict[str, List[float]] = {}


def _style_modules():
    try:
        from lucidpie import sketch_pipeline as sp, sketch_service as ss  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_pipeline as sp  # type: ignore
        import sketch_service as ss  # type: ignore
    return sp, ss


def _style_lab_take(current_user: dict) -> None:
    import time as _time

    uid = str((current_user or {}).get("id") or (current_user or {}).get("sub") or (current_user or {}).get("email") or "user")
    now = _time.time()
    uses = [t for t in _STYLE_LAB_USES.get(uid, []) if now - t < 3600]
    if len(uses) >= 40:
        raise HTTPException(status_code=429, detail="style lab limit reached (40 drawings per hour)")
    uses.append(now)
    _STYLE_LAB_USES[uid] = uses


def _openai_client():
    try:
        from openai import OpenAI

        return OpenAI(api_key=os.getenv("OPENAI_API_KEY")) if os.getenv("OPENAI_API_KEY") else None
    except Exception:  # noqa: BLE001
        return None


@app.get("/live-tutor/style-lab")
async def live_tutor_style_lab_page():
    html_path = _static_dir / "style-lab.html"
    html = html_path.read_text(encoding="utf-8") if html_path.exists() else "<h1>style-lab.html missing</h1>"
    return HTMLResponse(content=html, headers={"Cache-Control": "no-cache, no-store, must-revalidate, max-age=0"})


@app.get("/api/live-tutor/style-lab")
async def live_tutor_style_lab(subject: str = ""):
    """Every candidate house style with its drawing of each reference subject (null until drawn)."""
    sp, ss = _style_modules()
    subjects = [subject[:120]] if subject else list(ss.STYLE_LAB_SUBJECTS)
    out = []
    for sid, c in ss.STYLE_CANDIDATES.items():
        imgs = []
        for subj in subjects:
            key = sp.image_key(subj, sid)
            ready = bool(sp._cache_get(key) and ss.image_path(key))
            imgs.append({"subject": subj, "url": f"/api/live-tutor/sketch-image/{key}.png" if ready else None})
        out.append({"id": sid, "name": c["name"], "blurb": c["blurb"], "images": imgs})
    return {"active": ss.active_style_id(), "candidates": out}


@app.post("/api/live-tutor/style-lab/draw")
async def live_tutor_style_lab_draw(request: Request, current_user: dict = Depends(get_current_user)):
    """Draw one subject in one candidate style (signed in, rate-limited). Cached like lesson pictures."""
    from starlette.concurrency import run_in_threadpool

    sp, ss = _style_modules()
    body = await request.json()
    sid = str(body.get("style") or "")
    subject = str(body.get("subject") or "").strip()[:120]
    if sid not in ss.STYLE_CANDIDATES or not subject:
        raise HTTPException(status_code=400, detail="style and subject are required")
    key = sp.image_key(subject, sid)
    if not (sp._cache_get(key) and ss.image_path(key)):
        _style_lab_take(current_user)
        rep: Dict[str, Any] = {}
        out = await run_in_threadpool(lambda: sp.resolve(subject, subject, client=_openai_client(), model="gpt-4o-mini",
                                                         report=rep, style_id=sid))
        if not out:
            raise HTTPException(status_code=502, detail=f"drawing failed: {getattr(ss, 'LAST_ERROR', '') or rep.get('image')}")
    return {"style": sid, "subject": subject, "url": f"/api/live-tutor/sketch-image/{key}.png"}


@app.post("/api/live-tutor/style-lab/choose")
async def live_tutor_style_lab_choose(request: Request, current_user: dict = Depends(get_current_user)):
    """Make a candidate the house style for every new lesson picture (stored on the persistent disk)."""
    _, ss = _style_modules()
    body = await request.json()
    try:
        sid = ss.set_active_style(str(body.get("style") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _logging.getLogger("lucidpie.live_tutor").info("house illustration style set to %s", sid)
    return {"active": sid}


@app.post("/api/live-tutor/style-preview")
async def live_tutor_style_preview(request: Request, current_user: dict = Depends(get_current_user)):
    """Signed-in style lab: draw one illustration with a candidate style wording (and optional model /
    quality) so the house style can be tuned against the reference demos without a deploy per try.
    Rate-limited per user; images land in the normal cache and are viewed via /sketch-image/<key>.png."""
    import hashlib as _hashlib
    import time as _time

    from starlette.concurrency import run_in_threadpool

    try:
        from lucidpie import sketch_service as ss  # type: ignore
    except Exception:  # noqa: BLE001
        import sketch_service as ss  # type: ignore
    uid = str((current_user or {}).get("id") or (current_user or {}).get("sub") or (current_user or {}).get("email") or "user")
    now = _time.time()
    uses = [t for t in _STYLE_LAB_USES.get(uid, []) if now - t < 3600]
    if len(uses) >= 30:
        raise HTTPException(status_code=429, detail="style lab limit reached (30 per hour)")
    body = await request.json()
    subject = str(body.get("subject") or "plant vs animal cell")[:120]
    style = body.get("style")
    base = body.get("base")
    model = str(body.get("model") or "").strip()
    quality = str(body.get("quality") or "").strip()
    template = str(base) if base else ss.NOTEBOOK_SKETCH_PROMPT_TEMPLATE.replace("{style}{people}{simpler}", "")
    prompt = template.replace("{subject}", subject) + (str(style) if style is not None else ss.STYLE_CANDIDATES[ss.active_style_id()]["lock"])
    uses.append(now)
    _STYLE_LAB_USES[uid] = uses
    old_env = (os.environ.get("OPENAI_IMAGE_MODEL"), os.environ.get("OPENAI_IMAGE_QUALITY"))

    def run():
        if model:
            os.environ["OPENAI_IMAGE_MODEL"] = model
        if quality:
            os.environ["OPENAI_IMAGE_QUALITY"] = quality
        try:
            return ss._generate_openai_image(prompt)
        finally:
            for k, v in (("OPENAI_IMAGE_MODEL", old_env[0]), ("OPENAI_IMAGE_QUALITY", old_env[1])):
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    t0 = _time.time()
    try:
        img = await run_in_threadpool(run)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"image API: {str(exc)[:300]}")
    if not img:
        raise HTTPException(status_code=502, detail="no image returned")
    key = _hashlib.sha256((prompt + "|" + model + "|" + quality).encode()).hexdigest()[:24]
    ss.save_image(key, img)
    return {"url": f"/api/live-tutor/sketch-image/{key}.png", "key": key, "seconds": round(_time.time() - t0, 1),
            "prompt": prompt}


@app.get("/api/live-tutor/sketch-image/{name}")
async def live_tutor_sketch_image(name: str):
    """A cached generated illustration (PNG on the persistent sketch-cache disk). Same-origin, so the board
    canvas can paint it without tainting (no data URLs, no getImageData)."""
    from fastapi.responses import FileResponse

    try:
        from lucidpie.sketch_service import color_path, cut_path, image_path, ink_path  # type: ignore
    except Exception:  # noqa: BLE001
        from sketch_service import color_path, cut_path, image_path, ink_path  # type: ignore
    key = name[:-4] if name.endswith(".png") else name
    # <key>-c0.png .. -c3.png: the colour groups (lightest first) the board colours in one at a time.
    import re as _re
    m_c = _re.match(r"^(.+)-c([0-9])$", key)
    # <key>-ink.png: the line-art layer the pen draws first (sketch), before the colour is brushed in.
    # <key>-cut.png: the colour image with its paper made transparent (sits on the ruled page).
    if m_c:
        path = color_path(m_c.group(1), int(m_c.group(2)))
    elif key.endswith("-ink"):
        path = ink_path(key[:-4])
    elif key.endswith("-cut"):
        path = cut_path(key[:-4])
    else:
        path = image_path(key)
    if path is None:
        raise HTTPException(status_code=404, detail="illustration not found")
    # Library pictures are stored as WebP now (older ones are still PNG); the address keeps ".png" so saved
    # lessons and links keep working, and the real type is sent so every browser reads it right.
    media = "image/webp" if str(path).endswith(".webp") else "image/png"
    return FileResponse(str(path), media_type=media, headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.post("/api/live-tutor/sketch")
@app.post("/api/sketch")
async def live_tutor_sketch(
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Resolve a notebook sketch into sequential stroke JSON (cache-first).

    Body JSON:
      {
        "subject": str,                 # what to sketch
        "force_refresh": bool = false,  # bypass cache
        "allow_generate": bool = true   # try image API when keyed
      }

    Returns compact stroke payload for the iOS-safe <canvas> renderer.
    Never crashes when image-gen keys are missing — falls back to procedural strokes.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    token = authorization.replace("Bearer ", "")
    payload = verify_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    subject = (body.get("subject") or body.get("sketch_subject") or body.get("query") or "").strip()
    if not subject:
        raise HTTPException(status_code=400, detail="subject is required")
    force_refresh = bool(body.get("force_refresh") or body.get("refresh") or False)
    allow_generate = body.get("allow_generate")
    if allow_generate is None:
        allow_generate = True

    try:
        from lucidpie.sketch_service import (
            STYLE_VERSION,
            image_gen_provider,
            resolve_notebook_sketch,
        )
    except ImportError:
        from sketch_service import (  # type: ignore
            STYLE_VERSION,
            image_gen_provider,
            resolve_notebook_sketch,
        )

    sketch = resolve_notebook_sketch(
        subject,
        force_refresh=force_refresh,
        allow_generate=bool(allow_generate),
    )
    return JSONResponse(
        {
            "ok": True,
            "style_version": sketch.get("style_version") or STYLE_VERSION,
            "provider_available": image_gen_provider(),
            "sketch": sketch,
        }
    )


@app.get("/api/live-tutor/schema")
async def live_tutor_schema():
    """Return the public Live Tutor step schema for web + mobile clients."""
    return JSONResponse(
        {
            "version": 7,
            "endpoint": "POST /api/live-tutor/stream",
            "materials": "POST /api/live-tutor/materials",
            "sketch": "POST /api/live-tutor/sketch (alias POST /api/sketch)",
            "protocol": "SSE (text/event-stream)",
            "events": ["status", "step", "done", "error"],
            "draw_modes": ["draw_vector", "draw_notebook_sketch"],
            "tts": {
                "status": "GET /api/live-tutor/tts/status",
                "synthesize": "POST /api/live-tutor/tts",
                "fallback": "browser_speech_synthesis",
                "providers": ["kokoro", "openai", "browser_speech_synthesis"],
                "tutors": {"graham": "am_puck", "ginger": "af_heart"},
                "speeds": {"slow": 0.78, "natural": 0.90, "fast": 1.08},
                "env": {
                    "LUCIDPIE_TTS_BACKEND": "Set to 'kokoro' to enable Kokoro-82M (optional; lazy-loaded)",
                    "KOKORO_MODEL_PATH": "Path to kokoro-v1.0.onnx when using kokoro-onnx",
                    "KOKORO_VOICES_PATH": "Path to voices-v1.0.bin when using kokoro-onnx",
                },
            },
            "sketch_env": {
                "OPENAI_API_KEY": "Preferred image generation (gpt-image / images API)",
                "OPENAI_IMAGE_MODEL": "Optional OpenAI image model override",
                "GEMINI_API_KEY": "Optional Gemini image generation",
                "GOOGLE_API_KEY": "Alternate Gemini key",
                "XAI_API_KEY": "Optional xAI / Grok image generation",
                "LUCIDPIE_SKETCH_CACHE_DIR": "Optional persistent sketch cache path (default data/sketch_cache)",
            },
            "marker_colors": ["ink", "blue", "red", "green", "purple", "orange", "teal"],
            "marker_semantics": {
                "ink": "student main ink / setup",
                "blue": "worked steps",
                "red": "key formulas / watch-outs",
                "green": "checks / tips",
                "purple": "labels",
                "orange": "callouts",
                "teal": "secondary diagram accents",
            },
            "step": {
                "narration": "string — spoken teacher script (warm, conversational). What TTS speaks. NOT board lines.",
                "say": "string — short UI caption under the board (not a speech dump)",
                "color": "optional MarkerColor — default for this step",
                "draw": "draw_vector (default) | draw_notebook_sketch — hybrid whiteboard mode for this beat",
                "sketch_subject": "string — required when draw=draw_notebook_sketch; subject for cached/generated notebook sketch",
                "notebook_sketch": "optional server-attached stroke JSON (ink then color sweeps; iOS-safe canvas playback)",
                "lines": "Array of string | {text, color?} — concise board shorthand ONLY; markup *circle* _underline_ ~strike~ ==highlight==",
                "diagram": {
                    "nullable": True,
                    "types": ["tree", "flow", "axes_curve", "sketch"],
                    "color": "optional MarkerColor",
                    "note": "When draw=draw_notebook_sketch, diagram/arrows/lines are vector overlays after the sketch base",
                    "sketch": {
                        "box": "[x,y,w,h] — board box; item coords are 0–100 inside the box",
                        "items": "array of primitives",
                        "item_types": [
                            "ellipse",
                            "circle",
                            "curve",
                            "polygon",
                            "rect",
                            "line",
                            "dashed",
                            "arrow",
                            "axes",
                            "bar",
                            "dot",
                            "label",
                        ],
                        "tints": [
                            "pink",
                            "blue",
                            "green",
                            "yellow",
                            "purple",
                            "orange",
                            "teal",
                            "ochre",
                            "slate",
                            "olive",
                            "terra",
                            "charcoal",
                            "cobalt",
                            "amber",
                        ],
                        "c_aliases": ["ink", "accent", "teal"],
                    },
                },
                "arrows": "optional absolute sketch arrows (rare; prefer diagrams); may include color",
                "new_page": "boolean — clear board before this step (Page 2 sketch after Page 1 notes)",
                "citations": {
                    "nullable": True,
                    "items": {
                        "file": "string — uploaded material filename",
                        "kind": "optional pdf|img|doc|link|note|drive",
                        "at": "optional page/slide/problem reference",
                        "step": "optional problem index",
                    },
                },
                "check_in": {
                    "nullable": True,
                    "prompt": "string — natural mid-lesson question (no jargon labels)",
                    "choices": "optional string[] — quick taps",
                    "answer": "optional string — preferred choice for gentle feedback",
                    "hint": "optional string — shown after an answer",
                    "client_ui": "Always pair with a one-tap 'Skip — just keep teaching' control",
                },
            },
            "docs": "/docs/LIVE_TUTOR_API.md",
        }
    )


# Mount static files if they exist (but not root, we handle that separately)
static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    # Only mount sub-paths, not root
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


def run_server(host: str = "0.0.0.0", port: int = 8000, reload: bool = False):
    """Run the web server."""
    if PRODUCTION and not reload:
        # Production: optimized settings, no reload, proper timeouts
        uvicorn.run(
            "lucidpie.web_app:app",
            host=host,
            port=port,
            reload=False,
            log_level="info",
            access_log=True,
            timeout_keep_alive=30,  # Longer keep-alive for large uploads
            limit_concurrency=100,
            backlog=2048,
            timeout_graceful_shutdown=60  # Give time for ongoing requests to complete
        )
    else:
        # Development: with reload
        uvicorn.run(
            "lucidpie.web_app:app",
            host=host,
            port=port,
            reload=reload,
            timeout_keep_alive=5
        )


if __name__ == "__main__":
    run_server(reload=True)

