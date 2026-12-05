"""Rotas: importação de listas (módulo A). Upload e confirmação exigem `user.can_import`."""
import uuid
from pathlib import PurePath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import ImportBatch, ImportRawRecord, User
from app.schemas.companies import (
    ImportBatchOut,
    ImportConfirmIn,
    ImportDetailOut,
    ImportRowOut,
    ImportStatsOut,
    ImportUploadOut,
)
from app.security import get_current_user
from app.services import importer

router = APIRouter()


def _require_import(user: User) -> None:
    if not user.can_import:
        raise HTTPException(403, "Usuário sem permissão para importar listas")


def _preview(db: Session, batch_id: uuid.UUID, limit: int = 10) -> list[dict[str, str]]:
    rows = db.scalars(select(ImportRawRecord).where(ImportRawRecord.batch_id == batch_id)
                      .order_by(ImportRawRecord.row_number).limit(limit)).all()
    return [dict(r.raw) for r in rows]


@router.post("/imports/upload", response_model=ImportUploadOut)
def upload(
    file: UploadFile = File(...),
    origin_label: str | None = Form(None, max_length=120),
    sheet: str | None = Form(None, max_length=120),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_import(user)
    filename = PurePath(file.filename or "").name or "arquivo"
    if PurePath(filename).suffix.lower().lstrip(".") not in importer.ALLOWED_EXTENSIONS:
        raise HTTPException(422, "Formato não suportado: use csv, xlsx ou xls")
    limit = get_settings().max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)  # lê no máximo limite+1 bytes; nada é gravado em disco
    if len(content) > limit:
        raise HTTPException(413, f"Arquivo acima do limite de {get_settings().max_upload_mb} MB")
    try:
        batch = importer.create_batch(db, filename, content, user, origin_label, sheet=sheet)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return ImportUploadOut(
        batch_id=batch.id,
        headers=list(batch.headers or []),
        sheets=getattr(batch, "sheets", None) or None,  # só planilhas (xlsx/xls) têm abas
        preview_rows=_preview(db, batch.id),
        suggested_mapping=dict(batch.mapping or {}),
        fields=importer.IMPORT_FIELDS,
    )


@router.post("/imports/{batch_id}/confirm", response_model=ImportStatsOut)
def confirm(batch_id: uuid.UUID, body: ImportConfirmIn, db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    _require_import(user)
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise HTTPException(404, "Lote não encontrado")
    if batch.status != "uploaded":
        raise HTTPException(409, "Lote já confirmado")
    try:
        stats = importer.confirm_batch(db, batch, body.mapping, user, body.start_enrichment)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return ImportStatsOut(**stats)


@router.get("/imports", response_model=list[ImportBatchOut])
def list_batches(limit: int = 100, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    limit = min(max(limit, 1), 500)
    return list(db.scalars(select(ImportBatch).order_by(ImportBatch.created_at.desc()).limit(limit)).all())


@router.get("/imports/{batch_id}", response_model=ImportDetailOut)
def get_batch(batch_id: uuid.UUID, rows_limit: int = 500, db: Session = Depends(get_db),
              _user: User = Depends(get_current_user)):
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise HTTPException(404, "Lote não encontrado")
    records = db.scalars(select(ImportRawRecord).where(ImportRawRecord.batch_id == batch.id)
                         .order_by(ImportRawRecord.row_number).limit(min(max(rows_limit, 1), 2000))).all()
    rows = [ImportRowOut(row_number=r.row_number, status=r.status, errors=list(r.errors or []),
                         company_id=r.company_id, raw=dict(r.raw or {}), normalized=r.normalized)
            for r in records]
    return ImportDetailOut(**ImportBatchOut.model_validate(batch).model_dump(), rows=rows)
