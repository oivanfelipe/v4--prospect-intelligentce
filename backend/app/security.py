"""Autenticação: senhas (argon2), JWT em cookie httpOnly para humanos, API keys com escopos para agentes."""
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.enums import Role
from app.models import ApiCredential, User

_ph = PasswordHasher()
COOKIE_NAME = "v4si_session"
API_KEY_HEADER = "X-API-Key"


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def create_access_token(user: User) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {"sub": str(user.id), "role": user.role, "iat": now,
               "exp": now + timedelta(minutes=s.access_token_minutes)}
    return jwt.encode(payload, s.secret_key.get_secret_value(), algorithm="HS256")


def _decode(token: str) -> dict:
    return jwt.decode(token, get_settings().secret_key.get_secret_value(), algorithms=["HS256"])


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    auth = request.headers.get("Authorization", "")
    if not token and auth.lower().startswith("bearer "):
        token = auth[7:]
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Não autenticado")
    try:
        data = _decode(token)
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sessão inválida") from None
    user = db.get(User, uuid.UUID(data["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuário inativo")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != Role.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Requer perfil administrador")
    return user


# ------------------------------------------------------------------ API keys (agentes externos)
def generate_api_key() -> tuple[str, str, str]:
    """Retorna (chave_completa, prefixo, hash). A chave completa só é mostrada uma vez."""
    prefix = "v4si_" + secrets.token_hex(4)
    full = f"{prefix}.{secrets.token_urlsafe(32)}"
    return full, prefix, hashlib.sha256(full.encode()).hexdigest()


def require_api_scope(scope: str):
    def dep(request: Request, db: Session = Depends(get_db)) -> ApiCredential:
        key = request.headers.get(API_KEY_HEADER, "")
        if "." not in key:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API key ausente")
        prefix = key.split(".", 1)[0]
        cred = db.scalar(select(ApiCredential).where(ApiCredential.key_prefix == prefix))
        if (not cred or not cred.is_active or cred.revoked_at
                or not secrets.compare_digest(cred.key_hash, hashlib.sha256(key.encode()).hexdigest())):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API key inválida")
        if scope not in (cred.scopes or []):
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Escopo requerido: {scope}")
        cred.last_used_at = datetime.now(UTC)
        db.commit()
        return cred
    return dep


API_SCOPES = ["companies:read", "companies:write", "intelligence:read", "enrichment:write", "jobs:read"]
