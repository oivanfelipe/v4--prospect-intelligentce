"""Base de conhecimento administrativa (somente admin): documentos, versões, busca e instruções globais."""
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import ContentClassification
from app.models import KnowledgeChunk, KnowledgeDocument, KnowledgeDocumentVersion, User
from app.security import require_admin
from app.services import knowledge as kb
from app.services.audit import audit
from app.services.doc_extract import DocExtractError, extract_text, file_extension

router = APIRouter(dependencies=[Depends(require_admin)])
ALL_CLASSIFICATIONS = [c.value for c in ContentClassification]


class DocumentJsonIn(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    category: str
    classification: str = "interno"
    content: str = Field(min_length=1)
    source_url: str | None = Field(default=None, max_length=1000)


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    category: str | None = None
    classification: str | None = None
    active: bool | None = None
    tags: list[str] | None = None


class VersionJsonIn(BaseModel):
    content: str = Field(min_length=1)


class InstructionsIn(BaseModel):
    content: str = Field(min_length=20)
    notes: str | None = Field(default=None, max_length=500)


def _doc_out(doc: KnowledgeDocument, db: Session) -> dict[str, Any]:
    n_chunks = db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc.id,
                                               KnowledgeChunk.version == doc.current_version).count()
    return {
        "id": str(doc.id), "title": doc.title, "slug": doc.slug, "category": doc.category,
        "classification": doc.classification, "source_url": doc.source_url, "collected_at": doc.collected_at,
        "file_type": doc.file_type, "current_version": doc.current_version, "active": doc.active,
        "tags": doc.tags, "chunks": n_chunks, "updated_at": doc.updated_at,
    }


def _get_doc(db: Session, doc_id: uuid.UUID) -> KnowledgeDocument:
    doc = db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise HTTPException(404, "Documento não encontrado")
    return doc


async def _read_upload(request: Request) -> tuple[str | None, bytes | None, dict[str, str]]:
    """Lê multipart (file + campos de formulário). Retorna (nome, bytes, campos)."""
    form = await request.form()
    upload = form.get("file")
    fields = {k: str(v) for k, v in form.items() if k != "file"}
    if upload is None or not hasattr(upload, "read"):
        return None, None, fields
    return upload.filename, await upload.read(), fields


@router.get("/knowledge/documents")
def list_documents(db: Session = Depends(get_db), category: str | None = None, active: bool | None = None):
    q = select(KnowledgeDocument).order_by(KnowledgeDocument.category, KnowledgeDocument.title)
    if category:
        q = q.where(KnowledgeDocument.category == category)
    if active is not None:
        q = q.where(KnowledgeDocument.active.is_(active))
    return [_doc_out(d, db) for d in db.scalars(q)]


@router.post("/knowledge/documents", status_code=201)
async def create_document(request: Request, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """Aceita multipart/form-data (file, title?, category, classification) ou JSON (DocumentJsonIn)."""
    try:
        if "multipart/form-data" in request.headers.get("content-type", ""):
            filename, data, fields = await _read_upload(request)
            if not filename or data is None:
                raise HTTPException(422, "arquivo obrigatório (campo 'file')")
            content = extract_text(filename, data)
            title = fields.get("title", "").strip() or Path(filename).stem
            doc = kb.create_document(
                db, title=title, category=fields.get("category", ""),
                classification=fields.get("classification", "interno"), content=content,
                file_type=file_extension(filename).lstrip("."), original_filename=filename, file_bytes=data,
                user=admin, source_url=fields.get("source_url") or None,
            )
        else:
            body = DocumentJsonIn.model_validate(await request.json())
            doc = kb.create_document(
                db, title=body.title, category=body.category, classification=body.classification,
                content=body.content, file_type="md", source_url=body.source_url, user=admin,
            )
    except DocExtractError as e:
        raise HTTPException(422, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    audit(db, "knowledge.document.create", actor_id=admin.id, entity="knowledge_document", entity_id=doc.id,
          category=doc.category, classification=doc.classification)
    db.commit()
    return _doc_out(doc, db)


@router.get("/knowledge/documents/{doc_id}")
def get_document(doc_id: uuid.UUID, db: Session = Depends(get_db)):
    doc = _get_doc(db, doc_id)
    versions = list(db.scalars(select(KnowledgeDocumentVersion)
                               .where(KnowledgeDocumentVersion.document_id == doc.id)
                               .order_by(KnowledgeDocumentVersion.version.desc())))
    current = next((v for v in versions if v.version == doc.current_version), None)
    out = _doc_out(doc, db)
    out["content"] = current.content if current else None
    out["versions"] = [{"version": v.version, "original_filename": v.original_filename, "sha256": v.sha256,
                        "created_at": v.created_at} for v in versions]
    return out


@router.patch("/knowledge/documents/{doc_id}")
def update_document(doc_id: uuid.UUID, body: DocumentPatch, db: Session = Depends(get_db),
                    admin: User = Depends(require_admin)):
    doc = _get_doc(db, doc_id)
    data = body.model_dump(exclude_unset=True)
    try:
        kb._validate_meta(data.get("category", doc.category), data.get("classification", doc.classification))
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    for key, value in data.items():
        if value is not None:
            setattr(doc, key, value)
    audit(db, "knowledge.document.update", actor_id=admin.id, entity="knowledge_document", entity_id=doc.id,
          fields=sorted(data.keys()))
    db.commit()
    return _doc_out(doc, db)


@router.delete("/knowledge/documents/{doc_id}")
def delete_document(doc_id: uuid.UUID, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    doc = _get_doc(db, doc_id)
    audit(db, "knowledge.document.delete", actor_id=admin.id, entity="knowledge_document", entity_id=doc.id,
          slug=doc.slug)
    kb.delete_document(db, doc)
    db.commit()
    return {"ok": True}


@router.post("/knowledge/documents/{doc_id}/versions", status_code=201)
async def add_version(doc_id: uuid.UUID, request: Request, db: Session = Depends(get_db),
                      admin: User = Depends(require_admin)):
    doc = _get_doc(db, doc_id)
    try:
        if "multipart/form-data" in request.headers.get("content-type", ""):
            filename, data, _fields = await _read_upload(request)
            if not filename or data is None:
                raise HTTPException(422, "arquivo obrigatório (campo 'file')")
            content = extract_text(filename, data)
            row = kb.add_version(db, doc, content=content, original_filename=filename, file_bytes=data, user=admin)
        else:
            body = VersionJsonIn.model_validate(await request.json())
            row = kb.add_version(db, doc, content=body.content, user=admin)
    except (DocExtractError, ValueError) as e:
        raise HTTPException(422, str(e)) from e
    audit(db, "knowledge.document.version", actor_id=admin.id, entity="knowledge_document", entity_id=doc.id,
          version=row.version)
    db.commit()
    return {"id": str(doc.id), "version": row.version, "chunks": db.query(KnowledgeChunk).filter(
        KnowledgeChunk.document_id == doc.id, KnowledgeChunk.version == row.version).count()}


@router.post("/knowledge/documents/{doc_id}/reindex")
def reindex_document(doc_id: uuid.UUID, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    doc = _get_doc(db, doc_id)
    try:
        n = kb.reindex(db, doc)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    audit(db, "knowledge.document.reindex", actor_id=admin.id, entity="knowledge_document", entity_id=doc.id,
          chunks=n)
    db.commit()
    return {"id": str(doc.id), "chunks": n}


@router.get("/knowledge/search")
def search(q: str = Query(min_length=2, max_length=300), categories: list[str] | None = Query(default=None),
           classifications: list[str] | None = Query(default=None), limit: int = Query(default=6, ge=1, le=20),
           db: Session = Depends(get_db)):
    allowed = classifications or ALL_CLASSIFICATIONS
    return kb.search(db, q, categories=categories, allowed_classifications=allowed, limit=limit, max_chars=4000)


@router.get("/knowledge/instructions")
def get_instructions(db: Session = Depends(get_db)):
    row = kb.get_active_instructions(db)
    if row is None:
        return None
    return {"id": row.id, "version": row.version, "content": row.content, "notes": row.notes,
            "created_at": row.created_at}


@router.put("/knowledge/instructions")
def put_instructions(body: InstructionsIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    row = kb.save_instructions(db, body.content, admin, body.notes)
    audit(db, "knowledge.instructions.save", actor_id=admin.id, entity="prompt_version", entity_id=row.id,
          version=row.version)
    db.commit()
    return {"id": row.id, "version": row.version, "content": row.content, "notes": row.notes}


@router.get("/knowledge/instructions/versions")
def instruction_versions(db: Session = Depends(get_db)):
    return [{"id": r.id, "version": r.version, "active": r.active, "notes": r.notes,
             "created_at": r.created_at, "content": r.content} for r in kb.list_instruction_versions(db)]
