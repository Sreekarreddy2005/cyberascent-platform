"""Request-level auth: who is signed in, have they passed 2FA, may they do this, is the form genuine."""
import secrets

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import User, UserSession
from app.permissions import can
from app.security import load_session

COOKIE = "ca_session"
PRE_CSRF = "ca_pre_csrf"


class Redirect(Exception):
    def __init__(self, to: str):
        self.to = to


class Forbidden(Exception):
    pass


def get_db(request: Request):
    """One session per request. The `db_session` middleware in main.py commits it before the response is
    sent, so the next request (e.g. after a redirect) always sees this one's writes."""
    db = getattr(request.state, "db", None)
    if db is None:
        db = request.state.db = SessionLocal()
    yield db


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def current_session(request: Request, db: Session = Depends(get_db)) -> UserSession | None:
    return load_session(db, request.cookies.get(COOKIE))


class Ctx:
    """What a handler needs: the db, the signed-in user, their session."""

    def __init__(self, db: Session, user: User, sess: UserSession, request: Request):
        self.db, self.user, self.sess, self.request = db, user, sess, request

    @property
    def ip(self):
        return client_ip(self.request)

    def can(self, perm: str) -> bool:
        return can(self.user.role, perm)


def require(perm: str):
    def dep(request: Request, db: Session = Depends(get_db)) -> Ctx:
        sess = load_session(db, request.cookies.get(COOKIE))
        if sess is None:
            raise Redirect("/login")
        if not sess.user.totp_enabled:
            raise Redirect("/setup-2fa")
        if not sess.mfa_passed:
            raise Redirect("/login/2fa")
        if not can(sess.user.role, perm):
            raise Forbidden()
        return Ctx(db, sess.user, sess, request)
    return dep


def check_csrf(ctx: Ctx, token: str | None) -> None:
    if not token or not secrets.compare_digest(token, ctx.sess.csrf_token):
        raise Forbidden()
