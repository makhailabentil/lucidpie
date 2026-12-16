#!/usr/bin/env python3
"""
Stdlib-only dev server for the /live-tutor page (no FastAPI needed).

Serves the real static page and the real live-tutor backend code paths
(live_tutor.stream_live_tutor_events, board_contract, live_tutor_store) so the
board can be exercised and screenshotted in a headless browser.

Model output:
  * OPENAI_API_KEY set and `openai` importable -> the REAL model is used
    (same processor wiring as web_app: OPENAI_MODEL, default gpt-4o-mini).
  * otherwise -> a replay client streams recorded model responses from
    tests/golden/model_responses/*.json (chosen by matching the question).
    Replays go through exactly the same server validation / repair / render.

Usage:
  python scripts/live_tutor_dev_server.py --port 8765
"""
from __future__ import annotations

import argparse
import asyncio
import json
import mimetypes
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
STATIC = ROOT / "static"
GOLDEN = ROOT / "tests" / "golden" / "model_responses"

from lucidpie import live_tutor  # noqa: E402
from lucidpie import live_tutor_store as store  # noqa: E402

# Keep dev data out of the real store file.
store.DB_PATH = Path(os.environ.get("LT_DEV_DB", "/tmp/lucidpie_dev_live_tutor.json"))

USER_ID = "dev-user"

# Plans and weekly limits, as in production (dev plan from LT_DEV_PLAN; usage kept in /tmp).
os.environ.setdefault("LUCIDPIE_USAGE_DB", "/tmp/lucidpie_dev_usage.json")
from lucidpie import plans as lp_plans  # noqa: E402
from lucidpie import usage_meter  # noqa: E402


usage_meter._legacy_balance = lambda uid: 0  # the dev server has no old-pack credits


def _dev_plan():
    pid = os.environ.get("LT_DEV_PLAN", "free")
    return dict(lp_plans.PLANS.get(pid, lp_plans.PLANS["free"]), source="dev")


# ---------------------------------------------------------------------------
# Replay "model" (used only when no real API key is available)
# ---------------------------------------------------------------------------
class _Delta:
    def __init__(self, text):
        self.content = text


class _Choice:
    def __init__(self, text):
        self.delta = _Delta(text)


class _Chunk:
    def __init__(self, text):
        self.choices = [_Choice(text)]


class _ReplayStream:
    def __init__(self, text, delay):
        self._text = text
        self._delay = delay
        self.closed = False

    def __iter__(self):
        step = 24
        for i in range(0, len(self._text), step):
            if self.closed:
                return
            time.sleep(self._delay)
            yield _Chunk(self._text[i : i + step])

    def close(self):
        self.closed = True


def _load_replays():
    out = []
    extra = os.environ.get("LT_DEV_EXTRA_GOLDEN")
    dirs = [GOLDEN] + ([Path(extra)] if extra else [])
    for gd in dirs:
      if gd.exists():
        for p in sorted(gd.glob("*.json")):
            try:
                out.append(json.loads(p.read_text()))
            except Exception:
                pass
    return out


class ReplayCompletions:
    def __init__(self, delay):
        self.delay = delay
        self.replays = _load_replays()

    def _pick(self, messages):
        q = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                q = m.get("content", "")
                break
        ql = q.lower()
        best, score = None, 0
        for r in self.replays:
            keys = [k.lower() for k in r.get("match", [])]
            s = sum(1 for k in keys if k in ql)
            if s > score:
                best, score = r, s
        return best

    def create(self, **kw):
        r = self._pick(kw.get("messages") or [])
        structured = bool(kw.get("response_format"))
        schema_name = ((kw.get("response_format") or {}).get("json_schema") or {}).get("name")
        if schema_name in ("board_drawing", "needs_drawing"):
            # Drawing pipeline calls replay their own recorded answers (or nothing).
            key = "drawing" if schema_name == "board_drawing" else "needs_drawing"
            text = json.dumps((r or {}).get(key) or ({"needs_drawing": False, "subject": ""} if key == "needs_drawing" else {}))
        elif r is None:
            text = json.dumps({"steps": []}) if structured else ""
        elif structured:
            text = json.dumps(r["structured"], ensure_ascii=False)
        else:
            text = r.get("legacy_ndjson", "")
        if kw.get("stream"):
            return _ReplayStream(text, self.delay)

        class _Msg:
            content = text

        class _C:
            message = _Msg()

        class _R:
            choices = [_C()]

        return _R()


class ReplayClient:
    def __init__(self, delay=0.01):
        class _Chat:
            pass

        self.chat = _Chat()
        self.chat.completions = ReplayCompletions(delay)


class Processor:
    def __init__(self):
        self.client = None
        self.model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
        self.mode = "replay"
        key = os.environ.get("OPENAI_API_KEY")
        if key:
            try:
                from openai import OpenAI  # type: ignore

                self.client = OpenAI(api_key=key)
                self.mode = "real"
            except Exception:
                self.client = None
        if self.client is None:
            self.client = ReplayClient(float(os.environ.get("LT_REPLAY_DELAY", "0.01")))


PROCESSOR = Processor()

# LT_DEV_FAKE_IMAGE=<seconds>: pretend an image API is configured; after that delay it returns a cached
# sample illustration, so the board's picture path (incl. late pictures) can be tested without a key.
if os.getenv("LT_DEV_FAKE_IMAGE"):
    try:
        try:
            from lucidpie import sketch_service as _fss  # type: ignore
        except ImportError:
            import sketch_service as _fss  # type: ignore
        import glob as _glob
        import time as _time
        _samples = [p for p in sorted(_glob.glob(str(ROOT / "data" / "sketch_cache" / "img_*.png"))) if not p.endswith(("_cut.png", "_ink.png"))]
        _delay = float(os.getenv("LT_DEV_FAKE_IMAGE") or 0)
        _fss.image_gen_provider = lambda: "openai"

        def _fake_image(subject, **_kw):
            _time.sleep(_delay)
            print("[dev-server] fake image for %r after %.0fs" % (subject, _delay), flush=True)
            return open(_samples[0], "rb").read() if _samples else None

        _fss.generate_notebook_sketch_image = _fake_image
    except Exception as _exc:  # noqa: BLE001
        print("[dev-server] fake image setup failed:", _exc, flush=True)


# ---------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # quiet
        if os.environ.get("LT_DEV_LOG"):
            super().log_message(fmt, *args)

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path):
        if not path.is_file():
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw or b"{}")
        except Exception:
            return {}

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/live-tutor", "/live-tutor/") or path.startswith("/live-tutor/lesson/"):
            return self._file(STATIC / "live-tutor.html")
        page = {"/": "index.html"}.get(path) or (path.strip("/") + ".html" if path.count("/") == 1 else None)
        if page and (STATIC / page).exists() and not path.startswith("/api/"):
            return self._file(STATIC / page)
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            from urllib.parse import unquote

            return self._file(STATIC / unquote(rel))
        if path.startswith("/api/live-tutor/sketch-image/"):
            try:
                from lucidpie import sketch_service as ss  # type: ignore
            except Exception:  # noqa: BLE001
                import sketch_service as ss  # type: ignore

            key = path.rsplit("/", 1)[-1].replace(".png", "")
            import re as _re
            m_c = _re.match(r"^(.+)-c([0-9])$", key)
            if m_c:
                p = ss.color_path(m_c.group(1), int(m_c.group(2)))
            elif key.endswith("-ink"):
                p = ss.ink_path(key[:-4])
            elif key.endswith("-cut"):
                p = ss.cut_path(key[:-4])
            else:
                p = ss.image_path(key)
            if p is None:
                return self._json({"detail": "not found"}, 404)
            return self._file(p)
        if path == "/api/live-tutor/state":
            return self._json(store.get_state(USER_ID))
        if path == "/api/live-tutor/sessions":
            return self._json({"sessions": store.list_sessions(USER_ID)})
        if path.startswith("/api/live-tutor/sessions/"):
            sid = path.rsplit("/", 1)[-1]
            s = store.get_session(USER_ID, sid)
            if not s and store.is_session_deleted(USER_ID, sid):
                return self._json({"detail": "This lesson is in Recently deleted"}, 410)
            return self._json({"session": s} if s else {"detail": "not found"}, 200 if s else 404)
        if path == "/api/live-tutor/tts/status":
            from lucidpie import deepinfra_tts
            if deepinfra_tts.available():
                return self._json({"backend": "kokoro-deepinfra", "provider": "kokoro-deepinfra", "available": True})
            return self._json({"backend": "browser", "available": False})
        if path == "/api/live-tutor/drive/status":
            return self._json({"configured": False, "connected": False, "missing": [], "redirect_uri": ""})
        if path == "/api/user/me":
            return self._json({"id": USER_ID, "name": "MaKhaila", "email": "dev@example.com", "credits": 99})
        if path == "/api/usage/me":
            st = usage_meter.check(USER_ID, _dev_plan())
            st.update(expires_at=None, source="dev")
            return self._json(st)
        if path == "/api/plans":
            return self._json(lp_plans.public_plans())
        if path.startswith("/api/editor/"):
            return self._json({"sessions": []} if path.endswith("sessions") else {"detail": "not found"}, 200 if path.endswith("sessions") else 404)
        if path == "/__usage":  # dev only: set this week's credits used, e.g. /__usage?n=90
            from urllib.parse import parse_qs
            n = int((parse_qs(urlparse(self.path).query).get("n") or ["0"])[0])
            with usage_meter._lock:
                usage_meter._bucket(USER_ID)["credits"] = n
            return self._json(usage_meter.check(USER_ID, _dev_plan()))
        if path == "/__bonus":  # dev only
            from urllib.parse import parse_qs
            n = int((parse_qs(urlparse(self.path).query).get("n") or ["0"])[0])
            usage_meter.add_bonus(USER_ID, n, 30)
            return self._json(usage_meter.check(USER_ID, _dev_plan()))
        if path == "/__reset":
            try:
                store.DB_PATH.unlink()
            except FileNotFoundError:
                pass
            try:
                usage_meter.USAGE_PATH.unlink()
            except FileNotFoundError:
                pass
            usage_meter._data = None
            return self._json({"ok": True})
        if path == "/__mode":
            return self._json({"mode": PROCESSOR.mode})
        self.send_response(404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_PUT(self):
        path = urlparse(self.path).path
        body = self._body()
        if path == "/api/live-tutor/profile":
            return self._json(
                store.save_profile(
                    USER_ID,
                    courses=body.get("courses"),
                    styles=body.get("styles"),
                    active_course_id=body.get("active_course_id", body.get("activeCourseId")),
                )
            )
        if path == "/api/live-tutor/sessions":
            saved = store.save_session(USER_ID, body)
            return self._json({"session": store._session_summary(saved), "id": saved.get("id")})
        self._json({"ok": True})

    def do_PATCH(self):
        path = urlparse(self.path).path
        body = self._body()
        if path.startswith("/api/live-tutor/sessions/"):
            sid = path.rsplit("/", 1)[-1]
            kw = {k: body.get(k) for k in ("title", "course_id") if k in body}
            out = store.update_session_meta(USER_ID, sid, **kw)
            return self._json({"session": out} if out else {"detail": "not found"}, 200 if out else 404)
        self._json({"ok": True})

    def do_DELETE(self):
        u = urlparse(self.path)
        path = u.path
        if path.startswith("/api/live-tutor/sessions/"):
            ok = store.delete_session(USER_ID, path.rsplit("/", 1)[-1], permanent="permanent=1" in (u.query or ""))
            return self._json({"ok": ok, "trash": store.get_trash(USER_ID)}, 200 if ok else 404)
        if path.startswith("/api/live-tutor/courses/"):
            ok = store.purge_course(USER_ID, path.rsplit("/", 1)[-1])
            return self._json({"ok": ok, "state": store.get_state(USER_ID)}, 200 if ok else 404)
        self._json({"ok": True})

    def do_POST(self):
        path = urlparse(self.path).path
        body = self._body()
        if path.endswith("/restore") and path.startswith("/api/live-tutor/sessions/"):
            out = store.restore_session(USER_ID, path.split("/")[-2])
            return self._json({"session": out, "trash": store.get_trash(USER_ID)} if out else {"detail": "nf"}, 200 if out else 404)
        if path.startswith("/api/live-tutor/courses/") and path.endswith("/delete"):
            out = store.delete_course(USER_ID, path.split("/")[-2], with_lessons=body.get("lessons") == "delete")
            return self._json({"course": out, "state": store.get_state(USER_ID)} if out else {"detail": "nf"}, 200 if out else 404)
        if path.startswith("/api/live-tutor/courses/") and path.endswith("/restore"):
            out = store.restore_course(USER_ID, path.split("/")[-2])
            return self._json({"course": out, "state": store.get_state(USER_ID)} if out else {"detail": "nf"}, 200 if out else 404)
        if path == "/api/live-tutor/trash/empty":
            return self._json({"removed": store.empty_trash(USER_ID), "state": store.get_state(USER_ID)})
        if path == "/api/live-tutor/brownie":
            b = store.award_brownie(USER_ID, body.get("amount") or 0, str(body.get("label") or "Brownie Points"))
            return self._json({"brownie": b})
        if path == "/api/live-tutor/tts":
            from lucidpie import deepinfra_tts
            got = deepinfra_tts.synthesize(str(body.get("text") or ""), str(body.get("voice") or "graham"), 1.0, "mp3") if deepinfra_tts.available() else None
            if got:
                audio, media, words = got
                self.send_response(200)
                self.send_header("Content-Type", media)
                self.send_header("Content-Length", str(len(audio)))
                self.send_header("X-LucidPie-TTS-Provider", "kokoro-deepinfra")
                if words:
                    self.send_header("X-LucidPie-Words", deepinfra_tts.words_header(words))
                self.end_headers()
                self.wfile.write(audio)
                return
            self.send_response(503)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/live-tutor/stream":
            need = lp_plans.question_cost(len(body.get("materials") or []))
            if not usage_meter.spend(USER_ID, _dev_plan(), need, "question"):
                return self._json(dict(usage_meter.check(USER_ID, _dev_plan(), need=need), error="limit_reached"), 429)
            return self._stream(body)
        if path == "/api/live-tutor/sketch":
            return self._json({"strokes": []})
        self._json({"ok": True})

    def _stream(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        async def run():
            agen = live_tutor.stream_live_tutor_events(
                question=body.get("question") or "",
                history=body.get("conversation_history") or [],
                context=body.get("context") or "",
                processor=PROCESSOR,
                learning_style=body.get("learning_style"),
                course_label=body.get("course_label") or "",
                variant=str(body.get("preview") or "")[:20],  # dev: the owner preview, as on the site for admins
            )
            try:
                async for frame in agen:
                    try:
                        self.wfile.write(frame.encode())
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        return  # client aborted -> generator is closed below
            finally:
                await agen.aclose()

        try:
            asyncio.run(run())
        except Exception as exc:  # noqa: BLE001
            print("[dev-server] stream error:", exc, file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"live tutor dev server on http://127.0.0.1:{args.port}/live-tutor  (model: {PROCESSOR.mode})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
