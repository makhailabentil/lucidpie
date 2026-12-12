"""
Authentication and user management for Cheatsheet Generator.
"""

import hashlib
import secrets
import threading
from datetime import datetime, timedelta
from typing import Optional, Dict, List
from pathlib import Path
import json
import os

# Try to import JWT
try:
    import jwt
    JWT_AVAILABLE = True
except ImportError:
    JWT_AVAILABLE = False
    jwt = None

# User database file (inside lucidpie folder)
DB_DIR = Path(__file__).parent / "data"
DB_DIR.mkdir(exist_ok=True)
JWT_SECRET_FILE = DB_DIR / "jwt_secret.txt"
USERS_DB = DB_DIR / "users.json"
CREDITS_DB = DB_DIR / "credits.json"
RESET_TOKENS_DB = DB_DIR / "reset_tokens.json"
VERIFICATION_TOKENS_DB = DB_DIR / "verification_tokens.json"

# JWT secret: env wins; else persist in file so restarts don't log everyone out.
# For ephemeral deploys (e.g. new container each push), set JWT_SECRET in the environment so it's stable.
def _load_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET")
    if secret:
        return secret.strip()
    if JWT_SECRET_FILE.exists():
        try:
            return JWT_SECRET_FILE.read_text().strip()
        except Exception:
            pass
    new_secret = secrets.token_urlsafe(32)
    try:
        JWT_SECRET_FILE.write_text(new_secret)
        if hasattr(os, "chmod"):
            JWT_SECRET_FILE.chmod(0o600)
    except Exception:
        pass
    return new_secret

JWT_SECRET = _load_jwt_secret()
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = 24 * 365  # 365 days (1 year) - users stay logged in unless they explicitly log out

# Thread-safe locks for file operations
_users_lock = threading.Lock()
_credits_lock = threading.Lock()

# Explicitly export all public functions
__all__ = [
    "create_user",
    "authenticate_user",
    "verify_token",
    "get_user_credits",
    "use_credit",
    "add_credits",
    "create_token",
    "find_user_by_oauth",
    "find_user_by_email",
    "resolve_oauth_login",
    "OAuthAccountLinkError",
    "OAuthIdentityConflict",
    "generate_reset_token",
    "validate_reset_token",
    "mark_reset_token_used",
    "update_user_password",
    "get_user_subscription_tier",
    "has_feature_access",
]


def hash_password(password: str) -> str:
    """Hash a password using SHA-256."""
    return hashlib.sha256(password.encode()).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    """Verify a password against a hash."""
    return hash_password(password) == hashed


def create_token(user_id: str, email: str) -> str:
    """Create a JWT token for a user."""
    if not JWT_AVAILABLE:
        # Fallback: simple token (not secure, but works)
        return f"{user_id}:{email}:{secrets.token_urlsafe(16)}"
    
    payload = {
        "user_id": user_id,
        "email": email,
        "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRATION_HOURS),
        "iat": datetime.utcnow()
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def verify_token(token: str) -> Optional[Dict]:
    """Verify and decode a JWT token."""
    if not JWT_AVAILABLE:
        # Fallback: simple token verification
        try:
            parts = token.split(":")
            if len(parts) >= 2:
                return {"user_id": parts[0], "email": parts[1]}
        except:
            pass
        return None
    
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


def load_users() -> Dict:
    """Load users from database (thread-safe read)."""
    with _users_lock:
        if not USERS_DB.exists():
            return {}
        try:
            with open(USERS_DB, 'r') as f:
                return json.load(f)
        except:
            return {}


def _read_users_unlocked() -> Dict:
    """Read users.json. Caller must hold _users_lock."""
    if not USERS_DB.exists():
        return {}
    try:
        with open(USERS_DB, 'r') as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_users_unlocked(users: Dict):
    """Write users.json. Caller must hold _users_lock."""
    USERS_DB.parent.mkdir(parents=True, exist_ok=True)
    with open(USERS_DB, 'w') as f:
        json.dump(users, f, indent=2)
        f.flush()
        os.fsync(f.fileno())


def save_users(users: Dict):
    """Save users to database (thread-safe write)."""
    with _users_lock:  # Thread-safe: only one write at a time
        try:
            _write_users_unlocked(users)
        except Exception as e:
            print(f"Error saving users: {str(e)}")
            raise


def load_credits() -> Dict:
    """Load credits from database (thread-safe read)."""
    with _credits_lock:
        if not CREDITS_DB.exists():
            return {}
        try:
            with open(CREDITS_DB, 'r') as f:
                return json.load(f)
        except:
            return {}


def _grant_signup_credits(user_id: str):
    """Give a brand-new account the free-tier credit balance."""
    with _credits_lock:
        if not CREDITS_DB.exists():
            credits = {}
        else:
            try:
                with open(CREDITS_DB, 'r') as f:
                    credits = json.load(f)
            except Exception:
                credits = {}
        if not isinstance(credits, dict):
            credits = {}
        if user_id not in credits:
            credits[user_id] = {
                "total_credits": 3,
                "used_credits": 0,
                "remaining_credits": 3,
                "last_updated": datetime.utcnow().isoformat()
            }
        CREDITS_DB.parent.mkdir(parents=True, exist_ok=True)
        with open(CREDITS_DB, 'w') as f:
            json.dump(credits, f, indent=2)
            f.flush()
            os.fsync(f.fileno())


def save_credits(credits: Dict):
    """Save credits to database (thread-safe write)."""
    with _credits_lock:  # Thread-safe: only one write at a time
        try:
            CREDITS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(CREDITS_DB, 'w') as f:
                json.dump(credits, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
        except Exception as e:
            print(f"Error saving credits: {str(e)}")
            raise


class OAuthAccountLinkError(ValueError):
    """Provider did not prove the email, so it must not be attached to an existing account."""


class OAuthIdentityConflict(ValueError):
    """This email is already linked to a different subject at the same provider."""


def create_user(email: str, password: str = None, name: str = "", oauth_provider: str = None, oauth_id: str = None, email_verified: bool = False) -> Dict:
    """Create a new user. Supports both regular and OAuth users."""
    # Normalize email (lowercase, strip whitespace)
    email = email.lower().strip() if email else ""
    if not email:
        raise ValueError("Email is required")
    
    users = load_users()
    
    # Check if user exists by email
    if email in users:
        raise ValueError("User already exists")
    
    # Create user
    user_id = secrets.token_urlsafe(16)
    user_data = {
        "user_id": user_id,
        "email": email,
        "name": name,
        "created_at": datetime.utcnow().isoformat(),
        "last_login": datetime.utcnow().isoformat(),  # Track last login for inactive reminders
        "subscription": "free",
        "credits": 3,  # Free tier: 3 free generations
        "auth_method": "oauth" if oauth_provider else "password",
        "email_verified": bool(email_verified),
    }
    
    # Add password hash if provided
    if password:
        user_data["password_hash"] = hash_password(password)
    
    # Add OAuth info if provided
    if oauth_provider and oauth_id:
        user_data["oauth_provider"] = oauth_provider
        user_data["oauth_id"] = oauth_id
        user_data["oauth_identities"] = {oauth_provider: oauth_id}
    
    # Always add user to users dict (for both OAuth and password-based signups)
    users[email] = user_data
    
    # Save within same lock to ensure atomicity
    with _users_lock:
        try:
            USERS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(USERS_DB, 'w') as f:
                json.dump(users, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
        except Exception as e:
            print(f"Error saving users in create_user: {str(e)}")
            raise
    
    # Initialize credits (separate lock for credits)
    with _credits_lock:
        if not CREDITS_DB.exists():
            credits = {}
        else:
            try:
                with open(CREDITS_DB, 'r') as f:
                    credits = json.load(f)
            except:
                credits = {}
        
        credits[user_id] = {
            "total_credits": 3,
            "used_credits": 0,
            "remaining_credits": 3,
            "last_updated": datetime.utcnow().isoformat()
        }
        
        try:
            CREDITS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(CREDITS_DB, 'w') as f:
                json.dump(credits, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
        except Exception as e:
            print(f"Error saving credits in create_user: {str(e)}")
            raise
    
    return users[email]


def _merged_identities(user: Dict) -> Dict[str, str]:
    """Provider subject ids stored on a user, including the legacy single-provider fields."""
    identities: Dict[str, str] = {}
    raw = user.get("oauth_identities")
    if isinstance(raw, dict):
        for provider, subject in raw.items():
            if isinstance(provider, str) and isinstance(subject, str) and provider and subject:
                identities[provider] = subject
    legacy_provider = user.get("oauth_provider")
    legacy_id = user.get("oauth_id")
    if isinstance(legacy_provider, str) and isinstance(legacy_id, str) and legacy_provider and legacy_id:
        identities.setdefault(legacy_provider, legacy_id)
    return identities


def _identity_matches(user: Dict, oauth_provider: str, oauth_id: str) -> bool:
    return _merged_identities(user).get(oauth_provider) == oauth_id


def find_user_by_oauth(oauth_provider: str, oauth_id: str) -> Optional[Dict]:
    """Find a user by OAuth provider and ID."""
    users = load_users()
    
    for email, user in users.items():
        if isinstance(user, dict) and _identity_matches(user, oauth_provider, oauth_id):
            return user
    
    return None


def find_user_by_email(email: str) -> Optional[Dict]:
    """Find a user by email."""
    users = load_users()
    return users.get(email)


def _copy_user(record: Dict) -> Dict:
    copied = dict(record)
    identities = copied.get("oauth_identities")
    if isinstance(identities, dict):
        copied["oauth_identities"] = dict(identities)
    return copied


def resolve_oauth_login(
    *,
    provider: str,
    oauth_id: str,
    email: str,
    email_verified: bool,
    name: str = "",
) -> tuple:
    """
    Find, link, or create the LucidPie user for a finished social login.

    Returns ``(user, action)`` where action is ``"existing"``, ``"linked"``, or
    ``"created"``.

    ``email_verified`` is the caller's decision that the provider proved control
    of the mailbox. An existing account is linked only when that flag is true.
    When it is false and the email is already registered, this raises
    ``OAuthAccountLinkError`` and does not change the account. A brand-new
    email still gets an account, with ``email_verified`` left false.

    Password login is left intact: linking does not change ``auth_method`` or
    remove ``password_hash``.
    """
    provider = (provider or "").strip().lower()
    oauth_id = (oauth_id or "").strip()
    email = (email or "").lower().strip()
    name = (name or "").strip()[:200]
    if provider not in ("google", "microsoft"):
        raise ValueError("Unsupported OAuth provider")
    if not oauth_id or len(oauth_id) > 256:
        raise ValueError("OAuth subject is required")
    if not email or "@" not in email or len(email) > 320 or any(ch.isspace() for ch in email):
        raise ValueError("Email is required")

    created_user_id = None
    with _users_lock:
        users = _read_users_unlocked()
        now = datetime.utcnow().isoformat()
        matched_key = None
        for key, record in users.items():
            if isinstance(record, dict) and _identity_matches(record, provider, oauth_id):
                matched_key = key
                break

        if matched_key:
            record = users[matched_key]
            identities = _merged_identities(record)
            identities[provider] = oauth_id
            record["oauth_identities"] = identities
            record["oauth_provider"] = provider
            record["oauth_id"] = oauth_id
            record["last_login"] = now
            stored_email = str(record.get("email") or matched_key).lower()
            if email_verified and stored_email == email:
                record["email_verified"] = True
            if name and not str(record.get("name") or "").strip():
                record["name"] = name
            users[matched_key] = record
            _write_users_unlocked(users)
            result = (_copy_user(record), "existing")
        elif email in users:
            if not email_verified:
                raise OAuthAccountLinkError(
                    "This email already has an account, and the provider did not confirm the address."
                )
            record = users[email]
            if not isinstance(record, dict):
                raise OAuthAccountLinkError("This email already has an account.")
            identities = _merged_identities(record)
            existing_subject = identities.get(provider)
            if existing_subject and existing_subject != oauth_id:
                raise OAuthIdentityConflict(
                    "This email is already linked to a different account at that provider."
                )
            identities[provider] = oauth_id
            record["oauth_identities"] = identities
            record["oauth_provider"] = provider
            record["oauth_id"] = oauth_id
            record["email_verified"] = True
            record["last_login"] = now
            if name and not str(record.get("name") or "").strip():
                record["name"] = name
            users[email] = record
            _write_users_unlocked(users)
            result = (_copy_user(record), "linked")
        else:
            user_id = secrets.token_urlsafe(16)
            record = {
                "user_id": user_id,
                "email": email,
                "name": name,
                "created_at": now,
                "last_login": now,
                "subscription": "free",
                "credits": 3,
                "auth_method": "oauth",
                "email_verified": bool(email_verified),
                "oauth_provider": provider,
                "oauth_id": oauth_id,
                "oauth_identities": {provider: oauth_id},
            }
            users[email] = record
            _write_users_unlocked(users)
            created_user_id = user_id
            result = (_copy_user(record), "created")

    if created_user_id:
        _grant_signup_credits(created_user_id)
    return result


def authenticate_user(email: str, password: str) -> Optional[Dict]:
    """Authenticate a user and return user data."""
    users = load_users()
    
    # Normalize email for lookup
    email = email.lower().strip()
    
    if email not in users:
        return None
    
    user = users[email]
    
    # Check if user is an OAuth-only user (no password)
    if user.get("auth_method") == "oauth":
        return None  # OAuth users can't login with password
    
    # Check if password_hash exists
    if "password_hash" not in user:
        return None
    
    if not verify_password(password, user["password_hash"]):
        return None
    
    # Update last login time
    user["last_login"] = datetime.utcnow().isoformat()
    users[email] = user
    save_users(users)
    
    return user


def get_user_credits(user_id: str) -> int:
    """Get remaining credits for a user."""
    credits = load_credits()
    if user_id not in credits:
        return 0
    return credits[user_id].get("remaining_credits", 0)


def use_credit(user_id: str) -> bool:
    """Use one credit for a user (thread-safe atomic operation). Returns True if successful."""
    with _credits_lock:  # Thread-safe: atomic read-modify-write
        # Load within lock to ensure consistency
        if not CREDITS_DB.exists():
            credits = {}
        else:
            try:
                with open(CREDITS_DB, 'r') as f:
                    credits = json.load(f)
            except:
                credits = {}
        
        if user_id not in credits:
            return False
        
        if credits[user_id]["remaining_credits"] <= 0:
            return False
        
        credits[user_id]["remaining_credits"] -= 1
        credits[user_id]["used_credits"] += 1
        credits[user_id]["last_updated"] = datetime.utcnow().isoformat()
        
        # Save within same lock to ensure atomicity
        try:
            CREDITS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(CREDITS_DB, 'w') as f:
                json.dump(credits, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
        except Exception as e:
            print(f"Error saving credits in use_credit: {str(e)}")
            raise
        
        return True


def add_credits(user_id: str, amount: int):
    """Add credits to a user's account (thread-safe atomic operation)."""
    with _credits_lock:  # Thread-safe: atomic read-modify-write
        # Load within lock to ensure consistency
        if not CREDITS_DB.exists():
            credits = {}
        else:
            try:
                with open(CREDITS_DB, 'r') as f:
                    credits = json.load(f)
            except:
                credits = {}
        
        if user_id not in credits:
            credits[user_id] = {
                "total_credits": amount,
                "used_credits": 0,
                "remaining_credits": amount,
                "last_updated": datetime.utcnow().isoformat()
            }
        else:
            credits[user_id]["total_credits"] += amount
            credits[user_id]["remaining_credits"] += amount
            credits[user_id]["last_updated"] = datetime.utcnow().isoformat()
        
        # Save within same lock to ensure atomicity
        try:
            CREDITS_DB.parent.mkdir(parents=True, exist_ok=True)
            with open(CREDITS_DB, 'w') as f:
                json.dump(credits, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
        except Exception as e:
            print(f"Error saving credits in add_credits: {str(e)}")
            raise


def get_user_subscription_tier(user_id: str) -> str:
    """Get user's subscription tier based on their plan purchase."""
    users = load_users()
    for email, user in users.items():
        if user.get("user_id") == user_id:
            # Check if user has purchased a plan
            # For now, check subscription field, can be enhanced to check payment history
            subscription = user.get("subscription", "free")
            if subscription != "free":
                return subscription
            # Default to free if no subscription set
            return "free"
    return "free"


def has_feature_access(user_id: str, feature: str) -> bool:
    """
    Check if user has access to a specific feature based on their subscription tier.
    
    Args:
        user_id: User ID
        feature: Feature name ("libgen_access", "discussion_access", etc.)
        
    Returns:
        True if user has access, False otherwise
    """
    from lucidpie.payments import PRICING_PLANS
    
    tier = get_user_subscription_tier(user_id)
    
    # Free tier has no premium features
    if tier == "free":
        return False
    
    # Check if tier exists in pricing plans
    plan = PRICING_PLANS.get(tier, {})
    if not plan:
        return False
    
    # Check feature access
    if feature == "academic_resources_access" or feature == "libgen_access":  # Support both for backward compatibility
        return plan.get("academic_resources_access", False) or plan.get("libgen_access", False)
    elif feature == "discussion_access":
        return plan.get("discussion_access", False)
    elif feature in plan.get("features", []):
        return True
    
    return False


def load_reset_tokens() -> Dict:
    """Load password reset tokens from database."""
    if not RESET_TOKENS_DB.exists():
        return {}
    try:
        with open(RESET_TOKENS_DB, 'r') as f:
            return json.load(f)
    except:
        return {}


def save_reset_tokens(tokens: Dict):
    """Save password reset tokens to database."""
    with open(RESET_TOKENS_DB, 'w') as f:
        json.dump(tokens, f, indent=2)


def generate_reset_token(email: str) -> Optional[str]:
    """Generate a password reset token for a user."""
    users = load_users()
    
    if email not in users:
        return None  # Don't reveal if user exists for security
    
    user = users[email]
    if user.get("auth_method") == "oauth":
        return None  # OAuth users don't have passwords
    
    # Generate secure token
    token = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(hours=1)  # Token expires in 1 hour
    
    tokens = load_reset_tokens()
    tokens[token] = {
        "email": email,
        "created_at": datetime.utcnow().isoformat(),
        "expires_at": expires_at.isoformat(),
        "used": False
    }
    save_reset_tokens(tokens)
    
    return token


def validate_reset_token(token: str) -> Optional[str]:
    """Validate a password reset token and return the email if valid."""
    tokens = load_reset_tokens()
    
    if token not in tokens:
        return None
    
    token_data = tokens[token]
    
    # Check if token is expired
    expires_at = datetime.fromisoformat(token_data["expires_at"])
    if datetime.utcnow() > expires_at:
        # Remove expired token
        del tokens[token]
        save_reset_tokens(tokens)
        return None
    
    # Check if token has been used
    if token_data.get("used", False):
        return None
    
    return token_data["email"]


def mark_reset_token_used(token: str):
    """Mark a reset token as used."""
    tokens = load_reset_tokens()
    if token in tokens:
        tokens[token]["used"] = True
        save_reset_tokens(tokens)


def update_user_password(email: str, new_password: str) -> bool:
    """Update a user's password."""
    users = load_users()
    
    if email not in users:
        return False
    
    user = users[email]
    if user.get("auth_method") == "oauth":
        return False  # OAuth users don't have passwords
    
    user["password_hash"] = hash_password(new_password)
    users[email] = user
    save_users(users)
    
    return True


def load_verification_tokens() -> Dict:
    """Load email verification tokens from database."""
    if not VERIFICATION_TOKENS_DB.exists():
        return {}
    try:
        with open(VERIFICATION_TOKENS_DB, 'r') as f:
            return json.load(f)
    except:
        return {}


def save_verification_tokens(tokens: Dict):
    """Save email verification tokens to database."""
    with open(VERIFICATION_TOKENS_DB, 'w') as f:
        json.dump(tokens, f, indent=2)


def generate_verification_token(email: str) -> str:
    """Generate an email verification token for a user."""
    token = secrets.token_urlsafe(32)
    expires_at = datetime.utcnow() + timedelta(days=1)  # Token expires in 24 hours
    
    tokens = load_verification_tokens()
    tokens[token] = {
        "email": email,
        "created_at": datetime.utcnow().isoformat(),
        "expires_at": expires_at.isoformat(),
        "used": False
    }
    save_verification_tokens(tokens)
    
    return token


def validate_verification_token(token: str) -> Optional[str]:
    """Validate an email verification token and return the email if valid."""
    tokens = load_verification_tokens()
    
    if token not in tokens:
        return None
    
    token_data = tokens[token]
    
    # Check if token is expired
    expires_at = datetime.fromisoformat(token_data["expires_at"])
    if datetime.utcnow() > expires_at:
        # Remove expired token
        del tokens[token]
        save_verification_tokens(tokens)
        return None
    
    # Check if token already used
    if token_data.get("used", False):
        return None
    
    return token_data["email"]


def mark_verification_token_used(token: str):
    """Mark a verification token as used."""
    tokens = load_verification_tokens()
    if token in tokens:
        tokens[token]["used"] = True
        save_verification_tokens(tokens)


def verify_user_email(email: str) -> bool:
    """Mark a user's email as verified."""
    users = load_users()
    if email in users:
        users[email]["email_verified"] = True
        save_users(users)
        return True
    return False


def get_inactive_users(days_threshold: int = 30) -> List[Dict]:
    """Get list of users who haven't logged in for specified days."""
    users = load_users()
    inactive_users = []
    threshold_date = datetime.utcnow() - timedelta(days=days_threshold)
    
    for email, user in users.items():
        last_login_str = user.get("last_login")
        if not last_login_str:
            # If no last_login, use created_at as fallback
            created_at_str = user.get("created_at")
            if created_at_str:
                try:
                    last_login = datetime.fromisoformat(created_at_str)
                except:
                    continue
            else:
                continue
        else:
            try:
                last_login = datetime.fromisoformat(last_login_str)
            except:
                continue
        
        if last_login < threshold_date:
            inactive_users.append({
                "email": email,
                "name": user.get("name", "User"),
                "user_id": user.get("user_id"),
                "last_login": last_login_str,
                "days_inactive": (datetime.utcnow() - last_login).days
            })
    
    return inactive_users

