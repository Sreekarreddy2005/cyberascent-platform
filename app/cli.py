"""Operator commands:  uv run python -m app.cli <command>   (or: docker compose exec web python -m app.cli …)

  create-user EMAIL NAME ROLE        prompts for the password; 2FA is set up at first sign-in
  set-password EMAIL                 prompts for a new password; signs the user out everywhere
  reset-2fa EMAIL                    user enrols a new authenticator at next sign-in
  baseline [gsc|ga4|all]             queue a baseline capture (the worker runs it)
  run-jobs                           run due jobs now in this process (no worker needed)
  load-knowledge KIND FILE           KIND = courses | claims | brand
  set-cap MODULE USD [ALERT_PCT]     monthly model spend ceiling; MODULE = _total | blog | social | …
  init-totp-key                      create the 2FA encryption key file (once, on the host)
  encrypt-totp                       encrypt any 2FA seed still stored in plain text
  rotate-totp-key                    new key, re-encrypt every seed (old key kept until retired)
  retire-totp-key KEY_ID             remove an old key once nothing uses it
  research [SOURCE ...]              run research collectors now (default: all)
  propose-topics [N]                 score signals and propose N topics for Gate 1 (default 6)
  generate TOPIC_ID                  draft an approved topic now, in this process (local use)
  recheck                            re-run compliance checks on pending content
  seed-samples                       sample approval items, clearly marked SAMPLE (local only)
  try-model "PROMPT"                 one call through the model gateway (module: system)
"""
import getpass
import sys
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from app import approvals, audit
from app.config import get_settings
from app.db import session_scope
from app.jobs import queue
from app.models import ROLES, SpendCap, User
from app.security import end_all_sessions, hash_password, utcnow


def create_user(email, name, role):
    if role not in ROLES:
        sys.exit(f"role must be one of {', '.join(ROLES)}")
    pw = getpass.getpass("Password (12+ characters): ")
    if pw != getpass.getpass("Repeat: "):
        sys.exit("Passwords differ")
    with session_scope() as db:
        if db.scalar(select(User).where(User.email == email.lower())):
            sys.exit("A user with that email exists")
        u = User(email=email.lower(), name=name, role=role, password_hash=hash_password(pw))
        if role == "delivery_support":
            u.access_expires_at = utcnow() + timedelta(days=14)
        db.add(u)
        db.flush()
        audit.record(db, "user.created", actor="system:cli", entity_type="user", entity_id=u.id,
                     detail={"email": u.email, "role": role})
    print(f"Created {email} ({role}). They set up 2FA at first sign-in.")


def set_password(email):
    pw = getpass.getpass("New password (12+ characters): ")
    if pw != getpass.getpass("Repeat: "):
        sys.exit("Passwords differ")
    try:
        new_hash = hash_password(pw)
    except ValueError as e:
        sys.exit(str(e))
    with session_scope() as db:
        u = db.scalar(select(User).where(User.email == email.lower()))
        if not u:
            sys.exit("No such user")
        u.password_hash, u.failed_logins, u.locked_until = new_hash, 0, None
        end_all_sessions(db, u.id)
        audit.record(db, "user.password_set", actor="system:cli", entity_type="user", entity_id=u.id)
    print(f"Password changed for {email}. Any open sessions were signed out.")


def reset_2fa(email):
    with session_scope() as db:
        u = db.scalar(select(User).where(User.email == email.lower()))
        if not u:
            sys.exit("No such user")
        u.totp_secret, u.totp_enabled, u.totp_last_step = None, False, None
        audit.record(db, "user.2fa_reset", actor="system:cli", entity_type="user", entity_id=u.id)
    print("2FA reset; the user enrols again at next sign-in.")


def baseline(which="all"):
    sources = ["gsc", "ga4"] if which == "all" else [which]
    stamp = utcnow().strftime("%Y%m%d%H%M")
    with session_scope() as db:
        for s in sources:
            j = queue.enqueue(db, "baseline.capture", f"baseline:{s}:{stamp}", {"source": s}, max_attempts=3)
            print(f"queued job {j.id} baseline {s}")


def run_jobs():
    from app.jobs.worker import run_one
    n = 0
    while run_one(worker="cli"):
        n += 1
    print(f"ran {n} job(s)")


def load_knowledge(kind, path):
    from app.knowledge.loader import LOADERS, LoadError
    if kind not in LOADERS:
        sys.exit("KIND must be courses, claims or brand")
    raw = open(path, "rb").read()
    try:
        with session_scope() as db:
            print(LOADERS[kind](db, raw, source=path.rsplit("/", 1)[-1], user=None))
            print(f"re-checked {approvals.recheck_pending(db)} pending item(s)")
    except LoadError as e:
        print("Not loaded. Fix these and try again:")
        for p in e.problems:
            print("  -", p)
        sys.exit(1)


def set_cap(module, usd, alert_pct="80"):
    with session_scope() as db:
        cap = db.get(SpendCap, module) or SpendCap(module=module)
        cap.monthly_cap_usd, cap.alert_at_pct = Decimal(usd), int(alert_pct)
        db.merge(cap)
        audit.record(db, "spend.cap_set", actor="system:cli", detail={"module": module, "usd": usd,
                                                                     "alert_pct": alert_pct})
    print(f"cap {module}: ${usd}/month, alert at {alert_pct}%")


def init_totp_key():
    from app import secretbox
    print("Key file created." if secretbox.init_keys() else "Key file already exists; nothing changed.")


def encrypt_totp():
    from app.security import encrypt_legacy_secrets
    with session_scope() as db:
        n = encrypt_legacy_secrets(db)
        audit.record(db, "security.totp_encrypted", actor="system:cli", detail={"count": n})
    print(f"{n} plain 2FA seed(s) encrypted")


def rotate_totp_key():
    from app.security import rotate_totp_key as rotate
    with session_scope() as db:
        kid, n = rotate(db)
        audit.record(db, "security.totp_key_rotated", actor="system:cli", detail={"key": kid, "count": n})
    print(f"Active key is now {kid}; {n} seed(s) re-encrypted. Retire the old key with retire-totp-key.")


def retire_totp_key(kid):
    from app.security import retire_totp_key as retire
    with session_scope() as db:
        retire(db, kid)
        audit.record(db, "security.totp_key_retired", actor="system:cli", detail={"key": kid})
    print(f"Key {kid} removed.")


def recheck():
    with session_scope() as db:
        print(f"re-checked; {approvals.recheck_pending(db)} item(s) changed")


def seed_samples():
    if get_settings().env != "local":
        sys.exit("seed-samples is for local development only")
    from app.samples import SAMPLES
    with session_scope() as db:
        for s in SAMPLES:
            approvals.submit(db, author="agent:sample", is_sample=True, **s)
    print(f"{len(SAMPLES)} sample items ready in the approval queue")


def try_model(prompt):
    from app import gateway
    with session_scope() as db:
        out = gateway.generate(db, "system", prompt, max_tokens=200)
    print(f"[{out.provider}/{out.model}] {out.tokens_in}→{out.tokens_out} tokens\n{out.text}")


def research(*names):
    from app.research.collectors import run_collectors
    with session_scope() as db:
        for r in run_collectors(db, list(names) or None):
            print(f"{r.source:14} {r.status:15} rows={r.rows:<5} {(r.note or '')[:120]}")


def propose_topics(n="6"):
    from app.research.topics import propose_batch
    with session_scope() as db:
        for t in propose_batch(db, limit=int(n)):
            print(f"#{t.id} {t.score:>5} {t.confidence:6} {t.timing:9} {t.title}")


def generate(topic_id):
    from app.jobs.handlers import blog_generate
    from app.models import Job
    with session_scope() as db:
        print(blog_generate(db, Job(id=0, kind="blog.generate", payload={"topic_id": int(topic_id)})))


def preview(item_id):
    """Draft the package on the website (local test bench) and print its signed preview link."""
    from app.connectors import website
    from app.models import ContentItem
    with session_scope() as db:
        print(website.preview(db, db.get(ContentItem, int(item_id))))


def performance():
    """Per-URL performance of published posts and refresh tickets (also the weekly `blog.performance` job)."""
    from app.blog import performance as perf
    with session_scope() as db:
        print(perf.collect(db))
        for t in perf.decay(db):
            print("refresh ticket:", t)


COMMANDS = {"create-user": create_user, "set-password": set_password, "reset-2fa": reset_2fa,
            "baseline": baseline, "run-jobs": run_jobs,
            "load-knowledge": load_knowledge, "set-cap": set_cap, "recheck": recheck,
            "seed-samples": seed_samples, "try-model": try_model, "init-totp-key": init_totp_key,
            "encrypt-totp": encrypt_totp, "rotate-totp-key": rotate_totp_key, "retire-totp-key": retire_totp_key,
            "research": research, "propose-topics": propose_topics, "generate": generate,
            "performance": performance, "preview": preview}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(__doc__)
    COMMANDS[sys.argv[1]](*sys.argv[2:])
