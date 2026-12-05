"""Gestão de usuários e credenciais de agentes externos (admin)."""
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import Role
from app.models import ApiCredential, AuditLog, User
from app.schemas.common import ORM, UserOut
from app.security import API_SCOPES, generate_api_key, hash_password, require_admin
from app.services.audit import audit

router = APIRouter(dependencies=[Depends(require_admin)])


class UserIn(BaseModel):
    email: EmailStr
    name: str
    password: str = Field(min_length=10)
    role: Role = Role.operador
    can_import: bool = True


class UserPatch(BaseModel):
    name: str | None = None
    role: Role | None = None
    can_import: bool | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=10)


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.name)).all()


@router.post("/users", response_model=UserOut)
def create_user(body: UserIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "E-mail já cadastrado")
    u = User(email=body.email.lower(), name=body.name, password_hash=hash_password(body.password),
             role=body.role.value, can_import=body.can_import)
    db.add(u)
    db.flush()
    audit(db, "user.create", actor_id=admin.id, entity="user", entity_id=u.id, role=u.role)
    db.commit()
    return u


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: uuid.UUID, body: UserPatch, db: Session = Depends(get_db),
                admin: User = Depends(require_admin)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Usuário não encontrado")
    data = body.model_dump(exclude_unset=True)
    if "password" in data:
        u.password_hash = hash_password(data.pop("password"))
    for k, v in data.items():
        setattr(u, k, v.value if isinstance(v, Role) else v)
    audit(db, "user.update", actor_id=admin.id, entity="user", entity_id=u.id, fields=sorted(body.model_fields_set))
    db.commit()
    return u


class CredentialOut(ORM):
    id: uuid.UUID
    name: str
    key_prefix: str
    scopes: list[str]
    is_active: bool
    rate_limit_per_minute: int
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class CredentialIn(BaseModel):
    name: str
    scopes: list[str]
    rate_limit_per_minute: int = 60


@router.get("/api-credentials", response_model=list[CredentialOut])
def list_credentials(db: Session = Depends(get_db)):
    return db.scalars(select(ApiCredential).order_by(ApiCredential.created_at.desc())).all()


@router.post("/api-credentials")
def create_credential(body: CredentialIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    bad = set(body.scopes) - set(API_SCOPES)
    if bad:
        raise HTTPException(422, f"Escopos inválidos: {sorted(bad)}")
    full, prefix, hashed = generate_api_key()
    c = ApiCredential(name=body.name, key_prefix=prefix, key_hash=hashed, scopes=body.scopes,
                      rate_limit_per_minute=body.rate_limit_per_minute, created_by=admin.id)
    db.add(c)
    db.flush()
    audit(db, "api_credential.create", actor_id=admin.id, entity="api_credential", entity_id=c.id, scopes=body.scopes)
    db.commit()
    return {"id": str(c.id), "api_key": full, "warning": "Guarde esta chave agora; ela não será exibida novamente."}


@router.post("/api-credentials/{cred_id}/revoke")
def revoke_credential(cred_id: uuid.UUID, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    c = db.get(ApiCredential, cred_id)
    if not c:
        raise HTTPException(404)
    c.is_active = False
    c.revoked_at = datetime.now(UTC)
    audit(db, "api_credential.revoke", actor_id=admin.id, entity="api_credential", entity_id=c.id)
    db.commit()
    return {"ok": True}


@router.get("/audit")
def list_audit(limit: int = 200, action: str | None = None, db: Session = Depends(get_db)):
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))
    if action:
        q = q.where(AuditLog.action.like(f"{action}%"))
    return [{"id": a.id, "at": a.at, "actor_type": a.actor_type, "actor_id": a.actor_id, "action": a.action,
             "entity": a.entity, "entity_id": a.entity_id, "details": a.details} for a in db.scalars(q)]
