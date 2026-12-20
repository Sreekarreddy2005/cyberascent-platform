"""Audit trail. Every state change writes one row; rows can never be changed or deleted."""
from sqlalchemy.orm import Session

from app.models import AuditLog, User
from app.redact import redact_obj


def record(db: Session, action: str, *, user: User | None = None, actor: str | None = None,
           entity_type: str | None = None, entity_id=None, detail: dict | None = None,
           ip: str | None = None) -> None:
    if user is not None:
        actor_type, actor_id, label = "user", user.id, f"{user.name} <{user.email}>"
    else:
        actor_type, actor_id, label = ("agent" if actor and actor.startswith("agent:") else "system"), None, (
            actor or "system")
    db.add(AuditLog(actor_type=actor_type, actor_id=actor_id, actor_label=label, action=action,
                    entity_type=entity_type, entity_id=None if entity_id is None else str(entity_id),
                    detail=redact_obj(detail or {}), ip=ip))
