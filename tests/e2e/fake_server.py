"""A local LucidPie for "pretend student" tests: the real pages, the real lesson pipeline (polish, contract,
board steps) and the real lesson store, with only the AI and the voice replaced by recordings.

    python3 tests/e2e/fake_server.py --port 8777

Recorded lessons: tests/golden/model_responses/*.json and tests/e2e/lessons/*.json, picked by the words in the
question ("match"). Test-only controls (never in the real app):
    POST /__test/fault {"drop_after": 2}   the next lesson stream stops after 2 steps (a dropped connection)
    GET  /__test/log                         every request the page made, and any it made to a route we lack
    POST /__test/reset                       empty the lesson store
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import re
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent))
os.environ.setdefault("LUCIDPIE_LIVE_TUTOR_DB", str(Path(tempfile.mkdtemp(prefix="lp_e2e_")) / "live_tutor.json"))
os.environ.setdefault("LUCIDPIE_USAGE_DB", str(Path(tempfile.mkdtemp(prefix="lp_e2e_")) / "usage.json"))

from starlette.applications import Starlette  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402
from starlette.staticfiles import StaticFiles  # noqa: E402

from lucidpie import live_tutor, live_tutor_store as lts  # noqa: E402
from lucidpie import deepinfra_tts  # noqa: E402

USER = "u-e2e"
STATIC = ROOT / "static"
LOG: List[Dict[str, Any]] = []
MISSING: List[str] = []
FAULT: Dict[str, Any] = {}
SPEED = float(os.getenv("E2E_WORD_SECS") or 0.32)  # seconds per spoken word in the fake voice


# ---------------------------------------------------------------- recorded "AI"
def _recordings() -> List[Dict[str, Any]]:
    out = []
    for d in (ROOT / "tests" / "golden" / "model_responses", ROOT / "tests" / "e2e" / "lessons"):
        for f in sorted(d.glob("*.json")):
            r = json.loads(f.read_text())
            if r.get("structured"):
                r["_name"] = f.stem
                out.append(r)
    return out


RECS = _recordings()


def pick(question: str, history: List[Any]) -> Dict[str, Any]:
    q = question.lower()
    for r in RECS:
        if any(m.lower() in q for m in r.get("match") or []):
            return r
    # A follow-up with no recording of its own ("why?", "show me again") gets a lesson by its text, stable per question.
    return RECS[sum(map(ord, q)) % len(RECS)]


class _Stream:
    def __init__(self, text: str):
        self.text, self.closed = text, False

    def __iter__(self):
        for i in range(0, len(self.text), 40):
            if self.closed:
                return
            time.sleep(0.004)  # arrives over time, like a real model

            class C:
                pass
            c, d, ch = C(), C(), C()
            d.content = self.text[i: i + 40]
            ch.delta, c.choices, c.usage = d, [ch], None
            ch.finish_reason = None
            yield c

    def close(self):
        self.closed = True


class _Msg:
    def __init__(self, content: str):
        class M:
            pass
        m = M()
        m.content = content
        ch = M()
        ch.message, ch.finish_reason = m, "stop"
        self.choices, self.usage = [ch], None


class FakeClient:
    """Answers the lesson writer with a recording; every side call (classify, practice plan) gets a plain no."""

    def __init__(self, lesson_json: str):
        self.lesson_json = lesson_json

        class N:
            pass
        self.chat = N()
        self.chat.completions = N()
        self.chat.completions.create = self._create
        self.images = N()
        self.images.generate = self._no_image

    def _create(self, **kw):
        if kw.get("stream") and kw.get("response_format"):
            return _Stream(self.lesson_json)
        if kw.get("stream"):
            return _Stream("")
        return _Msg(json.dumps({"needs_drawing": False}))

    def _no_image(self, **kw):
        raise RuntimeError("no image generation in local tests")


class FakeProc:
    def __init__(self, client):
        self.client, self.model = client, "gpt-4.1-mini"


# ---------------------------------------------------------------- routes
async def page(request: Request):
    return HTMLResponse((STATIC / "live-tutor.html").read_text(encoding="utf-8"), headers={"Cache-Control": "no-store"})


def _auth(request: Request) -> bool:
    return (request.headers.get("authorization") or "").startswith("Bearer ")


async def state(request: Request):
    return JSONResponse(lts.get_state(USER))


async def profile(request: Request):
    b = await request.json()
    return JSONResponse(lts.save_profile(USER, courses=b.get("courses"), styles=b.get("styles"),
                                         active_course_id=b.get("active_course_id", b.get("activeCourseId"))))


async def brownie(request: Request):
    b = await request.json()
    return JSONResponse({"brownie": lts.award_brownie(USER, b.get("amount") or 0, str(b.get("label") or "Brownie Points"))})


async def sessions(request: Request):
    if request.method == "GET":
        return JSONResponse({"sessions": lts.list_sessions(USER)})
    saved = lts.save_session(USER, await request.json())
    return JSONResponse({"session": lts._session_summary(saved), "id": saved.get("id")})


async def session_one(request: Request):
    sid = request.path_params["sid"]
    if request.method == "GET":
        s = lts.get_session(USER, sid)
        if not s:
            code = 410 if lts.is_session_deleted(USER, sid) else 404
            return JSONResponse({"detail": "not found"}, status_code=code)
        return JSONResponse({"session": s})
    if request.method == "PATCH":
        b = await request.json()
        kw = {k: b.get(k) for k in ("title", "course_id") if k in b}
        out = lts.update_session_meta(USER, sid, **kw)
        return JSONResponse({"session": out}) if out else JSONResponse({"detail": "nf"}, status_code=404)
    ok = lts.delete_session(USER, sid, permanent=request.query_params.get("permanent") == "1")
    return JSONResponse({"ok": True, "trash": lts.get_trash(USER)}) if ok else JSONResponse({"detail": "nf"}, status_code=404)


async def session_restore(request: Request):
    out = lts.restore_session(USER, request.path_params["sid"])
    return JSONResponse({"session": out, "trash": lts.get_trash(USER)}) if out else JSONResponse({"detail": "nf"}, status_code=404)


async def course_delete(request: Request):
    try:
        b = await request.json()
    except Exception:  # noqa: BLE001
        b = {}
    out = lts.delete_course(USER, request.path_params["cid"], with_lessons=(b.get("lessons") == "delete"))
    return JSONResponse(out or {"detail": "nf"}, status_code=200 if out else 404)


async def course_restore(request: Request):
    out = lts.restore_course(USER, request.path_params["cid"])
    return JSONResponse(out or {"detail": "nf"}, status_code=200 if out else 404)


async def course_purge(request: Request):
    return JSONResponse({"ok": lts.purge_course(USER, request.path_params["cid"])})


async def trash_empty(request: Request):
    return JSONResponse({"removed": lts.empty_trash(USER), "trash": lts.get_trash(USER)})


async def usage_me(request: Request):
    return JSONResponse({"credits": 40, "limit": 1000, "questions": 4, "bonus": 0, "plan": "plus", "plan_name": "Plus",
                         "resets_at": "2030-01-01T00:00:00Z", "allowed": True})


async def tts_status(request: Request):
    return JSONResponse({"available": True, "provider": "kokoro-deepinfra", "backend": "kokoro-deepinfra",
                         "voices": ["am_puck", "af_heart"], "tutors": {"graham": "am_puck", "ginger": "af_heart"}})


async def tts(request: Request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    text = str(body.get("text") or "")
    t, words = 0.1, []
    for w in re.findall(r"[\w'.=+\-/]+|[,.!?]", text):
        d = 0.02 if re.fullmatch(r"[,.!?]", w) else SPEED
        words.append({"text": w, "start": t, "end": t + d})
        t += d + (0.18 if w in ".!?" else 0.02)
    buf = io.BytesIO()
    wf = wave.open(buf, "wb")
    wf.setnchannels(1), wf.setsampwidth(2), wf.setframerate(8000)
    wf.writeframes(b"\x00\x00" * int(8000 * (t + 0.2)))
    wf.close()
    return Response(buf.getvalue(), media_type="audio/wav", headers={
        "X-LucidPie-Words": deepinfra_tts.words_header(words), "X-LucidPie-TTS-Provider": "kokoro-deepinfra",
        "Access-Control-Expose-Headers": "X-LucidPie-Words, X-LucidPie-TTS-Provider"})


async def samples(request: Request):
    return JSONResponse({"samples": []})


async def sketch_image(request: Request):
    from lucidpie import sketch_service as ss
    name = request.path_params["name"]
    key = name[:-4] if name.endswith(".png") else name
    p = ss.image_path(key.split("-")[0])
    if not p:
        return JSONResponse({"detail": "illustration not found"}, status_code=404)
    return FileResponse(str(p), media_type="image/webp" if str(p).endswith(".webp") else "image/png")


async def stream(request: Request):
    body = await request.json()
    question = str(body.get("question") or "").strip()
    history = body.get("history") if isinstance(body.get("history"), list) else []
    if not question:
        return JSONResponse({"detail": "question is required"}, status_code=400)
    rec = pick(question, history)
    LOG.append({"t": time.time(), "lesson": rec["_name"], "question": question, "history": len(history)})
    variant = str(body.get("preview") or "")[:20] or os.getenv("LUCIDPIE_BOARD_STYLE", "v3")
    if variant == "classic":
        variant = ""
    seen = body.get("seen") if isinstance(body.get("seen"), list) else None
    drop = FAULT.pop("drop_after", None)

    async def gen():
        n = 0
        async for ev in live_tutor.stream_live_tutor_events(
                question=question, history=history, context="", processor=FakeProc(FakeClient(json.dumps(rec["structured"]))),
                variant=variant, seen=seen):
            yield ev
            if ev.startswith("data:") and '"type": "step"' in ev:
                n += 1
                if drop is not None and n >= drop:
                    return  # the connection drops mid-lesson
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


async def t_fault(request: Request):
    FAULT.update(await request.json())
    return JSONResponse(FAULT)


async def t_log(request: Request):
    return JSONResponse({"lessons": LOG, "missing": MISSING})


async def t_reset(request: Request):
    p = Path(os.environ["LUCIDPIE_LIVE_TUTOR_DB"])
    if p.exists():
        p.unlink()
    lts._CACHE = None if hasattr(lts, "_CACHE") else None
    LOG.clear(), MISSING.clear(), FAULT.clear()
    return JSONResponse({"ok": True})


async def missing(request: Request):
    MISSING.append(f"{request.method} {request.url.path}")
    return JSONResponse({"detail": "not in the local test server"}, status_code=404)


routes = [
    Route("/", page), Route("/live-tutor", page), Route("/live-tutor/lesson/{lid}", page),
    Route("/api/live-tutor/state", state), Route("/api/live-tutor/profile", profile, methods=["PUT"]),
    Route("/api/live-tutor/brownie", brownie, methods=["POST"]),
    Route("/api/live-tutor/sessions", sessions, methods=["GET", "PUT"]),
    Route("/api/live-tutor/sessions/{sid}", session_one, methods=["GET", "PATCH", "DELETE"]),
    Route("/api/live-tutor/sessions/{sid}/restore", session_restore, methods=["POST"]),
    Route("/api/live-tutor/courses/{cid}/delete", course_delete, methods=["POST"]),
    Route("/api/live-tutor/courses/{cid}/restore", course_restore, methods=["POST"]),
    Route("/api/live-tutor/courses/{cid}", course_purge, methods=["DELETE"]),
    Route("/api/live-tutor/trash/empty", trash_empty, methods=["POST"]),
    Route("/api/usage/me", usage_me), Route("/api/live-tutor/tts/status", tts_status),
    Route("/api/live-tutor/tts", tts, methods=["POST"]), Route("/api/live-tutor/samples", samples),
    Route("/api/live-tutor/sketch-image/{name}", sketch_image),
    Route("/api/live-tutor/stream", stream, methods=["POST"]),
    Route("/__test/fault", t_fault, methods=["POST"]), Route("/__test/log", t_log), Route("/__test/reset", t_reset, methods=["POST"]),
    Mount("/static", StaticFiles(directory=str(STATIC)), name="static"),
    Route("/api/{rest:path}", missing, methods=["GET", "POST", "PUT", "PATCH", "DELETE"]),
]
app = Starlette(routes=routes)

if __name__ == "__main__":
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8777)
    a = ap.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")
