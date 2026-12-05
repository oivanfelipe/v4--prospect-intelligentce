"""Qualificação: referências de segmento (ticket por segmento). Leitura para operador; escrita só administrador."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import SegmentReference
from app.security import get_current_user, require_admin
from app.services.audit import audit

router = APIRouter()
TicketLevel = Literal["muito_alto", "alto", "medio", "baixo"]
BusinessModel = Literal["B2B", "B2C", "B2B2C"]


class SegmentRefIn(BaseModel):
    segment: str = Field(min_length=2, max_length=120)
    subsegment: str | None = Field(default=None, max_length=120)
    business_model: BusinessModel | None = None
    keywords: list[str] = Field(default_factory=list)
    cnae_prefixes: list[str] = Field(default_factory=list)
    ticket_potential: TicketLevel
    ticket_min: float | None = Field(default=None, ge=0)
    ticket_max: float | None = Field(default=None, ge=0)
    characteristics: str | None = None
    arguments: str | None = None
    solutions: str | None = None
    source: str | None = Field(default=None, max_length=255)
    active: bool = True

    @field_validator("cnae_prefixes")
    @classmethod
    def _cnae(cls, v: list[str]) -> list[str]:
        out = []
        for p in v:
            p = str(p).strip()
            if not p.isdigit() or not 2 <= len(p) <= 8:
                raise ValueError(f"prefixo CNAE inválido: {p!r} (use 2 a 8 dígitos)")
            out.append(p)
        return out


class SegmentRefPatch(BaseModel):
    segment: str | None = Field(default=None, min_length=2, max_length=120)
    subsegment: str | None = Field(default=None, max_length=120)
    business_model: BusinessModel | None = None
    keywords: list[str] | None = None
    cnae_prefixes: list[str] | None = None
    ticket_potential: TicketLevel | None = None
    ticket_min: float | None = Field(default=None, ge=0)
    ticket_max: float | None = Field(default=None, ge=0)
    characteristics: str | None = None
    arguments: str | None = None
    solutions: str | None = None
    source: str | None = Field(default=None, max_length=255)
    active: bool | None = None


def _out(r: SegmentReference) -> dict[str, Any]:
    return {"id": r.id, "segment": r.segment, "subsegment": r.subsegment, "business_model": r.business_model,
            "keywords": r.keywords or [], "cnae_prefixes": r.cnae_prefixes or [],
            "ticket_potential": r.ticket_potential, "ticket_min": r.ticket_min, "ticket_max": r.ticket_max,
            "characteristics": r.characteristics, "arguments": r.arguments, "solutions": r.solutions,
            "source": r.source, "active": r.active}


def _get(db: Session, ref_id: int) -> SegmentReference:
    r = db.get(SegmentReference, ref_id)
    if r is None:
        raise HTTPException(404, "Referência de segmento não encontrada")
    return r


@router.get("/segment-references")
def list_segment_references(q: str | None = None, active: bool | None = None,
                            page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                            db: Session = Depends(get_db), _=Depends(get_current_user)) -> dict[str, Any]:
    cond = []
    if q:
        cond.append(func.lower(SegmentReference.segment).contains(q.lower()))
    if active is not None:
        cond.append(SegmentReference.active.is_(active))
    total = db.scalar(select(func.count(SegmentReference.id)).where(*cond)) or 0
    rows = db.scalars(select(SegmentReference).where(*cond).order_by(SegmentReference.segment, SegmentReference.id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_out(r) for r in rows], "total": total, "page": page, "page_size": page_size}


@router.post("/segment-references")
def create_segment_reference(body: SegmentRefIn, db: Session = Depends(get_db), user=Depends(require_admin)) -> dict[str, Any]:
    r = SegmentReference(**body.model_dump())
    db.add(r)
    db.flush()
    audit(db, "segment_reference.create", actor_id=user.id, entity="segment_reference", entity_id=r.id,
          segment=r.segment)
    db.commit()
    return _out(r)


@router.patch("/segment-references/{ref_id}")
def update_segment_reference(ref_id: int, body: SegmentRefPatch, db: Session = Depends(get_db),
                             user=Depends(require_admin)) -> dict[str, Any]:
    r = _get(db, ref_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(r, k, v)
    audit(db, "segment_reference.update", actor_id=user.id, entity="segment_reference", entity_id=r.id,
          campos=sorted(changes))
    db.commit()
    return _out(r)


@router.delete("/segment-references/{ref_id}")
def delete_segment_reference(ref_id: int, db: Session = Depends(get_db), user=Depends(require_admin)) -> dict[str, Any]:
    r = _get(db, ref_id)
    segment = r.segment
    db.execute(delete(SegmentReference).where(SegmentReference.id == ref_id))
    audit(db, "segment_reference.delete", actor_id=user.id, entity="segment_reference", entity_id=ref_id,
          segment=segment)
    db.commit()
    return {"deleted": True, "id": ref_id}
