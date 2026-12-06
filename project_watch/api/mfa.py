"""Cryptographic MFA OTP generation, hashed storage, and external SMTP/SMS delivery."""

import hashlib
import hmac
import os
import secrets
import smtplib
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Optional

import httpx
from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models_egov import OtpChallenge, SystemAuditLog, User

logger = get_logger(__name__)

OTP_TTL_MINUTES = 5
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_WINDOW_MINUTES = 10
OTP_MAX_RESENDS_PER_WINDOW = 3


def _otp_hmac_key() -> bytes:
    raw = os.getenv("JWT_SECRET", get_settings().app_env + "-project-watch-dev-secret-key")
    return hashlib.sha256(raw.encode("utf-8") + b":otp-hmac").digest()


def generate_otp_code() -> str:
    """Generate a 6-digit OTP using a cryptographically secure PRNG."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp(challenge_id: str, code: str) -> str:
    """Hash OTP with HMAC-SHA256 bound to challenge_id."""
    return hmac.new(_otp_hmac_key(), f"{challenge_id}:{code.strip()}".encode("utf-8"), hashlib.sha256).hexdigest()


def deliver_otp_email(recipient: str, code: str) -> tuple[bool, str]:
    """Deliver OTP via configured SMTP server. Never logs the OTP value."""
    settings = get_settings()
    host = os.getenv("SMTP_HOST", settings.smtp_host)
    if not host:
        return False, "SMTP_HOST not configured"
    port = int(os.getenv("SMTP_PORT", str(settings.smtp_port)))
    user = os.getenv("SMTP_USER", settings.smtp_user)
    password = os.getenv("SMTP_PASSWORD", settings.smtp_password)
    sender = os.getenv("SMTP_FROM", settings.smtp_from)

    msg = EmailMessage()
    msg["Subject"] = "Project Watch — Verification Code"
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(f"Your Project Watch verification code is: {code}\nValid for {OTP_TTL_MINUTES} minutes. Single use only.")

    try:
        with smtplib.SMTP(host, port, timeout=10) as smtp:
            smtp.starttls()
            if user and password:
                smtp.login(user, password)
            smtp.send_message(msg)
        return True, "sent"
    except Exception as exc:
        logger.warning("SMTP OTP delivery failed for %s: %s", recipient, type(exc).__name__)
        return False, f"smtp_error:{type(exc).__name__}"


def deliver_otp_sms(phone: str, code: str) -> tuple[bool, str]:
    """Deliver OTP via configured SMS HTTP webhook adapter. Never logs the OTP value."""
    settings = get_settings()
    url = os.getenv("SMS_WEBHOOK_URL", settings.sms_webhook_url)
    if not url:
        return False, "SMS_WEBHOOK_URL not configured"
    api_key = os.getenv("SMS_API_KEY", settings.sms_api_key)
    try:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        resp = httpx.post(url, json={"to": phone, "message": f"Project Watch OTP: {code}"}, headers=headers, timeout=10.0)
        if 200 <= resp.status_code < 300:
            return True, "sent"
        return False, f"sms_http_{resp.status_code}"
    except Exception as exc:
        logger.warning("SMS OTP delivery failed: %s", type(exc).__name__)
        return False, f"sms_error:{type(exc).__name__}"


def check_resend_allowed(db: Session, user_id: str) -> bool:
    """Enforce OTP resend throttling per user within rolling window."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=OTP_RESEND_WINDOW_MINUTES)
    recent = (
        db.query(OtpChallenge)
        .filter(OtpChallenge.user_id == user_id, OtpChallenge.created_at >= cutoff)
        .count()
    )
    return recent < OTP_MAX_RESENDS_PER_WINDOW


def create_and_deliver_otp(
    db: Session,
    user: User,
    channel: str = "email",
    phone: Optional[str] = None,
) -> tuple[bool, str, Optional[str]]:
    """Create hashed OtpChallenge and deliver via SMTP or SMS. Returns (ok, status_detail, challenge_id)."""
    if not check_resend_allowed(db, user.user_id):
        db.add(
            SystemAuditLog(
                actor_id=user.user_id,
                actor_role=user.role,
                action="auth.otp_resend_throttled",
                entity_type="user",
                entity_id=user.user_id,
                details={"channel": channel},
            )
        )
        db.commit()
        return False, "OTP resend limit exceeded", None

    cid = f"OTP-{uuid.uuid4().hex[:12].upper()}"
    code = generate_otp_code()
    otp_h = hash_otp(cid, code)
    now = datetime.now(timezone.utc)

    if channel == "sms":
        ok, detail = deliver_otp_sms(phone or "", code)
    else:
        ok, detail = deliver_otp_email(user.email, code)

    # Invalidate any prior unused challenges for this user so only the newest OTP is valid
    db.query(OtpChallenge).filter(OtpChallenge.user_id == user.user_id, OtpChallenge.used.is_(False)).update({"used": True})

    row = OtpChallenge(
        challenge_id=cid,
        user_id=user.user_id,
        channel=channel,
        otp_hash=otp_h,
        expires_at=now + timedelta(minutes=OTP_TTL_MINUTES),
        used=False,
        attempts=0,
        delivery_status="sent" if ok else f"failed:{detail}",
    )
    db.add(row)
    db.add(
        SystemAuditLog(
            actor_id=user.user_id,
            actor_role=user.role,
            action="auth.otp_requested" if ok else "auth.otp_delivery_failed",
            entity_type="otp_challenge",
            entity_id=cid,
            details={"channel": channel, "delivery_status": row.delivery_status},
        )
    )
    db.commit()
    return ok, detail, cid


def dev_otp_allowed() -> bool:
    """Dev OTP (123456) is strictly forbidden when APP_ENV=production or ALLOW_DEV_OTP=false."""
    settings = get_settings()
    env = os.getenv("APP_ENV", settings.app_env).lower()
    if env == "production":
        return False
    raw_flag = os.getenv("ALLOW_DEV_OTP")
    if raw_flag is not None:
        return raw_flag.lower() in ("1", "true", "yes")
    return settings.allow_dev_otp


def verify_user_otp(db: Session, user: User, otp_code: str) -> tuple[bool, str]:
    """Verify single-use expiring hashed OTP challenge (or non-prod dev fallback when enabled)."""
    code = otp_code.strip()
    if len(code) != 6 or not code.isdigit():
        return False, "Valid 6-digit MFA OTP required"

    now = datetime.now(timezone.utc)
    challenge = (
        db.query(OtpChallenge)
        .filter(OtpChallenge.user_id == user.user_id, OtpChallenge.used.is_(False))
        .order_by(OtpChallenge.created_at.desc())
        .first()
    )

    if challenge is not None:
        if challenge.delivery_status != "sent":
            return False, "Latest OTP delivery failed; request a new OTP"
        exp = challenge.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < now:
            return False, "OTP expired"
        if challenge.attempts >= OTP_MAX_ATTEMPTS:
            return False, "OTP attempt limit exceeded"

        expected = hash_otp(challenge.challenge_id, code)
        if hmac.compare_digest(expected, challenge.otp_hash):
            challenge.used = True
            db.commit()
            return True, "verified"

        challenge.attempts += 1
        db.commit()
        return False, "Invalid OTP"

    # No active OtpChallenge row: allow static dev OTP ONLY outside production when explicitly enabled
    if dev_otp_allowed() and code == "123456":
        return True, "dev_otp_verified"
    return False, "Invalid or missing MFA OTP challenge"
