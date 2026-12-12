from fastapi import FastAPI
from starlette.testclient import TestClient

from lucidpie.security_middleware import SecurityHeadersMiddleware


def test_csp_allows_blob_frames_for_document_viewer() -> None:
    """
    The LucidNotes document viewer renders PDF previews using an iframe pointed at a blob:
    URL (created via URL.createObjectURL). Our CSP must allow blob: in frame-src or
    Chromium browsers will show: "This content is blocked. Contact the site owner..."
    """
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/lucidnotes")
    def _lucidnotes():
        return {"ok": True}

    client = TestClient(app)
    res = client.get("/lucidnotes")
    assert res.status_code == 200
    csp = res.headers.get("Content-Security-Policy") or ""
    assert "frame-src" in csp
    assert "blob:" in csp
    assert "media-src 'self' blob:" in csp

