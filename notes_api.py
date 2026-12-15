"""
HTTP API for the LucidNotes study library.

Students bring their own material and get a note they keep. Review cards and
quiz questions are derived from that note. Asking the tutor about one section
is a separate handoff to /live-tutor.
"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from lucidpie.auth import use_credit, verify_token
from lucidpie.database import (
    _generations_lock,
    create_generation,
    get_generation_by_session_id,
    get_user_generations,
    save_generations,
    update_generation,
)
from lucidpie.notes_studio import (
    compose_note_document,
    matches_query,
    note_to_markdown,
    public_note_card,
    review_from_note,
    section_context,
    try_openai_note,
)
from lucidpie.production_config import UPLOAD_DIR

router = APIRouter()

_ALLOWED_SUFFIXES = {".pdf", ".docx", ".pptx", ".txt", ".md", ".markdown", ".text"}
_MAX_UPLOAD_BYTES = 20 * 1024 * 1024
_SECTION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


def _meter_bind(fn):
    try:
        from lucidpie import usage_meter

        return usage_meter.bind(fn)
    except Exception:  # noqa: BLE001
        return fn


def _user_id(authorization: Optional[str]) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    payload = verify_token(authorization.replace("Bearer ", "", 1).strip())
    if not payload or not payload.get("user_id"):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    uid = str(payload["user_id"])
    try:  # attribute this request's model calls (note organizing) to the user
        from lucidpie import usage_meter

        usage_meter.set_user(uid)
    except Exception:  # noqa: BLE001
        pass
    return uid


def _safe_filename(name: str) -> str:
    base = Path(name or "upload").name
    base = re.sub(r"[^A-Za-z0-9._ -]", "", base).strip(" .") or "upload"
    return base[:120]


def text_from_upload(filename: str, raw: bytes) -> str:
    """Extract readable text from a lecture file. Raises HTTPException on bad input."""
    if not raw:
        raise HTTPException(status_code=400, detail="That file is empty.")
    if len(raw) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="That file is too large. Try a file under 20 MB, or paste the text.")
    suffix = Path(filename or "").suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic"}:
        raise HTTPException(
            status_code=400,
            detail="Photos aren't read here. Paste the lecture text, or upload a PDF, Word, or PowerPoint file.",
        )
    if suffix not in _ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=400,
            detail="Upload a PDF, Word, PowerPoint, or text file, or paste the lecture instead.",
        )
    fd, tmp_name = tempfile.mkstemp(suffix=suffix)
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
        from lucidpie.parsers import parse_file

        parsed = parse_file(str(tmp_path))
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="Couldn't read that file. If it's a scan, paste the lecture text instead.",
        ) from exc
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass

    text = ""
    if isinstance(parsed, dict):
        if suffix in {".pptx", ".docx"}:
            chunks = []
            for section in parsed.get("sections") or []:
                if not isinstance(section, dict):
                    continue
                title = (section.get("title") or "").strip()
                body = (section.get("content") or "").strip()
                if title and body and title not in body[:80]:
                    chunks.append(f"## {title}\n{body}")
                elif body:
                    chunks.append(body)
            text = "\n\n".join(chunks).strip()
        if not text:
            text = (parsed.get("text") or "").strip()
    if len(text) < 20:
        raise HTTPException(
            status_code=400,
            detail="That file didn't contain readable text. If it's a scan, paste the lecture instead.",
        )
    return text


def _persist_upload(session_id: str, filename: str, raw: bytes) -> str:
    safe = _safe_filename(filename)
    dest_dir = UPLOAD_DIR / session_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / safe).write_bytes(raw)
    return safe


def _delete_session(user_id: str, session_id: str) -> bool:
    """Remove one generation by session id. Holds the generations lock only once."""
    with _generations_lock:
        from lucidpie.database import GENERATIONS_DB
        import json

        if not GENERATIONS_DB.exists():
            return False
        try:
            with open(GENERATIONS_DB, "r") as handle:
                generations = json.load(handle)
        except Exception:
            return False
        rows = generations.get(user_id)
        if not isinstance(rows, list):
            return False
        kept = [row for row in rows if row.get("session_id") != session_id]
        if len(kept) == len(rows):
            return False
        generations[user_id] = kept
        save_generations(generations, caller_holds_lock=True)
        return True


def _openai_client():
    try:
        from lucidpie.openai_processor import OpenAIProcessor

        processor = OpenAIProcessor()
        return getattr(processor, "client", None), getattr(processor, "model", None) or "gpt-4o-mini"
    except Exception:
        return None, "gpt-4o-mini"


async def _read_compose_request(request: Request) -> Dict[str, Any]:
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("file")
        filename = ""
        raw = b""
        if upload is not None and hasattr(upload, "read"):
            filename = getattr(upload, "filename", "") or ""
            raw = await upload.read()
        return {
            "kind": (form.get("kind") or ("upload" if raw else "paste") or "paste").strip().lower(),
            "title": (form.get("title") or "").strip(),
            "text": (form.get("text") or "").strip(),
            "filename": filename,
            "raw": raw,
        }
    try:
        body = await request.json()
    except Exception:
        body = {}
    if not isinstance(body, dict):
        body = {}
    return {
        "kind": str(body.get("kind") or "paste").strip().lower(),
        "title": str(body.get("title") or "").strip(),
        "text": str(body.get("text") or "").strip(),
        "filename": "",
        "raw": b"",
    }


@router.get("/api/notes")
async def list_notes(
    q: Optional[str] = None,
    kind: Optional[str] = None,
    authorization: Optional[str] = Header(None),
):
    """Searchable library of saved LucidNotes, newest first."""
    user_id = _user_id(authorization)
    generations = get_user_generations(user_id, include_editor_sessions=True)
    cards = []
    wanted_kind = (kind or "").strip().lower()
    for generation in generations:
        card = public_note_card(generation)
        if not card:
            continue
        if wanted_kind and wanted_kind != "all" and card["source_kind"] != wanted_kind:
            continue
        if not matches_query(card.get("haystack") or "", q or ""):
            continue
        card.pop("haystack", None)
        cards.append(card)
    cards.sort(key=lambda card: card.get("updated_at") or "", reverse=True)
    return JSONResponse({"notes": cards})


@router.post("/api/notes/compose")
async def compose_note(
    request: Request,
    authorization: Optional[str] = Header(None),
):
    """
    Organize a lecture, file, or chapter into a saved study note.
    Uses one credit, same as other note generation. Review cards are saved with the note.
    """
    user_id = _user_id(authorization)
    incoming = await _read_compose_request(request)
    kind = incoming["kind"] if incoming["kind"] in {"paste", "upload", "chapter"} else "paste"
    title = incoming["title"]
    text = incoming["text"]
    filename = incoming["filename"]
    raw = incoming["raw"]

    if raw:
        text = text_from_upload(filename, raw)
        kind = "upload"
    elif kind == "chapter":
        if not title and not text:
            raise HTTPException(status_code=400, detail="Name the chapter, or paste some of it.")
        if not text:
            text = title
    elif not text:
        raise HTTPException(status_code=400, detail="Paste a lecture, notes, or a chapter first.")

    # Plus and Pro organize notes without credits (fair use: it still counts toward the weekly cost safety cap).
    try:
        from lucidpie import plans as lp_plans, usage_meter

        _plan = lp_plans.plan_for_user(user_id)
        _paid = _plan["id"] != "free"
        if _paid and usage_meter.check(user_id, _plan).get("reason") == "cost":
            raise HTTPException(status_code=429, detail="You've reached this week's fair-use limit. It resets with your weekly questions (see Settings).")
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        _paid = False
    if not _paid and not use_credit(user_id):
        raise HTTPException(
            status_code=402,
            detail="You're out of note credits. Upgrade to Plus for unlimited note organizing.",
        )

    source_label = _safe_filename(filename) if filename else ""
    client, model = _openai_client()
    loop = asyncio.get_event_loop()

    def _build() -> Dict[str, Any]:
        ai_note = try_openai_note(client, model, kind, title, text, source_label)
        if ai_note:
            return ai_note
        return compose_note_document(kind, title, text, source_label)

    try:
        note = await loop.run_in_executor(None, _meter_bind(_build))
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Couldn't organize that into a note. Try again.") from exc

    session_id = str(uuid.uuid4())
    stored_name = ""
    if raw and filename:
        try:
            stored_name = _persist_upload(session_id, filename, raw)
            note["source_label"] = stored_name
        except Exception:
            stored_name = ""
    markdown = note_to_markdown(note)
    review = review_from_note(note)
    create_generation(
        user_id=user_id,
        title=note["title"],
        files=[stored_name] if stored_name else [],
        max_pages=1,
        output_file="",
        session_id=session_id,
        is_optimal=False,
        latex_content=markdown,
        file_metadata=[{"filename": stored_name, "source_kind": kind}] if stored_name else [],
        source="editor",
    )
    update_generation(
        user_id,
        session_id,
        {
            "studio_note": note,
            "studio_review": review,
            "source_kind": note["source_kind"],
            "title": note["title"],
        },
    )
    return JSONResponse(
        {
            "session_id": session_id,
            "note": note,
            "review": review,
            "title": note["title"],
        }
    )


def _load_owned(user_id: str, session_id: str) -> Dict[str, Any]:
    generation = get_generation_by_session_id(user_id, session_id)
    if not generation:
        raise HTTPException(status_code=404, detail="Note not found")
    return generation


@router.get("/api/notes/{session_id}")
async def get_note(
    session_id: str,
    authorization: Optional[str] = Header(None),
):
    user_id = _user_id(authorization)
    generation = _load_owned(user_id, session_id)
    studio = generation.get("studio_note") if isinstance(generation.get("studio_note"), dict) else None
    review = generation.get("studio_review") if isinstance(generation.get("studio_review"), dict) else None
    if studio and not (review and review.get("flashcards")):
        review = review_from_note(studio)
        try:
            update_generation(user_id, session_id, {"studio_review": review})
        except Exception:
            pass
    return JSONResponse(
        {
            "session_id": session_id,
            "title": (studio or {}).get("title") or generation.get("title") or "LucidNotes",
            "note": studio,
            "review": review or {"flashcards": [], "quiz": []},
            "classic": studio is None,
            "content": generation.get("latex_content") or "",
            "source_kind": (studio or {}).get("source_kind") or generation.get("source_kind"),
            "updated_at": generation.get("updated_at") or generation.get("created_at"),
        }
    )


@router.get("/api/notes/{session_id}/sections/{section_id}")
async def get_note_section(
    session_id: str,
    section_id: str,
    authorization: Optional[str] = Header(None),
):
    """Context for the Live Tutor: one section of a saved note."""
    if not _SECTION_ID_RE.match(section_id or ""):
        raise HTTPException(status_code=404, detail="Section not found")
    user_id = _user_id(authorization)
    generation = _load_owned(user_id, session_id)
    studio = generation.get("studio_note")
    if not isinstance(studio, dict):
        raise HTTPException(status_code=404, detail="Section not found")
    context = section_context(studio, section_id)
    if not context:
        raise HTTPException(status_code=404, detail="Section not found")
    from lucidpie.notes_studio import section_by_id

    section = section_by_id(studio, section_id) or {}
    heading = section.get("heading") or "this section"
    return JSONResponse(
        {
            "session_id": session_id,
            "section_id": section_id,
            "heading": heading,
            "context": context,
            "question": f"Explain this part of my notes: {heading}",
        }
    )


@router.post("/api/notes/{session_id}/review")
async def rebuild_review(
    session_id: str,
    authorization: Optional[str] = Header(None),
):
    """Rebuild flashcards and the quiz from the saved note. Does not spend a credit."""
    user_id = _user_id(authorization)
    generation = _load_owned(user_id, session_id)
    studio = generation.get("studio_note")
    if not isinstance(studio, dict):
        raise HTTPException(status_code=400, detail="Open this note in the classic editor to study it as a document.")
    review = review_from_note(studio)
    update_generation(user_id, session_id, {"studio_review": review})
    return JSONResponse({"session_id": session_id, "review": review})


@router.patch("/api/notes/{session_id}")
async def rename_note(
    session_id: str,
    request: Request,
    authorization: Optional[str] = Header(None),
):
    user_id = _user_id(authorization)
    generation = _load_owned(user_id, session_id)
    try:
        body = await request.json()
    except Exception:
        body = {}
    title = str((body or {}).get("title") or "").replace("\n", " ").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Title is required")
    title = title[:80]
    updates: Dict[str, Any] = {"title": title}
    studio = generation.get("studio_note")
    if isinstance(studio, dict):
        studio = dict(studio)
        studio["title"] = title
        updates["studio_note"] = studio
        updates["latex_content"] = note_to_markdown(studio)
        updates["studio_review"] = review_from_note(studio)
    update_generation(user_id, session_id, updates)
    return JSONResponse({"session_id": session_id, "title": title})


@router.delete("/api/notes/{session_id}")
async def delete_note(
    session_id: str,
    authorization: Optional[str] = Header(None),
):
    user_id = _user_id(authorization)
    if not _delete_session(user_id, session_id):
        raise HTTPException(status_code=404, detail="Note not found")
    return JSONResponse({"status": "deleted", "session_id": session_id})
