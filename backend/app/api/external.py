"""API externa v1 para agentes (X-API-Key com escopos). Só expõe informação autorizada para saída.

Rate limit por credencial (janela de 60 s em memória do processo). Escritas auditadas com actor_type="api".
"""
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import Stage
from app.models import ApiCredential, Company, CompanyProfile, Task
from app.pipeline import orchestrator
from app.security import require_api_scope
from app.services import intelligence, normalize
from app.services.audit import audit

router = APIRouter()
_WINDOWS: dict[str, deque[float]] = {}
_RL_LOCK = threading.Lock()
ANALYSIS_KEYS = ("facts", "primary_opportunity", "secondary_opportunities", "strategic_hypotheses",
                 "recommended_cases", "applicable_solutions", "commercial_arguments", "validation_questions",
                 "opening_direction", "suggested_opening", "unknown_information", "restrictions")


def reset_rate_limits() -> None:
    with _RL_LOCK:
        _WINDOWS.clear()


def _check_rate(cred: ApiCredential) -> None:
    limit = max(int(cred.rate_limit_per_minute or 60), 1)
    now = time.monotonic()
    with _RL_LOCK:
        q = _WINDOWS.setdefault(cred.key_prefix, deque())
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, int(60 - (now - q[0])) + 1)
            raise HTTPException(429, "Limite de requisições por minuto excedido",
                                headers={"Retry-After": str(retry)})
        q.append(now)


def scoped(scope: str):
    """Autentica (401/403) e aplica rate limit (429) por credencial."""
    base = require_api_scope(scope)

    def dep(cred: ApiCredential = Depends(base)) -> ApiCredential:
        _check_rate(cred)
        return cred

    return dep


class CompanyCreateIn(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    legal_name: str | None = Field(default=None, max_length=255)
    cnpj: str | None = None
    website: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=2)
    segment: str | None = Field(default=None, max_length=120)
    business_model: Literal["B2B", "B2C", "B2B2C"] | None = None


class JobIn(BaseModel):
    company_id: uuid.UUID | None = None
    name: str | None = Field(default=None, min_length=2, max_length=255)
    website: str | None = Field(default=None, max_length=500)
    cnpj: str | None = None
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=2)

    @model_validator(mode="after")
    def _one_of(self) -> "JobIn":
        if self.company_id is None and not self.name:
            raise ValueError("informe company_id ou name")
        return self


def _normalized_keys(cnpj: str | None, website: str | None) -> tuple[str | None, str | None, str | None]:
    """Retorna (cnpj_limpo, website_normalizado, domínio). Levanta 422 para CNPJ inválido."""
    clean = normalize.clean_cnpj(cnpj) if cnpj else None
    if clean and not normalize.is_valid_cnpj(clean):
        raise HTTPException(422, "CNPJ inválido")
    url = normalize.normalize_url(website) if website else None
    return clean, url, normalize.extract_domain(url) if url else None


def _find_duplicate(db: Session, cnpj: str | None, domain: str | None) -> Company | None:
    if cnpj:
        found = db.scalar(select(Company).where(Company.cnpj == cnpj, Company.merged_into_id.is_(None)))
        if found:
            return found
    if domain:
        return db.scalar(select(Company).where(Company.domain == domain, Company.merged_into_id.is_(None)))
    return None


def _create_company(db: Session, cred: ApiCredential, *, name: str, legal_name: str | None, cnpj: str | None,
                    url: str | None, domain: str | None, city: str | None, state: str | None,
                    segment: str | None, business_model: str | None) -> Company:
    company = Company(name=name, legal_name=legal_name, cnpj=cnpj, website=url, domain=domain, city=city,
                      state=state.upper() if state else None, segment=segment, business_model=business_model,
                      origin="api", origin_detail=f"api:{cred.key_prefix}")
    company.profile = CompanyProfile()
    db.add(company)
    db.flush()
    return company


def _summary(c: Company) -> dict[str, Any]:
    return {"id": str(c.id), "name": c.name, "cnpj": c.cnpj, "website": c.website, "segment": c.segment,
            "city": c.city, "state": c.state, "business_model": c.business_model, "priority": c.priority,
            "score": c.score, "completeness": c.completeness, "confidence": c.confidence,
            "processing_status": c.processing_status, "ready_at": c.ready_at, "updated_at": c.updated_at}


def _company_or_404(db: Session, company_id: uuid.UUID) -> Company:
    c = db.get(Company, company_id)
    if c is None or c.merged_into_id is not None:
        raise HTTPException(404, "Empresa não encontrada")
    return c


# ----------------------------------------------------------------- empresas (leitura)
@router.get("/companies")
def list_companies(ready: bool = False, priority: str | None = Query(default=None, pattern="^[ABCD]$"),
                   updated_since: datetime | None = None, page: int = Query(default=1, ge=1),
                   page_size: int = Query(default=50, ge=1, le=100), db: Session = Depends(get_db),
                   _cred: ApiCredential = Depends(scoped("companies:read"))):
    stmt = select(Company).where(Company.merged_into_id.is_(None))
    if ready:
        stmt = stmt.where(Company.processing_status == "pronta")
    if priority:
        stmt = stmt.where(Company.priority == priority)
    if updated_since:
        stmt = stmt.where(Company.updated_at >= updated_since)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Company.updated_at.desc(), Company.id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_summary(c) for c in rows], "total": total, "page": page, "page_size": page_size}


@router.get("/companies/{company_id}")
def get_company(company_id: uuid.UUID, db: Session = Depends(get_db),
                _cred: ApiCredential = Depends(scoped("companies:read"))):
    c = _company_or_404(db, company_id)
    return {**_summary(c), "legal_name": c.legal_name, "subsegment": c.subsegment,
            "financial_status": c.financial_status, "revenue_confirmed": c.revenue_confirmed,
            "ticket_potential": c.ticket_potential, "marketing_maturity": c.marketing_maturity,
            "primary_opportunity": c.primary_opportunity}


@router.get("/companies/{company_id}/context")
def get_context(company_id: uuid.UUID, db: Session = Depends(get_db),
                _cred: ApiCredential = Depends(scoped("intelligence:read"))):
    """Contrato de contexto v1 (schema_version "1.0")."""
    return intelligence.build_external_context(db, _company_or_404(db, company_id))


@router.get("/companies/{company_id}/intelligence")
def get_intelligence(company_id: uuid.UUID, db: Session = Depends(get_db),
                     _cred: ApiCredential = Depends(scoped("intelligence:read"))):
    c = _company_or_404(db, company_id)
    ctx = intelligence.build_external_context(db, c)
    report = intelligence.current_report(db, c.id)
    return {"company_id": str(c.id), "version": report.version if report else None,
            "review_status": ctx["review_status"], "generated_at": ctx["generated_at"],
            "confidence": report.content.get("confidence") if report else None,
            "analysis": {k: ctx[k] for k in ANALYSIS_KEYS}}


@router.get("/companies/{company_id}/evidence")
def get_evidence(company_id: uuid.UUID, db: Session = Depends(get_db),
                 _cred: ApiCredential = Depends(scoped("intelligence:read"))):
    c = _company_or_404(db, company_id)
    return {"company_id": str(c.id), "items": intelligence.external_evidence(db, c)}


# ----------------------------------------------------------------- escrita
@router.post("/companies", status_code=201)
def create_company(body: CompanyCreateIn, db: Session = Depends(get_db),
                   cred: ApiCredential = Depends(scoped("companies:write"))):
    cnpj, url, domain = _normalized_keys(body.cnpj, body.website)
    dup = _find_duplicate(db, cnpj, domain)
    if dup is not None:
        return JSONResponse(status_code=409, content={"detail": "Empresa já cadastrada", "duplicate_of": str(dup.id)})
    c = _create_company(db, cred, name=body.name, legal_name=body.legal_name, cnpj=cnpj, url=url, domain=domain,
                        city=body.city, state=body.state, segment=body.segment,
                        business_model=body.business_model)
    audit(db, "api.company.create", actor_type="api", actor_id=cred.key_prefix, entity="company", entity_id=c.id)
    db.commit()
    return _summary(c)


@router.post("/enrichment-jobs", status_code=202)
def create_job(body: JobIn, db: Session = Depends(get_db),
               cred: ApiCredential = Depends(scoped("enrichment:write"))):
    if body.company_id is not None:
        company = _company_or_404(db, body.company_id)
    else:
        cnpj, url, domain = _normalized_keys(body.cnpj, body.website)
        company = _find_duplicate(db, cnpj, domain)
        if company is None:
            company = _create_company(db, cred, name=body.name or domain or cnpj or "sem nome", legal_name=None,
                                      cnpj=cnpj, url=url, domain=domain, city=body.city, state=body.state,
                                      segment=None, business_model=None)
            audit(db, "api.company.create", actor_type="api", actor_id=cred.key_prefix, entity="company",
                  entity_id=company.id, via="enrichment-jobs")
    orchestrator.start_pipeline(db, company, requested_by=f"api:{cred.key_prefix}")
    job = db.scalar(select(Task).where(Task.company_id == company.id, Task.stage == Stage.identify.value)
                    .order_by(Task.id.desc()).limit(1))
    audit(db, "api.enrichment.start", actor_type="api", actor_id=cred.key_prefix, entity="company",
          entity_id=company.id, job_id=job.id if job else None)
    db.commit()
    return {"job_id": job.id if job else None, "company_id": str(company.id),
            "status": job.status if job else "sem_tarefa", "processing_status": company.processing_status}


@router.get("/enrichment-jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db), _cred: ApiCredential = Depends(scoped("jobs:read"))):
    task = db.get(Task, job_id)
    if task is None or task.company_id is None:
        raise HTTPException(404, "Job não encontrado")
    company = db.get(Company, task.company_id)
    stages = {k: v.get("state") for k, v in (company.stage_states or {}).items()} if company else {}
    return {"job_id": task.id, "stage": task.stage, "status": task.status, "attempts": task.attempts,
            "finished_at": task.finished_at, "company_id": str(task.company_id),
            "processing_status": company.processing_status if company else None,
            "ready_at": company.ready_at if company else None, "stages": stages}
