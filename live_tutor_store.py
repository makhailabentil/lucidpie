"""Server-side Live Tutor profile: courses, learning style, Brownie Points, session notes.

JSON file under lucidpie/data (same pattern as the rest of the app). Render's disk is
ephemeral unless a persistent disk is mounted on the data directory; the API is still
the source of truth rather than browser localStorage.
"""

from __future__ import annotations

import json
import os
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from lucidpie.database import DB_DIR

DB_PATH = Path(os.environ.get("LUCIDPIE_LIVE_TUTOR_DB") or (DB_DIR / "live_tutor.json"))
_lock = threading.Lock()

_MAX_COURSES = 40
_MAX_SESSIONS = 1000  # every lesson is kept, like chatbot history
_MAX_LOG = 24
_MAX_NOTES = 80000
_MAX_STEPS = 240
_AWARD_CAP = 40
_SUBJECT_COLORS = {"none", "red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "gray"}
_OLD_SUBJECT_COLORS = {"mint": "teal", "peach": "orange", "butter": "yellow", "sky": "blue", "lavender": "purple",
                       "rose": "pink", "sage": "green", "sand": "gray"}


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _empty_user() -> Dict[str, Any]:
    return {
        "courses": [],
        "styles": {},
        "active_course_id": None,
        "brownie": {"score": 0, "log": [], "streak": 0, "last_study_date": None, "initialized": True},
        "sessions": [],
        "drive": None,
    }


def _load() -> Dict[str, Any]:
    if not DB_PATH.exists():
        return {}
    try:
        with open(DB_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(data: Dict[str, Any]) -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = DB_PATH.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, DB_PATH)


def _user(data: Dict[str, Any], user_id: str) -> Dict[str, Any]:
    row = data.get(user_id)
    if not isinstance(row, dict):
        row = _empty_user()
        data[user_id] = row
    row.setdefault("courses", [])
    row.setdefault("styles", {})
    row.setdefault("sessions", [])
    row.setdefault("deleted_courses", [])
    _purge_trash(row)
    brownie = row.get("brownie")
    if not isinstance(brownie, dict):
        row["brownie"] = _empty_user()["brownie"]
    else:
        brownie.setdefault("score", 0)
        brownie.setdefault("log", [])
        brownie.setdefault("streak", 0)
        brownie.setdefault("initialized", True)
    return row


TRASH_DAYS = 30


def _is_deleted(s: Any) -> bool:
    return isinstance(s, dict) and bool(s.get("deleted_at"))


def _purge_trash(row: Dict[str, Any]) -> None:
    """Recently deleted keeps lessons and subjects for TRASH_DAYS, then they are gone for good."""
    cutoff = (datetime.now(timezone.utc).timestamp() - TRASH_DAYS * 86400)

    def expired(item: Dict[str, Any]) -> bool:
        try:
            return datetime.fromisoformat(str(item.get("deleted_at"))).timestamp() < cutoff
        except Exception:  # noqa: BLE001
            return False

    row["sessions"] = [s for s in row["sessions"] if not (_is_deleted(s) and expired(s))]
    row["deleted_courses"] = [c for c in row["deleted_courses"] if isinstance(c, dict) and not expired(c)]


def _trash(row: Dict[str, Any]) -> Dict[str, Any]:
    sessions = sorted([s for s in row["sessions"] if _is_deleted(s)], key=lambda s: s.get("deleted_at") or "", reverse=True)
    courses = sorted(row.get("deleted_courses") or [], key=lambda c: c.get("deleted_at") or "", reverse=True)
    return {
        "days": TRASH_DAYS,
        "sessions": [dict(_session_summary(s), deleted_at=s.get("deleted_at"), deleted_with=s.get("deleted_with")) for s in sessions],
        "courses": [
            {"id": c.get("id"), "label": c.get("label"), "deleted_at": c.get("deleted_at"),
             "lessons": sum(1 for s in row["sessions"] if isinstance(s, dict) and s.get("deleted_with") == c.get("id"))}
            for c in courses
        ],
    }


def _public_brownie(brownie: Dict[str, Any]) -> Dict[str, Any]:
    log = brownie.get("log") if isinstance(brownie.get("log"), list) else []
    return {
        "score": int(brownie.get("score") or 0),
        "log": log[:_MAX_LOG],
        "streak": int(brownie.get("streak") or 0),
        "last_study_date": brownie.get("last_study_date"),
    }


def _session_summary(session: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "id": session.get("id"),
        "course_id": session.get("course_id"),
        "title": session.get("title") or "Untitled lesson",
        "updated_at": session.get("updated_at"),
        "created_at": session.get("created_at"),
        "pages": session.get("pages") or 1,
    }


def get_state(user_id: str) -> Dict[str, Any]:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        sessions = sorted(
            [s for s in row["sessions"] if isinstance(s, dict) and not _is_deleted(s)],
            key=lambda s: s.get("updated_at") or "",
            reverse=True,
        )
        return {
            "courses": list(row["courses"]),
            "styles": dict(row["styles"]),
            "active_course_id": row.get("active_course_id"),
            "brownie": _public_brownie(row["brownie"]),
            "sessions": [_session_summary(s) for s in sessions],
            "trash": _trash(row),
            "drive_connected": bool(isinstance(row.get("drive"), dict) and row["drive"].get("refresh_token")),
        }


def save_profile(
    user_id: str,
    *,
    courses: Optional[List[Any]] = None,
    styles: Optional[Dict[str, Any]] = None,
    active_course_id: Optional[str] = None,
) -> Dict[str, Any]:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        if isinstance(courses, list):
            clean: List[Dict[str, Any]] = []
            seen = {c.get("id") for c in row.get("deleted_courses") or [] if isinstance(c, dict)}
            for item in courses[:_MAX_COURSES]:
                if not isinstance(item, dict):
                    continue
                label = str(item.get("label") or "").strip()[:80]
                cid = str(item.get("id") or "").strip()[:64]
                if not label or not cid or cid in seen:
                    continue
                seen.add(cid)
                entry = {
                    "id": cid,
                    "label": label,
                    "where": str(item.get("where") or "")[:80],
                    "created_at": item.get("created_at") or _now(),
                    "updated_at": _now(),
                }
                color = str(item.get("color") or "")
                color = _OLD_SUBJECT_COLORS.get(color, color)
                if color in _SUBJECT_COLORS:
                    entry["color"] = color
                clean.append(entry)
            row["courses"] = clean
            # A deleted subject's lessons stay, without a subject (like chats leaving a deleted project).
            ids = {c["id"] for c in clean}
            for sess in row["sessions"]:
                if isinstance(sess, dict) and sess.get("course_id") and sess["course_id"] not in ids:
                    sess["course_id"] = None
        if isinstance(styles, dict):
            nxt: Dict[str, List[str]] = {}
            allowed = {"cases", "diagrams", "steps", "quiz"}
            for key, val in list(styles.items())[:_MAX_COURSES]:
                cid = str(key).strip()[:64]
                if not cid:
                    continue
                keys: List[str] = []
                if isinstance(val, list):
                    for s in val:
                        token = str(s).strip()
                        if token in allowed and token not in keys:
                            keys.append(token)
                elif isinstance(val, str) and val.strip() in allowed:
                    keys = [val.strip()]
                nxt[cid] = keys
            row["styles"] = nxt
        if active_course_id is not None:
            cid = str(active_course_id or "").strip()[:64]
            known = {c.get("id") for c in row["courses"]}
            row["active_course_id"] = cid if cid in known else (row["courses"][0]["id"] if row["courses"] else None)
        _save(data)
    return get_state(user_id)


def award_brownie(user_id: str, amount: int, label: str) -> Dict[str, Any]:
    try:
        delta = int(amount)
    except (TypeError, ValueError):
        delta = 0
    delta = max(-_AWARD_CAP, min(_AWARD_CAP, delta))
    reason = (label or "Brownie Points").strip()[:80] or "Brownie Points"
    today = datetime.now(timezone.utc).date().isoformat()
    with _lock:
        data = _load()
        row = _user(data, user_id)
        brownie = row["brownie"]
        log = brownie.get("log") if isinstance(brownie.get("log"), list) else []
        # Drop a duplicate tap of the same award in a short window.
        if log:
            last = log[0] if isinstance(log[0], dict) else {}
            if last.get("label") == reason and int(last.get("amount") or 0) == delta:
                try:
                    prev = datetime.fromisoformat(str(last.get("ts")).replace("Z", "+00:00"))
                    if (datetime.now(timezone.utc) - prev).total_seconds() < 8:
                        return _public_brownie(brownie)
                except Exception:
                    pass
        score = int(brownie.get("score") or 0) + delta
        if score < 0:
            score = 0
        entry = {"label": reason, "amount": delta, "ts": _now()}
        brownie["score"] = score
        brownie["log"] = [entry] + [e for e in log if isinstance(e, dict)][: _MAX_LOG - 1]
        last_day = brownie.get("last_study_date")
        if last_day != today:
            if last_day:
                try:
                    prev_day = datetime.fromisoformat(last_day).date()
                    gap = (datetime.now(timezone.utc).date() - prev_day).days
                    brownie["streak"] = (int(brownie.get("streak") or 0) + 1) if gap == 1 else 1
                except Exception:
                    brownie["streak"] = 1
            else:
                brownie["streak"] = max(1, int(brownie.get("streak") or 0) or 1)
            brownie["last_study_date"] = today
        brownie["initialized"] = True
        _save(data)
        return _public_brownie(brownie)


def _trim_diagram(diagram: Any) -> Optional[Dict[str, Any]]:
    """Keep vector diagrams for replay; drop oversized sketch item lists."""
    if not isinstance(diagram, dict):
        return None
    dtype = str(diagram.get("type") or "").strip().lower()
    out: Dict[str, Any] = {"type": dtype or "flow"}
    if diagram.get("color"):
        out["color"] = diagram.get("color")
    if dtype == "tree" and isinstance(diagram.get("levels"), list):
        out["levels"] = diagram.get("levels")[:6]
        return out
    if dtype == "flow" and isinstance(diagram.get("boxes"), list):
        out["boxes"] = [str(b)[:48] for b in diagram.get("boxes")[:8]]
        return out
    if dtype == "axes_curve":
        for key in ("label_x", "label_y", "annotate"):
            if diagram.get(key) is not None:
                out[key] = diagram.get(key)
        return out
    if dtype == "sketch":
        items = diagram.get("items") if isinstance(diagram.get("items"), list) else []
        # Cap item count so saved notebooks stay small but still redraw.
        out["items"] = items[:40]
        if isinstance(diagram.get("box"), list):
            out["box"] = diagram.get("box")[:4]
        return out
    if dtype == "figure":
        # Server-compiled figure: keep the drawing (bounded) so saved notebooks redraw it.
        for key in ("kind", "w", "h", "id", "anchor", "subject", "sketch_key"):
            if diagram.get(key) is not None:
                out[key] = diagram.get(key)
        for key in ("items", "delta", "full"):
            if isinstance(diagram.get(key), list):
                out[key] = diagram.get(key)[:600]
        return out
    if dtype == "graph":
        series = []
        for ser in (diagram.get("series") or [])[:3]:
            if isinstance(ser, dict) and isinstance(ser.get("points"), list):
                series.append({"points": ser["points"][:80], "label": str(ser.get("label") or "")[:60]})
        out["series"] = series
    # Board-contract visuals (fraction bars, tables, timelines, ...): keep the data the
    # engine template needs, bounded. Saved notebooks used to lose these and reopen blank.
    for key in (
        "levels", "boxes", "items", "box", "label_x", "label_y", "annotate",
        "bars", "caption", "rows", "cols", "shaded_count", "label", "min", "max", "ticks", "marks",
        "xmin", "xmax", "ymin", "ymax", "equation", "origin_axes", "nodes", "headers", "events",
        "center", "parts", "atoms", "bonds", "formula", "shade", "points",
    ):
        if key in diagram and key not in out:
            val = diagram.get(key)
            out[key] = val[:16] if isinstance(val, list) else val
    return out if len(out) > 1 else None


def _trim_step(step: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(step, dict):
        return None
    if step.get("id") == "greet":
        return None
    keep = {
        "id": step.get("id"),
        "say": (step.get("say") or "")[:160],
        "narration": (step.get("narration") or "")[:900],
        "lines": step.get("lines") if isinstance(step.get("lines"), list) else [],
        "check_in": step.get("check_in") if isinstance(step.get("check_in"), dict) else None,
        "new_page": bool(step.get("new_page")),
        "page": step.get("page"),
        "citations": step.get("citations") if isinstance(step.get("citations"), list) else None,
        "draw": step.get("draw"),
        "tier": step.get("tier"),
        "color": step.get("color"),
        "sketch_subject": (step.get("sketch_subject") or "")[:160] or None,
        "diagram": _trim_diagram(step.get("diagram")),
        "arrows": step.get("arrows") if isinstance(step.get("arrows"), list) else None,
        "contract": step.get("contract") if isinstance(step.get("contract"), str) else None,
    }
    lines = []
    for line in keep["lines"][:8]:
        if isinstance(line, str):
            lines.append(line[:180])
        elif isinstance(line, dict):
            lines.append({"text": str(line.get("text") or "")[:180], "color": line.get("color")})
    keep["lines"] = lines
    if not keep["check_in"]:
        keep.pop("check_in", None)
    if not keep["citations"]:
        keep.pop("citations", None)
    if not keep["diagram"]:
        keep.pop("diagram", None)
    if not keep["arrows"]:
        keep.pop("arrows", None)
    else:
        keep["arrows"] = keep["arrows"][:12]
    if not keep["sketch_subject"]:
        keep.pop("sketch_subject", None)
    if not keep.get("contract"):
        keep.pop("contract", None)
    if keep.get("draw") not in ("draw_vector", "draw_notebook_sketch"):
        keep.pop("draw", None)
    if keep.get("tier") not in (1, 2):
        keep.pop("tier", None)
    if not keep.get("color"):
        keep.pop("color", None)
    # Persist a slim notebook sketch when present (subject + stroke count capped).
    nb = step.get("notebook_sketch")
    if isinstance(nb, dict) and isinstance(nb.get("strokes"), list) and nb.get("strokes"):
        # Whole drawings (a starter-set or AI sketch is a few hundred strokes); coordinates at 0.1 precision.
        strokes = []
        for st in nb["strokes"][:1500]:
            if isinstance(st, dict) and isinstance(st.get("pts"), list):
                strokes.append({"phase": st.get("phase"), "color": st.get("color"), "width": st.get("width"),
                                "pts": [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in st["pts"][:80] if isinstance(p, (list, tuple)) and len(p) >= 2]})
        keep["notebook_sketch"] = {
            "subject": (nb.get("subject") or keep.get("sketch_subject") or "")[:160],
            "topic": nb.get("topic"),
            "coord_space": nb.get("coord_space") or "normalized_0_100",
            "width": nb.get("width"),
            "height": nb.get("height"),
            "w": nb.get("w"),
            "h": nb.get("h"),
            "strokes": strokes,
            "box": nb.get("box"),
            "style_version": nb.get("style_version"),
            "source": nb.get("source"),
        }
        keep["sketch_status"] = step.get("sketch_status") or "ready"
    return keep


def save_session(user_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    sid = str(payload.get("id") or "").strip()[:64] or ("lt_" + uuid.uuid4().hex[:16])
    title = str(payload.get("title") or "Untitled lesson").strip()[:80] or "Untitled lesson"
    course_id = str(payload.get("course_id") or "").strip()[:64] or None
    notes = str(payload.get("notes_text") or "")[:_MAX_NOTES]
    messages_in = payload.get("messages") if isinstance(payload.get("messages"), list) else []
    messages: List[Dict[str, str]] = []
    for msg in messages_in[-200:]:
        if not isinstance(msg, dict):
            continue
        role = msg.get("role")
        content = str(msg.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:2000]})
    steps_in = payload.get("steps") if isinstance(payload.get("steps"), list) else []
    steps = [s for s in (_trim_step(st) for st in steps_in[:_MAX_STEPS]) if s]
    try:
        pages = max(1, int(payload.get("pages") or 1))
    except (TypeError, ValueError):
        pages = 1
    with _lock:
        data = _load()
        row = _user(data, user_id)
        sessions = [s for s in row["sessions"] if isinstance(s, dict)]
        now = _now()
        found = None
        for s in sessions:
            if s.get("id") == sid:
                found = s
                break
        if found and _is_deleted(found):
            return found  # deleted elsewhere (e.g. another tab still open): stay deleted
        record = {
            "id": sid,
            "course_id": course_id,
            "title": title,
            "created_at": (found or {}).get("created_at") or now,
            "updated_at": now,
            "pages": pages,
            "messages": messages,
            "steps": steps,
            "notes_text": notes,
        }
        if found:
            sessions = [record if s.get("id") == sid else s for s in sessions]
        else:
            sessions.insert(0, record)
        sessions.sort(key=lambda s: (s.get("updated_at") or ""), reverse=True)
        row["sessions"] = sessions[:_MAX_SESSIONS]
        # Keep the course switcher subtitle in sync with the saved notebook.
        for course in row["courses"]:
            if isinstance(course, dict) and course.get("id") == course_id:
                course["where"] = f"Saved · {pages} page" + ("" if pages == 1 else "s")
                course["updated_at"] = now
        _save(data)
        return record


_UNSET = object()


def update_session_meta(user_id: str, session_id: str, *, title: Any = _UNSET, course_id: Any = _UNSET) -> Optional[Dict[str, Any]]:
    """Rename a lesson or move it to another subject (None = no subject). Returns the summary, or None."""
    with _lock:
        data = _load()
        row = _user(data, user_id)
        for s in row["sessions"]:
            if isinstance(s, dict) and s.get("id") == session_id:
                if title is not _UNSET:
                    t = str(title or "").strip()[:80]
                    if t:
                        s["title"] = t
                if course_id is not _UNSET:
                    s["course_id"] = (str(course_id).strip()[:64] or None) if course_id else None
                    s.pop("prev_course_id", None)  # moved on purpose: restoring an old subject leaves it be
                _save(data)
                return _session_summary(s)
    return None


def delete_session(user_id: str, session_id: str, permanent: bool = False) -> bool:
    """Move a lesson to Recently deleted (or remove it for good)."""
    with _lock:
        data = _load()
        row = _user(data, user_id)
        for s in row["sessions"]:
            if isinstance(s, dict) and s.get("id") == session_id:
                if permanent:
                    row["sessions"] = [x for x in row["sessions"] if x is not s]
                else:
                    s["deleted_at"] = _now()
                _save(data)
                return True
    return False


def restore_session(user_id: str, session_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        live_courses = {c.get("id") for c in row["courses"] if isinstance(c, dict)}
        for s in row["sessions"]:
            if isinstance(s, dict) and s.get("id") == session_id and _is_deleted(s):
                s.pop("deleted_at", None)
                s.pop("deleted_with", None)
                if s.get("course_id") and s["course_id"] not in live_courses:
                    s["course_id"] = None  # its subject is gone: back to the plain lesson list
                _save(data)
                return _session_summary(s)
    return None


def delete_course(user_id: str, course_id: str, with_lessons: bool = False) -> Optional[Dict[str, Any]]:
    """Move a subject to Recently deleted. Its lessons either leave the subject (kept) or go to
    Recently deleted with it. Restoring the subject brings both back as they were."""
    with _lock:
        data = _load()
        row = _user(data, user_id)
        course = next((c for c in row["courses"] if isinstance(c, dict) and c.get("id") == course_id), None)
        if not course:
            return None
        now = _now()
        row["courses"] = [c for c in row["courses"] if c is not course]
        row["deleted_courses"].insert(0, dict(course, deleted_at=now, with_lessons=bool(with_lessons)))
        for s in row["sessions"]:
            if not isinstance(s, dict) or s.get("course_id") != course_id:
                continue
            if _is_deleted(s):
                continue
            if with_lessons:
                s["deleted_at"] = now
                s["deleted_with"] = course_id
            else:
                s["course_id"] = None
                s["prev_course_id"] = course_id
        if row.get("active_course_id") == course_id:
            row["active_course_id"] = None
        _save(data)
        return {"id": course_id, "label": course.get("label")}


def restore_course(user_id: str, course_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        item = next((c for c in row["deleted_courses"] if isinstance(c, dict) and c.get("id") == course_id), None)
        if not item:
            return None
        row["deleted_courses"] = [c for c in row["deleted_courses"] if c is not item]
        course = {k: v for k, v in item.items() if k not in ("deleted_at", "with_lessons")}
        row["courses"].insert(0, course)
        for s in row["sessions"]:
            if not isinstance(s, dict):
                continue
            if s.get("deleted_with") == course_id:
                s.pop("deleted_at", None)
                s.pop("deleted_with", None)
                s["course_id"] = course_id
            elif s.get("prev_course_id") == course_id and not s.get("course_id"):
                s["course_id"] = course_id
            if s.get("prev_course_id") == course_id:
                s.pop("prev_course_id", None)
        _save(data)
        return course


def purge_course(user_id: str, course_id: str) -> bool:
    """Delete a subject from Recently deleted for good (with any lessons deleted along with it)."""
    with _lock:
        data = _load()
        row = _user(data, user_id)
        before = len(row["deleted_courses"])
        row["deleted_courses"] = [c for c in row["deleted_courses"] if not (isinstance(c, dict) and c.get("id") == course_id)]
        if len(row["deleted_courses"]) == before:
            return False
        row["sessions"] = [s for s in row["sessions"] if not (isinstance(s, dict) and s.get("deleted_with") == course_id)]
        for s in row["sessions"]:
            if isinstance(s, dict) and s.get("prev_course_id") == course_id:
                s.pop("prev_course_id", None)
        _save(data)
        return True


def empty_trash(user_id: str) -> int:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        gone = [c.get("id") for c in row["deleted_courses"] if isinstance(c, dict)]
        n = sum(1 for s in row["sessions"] if _is_deleted(s)) + len(gone)
        row["sessions"] = [s for s in row["sessions"] if not _is_deleted(s)]
        row["deleted_courses"] = []
        for s in row["sessions"]:
            if isinstance(s, dict) and s.get("prev_course_id") in gone:
                s.pop("prev_course_id", None)
        _save(data)
        return n


def get_trash(user_id: str) -> Dict[str, Any]:
    with _lock:
        data = _load()
        return _trash(_user(data, user_id))


def list_sessions(user_id: str) -> List[Dict[str, Any]]:
    state = get_state(user_id)
    return state["sessions"]


def get_session(user_id: str, session_id: str, include_deleted: bool = False) -> Optional[Dict[str, Any]]:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        for s in row["sessions"]:
            if isinstance(s, dict) and s.get("id") == session_id:
                if _is_deleted(s) and not include_deleted:
                    return None
                return s
    return None


def is_session_deleted(user_id: str, session_id: str) -> bool:
    s = get_session(user_id, session_id, include_deleted=True)
    return _is_deleted(s)


def session_markdown(session: Dict[str, Any]) -> str:
    title = session.get("title") or "LucidPie notes"
    lines = [f"# {title}", "", f"Saved {session.get('updated_at') or ''}", ""]
    for msg in session.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        who = "You" if msg.get("role") == "user" else "Graham"
        lines.append(f"**{who}:** {msg.get('content') or ''}")
        lines.append("")
    notes = (session.get("notes_text") or "").strip()
    if notes:
        lines.append(notes)
        lines.append("")
    for step in session.get("steps") or []:
        if not isinstance(step, dict):
            continue
        say = step.get("say") or "Step"
        lines.append(f"## {say}")
        narr = (step.get("narration") or "").strip()
        if narr:
            lines.append(narr)
        for line in step.get("lines") or []:
            text = line if isinstance(line, str) else (line.get("text") if isinstance(line, dict) else "")
            if text:
                lines.append(f"- {text}")
        lines.append("")
    return "\n".join(lines).strip() + "\n"


def get_drive(user_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        drive = row.get("drive")
        return dict(drive) if isinstance(drive, dict) else None


def set_drive(user_id: str, token: Optional[Dict[str, Any]]) -> None:
    with _lock:
        data = _load()
        row = _user(data, user_id)
        row["drive"] = token
        _save(data)
