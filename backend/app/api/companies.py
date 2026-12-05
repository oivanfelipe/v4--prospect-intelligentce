"""Rotas: empresas (módulo A) — listagem, cadastro, dossiê, informação manual, duplicidades e CNPJ candidatos."""
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import Stage
from app.models import (
    CnpjCandidate,
    Company,
    CompanyScoreHistory,
    CompanyStatusHistory,
    DuplicateCandidate,
    ManualInformation,
    User,
)
from app.pipeline import orchestrator
from app.schemas.common import Page
from app.schemas.companies import (
    BulkEnrichIn,
    CnpjCandidateOut,
    CnpjResolveIn,
    CompanyCreateIn,
    CompanyDetail,
    CompanyPatch,
    CompanyRow,
    CompanySummaryOut,
    DuplicateOut,
    DuplicateResolveIn,
    ManualInfoIn,
    ManualInfoOut,
    ManualInfoPatch,
    ReprocessIn,
    SortKey,
)
from app.security import get_current_user
from app.services import companies as svc
from app.services import dedup
from app.services.audit import audit
from app.services.importer import normalize_row

router = APIRouter()

DEFAULT_REPROCESS = [Stage.qualify_financial, Stage.ticket, Stage.match_cases, Stage.intelligence]


def _company_or_404(db: Session, company_id: uuid.UUID) -> Company:
    company = db.get(Company, company_id)
    if company is None:
        raise HTTPException(404, "Empresa não encontrada")
    if company.merged_into_id is not None:
        raise HTTPException(404, f"Empresa mesclada na empresa {company.merged_into_id}")
    return company


def _uid(user: User) -> str:
    return str(user.id)


def _summary(c: Company | None) -> CompanySummaryOut:
    if c is None:
        raise HTTPException(500, "Empresa de candidato não encontrada")
    return CompanySummaryOut(id=c.id, name=c.name, cnpj=c.cnpj, domain=c.domain, city=c.city, state=c.state,
                             processing_status=c.processing_status)


def _detail(db: Session, company: Company) -> CompanyDetail:
    return CompanyDetail(**svc.company_detail_dict(db, company))


# ---------------------------------------------------------------- listagem e busca
@router.get("/companies", response_model=Page[CompanyRow])
def list_companies(
    q: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    sort: SortKey | None = None,
    segment: str | None = None,
    subsegment: str | None = None,
    city: str | None = None,
    state: str | None = Query(None, min_length=2, max_length=2),
    business_model: str | None = None,
    financial_status: str | None = None,
    ticket_potential: str | None = None,
    maturity_min: int | None = Query(None, ge=0, le=4),
    maturity_max: int | None = Query(None, ge=0, le=4),
    score_min: float | None = Query(None, ge=0, le=100),
    score_max: float | None = Query(None, ge=0, le=100),
    priority: str | None = Query(None, pattern="^[ABCD]$"),
    tech: str | None = None,
    has_cases: bool | None = None,
    origin: str | None = None,
    processing_status: str | None = None,
    qualification_status: str | None = None,
    has_manual: bool | None = None,
    completeness_min: float | None = Query(None, ge=0, le=1),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
):
    filters: dict[str, Any] = {
        "q": q, "segment": segment, "subsegment": subsegment, "city": city, "state": state,
        "business_model": business_model, "financial_status": financial_status,
        "ticket_potential": ticket_potential, "maturity_min": maturity_min, "maturity_max": maturity_max,
        "score_min": score_min, "score_max": score_max, "priority": priority, "tech": tech,
        "has_cases": has_cases, "origin": origin, "processing_status": processing_status,
        "qualification_status": qualification_status, "has_manual": has_manual,
        "completeness_min": completeness_min,
    }
    try:
        companies, total = svc.list_companies(db, filters, sort, page, page_size)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    items = [CompanyRow(**d) for d in svc.company_row_dicts(db, companies)]
    return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/companies/search-local", response_model=list[CompanyRow])
def search_local(q: str = Query(min_length=2, max_length=120), db: Session = Depends(get_db),
                 _user: User = Depends(get_current_user)):
    companies, _ = svc.list_companies(db, {"q": q}, None, 1, 20)
    return [CompanyRow(**d) for d in svc.company_row_dicts(db, companies)]


# ---------------------------------------------------------------- cadastro e dossiê
@router.post("/companies", response_model=CompanyDetail,
             responses={409: {"description": "CNPJ ou domínio já cadastrado"}})
def create_company(body: CompanyCreateIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    data = body.model_dump(exclude={"start_enrichment", "force"})
    if not body.force:
        normalized, _ = normalize_row({k: v for k, v in data.items() if v is not None}, {
            k: k for k, v in data.items() if v is not None})
        matches = dedup.exact_matches(db, normalized)
        if matches:
            return JSONResponse(status_code=409, content={
                "detail": "Empresa já cadastrada com este CNPJ ou domínio",
                "duplicate_of": [str(m.id) for m in matches]})
    try:
        company = svc.create_company(db, data, user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    if body.start_enrichment:
        orchestrator.start_pipeline(db, company, requested_by=_uid(user))
    db.commit()
    return _detail(db, company)


@router.get("/companies/{company_id}", response_model=CompanyDetail)
def get_company(company_id: uuid.UUID, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    return _detail(db, _company_or_404(db, company_id))


@router.patch("/companies/{company_id}", response_model=CompanyDetail)
def patch_company(company_id: uuid.UUID, body: CompanyPatch, db: Session = Depends(get_db),
                  user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    patch = body.model_dump(exclude_unset=True)
    if "name" in patch and not patch["name"]:
        raise HTTPException(422, "Nome não pode ser vazio")
    try:
        svc.update_company(db, company, patch, user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return _detail(db, company)


# ---------------------------------------------------------------- processamento
@router.post("/companies/bulk/enrich")
def bulk_enrich(body: BulkEnrichIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    companies = db.scalars(select(Company).where(Company.id.in_(body.ids), Company.merged_into_id.is_(None))).all()
    found = {c.id for c in companies}
    for company in companies:
        orchestrator.start_pipeline(db, company, requested_by=_uid(user))
    audit(db, "company.bulk_enrich", actor_id=user.id, entity="company", count=len(companies))
    db.commit()
    return {"enqueued": len(companies), "not_found": [str(i) for i in body.ids if i not in found]}


@router.post("/companies/{company_id}/enrich")
def enrich(company_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    orchestrator.start_pipeline(db, company, requested_by=_uid(user))
    audit(db, "company.enrich", actor_id=user.id, entity="company", entity_id=company.id)
    db.commit()
    return {"ok": True, "processing_status": company.processing_status}


@router.post("/companies/{company_id}/reprocess")
def reprocess(company_id: uuid.UUID, body: ReprocessIn | None = None, db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    raw = body.stages if body and body.stages else [s.value for s in DEFAULT_REPROCESS]
    try:
        stages = [Stage(s) for s in raw]
    except ValueError as exc:
        raise HTTPException(422, f"Estágio inválido: {exc}") from None
    orchestrator.request_reprocess(db, company, stages, requested_by=_uid(user))
    audit(db, "company.reprocess", actor_id=user.id, entity="company", entity_id=company.id,
          stages=[s.value for s in stages])
    db.commit()
    return {"ok": True, "stages": [s.value for s in stages]}


@router.post("/companies/{company_id}/priority")
def manual_priority(company_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    orchestrator.request_manual_priority(db, company, _uid(user))
    audit(db, "company.priority", actor_id=user.id, entity="company", entity_id=company.id, manual=True)
    db.commit()
    return {"manual_priority": company.manual_priority, "processing_priority": company.processing_priority}


@router.get("/companies/{company_id}/history")
def history(company_id: uuid.UUID, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    status_rows = db.scalars(select(CompanyStatusHistory).where(CompanyStatusHistory.company_id == company.id)
                             .order_by(CompanyStatusHistory.id.desc()).limit(200)).all()
    score_rows = db.scalars(select(CompanyScoreHistory).where(CompanyScoreHistory.company_id == company.id)
                            .order_by(CompanyScoreHistory.id.desc()).limit(200)).all()
    return {
        "status": [{"field": r.field, "old_value": r.old_value, "new_value": r.new_value, "reason": r.reason,
                    "actor": r.actor, "at": r.at} for r in status_rows],
        "score": [{"score": r.score, "completeness": r.completeness, "priority": r.priority,
                   "breakdown": r.breakdown, "weights_version": r.weights_version, "reason": r.reason, "at": r.at}
                  for r in score_rows],
    }


# ---------------------------------------------------------------- informação manual
@router.get("/companies/{company_id}/manual-info", response_model=list[ManualInfoOut])
def list_manual_info(company_id: uuid.UUID, db: Session = Depends(get_db), _user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    return list(db.scalars(select(ManualInformation).where(ManualInformation.company_id == company.id)
                           .order_by(ManualInformation.id.desc())).all())


@router.post("/companies/{company_id}/manual-info", response_model=ManualInfoOut)
def add_manual_info(company_id: uuid.UUID, body: ManualInfoIn, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    try:
        info = svc.add_manual_info(db, company, body.model_dump(), user)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return info


@router.patch("/companies/{company_id}/manual-info/{info_id}", response_model=ManualInfoOut)
def patch_manual_info(company_id: uuid.UUID, info_id: int, body: ManualInfoPatch, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    company = _company_or_404(db, company_id)
    info = db.scalar(select(ManualInformation).where(ManualInformation.id == info_id,
                                                     ManualInformation.company_id == company.id))
    if info is None:
        raise HTTPException(404, "Informação não encontrada")
    try:
        svc.update_manual_info(db, company, info, body.model_dump(exclude_unset=True), user)
    except PermissionError as exc:
        db.rollback()
        raise HTTPException(403, str(exc)) from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    db.commit()
    return info


# ---------------------------------------------------------------- duplicidades
def _dup_out(dc: DuplicateCandidate, companies: dict[uuid.UUID, Company]) -> DuplicateOut:
    return DuplicateOut(id=dc.id, similarity=dc.similarity, reasons=list(dc.reasons or []), status=dc.status,
                        company_a=_summary(companies.get(dc.company_a_id)),
                        company_b=_summary(companies.get(dc.company_b_id)), created_at=dc.created_at)


@router.get("/duplicates", response_model=list[DuplicateOut])
def list_duplicates(status: str = "pendente", limit: int = Query(200, ge=1, le=1000), db: Session = Depends(get_db),
                    _user: User = Depends(get_current_user)):
    rows = dedup.list_duplicates(db, status=status, limit=limit)
    ids = {r.company_a_id for r in rows} | {r.company_b_id for r in rows}
    companies = {c.id: c for c in db.scalars(select(Company).where(Company.id.in_(ids))).all()} if ids else {}
    return [_dup_out(r, companies) for r in rows]


@router.post("/duplicates/{dup_id}/resolve", response_model=DuplicateOut)
def resolve_duplicate(dup_id: int, body: DuplicateResolveIn, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user)):
    dc = db.get(DuplicateCandidate, dup_id)
    if dc is None:
        raise HTTPException(404, "Candidato não encontrado")
    if dc.status != "pendente":
        raise HTTPException(409, "Candidato já resolvido")
    a = db.get(Company, dc.company_a_id)
    b = db.get(Company, dc.company_b_id)
    if body.action == "distinct":
        dc.status = "distinta"
        dc.resolved_by = user.id
        audit(db, "duplicate.distinct", actor_id=user.id, entity="duplicate", entity_id=dup_id)
    else:
        if body.keep_id not in (a.id, b.id):
            raise HTTPException(422, "keep_id deve ser uma das empresas do candidato")
        keep, drop = (a, b) if body.keep_id == a.id else (b, a)
        try:
            dedup.merge_companies(db, keep, drop, user)
        except ValueError as exc:
            db.rollback()
            raise HTTPException(422, str(exc)) from None
        dc.resolved_by = user.id
    db.commit()
    companies = {a.id: a, b.id: b}
    return _dup_out(dc, companies)


# ---------------------------------------------------------------- CNPJ candidatos
@router.get("/cnpj-candidates", response_model=list[CnpjCandidateOut])
def list_cnpj_candidates(company_id: uuid.UUID | None = None, db: Session = Depends(get_db),
                         _user: User = Depends(get_current_user)):
    q = select(CnpjCandidate).where(CnpjCandidate.status == "candidato")
    if company_id is not None:
        q = q.where(CnpjCandidate.company_id == company_id)
    return list(db.scalars(q.order_by(CnpjCandidate.confidence.desc(), CnpjCandidate.id)).all())


@router.post("/cnpj-candidates/{cand_id}/resolve", response_model=CnpjCandidateOut)
def resolve_cnpj_candidate(cand_id: int, body: CnpjResolveIn, db: Session = Depends(get_db),
                           user: User = Depends(get_current_user)):
    cand = db.get(CnpjCandidate, cand_id)
    if cand is None:
        raise HTTPException(404, "Candidato não encontrado")
    try:
        svc.resolve_cnpj_candidate(db, cand, body.action, user)
    except LookupError as exc:
        db.rollback()
        raise HTTPException(404, str(exc)) from None
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from None
    db.commit()
    return cand
