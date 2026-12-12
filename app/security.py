"""Passwords (argon2id), TOTP second factor, server-side sessions, CSRF tokens."""
import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import secretbox
from app.config import get_settings
from app.models import LoginFailure, User, UserSession

_ph = PasswordHasher()
# Used when the email is unknown, so timing does not reveal which accounts exist.
_DUMMY_HASH = _ph.hash("not-a-real-password")

MIN_PASSWORD = 12


def utcnow() -> datetime:
    return datetime.now(UTC)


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
# The seed is stored encrypted (app/secretbox.py), bound to the user's id. A legacy plain seed from before
# encryption is still read, and is encrypted the next time it is used (and by `app.cli encrypt-totp`).

def new_totp_secret() -> str:
    return pyotp.random_base32()


def _ctx(user: User) -> str:
    if user.id is None:
        raise ValueError("Save the user before setting a 2FA secret")
    return f"totp:{user.id}"


def set_totp_secret(user: User, plain: str | None) -> None:
    user.totp_secret = secretbox.encrypt(plain, _ctx(user)) if plain else None


def get_totp_secret(user: User) -> str | None:
    stored = user.totp_secret
    if not stored:
        return None
    if not secretbox.is_encrypted(stored):
        set_totp_secret(user, stored)  # legacy plain value: encrypt it now
        return stored
    return secretbox.decrypt(stored, _ctx(user))


def totp_uri(user: User) -> str:
    return pyotp.TOTP(get_totp_secret(user)).provisioning_uri(name=user.email, issuer_name="CyberAscent Portal")


def verify_totp(user: User, code: str) -> bool:
    """Accepts the current or adjacent 30-second step, and never the same step twice (no replay)."""
    secret = get_totp_secret(user)
    if not secret:
        return False
    code = "".join(ch for ch in code if ch.isdigit())
    if len(code) != 6:
        return False
    totp = pyotp.TOTP(secret)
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


def encrypt_legacy_secrets(db: Session) -> int:
    """Encrypt any 2FA seed still stored in plain text (from before Phase 2A). Idempotent."""
    n = 0
    for u in db.scalars(select(User).where(User.totp_secret.is_not(None))):
        if not secretbox.is_encrypted(u.totp_secret):
            set_totp_secret(u, u.totp_secret)
            n += 1
    return n


def rotate_totp_key(db: Session) -> tuple[str, int]:
    """Add a key, make it active, re-encrypt every seed with it. The old key stays until retired, so a failure
    part-way (the database transaction rolls back) leaves every seed readable."""
    kid = secretbox.add_key()
    n = 0
    for u in db.scalars(select(User).where(User.totp_secret.is_not(None))):
        set_totp_secret(u, get_totp_secret(u))
        n += 1
    return kid, n


def retire_totp_key(db: Session, kid: str) -> None:
    """Remove an old key, only once no stored seed uses it."""
    users = db.scalars(select(User).where(User.totp_secret.is_not(None))).all()
    in_use = [u.email for u in users if secretbox.key_id(u.totp_secret) == kid]
    if in_use:
        raise secretbox.SecretBoxError(f"Key {kid} still protects {len(in_use)} seed(s); rotate first")
    secretbox.remove_key(kid)


# --- Throttling by address --------------------------------------------------------------------------------
# Account lockout stops guessing one account; this stops one address guessing across many accounts (password
# spraying) and across the 2FA step. Counted per client address over a sliding window.

def ip_throttled(db: Session, ip: str | None) -> bool:
    if not ip:
        return False
    s = get_settings()
    since = utcnow() - timedelta(minutes=s.login_ip_window_minutes)
    n = db.scalar(select(func.count(LoginFailure.id)).where(LoginFailure.ip == ip, LoginFailure.at > since))
    return n >= s.login_ip_max_failures


def record_ip_failure(db: Session, ip: str | None) -> None:
    if not ip:
        return
    db.execute(delete(LoginFailure).where(LoginFailure.ip == ip, LoginFailure.at < utcnow() - timedelta(days=1)))
    db.add(LoginFailure(ip=ip[:64]))
    db.flush()
