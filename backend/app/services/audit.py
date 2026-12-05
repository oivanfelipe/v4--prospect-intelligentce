from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog


def audit(db: Session, action: str, *, actor_type: str = "user", actor_id: Any = None,
          entity: str | None = None, entity_id: Any = None, **details: Any) -> None:
    """Registra auditoria (não faz commit). Nunca passar segredos em details."""
    db.add(AuditLog(action=action, actor_type=actor_type, actor_id=str(actor_id) if actor_id else None,
                    entity=entity, entity_id=str(entity_id) if entity_id else None, details=details))
