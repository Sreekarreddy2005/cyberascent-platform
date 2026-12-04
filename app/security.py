"""Passwords (argon2id), TOTP second factor, server-side sessions, CSRF tokens."""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import User, UserSession

_ph = PasswordHasher()
# Used when the email is unknown, so timing does not reveal which accounts exist.
_DUMMY_HASH = _ph.hash("not-a-real-password")

MIN_PASSWORD = 12


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Password must be at least {MIN_PASSWORD} characters")
    return _ph.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    try:
        return _ph.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def authenticate(db: Session, email: str, password: str) -> tuple[User | None, str | None]:
    """Returns (user, None) on success or (None, reason). Locks the account after repeated failures."""
    s = get_settings()
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    ok = verify_password(user.password_hash if user else None, password)
    if user is None or not user.is_active:
        return None, "invalid"
    if user.access_expires_at and user.access_expires_at <= utcnow():
        return None, "expired"
    if user.locked_until and user.locked_until > utcnow():
        return None, "locked"
    if not ok:
        user.failed_logins += 1
        if user.failed_logins >= s.login_max_failures:
            user.locked_until = utcnow() + timedelta(minutes=s.login_lock_minutes)
            user.failed_logins = 0
            return None, "locked"
        return None, "invalid"
    user.failed_logins = 0
    user.locked_until = None
    return user, None


# --- TOTP -----------------------------------------------------------------------------------------------

def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(user: User) -> str:
    return pyotp.TOTP(user.totp_secret).provisioning_uri(name=user.email, issuer_name="CyberAscent Portal")


def verify_totp(user: User, code: str) -> bool:
    """Accepts the current or adjacent 30-second step, and never the same step twice (no replay)."""
    if not user.totp_secret:
        return False
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return False
    totp = pyotp.TOTP(user.totp_secret)
    now_step = int(utcnow().timestamp()) // 30
    for step in (now_step - 1, now_step, now_step + 1):
        if secrets.compare_digest(totp.at(step * 30), code):
            if user.totp_last_step is not None and step <= user.totp_last_step:
                return False
            user.totp_last_step = step
            return True
    return False


# --- Sessions -------------------------------------------------------------------------------------------

def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, user: User, ip: str | None) -> str:
    token = secrets.token_urlsafe(32)
    db.add(UserSession(token_hash=_hash_token(token), user_id=user.id, mfa_passed=False,
                       csrf_token=secrets.token_urlsafe(32), ip=ip,
                       expires_at=utcnow() + timedelta(hours=get_settings().session_hours)))
    return token


def load_session(db: Session, token: str | None) -> UserSession | None:
    if not token:
        return None
    sess = db.scalar(select(UserSession).where(UserSession.token_hash == _hash_token(token)))
    if sess is None or sess.expires_at <= utcnow() or not sess.user.is_active:
        return None
    if sess.user.access_expires_at and sess.user.access_expires_at <= utcnow():
        return None
    return sess


def end_session(db: Session, token: str | None) -> None:
    if token:
        sess = db.scalar(select(UserSession).where(UserSession.token_hash == _hash_token(token)))
        if sess:
            db.delete(sess)


def end_all_sessions(db: Session, user_id: int) -> None:
    for sess in db.scalars(select(UserSession).where(UserSession.user_id == user_id)):
        db.delete(sess)
