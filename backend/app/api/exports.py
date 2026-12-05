"""Exportação de empresas (CSV, XLSX, JSON). Operador ou administrador; só dados autorizados."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.security import get_current_user
from app.services import exporter
from app.services.audit import audit

router = APIRouter()


@router.get("/exports/companies")
def export_companies(
    fmt: Literal["csv", "xlsx", "json"] = Query(default="csv", alias="format"),
    ids: str | None = None,
    ready_only: bool = False,
    segment: str | None = None,
    state: str | None = Query(default=None, max_length=2),
    priority: str | None = Query(default=None, pattern="^[ABCD]$"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        parsed_ids = [uuid.UUID(x.strip()) for x in ids.split(",") if x.strip()] if ids else None
    except ValueError:
        raise HTTPException(422, "ids deve ser uma lista de UUIDs separada por vírgulas") from None
    try:
        data, media, filename, count = exporter.export_companies(
            db, fmt, ids=parsed_ids, ready_only=ready_only, segment=segment, state=state, priority=priority)
    except exporter.ExportError as exc:
        raise HTTPException(422, str(exc)) from None
    audit(db, "export.companies", actor_id=user.id, format=fmt, rows=count, ready_only=ready_only)
    db.commit()
    return Response(content=data, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})
