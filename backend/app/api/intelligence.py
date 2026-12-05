"""Rotas internas de inteligência por empresa (UI). Operador ou administrador."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import Stage
from app.models import Company, IntelligenceReport, User
from app.pipeline import orchestrator
from app.security import get_current_user
from app.services import intelligence
from app.services.audit import audit

router = APIRouter()


def _company_or_404(db: Session, company_id: uuid.UUID) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(404, "Empresa não encontrada")
    return company


def _report_out(report: IntelligenceReport) -> dict:
    return {
        "report_id": report.id, "version": report.version, "is_current": report.is_current,
        "review_status": report.review_status, "model": report.model, "prompt_version": report.prompt_version,
        "knowledge_version": report.knowledge_version, "tokens_in": report.tokens_in,
        "tokens_out": report.tokens_out, "in_sample": report.in_sample, "sample_reason": report.sample_reason,
        "parent_report_id": report.parent_report_id, "created_at": report.created_at, "created_by": report.created_by,
        "content": report.content,
    }


@router.get("/companies/{company_id}/intelligence")
def get_intelligence(company_id: uuid.UUID, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    report = intelligence.current_report(db, company.id)
    if report is None:
        raise HTTPException(404, "Relatório de inteligência ainda não gerado")
    return _report_out(report)


@router.get("/companies/{company_id}/intelligence/versions")
def list_versions(company_id: uuid.UUID, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    rows = db.scalars(select(IntelligenceReport).where(IntelligenceReport.company_id == company.id)
                      .order_by(IntelligenceReport.version.desc())).all()
    return [{"report_id": r.id, "version": r.version, "is_current": r.is_current, "review_status": r.review_status,
             "model": r.model, "prompt_version": r.prompt_version, "created_at": r.created_at,
             "parent_report_id": r.parent_report_id} for r in rows]


@router.post("/companies/{company_id}/intelligence/regenerate", status_code=202)
def regenerate(company_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    orchestrator.request_reprocess(db, company, [Stage.intelligence], requested_by=user.email)
    audit(db, "intelligence.regenerate", actor_id=user.id, entity="company", entity_id=company.id)
    db.commit()
    return {"ok": True, "processing_status": company.processing_status}


@router.get("/companies/{company_id}/context")
def get_context(company_id: uuid.UUID, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    """Mesmo contrato da API v1 (schema_version 1.0), para o botão "copiar contexto"."""
    company = _company_or_404(db, company_id)
    return intelligence.build_external_context(db, company)
