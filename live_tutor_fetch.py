"""Real link fetch, web search, and Google Drive for Live Tutor.

Drive needs an OAuth client (the same one used for Google sign-in is fine) plus the
Drive API enabled and this redirect URI registered:

  GOOGLE_CLIENT_ID
  GOOGLE_CLIENT_SECRET
  BASE_URL                         (used to build the redirect if unset)
  GOOGLE_DRIVE_REDIRECT_URI        (optional; default {BASE_URL}/api/live-tutor/drive/callback)

Web search uses the public Wikipedia API and DuckDuckGo instant answers. No extra key.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import ipaddress
import os
import re
import socket
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote, urlencode, urlparse

import httpx

_TAG_RE = re.compile(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", re.I)
_HTML_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_MAX_BYTES = 180_000
_UA = "LucidPieLiveTutor/1.0 (+https://lucidpie.com)"


def drive_env_status() -> Dict[str, Any]:
    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    base = (os.getenv("BASE_URL") or "").strip().rstrip("/")
    redirect = (os.getenv("GOOGLE_DRIVE_REDIRECT_URI") or "").strip()
    if not redirect and base:
        redirect = base + "/api/live-tutor/drive/callback"
    missing = []
    if not client_id:
        missing.append("GOOGLE_CLIENT_ID")
    if not secret:
        missing.append("GOOGLE_CLIENT_SECRET")
    if not redirect:
        missing.append("BASE_URL")
    return {
        "configured": not missing,
        "missing": missing,
        "client_id": client_id,
        "client_secret": secret,
        "redirect_uri": redirect,
    }


def _jwt_secret() -> bytes:
    try:
        from lucidpie.auth import JWT_SECRET

        raw = JWT_SECRET if isinstance(JWT_SECRET, str) else str(JWT_SECRET or "")
    except Exception:
        raw = os.getenv("JWT_SECRET") or "lucidpie-drive"
    return raw.encode("utf-8")


def sign_drive_state(user_id: str) -> str:
    exp = int(time.time()) + 600
    msg = f"{user_id}.{exp}".encode("utf-8")
    sig = hmac.new(_jwt_secret(), msg, hashlib.sha256).hexdigest()
    return f"{user_id}.{exp}.{sig}"


def read_drive_state(state: str) -> Optional[str]:
    parts = (state or "").split(".")
    if len(parts) != 3:
        return None
    user_id, exp_s, sig = parts
    try:
        exp = int(exp_s)
    except ValueError:
        return None
    if exp < int(time.time()) or not user_id:
        return None
    msg = f"{user_id}.{exp_s}".encode("utf-8")
    expect = hmac.new(_jwt_secret(), msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, sig):
        return None
    return user_id


def _host_is_public(host: str) -> bool:
    name = (host or "").strip().lower().rstrip(".")
    if not name or name in ("localhost", "metadata.google.internal") or name.endswith(".local"):
        return False
    try:
        infos = socket.getaddrinfo(name, None)
    except socket.gaierror:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            return False
    return True


def is_public_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.username or parsed.password:
        return False
    return _host_is_public(parsed.hostname or "")


def html_to_text(raw: str) -> str:
    no_script = _TAG_RE.sub(" ", raw or "")
    text = _HTML_RE.sub(" ", no_script)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()


def _title_from_html(raw: str) -> str:
    m = re.search(r"<title[^>]*>([\s\S]*?)</title>", raw or "", re.I)
    if not m:
        return ""
    return html_to_text(m.group(1))[:140]


async def _get(client: httpx.AsyncClient, url: str) -> Optional[httpx.Response]:
    current = url
    for _ in range(3):
        if not is_public_http_url(current):
            return None
        res = await client.get(current, follow_redirects=False)
        if res.status_code in (301, 302, 303, 307, 308):
            loc = res.headers.get("location") or ""
            if not loc:
                return None
            current = str(httpx.URL(current).join(loc))
            continue
        return res
    return None


async def fetch_link_text(url: str) -> Tuple[str, str]:
    """Return (title, plain text) for a public http(s) URL. Empty text on failure."""
    target = (url or "").strip()
    if not is_public_http_url(target):
        return "", ""
    parsed = urlparse(target)
    host = (parsed.hostname or "").lower()
    try:
        async with httpx.AsyncClient(timeout=8.0, headers={"User-Agent": _UA}) as client:
            if host in ("youtu.be", "www.youtube.com", "youtube.com", "m.youtube.com"):
                oembed = "https://www.youtube.com/oembed?format=json&url=" + quote(target, safe="")
                res = await _get(client, oembed)
                if res is not None and res.status_code == 200:
                    data = res.json()
                    title = str(data.get("title") or "YouTube").strip()
                    author = str(data.get("author_name") or "").strip()
                    body = f"{title}\nChannel: {author}\nURL: {target}\n"
                    return title, body.strip()
            if "wikipedia.org" in host:
                slug = parsed.path.rstrip("/").split("/")[-1]
                if slug:
                    summary = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(slug)}"
                    res = await _get(client, summary)
                    if res is not None and res.status_code == 200:
                        data = res.json()
                        title = str(data.get("title") or slug).strip()
                        extract = str(data.get("extract") or "").strip()
                        if extract:
                            return title, f"{title}\n{extract}\nSource: {target}"
            res = await _get(client, target)
            if res is None or res.status_code >= 400:
                return "", ""
            ctype = (res.headers.get("content-type") or "").lower()
            raw = res.content[:_MAX_BYTES]
            if "html" in ctype or raw[:200].lower().lstrip().startswith(b"<!doctype") or raw[:200].lstrip().startswith(b"<html"):
                text_raw = raw.decode("utf-8", errors="replace")
                title = _title_from_html(text_raw) or host
                body = html_to_text(text_raw)[:6000]
                return title, f"{title}\n{body}\nSource: {target}".strip()
            if "json" in ctype:
                body = raw.decode("utf-8", errors="replace")[:4000]
                return host, body
            text = raw.decode("utf-8", errors="replace")
            text = html_to_text(text) if "<" in text[:200] else text
            return host, text[:6000].strip()
    except Exception:
        return "", ""


async def search_web(query: str) -> str:
    """Pull real public snippets for a tutor question. Empty string if nothing comes back."""
    q = _WS_RE.sub(" ", (query or "").strip())[:240]
    if not q:
        return ""
    chunks: List[str] = []
    try:
        async with httpx.AsyncClient(timeout=8.0, headers={"User-Agent": _UA}) as client:
            wiki = (
                "https://en.wikipedia.org/w/api.php?"
                + urlencode(
                    {
                        "action": "query",
                        "list": "search",
                        "srsearch": q,
                        "srlimit": "3",
                        "utf8": "1",
                        "format": "json",
                    }
                )
            )
            res = await client.get(wiki)
            titles: List[str] = []
            if res.status_code == 200:
                hits = ((res.json().get("query") or {}).get("search") or [])[:3]
                for hit in hits:
                    title = str(hit.get("title") or "").strip()
                    if title:
                        titles.append(title)
                    snippet = html_to_text(str(hit.get("snippet") or ""))
                    if title and snippet:
                        chunks.append(f"- {title}: {snippet}")
            if titles:
                extract_url = (
                    "https://en.wikipedia.org/w/api.php?"
                    + urlencode(
                        {
                            "action": "query",
                            "prop": "extracts",
                            "exintro": "1",
                            "explaintext": "1",
                            "titles": titles[0],
                            "format": "json",
                        }
                    )
                )
                ex = await client.get(extract_url)
                if ex.status_code == 200:
                    pages = ((ex.json().get("query") or {}).get("pages") or {})
                    for page in pages.values():
                        extract = str(page.get("extract") or "").strip()
                        if extract:
                            chunks.insert(0, extract[:900])
                            break
            ddg = "https://api.duckduckgo.com/?" + urlencode(
                {"q": q, "format": "json", "no_html": "1", "skip_disambig": "1"}
            )
            dres = await client.get(ddg)
            if dres.status_code == 200:
                data = dres.json()
                abstract = str(data.get("AbstractText") or "").strip()
                if abstract:
                    heading = str(data.get("Heading") or "Web").strip()
                    chunks.append(f"{heading}: {abstract[:700]}")
                for topic in (data.get("RelatedTopics") or [])[:3]:
                    if isinstance(topic, dict) and topic.get("Text"):
                        chunks.append("- " + str(topic["Text"])[:300])
    except Exception:
        return ""
    # De-dupe while keeping order.
    seen = set()
    out: List[str] = []
    for chunk in chunks:
        key = chunk[:80]
        if key in seen:
            continue
        seen.add(key)
        out.append(chunk)
    return "\n".join(out)[:3500]


def drive_auth_url(user_id: str) -> Optional[str]:
    cfg = drive_env_status()
    if not cfg["configured"]:
        return None
    params = {
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "response_type": "code",
        "scope": "https://www.googleapis.com/auth/drive.readonly",
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": sign_drive_state(user_id),
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(params)


async def exchange_drive_code(code: str) -> Optional[Dict[str, Any]]:
    cfg = drive_env_status()
    if not cfg["configured"] or not code:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": cfg["client_id"],
                    "client_secret": cfg["client_secret"],
                    "redirect_uri": cfg["redirect_uri"],
                    "grant_type": "authorization_code",
                },
            )
        if res.status_code >= 400:
            return None
        data = res.json()
        if not data.get("access_token"):
            return None
        return {
            "access_token": data.get("access_token"),
            "refresh_token": data.get("refresh_token"),
            "expires_at": int(time.time()) + int(data.get("expires_in") or 3600) - 30,
        }
    except Exception:
        return None


async def refresh_drive_access(token: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    cfg = drive_env_status()
    refresh = (token or {}).get("refresh_token")
    if not cfg["configured"] or not refresh:
        return None
    if token.get("access_token") and int(token.get("expires_at") or 0) > int(time.time()) + 15:
        return token
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": cfg["client_id"],
                    "client_secret": cfg["client_secret"],
                    "refresh_token": refresh,
                    "grant_type": "refresh_token",
                },
            )
        if res.status_code >= 400:
            return None
        data = res.json()
        token = dict(token)
        token["access_token"] = data.get("access_token")
        token["expires_at"] = int(time.time()) + int(data.get("expires_in") or 3600) - 30
        if data.get("refresh_token"):
            token["refresh_token"] = data["refresh_token"]
        return token
    except Exception:
        return None


async def list_drive_files(access_token: str) -> List[Dict[str, Any]]:
    if not access_token:
        return []
    params = {
        "pageSize": "20",
        "orderBy": "modifiedTime desc",
        "fields": "files(id,name,mimeType,modifiedTime)",
        "q": "trashed = false and (mimeType contains 'application/' or mimeType contains 'text/' or mimeType contains 'image/' or mimeType contains 'google-apps')",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            res = await client.get(
                "https://www.googleapis.com/drive/v3/files",
                params=params,
                headers={"Authorization": "Bearer " + access_token},
            )
        if res.status_code >= 400:
            return []
        files = res.json().get("files") or []
        out = []
        for f in files:
            if not isinstance(f, dict) or not f.get("id"):
                continue
            out.append(
                {
                    "id": f.get("id"),
                    "name": f.get("name") or "Untitled",
                    "mime_type": f.get("mimeType") or "",
                    "modified_time": f.get("modifiedTime") or "",
                }
            )
        return out
    except Exception:
        return []


_EXPORT_MIME = {
    "application/vnd.google-apps.document": "text/plain",
    "application/vnd.google-apps.presentation": "text/plain",
    "application/vnd.google-apps.spreadsheet": "text/csv",
}


async def download_drive_file(access_token: str, file_id: str) -> Optional[Dict[str, Any]]:
    if not access_token or not file_id:
        return None
    headers = {"Authorization": "Bearer " + access_token}
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            meta_res = await client.get(
                f"https://www.googleapis.com/drive/v3/files/{quote(file_id)}",
                params={"fields": "id,name,mimeType"},
                headers=headers,
            )
            if meta_res.status_code >= 400:
                return None
            meta = meta_res.json()
            mime = meta.get("mimeType") or ""
            name = meta.get("name") or "Drive file"
            export_as = _EXPORT_MIME.get(mime)
            if export_as:
                res = await client.get(
                    f"https://www.googleapis.com/drive/v3/files/{quote(file_id)}/export",
                    params={"mimeType": export_as},
                    headers=headers,
                )
            else:
                res = await client.get(
                    f"https://www.googleapis.com/drive/v3/files/{quote(file_id)}",
                    params={"alt": "media"},
                    headers=headers,
                )
            if res.status_code >= 400:
                return None
            raw = res.content[:_MAX_BYTES]
            ctype = (res.headers.get("content-type") or export_as or "").lower()
            if "html" in ctype:
                text = html_to_text(raw.decode("utf-8", errors="replace"))
            else:
                text = raw.decode("utf-8", errors="replace")
                if "\x00" in text[:200]:
                    text = f"(Binary file {name} imported from Google Drive. Ask about its filename; text extraction needs a PDF or Doc export.)"
            text = text.strip()[:8000]
            return {"name": name, "mime_type": mime, "text": text or name}
    except Exception:
        return None
