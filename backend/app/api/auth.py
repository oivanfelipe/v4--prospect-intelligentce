"""Login/logout/me."""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.schemas.common import UserOut
from app.security import COOKIE_NAME, create_access_token, get_current_user, verify_password
from app.services.audit import audit

router = APIRouter()


class LoginIn(BaseModel):
    email: EmailStr
    password: str


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not user.is_active or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Credenciais inválidas")
    user.last_login_at = datetime.now(UTC)
    audit(db, "auth.login", actor_id=user.id)
    db.commit()
    response.set_cookie(COOKIE_NAME, create_access_token(user), httponly=True, samesite="lax",
                        secure=get_settings().env == "production", max_age=get_settings().access_token_minutes * 60)
    return user


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user
