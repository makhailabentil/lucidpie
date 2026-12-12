"""Google and Microsoft sign-in: OAuth request, ID tokens, and account linking."""

import json
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from lucidpie import auth
from lucidpie.auth import (
    OAuthAccountLinkError,
    OAuthIdentityConflict,
    authenticate_user,
    create_user,
    find_user_by_oauth,
    generate_reset_token,
    get_user_credits,
    resolve_oauth_login,
)
from lucidpie import oauth_flow
from lucidpie.oauth_flow import (
    MICROSOFT_CONSUMER_TENANT_ID,
    OAuthFlowError,
    enabled_providers,
    identity_from_claims,
    microsoft_email_is_safe_to_link,
    pkce_challenge,
    provider_redirect_uri,
    safe_next_path,
    verify_id_token,
)


@pytest.fixture
def auth_db(tmp_path, monkeypatch):
    monkeypatch.setattr(auth, "USERS_DB", tmp_path / "users.json")
    monkeypatch.setattr(auth, "CREDITS_DB", tmp_path / "credits.json")
    monkeypatch.setattr(auth, "RESET_TOKENS_DB", tmp_path / "reset_tokens.json")
    monkeypatch.setattr(auth, "VERIFICATION_TOKENS_DB", tmp_path / "verification_tokens.json")
    return tmp_path


def _rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _id_token(key, claims):
    return jwt.encode(claims, key, algorithm="RS256")


def _google_claims(**overrides):
    now = datetime.utcnow()
    claims = {
        "sub": "google-subject",
        "email": "ada@example.com",
        "email_verified": True,
        "name": "Ada Lovelace",
        "iss": "https://accounts.google.com",
        "aud": "google-client",
        "nonce": "nonce-1",
        "exp": now + timedelta(minutes=5),
        "iat": now,
    }
    claims.update(overrides)
    return claims


def test_pkce_s256_matches_rfc_7636_vector():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert pkce_challenge(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_code_verifier_length_is_within_rfc_limits():
    verifier = oauth_flow._new_code_verifier()
    assert 43 <= len(verifier) <= 128
    assert pkce_challenge(verifier)


def test_redirect_uri_uses_base_url(monkeypatch):
    monkeypatch.setenv("BASE_URL", "https://www.lucidpie.com/")
    assert provider_redirect_uri("google") == "https://www.lucidpie.com/auth/callback/google"
    assert provider_redirect_uri("microsoft") == "https://www.lucidpie.com/auth/callback/microsoft"


def test_redirect_uri_defaults_to_localhost(monkeypatch):
    monkeypatch.delenv("BASE_URL", raising=False)
    assert provider_redirect_uri("google") == "http://localhost:8000/auth/callback/google"


def test_provider_buttons_follow_env(monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("MICROSOFT_CLIENT_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_CLIENT_SECRET", raising=False)
    assert enabled_providers() == {"google": False, "microsoft": False}

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "gid")
    assert enabled_providers()["google"] is False
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "gsec")
    assert enabled_providers()["google"] is True
    assert enabled_providers()["microsoft"] is False

    monkeypatch.setenv("MICROSOFT_CLIENT_ID", "mid")
    monkeypatch.setenv("MICROSOFT_CLIENT_SECRET", "msec")
    assert enabled_providers() == {"google": True, "microsoft": True}


def test_safe_next_path_rejects_open_redirects():
    assert safe_next_path("/pricing?plan=pro") == "/pricing?plan=pro"
    assert safe_next_path(None) == "/dashboard"
    assert safe_next_path("https://evil.example/phish") == "/dashboard"
    assert safe_next_path("//evil.example") == "/dashboard"
    assert safe_next_path("/\\evil") == "/dashboard"
    assert safe_next_path("/%2f%2fevil.example") == "/dashboard"


def test_microsoft_personal_account_email_is_safe_to_link():
    claims = {
        "tid": MICROSOFT_CONSUMER_TENANT_ID,
        "preferred_username": "Person@Outlook.com",
        "email": "person@outlook.com",
    }
    assert microsoft_email_is_safe_to_link(claims) is True


def test_microsoft_work_email_is_not_safe_without_email_verified():
    claims = {
        "tid": "11111111-2222-3333-4444-555555555555",
        "email": "student@university.edu",
        "preferred_username": "student@university.edu",
        "xms_edov": True,
    }
    assert microsoft_email_is_safe_to_link(claims) is False


def test_microsoft_explicit_email_verified_is_safe():
    claims = {
        "tid": "11111111-2222-3333-4444-555555555555",
        "email": "student@university.edu",
        "email_verified": "true",
    }
    assert microsoft_email_is_safe_to_link(claims) is True


def test_verify_google_id_token_and_reject_bad_signature_nonce_and_issuer(monkeypatch):
    key = _rsa_key()
    other = _rsa_key()
    token = _id_token(key, _google_claims())
    monkeypatch.setattr(oauth_flow, "get_signing_key", lambda provider, id_token: key.public_key())

    claims = verify_id_token("google", token, nonce="nonce-1", client_id="google-client")
    identity = identity_from_claims("google", claims)
    assert identity["email"] == "ada@example.com"
    assert identity["email_verified"] is True
    assert identity["oauth_id"] == "google-subject"

    monkeypatch.setattr(oauth_flow, "get_signing_key", lambda provider, id_token: other.public_key())
    with pytest.raises(OAuthFlowError) as bad_sig:
        verify_id_token("google", token, nonce="nonce-1", client_id="google-client")
    assert bad_sig.value.code == "oauth_failed"

    monkeypatch.setattr(oauth_flow, "get_signing_key", lambda provider, id_token: key.public_key())
    with pytest.raises(OAuthFlowError) as bad_nonce:
        verify_id_token("google", token, nonce="other-nonce", client_id="google-client")
    assert bad_nonce.value.code == "oauth_state"

    wrong_iss = _id_token(key, _google_claims(iss="https://evil.example"))
    with pytest.raises(OAuthFlowError) as bad_iss:
        verify_id_token("google", wrong_iss, nonce="nonce-1", client_id="google-client")
    assert bad_iss.value.code == "oauth_failed"

    hs_token = jwt.encode(_google_claims(), "not-the-rsa-key", algorithm="HS256")
    with pytest.raises(OAuthFlowError):
        verify_id_token("google", hs_token, nonce="nonce-1", client_id="google-client")


def test_verify_microsoft_id_token_issuer_must_match_tenant(monkeypatch):
    key = _rsa_key()
    monkeypatch.setattr(oauth_flow, "get_signing_key", lambda provider, id_token: key.public_key())
    tid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    now = datetime.utcnow()
    good = {
        "sub": "ms-sub",
        "oid": "ms-oid",
        "tid": tid,
        "iss": f"https://login.microsoftonline.com/{tid}/v2.0",
        "aud": "ms-client",
        "nonce": "n1",
        "ver": "2.0",
        "exp": now + timedelta(minutes=5),
        "iat": now,
        "preferred_username": "student@university.edu",
        "email": "student@university.edu",
    }
    token = _id_token(key, good)
    claims = verify_id_token("microsoft", token, nonce="n1", client_id="ms-client")
    identity = identity_from_claims("microsoft", claims)
    assert identity["oauth_id"] == "ms-oid"
    assert identity["email"] == "student@university.edu"
    assert identity["email_verified"] is False

    bad = dict(good)
    bad["iss"] = "https://login.microsoftonline.com/common/v2.0"
    with pytest.raises(OAuthFlowError) as exc:
        verify_id_token("microsoft", _id_token(key, bad), nonce="n1", client_id="ms-client")
    assert exc.value.code == "oauth_failed"


def test_new_social_user_gets_credits_and_second_login_is_the_same_account(auth_db):
    user, action = resolve_oauth_login(
        provider="google",
        oauth_id="gsub",
        email="New.User@Example.com",
        email_verified=True,
        name="New User",
    )
    assert action == "created"
    assert user["email"] == "new.user@example.com"
    assert user["auth_method"] == "oauth"
    assert user["email_verified"] is True
    assert get_user_credits(user["user_id"]) == 3
    assert authenticate_user("new.user@example.com", "whatever") is None

    again, again_action = resolve_oauth_login(
        provider="google",
        oauth_id="gsub",
        email="new.user@example.com",
        email_verified=True,
        name="New User",
    )
    assert again_action == "existing"
    assert again["user_id"] == user["user_id"]
    assert generate_reset_token("new.user@example.com") is None


def test_verified_email_links_password_account_without_removing_password(auth_db):
    created = create_user("ada@example.com", "secretpass", "Ada")
    assert created["email_verified"] is False
    linked, action = resolve_oauth_login(
        provider="google",
        oauth_id="gsub",
        email="Ada@Example.com",
        email_verified=True,
        name="",
    )
    assert action == "linked"
    assert linked["user_id"] == created["user_id"]
    assert linked["auth_method"] == "password"
    assert linked["email_verified"] is True
    assert authenticate_user("ada@example.com", "secretpass")["user_id"] == created["user_id"]
    assert find_user_by_oauth("google", "gsub")["user_id"] == created["user_id"]
    assert generate_reset_token("ada@example.com")


def test_unverified_provider_email_does_not_link_or_duplicate(auth_db):
    created = create_user("student@university.edu", "secretpass", "Student")
    with pytest.raises(OAuthAccountLinkError):
        resolve_oauth_login(
            provider="microsoft",
            oauth_id="ms-oid",
            email="student@university.edu",
            email_verified=False,
            name="Student",
        )
    assert find_user_by_oauth("microsoft", "ms-oid") is None
    saved = auth.load_users()["student@university.edu"]
    assert "oauth_identities" not in saved
    assert authenticate_user("student@university.edu", "secretpass")["user_id"] == created["user_id"]

    created_social, action = resolve_oauth_login(
        provider="microsoft",
        oauth_id="other-oid",
        email="new.student@university.edu",
        email_verified=False,
        name="New",
    )
    assert action == "created"
    assert created_social["email_verified"] is False
    with pytest.raises(OAuthAccountLinkError):
        resolve_oauth_login(
            provider="microsoft",
            oauth_id="attacker-oid",
            email="new.student@university.edu",
            email_verified=False,
        )


def test_same_provider_cannot_relink_a_different_subject(auth_db):
    resolve_oauth_login(
        provider="google",
        oauth_id="original",
        email="ada@example.com",
        email_verified=True,
        name="Ada",
    )
    with pytest.raises(OAuthIdentityConflict):
        resolve_oauth_login(
            provider="google",
            oauth_id="someone-else",
            email="ada@example.com",
            email_verified=True,
            name="Ada",
        )


def test_legacy_single_provider_fields_still_sign_in(auth_db):
    auth.save_users({
        "old@example.com": {
            "user_id": "legacy-user",
            "email": "old@example.com",
            "name": "Old",
            "auth_method": "oauth",
            "oauth_provider": "google",
            "oauth_id": "legacy-sub",
            "email_verified": True,
        }
    })
    user, action = resolve_oauth_login(
        provider="google",
        oauth_id="legacy-sub",
        email="old@example.com",
        email_verified=True,
        name="Old",
    )
    assert action == "existing"
    assert user["user_id"] == "legacy-user"
    assert user["oauth_identities"]["google"] == "legacy-sub"


def test_password_signup_still_starts_unverified(auth_db):
    user = create_user("plain@example.com", "secretpass", "Plain")
    assert user["auth_method"] == "password"
    assert user["email_verified"] is False
    assert "oauth_provider" not in user
    assert authenticate_user("plain@example.com", "secretpass")["user_id"] == user["user_id"]


@pytest.fixture
def client(auth_db, monkeypatch):
    import lucidpie.email_service as email_service

    monkeypatch.setattr(email_service, "send_login_notification_email", lambda *args, **kwargs: False)
    monkeypatch.setattr(email_service, "send_welcome_email", lambda *args, **kwargs: False)
    monkeypatch.setattr(email_service, "send_email_verification_email", lambda *args, **kwargs: False)
    monkeypatch.setattr(email_service, "send_password_reset_email", lambda *args, **kwargs: False)
    monkeypatch.setattr(email_service, "send_password_changed_email", lambda *args, **kwargs: False)
    from fastapi.testclient import TestClient
    from lucidpie.web_app import app

    return TestClient(app)


def _configure_providers(monkeypatch):
    monkeypatch.setenv("BASE_URL", "https://www.lucidpie.com")
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "google-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "google-secret")
    monkeypatch.setenv("MICROSOFT_CLIENT_ID", "ms-client")
    monkeypatch.setenv("MICROSOFT_CLIENT_SECRET", "ms-secret")


def _authorize_query(location):
    return parse_qs(urlparse(location).query)


def test_unconfigured_provider_redirects_instead_of_crashing(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("MICROSOFT_CLIENT_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_CLIENT_SECRET", raising=False)
    google = client.get("/auth/google", follow_redirects=False)
    assert google.status_code == 302
    assert google.headers["location"] == "/login?error=oauth_unavailable"
    signup = client.get("/auth/microsoft?from=signup", follow_redirects=False)
    assert signup.status_code == 302
    assert signup.headers["location"] == "/signup?error=oauth_unavailable"
    facebook = client.get("/auth/facebook", follow_redirects=False)
    assert facebook.status_code == 302
    assert "oauth_unavailable" in facebook.headers["location"]
    assert client.get("/api/auth/providers").json() == {"google": False, "microsoft": False}


def test_login_and_signup_pages_hide_providers_until_configured(client, monkeypatch):
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("MICROSOFT_CLIENT_ID", raising=False)
    monkeypatch.delenv("MICROSOFT_CLIENT_SECRET", raising=False)
    login = client.get("/login")
    assert login.status_code == 200
    assert "Continue with Google" in login.text
    assert "Continue with Microsoft" in login.text
    assert "Continue with Facebook" not in login.text
    assert '{"google":false,"microsoft":false}' in login.text
    assert 'data-provider="google"' in login.text
    assert 'data-provider="microsoft"' in login.text

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "google-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "google-secret")
    signup = client.get("/signup")
    assert '{"google":true,"microsoft":false}' in signup.text
    assert 'href="/auth/google?from=signup"' in signup.text
    assert 'href="/auth/microsoft?from=signup"' in signup.text


def test_authorize_redirect_uses_pkce_state_and_nonce(client, monkeypatch):
    _configure_providers(monkeypatch)
    response = client.get("/auth/google", params={"return": "https://evil.example"}, follow_redirects=False)
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    assert "google-secret" not in location
    query = _authorize_query(location)
    assert query["redirect_uri"] == ["https://www.lucidpie.com/auth/callback/google"]
    assert query["response_type"] == ["code"]
    assert query["scope"] == ["openid email profile"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["client_id"] == ["google-client"]
    txn = jwt.decode(response.cookies["lp_oauth_txn"], auth.JWT_SECRET, algorithms=["HS256"])
    assert txn["state"] == query["state"][0]
    assert txn["nonce"] == query["nonce"][0]
    assert pkce_challenge(txn["code_verifier"]) == query["code_challenge"][0]
    assert "code_verifier" not in location
    assert txn["next"] == "/dashboard"

    microsoft = client.get("/auth/microsoft", params={"return": "/pricing"}, follow_redirects=False)
    ms_location = microsoft.headers["location"]
    assert ms_location.startswith("https://login.microsoftonline.com/common/oauth2/v2.0/authorize?")
    ms_query = _authorize_query(ms_location)
    assert ms_query["redirect_uri"] == ["https://www.lucidpie.com/auth/callback/microsoft"]
    assert ms_query["response_mode"] == ["query"]
    ms_txn = jwt.decode(microsoft.cookies["lp_oauth_txn"], auth.JWT_SECRET, algorithms=["HS256"])
    assert ms_txn["next"] == "/pricing"


def test_production_transaction_cookie_is_secure(client, monkeypatch):
    _configure_providers(monkeypatch)
    monkeypatch.setenv("PRODUCTION", "true")
    response = client.get("/auth/google", follow_redirects=False)
    assert "secure" in response.headers["set-cookie"].lower()
    assert "httponly" in response.headers["set-cookie"].lower()
    assert "samesite=lax" in response.headers["set-cookie"].lower()


def test_callback_rejects_missing_or_mismatched_state(client, monkeypatch):
    _configure_providers(monkeypatch)

    async def explode(*args, **kwargs):
        raise AssertionError("token exchange should not run")

    monkeypatch.setattr(oauth_flow, "exchange_code", explode)
    missing = client.get("/auth/callback/google", params={"code": "abc", "state": "nope"}, follow_redirects=False)
    assert missing.status_code == 302
    assert missing.headers["location"] == "/login?error=oauth_state"

    started = client.get("/auth/google?from=signup", follow_redirects=False)
    mismatched = client.get(
        "/auth/callback/google",
        params={"code": "abc", "state": "not-the-state"},
        follow_redirects=False,
    )
    assert mismatched.status_code == 302
    assert mismatched.headers["location"] == "/signup?error=oauth_state"
    assert started.status_code == 302


def test_google_callback_signs_in_with_the_app_jwt(client, monkeypatch):
    _configure_providers(monkeypatch)
    seen = {}

    async def fake_exchange(provider, code, code_verifier):
        seen["provider"] = provider
        seen["code"] = code
        seen["code_verifier"] = code_verifier
        return {"id_token": "header.payload.sig", "access_token": "access-token"}

    def fake_verify(provider, id_token, *, nonce, client_id):
        assert nonce
        assert client_id == "google-client"
        return {
            "sub": "google-subject-1",
            "email": "ada@example.com",
            "email_verified": True,
            "name": "Ada Lovelace",
            "nonce": nonce,
        }

    monkeypatch.setattr(oauth_flow, "exchange_code", fake_exchange)
    monkeypatch.setattr(oauth_flow, "verify_id_token", fake_verify)

    start = client.get("/auth/google", params={"return": "/pricing"}, follow_redirects=False)
    txn = jwt.decode(start.cookies["lp_oauth_txn"], auth.JWT_SECRET, algorithms=["HS256"])
    callback = client.get(
        "/auth/callback/google",
        params={"code": "auth-code", "state": txn["state"]},
        follow_redirects=False,
    )
    assert callback.status_code == 200
    assert "localStorage.setItem('token'" in callback.text
    assert "ada@example.com" in callback.text
    assert "/pricing" in callback.text
    assert "?token=" not in callback.text
    assert "google-secret" not in callback.text
    assert seen["code"] == "auth-code"
    assert seen["code_verifier"] == txn["code_verifier"]
    stored = auth.load_users()["ada@example.com"]
    assert stored["auth_method"] == "oauth"
    assert stored["email_verified"] is True
    assert get_user_credits(stored["user_id"]) == 3

    token = json.loads(callback.text.split('id="oauth-session" type="application/json">', 1)[1].split("</script>", 1)[0])["token"]
    me = client.get("/api/user/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["email"] == "ada@example.com"


def test_microsoft_work_account_does_not_take_over_password_account(client, monkeypatch):
    _configure_providers(monkeypatch)
    create_user("student@university.edu", "secretpass", "Student")

    async def fake_exchange(provider, code, code_verifier):
        return {"id_token": "header.payload.sig"}

    def fake_verify(provider, id_token, *, nonce, client_id):
        return {
            "sub": "ms-sub",
            "oid": "ms-oid",
            "tid": "11111111-2222-3333-4444-555555555555",
            "preferred_username": "student@university.edu",
            "email": "student@university.edu",
            "name": "Student",
            "nonce": nonce,
        }

    monkeypatch.setattr(oauth_flow, "exchange_code", fake_exchange)
    monkeypatch.setattr(oauth_flow, "verify_id_token", fake_verify)
    start = client.get("/auth/microsoft", follow_redirects=False)
    txn = jwt.decode(start.cookies["lp_oauth_txn"], auth.JWT_SECRET, algorithms=["HS256"])
    callback = client.get(
        "/auth/callback/microsoft",
        params={"code": "auth-code", "state": txn["state"]},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"] == "/login?error=oauth_unverified"
    assert find_user_by_oauth("microsoft", "ms-oid") is None
    login = client.post("/api/auth/login", json={"email": "student@university.edu", "password": "secretpass"})
    assert login.status_code == 200
    assert login.json()["token"]


def test_existing_email_password_login_signup_and_pages_still_work(client):
    signup = client.post(
        "/api/auth/signup",
        json={"name": "Grace", "email": "grace@example.com", "password": "secretpass"},
    )
    assert signup.status_code == 200
    assert signup.json()["token"]
    assert signup.json()["user"]["email"] == "grace@example.com"

    login = client.post("/api/auth/login", json={"email": "grace@example.com", "password": "secretpass"})
    assert login.status_code == 200
    bad = client.post("/api/auth/login", json={"email": "grace@example.com", "password": "nope"})
    assert bad.status_code == 401

    social, _action = resolve_oauth_login(
        provider="google",
        oauth_id="only-social",
        email="social@example.com",
        email_verified=True,
        name="Social",
    )
    social_login = client.post(
        "/api/auth/login",
        json={"email": social["email"], "password": "secretpass"},
    )
    assert social_login.status_code == 401
    assert "Microsoft" in social_login.json()["detail"]
    assert "Facebook" not in social_login.json()["detail"]

    forgot = client.post("/api/auth/forgot-password", json={"email": "grace@example.com"})
    assert forgot.status_code == 200
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "healthy"
    tutor = client.get("/live-tutor")
    assert tutor.status_code == 200
    assert "LucidPie" in tutor.text

    from lucidpie.web_app import app

    paths = {getattr(route, "path", None) for route in app.routes}
    for path in (
        "/api/auth/login",
        "/api/auth/signup",
        "/api/auth/forgot-password",
        "/api/auth/reset-password",
        "/api/auth/verify-email",
        "/api/payment/create-order",
        "/api/payment/capture",
        "/live-tutor",
        "/api/health",
    ):
        assert path in paths
