"""
Server-side OAuth 2.0 / OpenID Connect sign-in for Google and Microsoft.

Both providers use the authorization-code flow with a signed state cookie, PKCE
(S256), and an OIDC nonce. The ID token is verified (signature, audience,
expiry, issuer, nonce) before any account is created or linked.

Redirect URIs are derived from BASE_URL:

- Google:    {BASE_URL}/auth/callback/google
- Microsoft: {BASE_URL}/auth/callback/microsoft

Production (BASE_URL=https://www.lucidpie.com):

- Google authorized redirect URI: https://www.lucidpie.com/auth/callback/google
- Google JavaScript origin:       https://www.lucidpie.com
- Microsoft redirect URI:         https://www.lucidpie.com/auth/callback/microsoft

Microsoft uses the Entra ID "common" tenant so personal Microsoft accounts and
work/school accounts can both sign in.

Email linking policy
--------------------
Google's ID token includes ``email_verified``. We link to an existing LucidPie
account only when that claim is true.

Microsoft Identity Platform does not reliably emit ``email_verified``, and
``preferred_username`` / ``email`` on work or school tokens are mutable
directory attributes. ``xms_edov`` only means the tenant verified that it owns
the email's domain, which a directory admin can assign. Those signals are not
treated as proof that this sign-in controls an existing LucidPie mailbox.

A Microsoft email is safe to link onto an existing account only when:

- the token's ``email_verified`` claim is explicitly true, or
- the token is from the Microsoft Account consumer tenant
  (9188040d-6c67-4c5b-b112-36a304b66dad) and the address is that account's
  sign-in alias. Personal Microsoft accounts must verify that alias.

Otherwise, if the email is already registered, sign-in is refused and nothing
is linked. If the email is new, an account is still created automatically and
``email_verified`` stays false until the user completes LucidPie's own email
verification. Returning visits match the stored provider subject, not the email.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, Optional
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse

from lucidpie import auth
from lucidpie.auth import (
    OAuthAccountLinkError,
    OAuthIdentityConflict,
    resolve_oauth_login,
)

OAUTH_TXN_COOKIE = "lp_oauth_txn"
OAUTH_TXN_TTL_SECONDS = 10 * 60

# Personal Microsoft accounts (Outlook, Hotmail, Live) live in this tenant.
MICROSOFT_CONSUMER_TENANT_ID = "9188040d-6c67-4c5b-b112-36a304b66dad"

ERROR_CODES = {
    "oauth_denied",
    "oauth_state",
    "oauth_email",
    "oauth_unverified",
    "oauth_conflict",
    "oauth_failed",
    "oauth_unavailable",
}

GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")


class OAuthFlowError(Exception):
    """A sign-in attempt that should return the user to login or signup."""

    def __init__(self, code: str, origin: str = "login"):
        self.code = code if code in ERROR_CODES else "oauth_failed"
        self.origin = "signup" if origin == "signup" else "login"
        super().__init__(self.code)


@dataclass(frozen=True)
class OAuthProvider:
    name: str
    authorize_url: str
    token_url: str
    jwks_url: str
    scopes: str
    client_id_env: str
    client_secret_env: str


@dataclass(frozen=True)
class CompletedOAuthLogin:
    user: dict
    action: str
    next_path: str
    origin: str


PROVIDERS: Dict[str, OAuthProvider] = {
    "google": OAuthProvider(
        name="google",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        jwks_url="https://www.googleapis.com/oauth2/v3/certs",
        scopes="openid email profile",
        client_id_env="GOOGLE_CLIENT_ID",
        client_secret_env="GOOGLE_CLIENT_SECRET",
    ),
    "microsoft": OAuthProvider(
        name="microsoft",
        authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
        token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",
        jwks_url="https://login.microsoftonline.com/common/discovery/v2.0/keys",
        scopes="openid email profile",
        client_id_env="MICROSOFT_CLIENT_ID",
        client_secret_env="MICROSOFT_CLIENT_SECRET",
    ),
}

_JWKS_CLIENTS: Dict[str, jwt.PyJWKClient] = {}


def app_base_url() -> str:
    """Public origin used to build OAuth redirect URIs. No trailing slash."""
    return os.getenv("BASE_URL", "http://localhost:8000").strip().rstrip("/")


def provider_redirect_uri(provider: str) -> str:
    return f"{app_base_url()}/auth/callback/{provider}"


def provider_configured(provider: str) -> bool:
    spec = PROVIDERS.get(provider)
    if spec is None:
        return False
    client_id = os.getenv(spec.client_id_env, "").strip()
    client_secret = os.getenv(spec.client_secret_env, "").strip()
    return bool(client_id and client_secret)


def enabled_providers() -> Dict[str, bool]:
    """Which buttons the login and signup pages should show."""
    return {name: provider_configured(name) for name in PROVIDERS}


def safe_next_path(value: Optional[str]) -> str:
    """Allow only same-site relative paths after sign-in."""
    if not isinstance(value, str):
        return "/dashboard"
    path = value.strip()
    if not path or len(path) > 512:
        return "/dashboard"
    if not path.startswith("/") or path.startswith("//") or path.startswith("/\\"):
        return "/dashboard"
    if "\\" in path or "://" in path:
        return "/dashboard"
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in path):
        return "/dashboard"
    lowered = path.lower()
    if "%2f%2f" in lowered or "%5c" in lowered or "%00" in lowered:
        return "/dashboard"
    return path


def pkce_challenge(verifier: str) -> str:
    """S256 code challenge for an RFC 7636 code verifier."""
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _new_code_verifier() -> str:
    # token_urlsafe(64) is 86 characters, inside the 43-128 verifier range.
    return secrets.token_urlsafe(64)


def _consteq(left: object, right: object) -> bool:
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    if len(left) != len(right):
        return False
    return secrets.compare_digest(left, right)


def _claim_true(value: object) -> bool:
    if value is True:
        return True
    if isinstance(value, str) and value.strip().lower() == "true":
        return True
    return False


def _signin_origin(started_from: Optional[str]) -> str:
    return "signup" if started_from == "signup" else "login"


def cookie_secure(request: Request) -> bool:
    """Mark the transaction cookie Secure on HTTPS, including Render's proxy."""
    forwarded = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if request.url.scheme == "https" or forwarded == "https":
        return True
    if os.getenv("PRODUCTION", "").lower() == "true" and app_base_url().startswith("https://"):
        return True
    return False


def _set_txn_cookie(response, request: Request, token: str) -> None:
    response.set_cookie(
        key=OAUTH_TXN_COOKIE,
        value=token,
        max_age=OAUTH_TXN_TTL_SECONDS,
        httponly=True,
        secure=cookie_secure(request),
        samesite="lax",
        path="/auth",
    )


def _clear_txn_cookie(response, request: Request) -> None:
    response.delete_cookie(
        OAUTH_TXN_COOKIE,
        path="/auth",
        secure=cookie_secure(request),
        httponly=True,
        samesite="lax",
    )


def _sign_txn(payload: dict) -> str:
    body = dict(payload)
    body["exp"] = datetime.utcnow() + timedelta(seconds=OAUTH_TXN_TTL_SECONDS)
    token = jwt.encode(body, auth.JWT_SECRET, algorithm="HS256")
    if isinstance(token, bytes):
        token = token.decode("ascii")
    return token


def read_oauth_txn(token: Optional[str]) -> dict:
    if not token or not isinstance(token, str):
        raise OAuthFlowError("oauth_state")
    try:
        payload = jwt.decode(token, auth.JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise OAuthFlowError("oauth_state") from exc
    if not isinstance(payload, dict):
        raise OAuthFlowError("oauth_state")
    return payload


def _credentials(provider: str) -> tuple:
    spec = PROVIDERS[provider]
    client_id = os.getenv(spec.client_id_env, "").strip()
    client_secret = os.getenv(spec.client_secret_env, "").strip()
    if not client_id or not client_secret:
        raise OAuthFlowError("oauth_unavailable")
    return client_id, client_secret


def build_authorize_url(provider: str, *, state: str, nonce: str, code_challenge: str) -> str:
    spec = PROVIDERS[provider]
    client_id, _secret = _credentials(provider)
    params = {
        "client_id": client_id,
        "redirect_uri": provider_redirect_uri(provider),
        "response_type": "code",
        "scope": spec.scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if provider == "microsoft":
        # Authorization-code response on the query string, for a Web platform.
        params["response_mode"] = "query"
    return f"{spec.authorize_url}?{urlencode(params)}"


def begin_oauth(
    provider: str,
    request: Request,
    *,
    return_to: Optional[str],
    started_from: Optional[str],
) -> RedirectResponse:
    origin = _signin_origin(started_from)
    if provider not in PROVIDERS or not provider_configured(provider):
        raise OAuthFlowError("oauth_unavailable", origin=origin)

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = _new_code_verifier()
    try:
        authorize_url = build_authorize_url(
            provider,
            state=state,
            nonce=nonce,
            code_challenge=pkce_challenge(code_verifier),
        )
    except OAuthFlowError as exc:
        raise OAuthFlowError(exc.code, origin=origin) from exc
    txn = _sign_txn({
        "state": state,
        "nonce": nonce,
        "code_verifier": code_verifier,
        "provider": provider,
        "next": safe_next_path(return_to),
        "origin": origin,
    })
    response = RedirectResponse(url=authorize_url, status_code=302)
    response.headers["Cache-Control"] = "no-store"
    _set_txn_cookie(response, request, txn)
    return response


def oauth_error_redirect(request: Request, origin: Optional[str], code: str) -> RedirectResponse:
    page = "/signup" if origin == "signup" else "/login"
    safe_code = code if code in ERROR_CODES else "oauth_failed"
    response = RedirectResponse(url=f"{page}?error={safe_code}", status_code=302)
    response.headers["Cache-Control"] = "no-store"
    _clear_txn_cookie(response, request)
    return response


def _jwks_client(provider: str) -> jwt.PyJWKClient:
    existing = _JWKS_CLIENTS.get(provider)
    if existing is not None:
        return existing
    spec = PROVIDERS[provider]
    client = jwt.PyJWKClient(spec.jwks_url, cache_keys=True, lifespan=3600, timeout=10)
    _JWKS_CLIENTS[provider] = client
    return client


def get_signing_key(provider: str, id_token: str):
    """Return the public key for an ID token. Tests replace this."""
    try:
        return _jwks_client(provider).get_signing_key_from_jwt(id_token).key
    except OAuthFlowError:
        raise
    except Exception as exc:
        raise OAuthFlowError("oauth_failed") from exc


def _expected_microsoft_issuer(claims: dict) -> str:
    tid = str(claims.get("tid") or "").strip()
    if len(tid) != 36 or tid.count("-") != 4:
        raise OAuthFlowError("oauth_failed")
    # Reject anything that is not a hex GUID so the issuer cannot be steered.
    hexdigits = set("0123456789abcdef")
    if any(ch not in hexdigits and ch != "-" for ch in tid.lower()):
        raise OAuthFlowError("oauth_failed")
    return f"https://login.microsoftonline.com/{tid}/v2.0"


def verify_id_token(provider: str, id_token: str, *, nonce: str, client_id: str) -> dict:
    """Verify an OpenID Connect ID token and return its claims."""
    if provider not in PROVIDERS or not isinstance(id_token, str) or id_token.count(".") != 2:
        raise OAuthFlowError("oauth_failed")
    key = get_signing_key(provider, id_token)
    try:
        claims = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=client_id,
            options={"verify_iss": False, "require": ["exp", "aud", "sub"]},
            leeway=60,
        )
    except jwt.PyJWTError as exc:
        raise OAuthFlowError("oauth_failed") from exc
    if not isinstance(claims, dict):
        raise OAuthFlowError("oauth_failed")

    issuer = str(claims.get("iss") or "")
    if provider == "google":
        if issuer.rstrip("/") not in GOOGLE_ISSUERS and issuer not in GOOGLE_ISSUERS:
            raise OAuthFlowError("oauth_failed")
    elif provider == "microsoft":
        expected = _expected_microsoft_issuer(claims).rstrip("/")
        if issuer.lower() != expected.lower():
            raise OAuthFlowError("oauth_failed")
        version = claims.get("ver")
        if version is not None and str(version) != "2.0":
            raise OAuthFlowError("oauth_failed")
    else:
        raise OAuthFlowError("oauth_failed")

    token_nonce = claims.get("nonce")
    if not _consteq(token_nonce if isinstance(token_nonce, str) else "", nonce):
        raise OAuthFlowError("oauth_state")

    azp = claims.get("azp")
    if isinstance(azp, str) and azp and not _consteq(azp, client_id):
        raise OAuthFlowError("oauth_failed")
    return claims


def microsoft_email_is_safe_to_link(claims: dict) -> bool:
    """
    Whether a Microsoft identity may be attached to an existing LucidPie account.

    See the module docstring. Work and school emails are not linked unless
    ``email_verified`` is explicitly true. ``xms_edov`` is intentionally ignored.
    """
    if not isinstance(claims, dict):
        return False
    if _claim_true(claims.get("email_verified")) and _microsoft_email(claims):
        return True
    tid = str(claims.get("tid") or "").strip().lower()
    if tid != MICROSOFT_CONSUMER_TENANT_ID:
        return False
    preferred = str(claims.get("preferred_username") or "").strip().lower()
    if "@" not in preferred or any(ch.isspace() for ch in preferred):
        return False
    # The consumer sign-in alias is the verified mailbox for a personal account.
    return True


def _microsoft_email(claims: dict) -> str:
    email_claim = str(claims.get("email") or "").strip()
    preferred = str(claims.get("preferred_username") or "").strip()
    tid = str(claims.get("tid") or "").strip().lower()
    if tid == MICROSOFT_CONSUMER_TENANT_ID and "@" in preferred:
        return preferred.lower()
    if "@" in email_claim:
        return email_claim.lower()
    if "@" in preferred:
        return preferred.lower()
    return ""


def identity_from_claims(provider: str, claims: dict) -> dict:
    """Map verified ID token claims to the fields stored on a LucidPie user."""
    if not isinstance(claims, dict):
        raise OAuthFlowError("oauth_failed")
    name = str(claims.get("name") or "").strip()[:200]
    if provider == "google":
        oauth_id = str(claims.get("sub") or "").strip()
        email = str(claims.get("email") or "").strip().lower()
        email_verified = _claim_true(claims.get("email_verified"))
    elif provider == "microsoft":
        oauth_id = str(claims.get("oid") or claims.get("sub") or "").strip()
        email = _microsoft_email(claims)
        email_verified = microsoft_email_is_safe_to_link(claims)
    else:
        raise OAuthFlowError("oauth_failed")
    if not oauth_id:
        raise OAuthFlowError("oauth_failed")
    if not email or "@" not in email:
        raise OAuthFlowError("oauth_email")
    return {
        "oauth_id": oauth_id,
        "email": email,
        "email_verified": email_verified,
        "name": name,
    }


async def exchange_code(provider: str, code: str, code_verifier: str) -> dict:
    """Exchange an authorization code. The client secret stays on the server."""
    spec = PROVIDERS[provider]
    client_id, client_secret = _credentials(provider)
    data = {
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": provider_redirect_uri(provider),
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
    }
    if provider == "microsoft":
        data["scope"] = spec.scopes
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
            response = await client.post(spec.token_url, data=data)
    except httpx.HTTPError as exc:
        print(f"[OAuth] {provider} token endpoint request failed")
        raise OAuthFlowError("oauth_failed") from exc
    if response.status_code != 200:
        error_code = None
        try:
            error_code = response.json().get("error")
        except Exception:
            error_code = None
        print(f"[OAuth] {provider} token exchange failed: HTTP {response.status_code} error={error_code}")
        raise OAuthFlowError("oauth_failed")
    try:
        body = response.json()
    except Exception as exc:
        raise OAuthFlowError("oauth_failed") from exc
    if not isinstance(body, dict) or not body.get("id_token"):
        raise OAuthFlowError("oauth_failed")
    return body


async def complete_oauth(
    provider: str,
    request: Request,
    *,
    code: Optional[str],
    state: Optional[str],
    error: Optional[str],
) -> CompletedOAuthLogin:
    """Validate the callback and resolve the LucidPie user. Does not issue a JWT."""
    if provider not in PROVIDERS:
        raise OAuthFlowError("oauth_unavailable")

    txn = read_oauth_txn(request.cookies.get(OAUTH_TXN_COOKIE))
    origin = _signin_origin(txn.get("origin") if isinstance(txn.get("origin"), str) else None)
    try:
        if not _consteq(txn.get("provider"), provider) or not _consteq(txn.get("state"), state or ""):
            raise OAuthFlowError("oauth_state", origin=origin)
        if error:
            if error in ("access_denied", "consent_required"):
                raise OAuthFlowError("oauth_denied", origin=origin)
            raise OAuthFlowError("oauth_failed", origin=origin)
        if not code or not isinstance(code, str):
            raise OAuthFlowError("oauth_failed", origin=origin)
        code_verifier = txn.get("code_verifier")
        nonce = txn.get("nonce")
        if not isinstance(code_verifier, str) or not isinstance(nonce, str):
            raise OAuthFlowError("oauth_state", origin=origin)
        if not provider_configured(provider):
            raise OAuthFlowError("oauth_unavailable", origin=origin)

        client_id, _secret = _credentials(provider)
        token_body = await exchange_code(provider, code, code_verifier)
        claims = verify_id_token(
            provider,
            token_body.get("id_token"),
            nonce=nonce,
            client_id=client_id,
        )
        identity = identity_from_claims(provider, claims)
        try:
            user, action = resolve_oauth_login(
                provider=provider,
                oauth_id=identity["oauth_id"],
                email=identity["email"],
                email_verified=bool(identity["email_verified"]),
                name=identity.get("name") or "",
            )
        except OAuthAccountLinkError as exc:
            raise OAuthFlowError("oauth_unverified", origin=origin) from exc
        except OAuthIdentityConflict as exc:
            raise OAuthFlowError("oauth_conflict", origin=origin) from exc
        except ValueError as exc:
            text = str(exc).lower()
            if "email" in text:
                raise OAuthFlowError("oauth_email", origin=origin) from exc
            raise OAuthFlowError("oauth_failed", origin=origin) from exc
        print(f"[OAuth] {provider} login action={action} email={user.get('email')}")
        return CompletedOAuthLogin(
            user=user,
            action=action,
            next_path=safe_next_path(txn.get("next") if isinstance(txn.get("next"), str) else None),
            origin=origin,
        )
    except OAuthFlowError as exc:
        if exc.origin == "login" and origin == "signup":
            raise OAuthFlowError(exc.code, origin=origin) from exc
        raise


def render_signed_in_page(
    request: Request,
    *,
    token: str,
    user: dict,
    next_path: str,
    created: bool,
) -> HTMLResponse:
    """
    Hand the existing JWT to localStorage, then continue in the app.

    The token is embedded in the document, not the URL, so it is not written
    to access logs or sent onward as a Referer.
    """
    payload = {
        "token": token,
        "created": bool(created),
        "next": safe_next_path(next_path),
        "user": {
            "user_id": user.get("user_id"),
            "email": user.get("email"),
            "name": user.get("name") or "",
            "credits": user.get("credits", 0),
            "email_verified": bool(user.get("email_verified", False)),
        },
    }
    encoded = (
        json.dumps(payload)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    html = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<title>Signing in - LucidPie</title>
</head>
<body>
<p style="font-family: sans-serif;">Signing you in…</p>
<script id="oauth-session" type="application/json">__OAUTH_SESSION_JSON__</script>
<script>
(function () {
  try {
    var data = JSON.parse(document.getElementById('oauth-session').textContent);
    if (!data || typeof data.token !== 'string' || !data.token) {
      window.location.replace('/login?error=oauth_failed');
      return;
    }
    localStorage.setItem('token', data.token);
    localStorage.setItem('user', JSON.stringify(data.user || {}));
    sessionStorage.setItem('justLoggedIn', 'true');
    var next = (typeof data.next === 'string') ? data.next : '/dashboard';
    if (next.charAt(0) !== '/' || next.charAt(1) === '/' || next.indexOf('\\\\') !== -1 || next.indexOf('://') !== -1) {
      next = '/dashboard';
    }
    if (data.created && data.user && data.user.email_verified === false) {
      sessionStorage.setItem('justSignedUp', 'true');
      var dest = '/verify-email';
      if (next !== '/dashboard') {
        dest += '?return=' + encodeURIComponent(next);
      }
      window.location.replace(dest);
      return;
    }
    window.location.replace(next);
  } catch (e) {
    window.location.replace('/login?error=oauth_failed');
  }
})();
</script>
</body>
</html>
"""
    # The JS source must contain a real backslash-backslash so indexOf checks
    # for a backslash character. The placeholder above uses a doubled escape
    # because this is a normal Python string. Confirm the page actually has it.
    html = html.replace("__OAUTH_SESSION_JSON__", encoded)
    response = HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "Referrer-Policy": "no-referrer",
        },
    )
    _clear_txn_cookie(response, request)
    return response
