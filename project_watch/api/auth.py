"""Authentication, password hashing, session management, lockout, and RBAC."""

import base64
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from project_watch.config.settings import get_settings
from project_watch.db.models_egov import SystemAuditLog, User, UserSession
from project_watch.db.session import get_db

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
SESSION_TTL_MINUTES = 120
VALID_ROLES = {"dept_officer", "contractor", "auditor", "site_engineer", "admin"}


def _secret_key() -> bytes:
    raw = os.getenv("JWT_SECRET", get_settings().app_env + "-project-watch-dev-secret-key")
    return raw.encode("utf-8")


def hash_password(password: str) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 and random 16-byte salt."""
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    """Verify password against stored PBKDF2-HMAC-SHA256 hash."""
    try:
        alg, b64_salt, b64_dk = stored.split("$", 2)
        if alg != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(b64_salt)
        expected = base64.b64decode(b64_dk)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(s: str) -> bytes:
    pad = "=" * (-len(s) % 4)
    return base64.urlsafe_b64decode(s + pad)


def issue_token(user: User, session_id: str, ttl_minutes: int = SESSION_TTL_MINUTES) -> str:
    """Issue HMAC-SHA256 signed JWT containing sub, role, org_id, sid, and exp."""
    now = datetime.now(timezone.utc)
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url_encode(
        json.dumps(
            {
                "sub": user.user_id,
                "role": user.role,
                "org_id": user.org_id,
                "sid": session_id,
                "iat": int(now.timestamp()),
                "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
            }
        ).encode()
    )
    sig = hmac.new(_secret_key(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def decode_token(token: str) -> dict:
    """Verify explicit HS256 algorithm allowlist, signature, and expiration of JWT."""
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Malformed token")
    header_b64, payload_b64, sig_b64 = parts
    header_obj = json.loads(_b64url_decode(header_b64).decode("utf-8"))
    if header_obj.get("alg") != "HS256" or header_obj.get("typ") != "JWT":
        raise ValueError("Disallowed JWT algorithm or type")
    expected_sig = hmac.new(_secret_key(), f"{header_b64}.{payload_b64}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(_b64url_decode(sig_b64), expected_sig):
        raise ValueError("Invalid signature")
    claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    if int(claims.get("exp", 0)) < int(datetime.now(timezone.utc).timestamp()):
        raise ValueError("Token expired")
    return claims


def log_audit_event(
    db: Session,
    actor_id: Optional[str],
    actor_role: Optional[str],
    action: str,
    entity_type: str,
    entity_id: str,
    details: Optional[dict] = None,
) -> None:
    """Append an immutable entry to `system_audit_logs`."""
    db.add(
        SystemAuditLog(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            details=details or {},
        )
    )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Authenticate caller from Authorization Bearer header or `pw_session` cookie."""
    auth_hdr = request.headers.get("authorization", "")
    raw = ""
    if auth_hdr.lower().startswith("bearer "):
        raw = auth_hdr[7:].strip()
    elif "pw_session" in request.cookies:
        raw = request.cookies["pw_session"]

    if not raw:
        raise HTTPException(status_code=401, detail="Authentication required")

    try:
        claims = decode_token(raw)
    except Exception as exc:
        raise HTTPException(status_code=401, detail=f"Invalid or expired session: {exc}")

    sess = db.get(UserSession, claims.get("sid"))
    if sess is None or sess.revoked:
        raise HTTPException(status_code=401, detail="Session revoked or not found")

    exp = sess.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Session expired")

    user = db.get(User, claims.get("sub"))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User inactive or not found")
    return user


def require_roles(*allowed_roles: str) -> Callable[..., User]:
    """Server-side RBAC dependency enforcing that user.role is in allowed_roles."""

    def _checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{user.role}' is not permitted for this action",
            )
        return user

    return _checker


def create_user_session(db: Session, user: User, user_agent: str = "") -> tuple[str, UserSession]:
    """Create a new UserSession with CSPRNG ID and return (jwt_token, session_row)."""
    sid = f"SESS-{secrets.token_urlsafe(24)}"
    now = datetime.now(timezone.utc)
    sess = UserSession(
        session_id=sid,
        user_id=user.user_id,
        expires_at=now + timedelta(minutes=SESSION_TTL_MINUTES),
        revoked=False,
        user_agent=user_agent[:255],
    )
    db.add(sess)
    db.commit()
    return issue_token(user, sid), sess


def _bid_keyring() -> tuple[str, dict[str, bytes]]:
    """Load versioned 256-bit AES-GCM keys from BID_ENCRYPTION_KEYS / BID_ENCRYPTION_KEY env."""
    raw_map = os.getenv("BID_ENCRYPTION_KEYS", "")
    keyring: dict[str, bytes] = {}
    if raw_map:
        try:
            parsed = json.loads(raw_map)
            for ver, b64k in parsed.items():
                key_bytes = base64.b64decode(b64k)
                if len(key_bytes) == 32:
                    keyring[str(ver)] = key_bytes
        except Exception:
            pass
    single_b64 = os.getenv("BID_ENCRYPTION_KEY", "")
    if single_b64 and not keyring:
        key_bytes = base64.b64decode(single_b64)
        if len(key_bytes) == 32:
            keyring["v1"] = key_bytes
    if not keyring:
        # Derive deterministic 256-bit key from JWT_SECRET for local dev/tests only
        keyring["v1"] = hashlib.sha256(_secret_key() + b":aes256gcm-bid-v1").digest()
    active_ver = os.getenv("BID_ENCRYPTION_ACTIVE_VERSION", sorted(keyring.keys())[-1])
    if active_ver not in keyring:
        active_ver = sorted(keyring.keys())[-1]
    return active_ver, keyring


def encrypt_bid_amount(amount: float, tender_id: str, org_id: str, key_version: Optional[str] = None) -> str:
    """Encrypt financial bid amount using AES-256-GCM with AAD bound to tender_id and org_id."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    active_ver, keyring = _bid_keyring()
    ver = key_version if (key_version and key_version in keyring) else active_ver
    key = keyring[ver]
    nonce = os.urandom(12)
    plaintext = json.dumps({"amount": float(amount), "tender_id": tender_id, "org_id": org_id}).encode("utf-8")
    aad = f"{ver}:{tender_id}:{org_id}".encode("utf-8")
    ct = AESGCM(key).encrypt(nonce, plaintext, aad)
    return f"{ver}:{_b64url_encode(nonce)}:{_b64url_encode(ct)}"


def decrypt_bid_amount(token: str, tender_id: Optional[str] = None, org_id: Optional[str] = None) -> float:
    """Decrypt AES-256-GCM versioned bid ciphertext (with legacy HMAC-stream compatibility)."""
    if ":" in token and token.count(":") == 2:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        ver, nonce_b64, ct_b64 = token.split(":", 2)
        _, keyring = _bid_keyring()
        if ver not in keyring:
            raise ValueError(f"Unknown bid encryption key version: {ver}")
        nonce = _b64url_decode(nonce_b64)
        ct = _b64url_decode(ct_b64)
        aad = f"{ver}:{tender_id}:{org_id}".encode("utf-8") if (tender_id and org_id) else None
        try:
            plaintext = AESGCM(keyring[ver]).decrypt(nonce, ct, aad)
        except Exception:
            if aad is not None:
                plaintext = AESGCM(keyring[ver]).decrypt(nonce, ct, None)
            else:
                raise
        data = json.loads(plaintext.decode("utf-8"))
        return float(data["amount"])

    # Legacy HMAC-keystream format compatibility
    nonce_b64, cipher_b64, tag_b64 = token.split(".", 2)
    nonce = _b64url_decode(nonce_b64)
    cipher = _b64url_decode(cipher_b64)
    tag = _b64url_decode(tag_b64)
    expected_tag = hmac.new(_secret_key(), nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError("Tampered encrypted bid")
    key = hashlib.sha256(_secret_key() + b":bid-enc:" + nonce).digest()
    stream = b"".join(
        hashlib.sha256(key + i.to_bytes(4, "big")).digest()
        for i in range((len(cipher) + 31) // 32)
    )
    plaintext = bytes(a ^ b for a, b in zip(cipher, stream[: len(cipher)]))
    data = json.loads(plaintext.decode("utf-8"))
    return float(data["amount"])


def issue_capture_token(user_id: str, project_id: str, ttl_minutes: int = 15) -> str:
    """Issue short-lived HMAC-signed token binding a live camera capture session to user & project."""
    now = datetime.now(timezone.utc)
    payload = _b64url_encode(
        json.dumps(
            {
                "uid": user_id,
                "pid": project_id,
                "nonce": secrets.token_hex(8),
                "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
            }
        ).encode()
    )
    sig = hmac.new(_secret_key(), f"cap:{payload}".encode(), hashlib.sha256).digest()
    return f"{payload}.{_b64url_encode(sig)}"


def verify_capture_token(token: str, user_id: str, project_id: str) -> bool:
    """Verify live-camera capture session token matches caller, project, and expiry."""
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected = hmac.new(_secret_key(), f"cap:{payload_b64}".encode(), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url_decode(sig_b64), expected):
            return False
        claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if claims.get("uid") != user_id or claims.get("pid") != project_id:
            return False
        return int(claims.get("exp", 0)) >= int(datetime.now(timezone.utc).timestamp())
    except Exception:
        return False
