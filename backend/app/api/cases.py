"""Cases, indicadores e sincronização (upload de XLSX, link do Google Sheets ou service account).

Visibilidade:
- Operador: só cases ativos, com disclosure_authorized e não fictícios; sem client_name (usa public_name);
  só indicadores autorizados; sem validation_errors nem notas de cálculo.
- Admin: tudo, inclusive validation_errors, calc_notes e histórico de sincronização.
"""
from pathlib import Path, PurePath
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.enums import Role
from app.models import Case, CaseMetric, CommercialArgument, IcpCriterion, SheetSyncRun, User
from app.security import get_current_user, require_admin
from app.services.audit import audit
from app.services.case_metrics import format_metric_for_context
from app.services.settings_store import set_setting
from app.services.sheets_sync import cases_source, parse_sheet_link, sync_from_sheets, sync_from_upload

router = APIRouter()
TEMPLATE_PATH = Path(__file__).resolve().parents[2] / "templates" / "cases_template.xlsx"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _is_admin(user: User) -> bool:
    return user.role == Role.admin.value


def _visible_case_query(user: User):
    q = select(Case)
    if not _is_admin(user):
        q = q.where(Case.status == "ativo", Case.disclosure_authorized.is_(True), Case.is_fictitious.is_(False))
    return q


def _metric_out(m: CaseMetric, admin: bool) -> dict[str, Any]:
    base = {
        "metric_code": m.metric_code, "category": m.category, "name": m.name, "definition": m.definition,
        "unit": m.unit, "initial_value": m.initial_value, "final_value": m.final_value,
        "initial_period": m.initial_period, "final_period": m.final_period,
        "abs_change": m.abs_change, "pct_change": m.pct_change, "pp_change": m.pp_change,
        "evidence_url": m.evidence_url, "text": format_metric_for_context({
            "name": m.name, "unit": m.unit, "initial_value": m.initial_value, "final_value": m.final_value,
            "initial_numerator": m.initial_numerator, "initial_denominator": m.initial_denominator,
            "final_numerator": m.final_numerator, "final_denominator": m.final_denominator,
            "initial_period": m.initial_period, "final_period": m.final_period, "direction": None,
        }),
    }
    if admin:
        base.update({"validation_status": m.validation_status, "validation_errors": m.validation_errors,
                     "calc_notes": m.calc_notes, "disclosure_authorized": m.disclosure_authorized,
                     "source": m.source, "notes": m.notes})
    return base


def _case_out(case: Case, db: Session, user: User) -> dict[str, Any]:
    admin = _is_admin(user)
    metrics_q = select(CaseMetric).where(CaseMetric.case_id == case.id).order_by(CaseMetric.metric_code)
    if not admin:
        metrics_q = metrics_q.where(CaseMetric.disclosure_authorized.is_(True))
    metrics = [_metric_out(m, admin) for m in db.scalars(metrics_q)]
    out: dict[str, Any] = {
        "id": case.id, "case_code": case.case_code, "public_name": case.public_name, "segment": case.segment,
        "subsegment": case.subsegment, "business_model": case.business_model, "products": case.products,
        "region": case.region, "v4_solutions": case.v4_solutions, "channels": case.channels,
        "period": case.period, "executive_summary": case.executive_summary,
        "commercial_argument": case.commercial_argument, "evidence_url": case.evidence_url, "metrics": metrics,
    }
    if admin:
        out.update({
            "client_name": case.client_name, "website": case.website, "status": case.status,
            "is_fictitious": case.is_fictitious, "disclosure_authorized": case.disclosure_authorized,
            "owner": case.owner, "validation_errors": case.validation_errors,
            "main_problem": case.main_problem, "bottleneck": case.bottleneck, "objective": case.objective,
            "strategy": case.strategy, "avg_ticket": case.avg_ticket, "sales_cycle": case.sales_cycle,
            "target_audience": case.target_audience, "initial_scenario": case.initial_scenario,
            "sheet_updated_at": case.sheet_updated_at, "updated_at": case.updated_at,
        })
    return out


# ------------------------------------------------------------------ rotas fixas (antes de /cases/{id})
@router.get("/cases/template")
def download_template(user: User = Depends(get_current_user)):
    if not TEMPLATE_PATH.is_file():
        raise HTTPException(404, "Template não gerado: rode backend/scripts/build_cases_template.py")
    return FileResponse(TEMPLATE_PATH, media_type=XLSX_MIME, filename="cases_template.xlsx")


@router.get("/cases/sync-runs")
def list_sync_runs(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db),
                   admin: User = Depends(require_admin)):
    rows = db.scalars(select(SheetSyncRun).order_by(SheetSyncRun.id.desc()).limit(limit))
    return [{"id": r.id, "started_at": r.started_at, "finished_at": r.finished_at, "status": r.status,
             "stats": r.stats, "errors": r.errors, "triggered_by": r.triggered_by} for r in rows]


@router.post("/cases/sync")
def sync_cases(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    run = sync_from_sheets(db, triggered_by=f"user:{admin.id}")
    audit(db, "cases.sync", actor_id=admin.id, entity="sheet_sync_run", entity_id=run.id, status=run.status)
    db.commit()
    return _run_out(run)


def _run_out(run: SheetSyncRun) -> dict[str, Any]:
    return {"id": run.id, "status": run.status, "stats": run.stats, "errors": run.errors}


class CasesSourceIn(BaseModel):
    link: str = Field(min_length=1, max_length=500)


@router.get("/cases/source")
def get_source(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    src = cases_source(db)
    last = db.scalars(select(SheetSyncRun).order_by(SheetSyncRun.id.desc()).limit(1)).first()
    return src | {"last_run": None if last is None else _run_out(last) | {"finished_at": last.finished_at,
                                                                         "triggered_by": last.triggered_by}}


@router.put("/cases/source")
def set_source(body: CasesSourceIn, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    if not parse_sheet_link(body.link):
        raise HTTPException(422, "Link inválido: use o endereço da planilha do Google Sheets "
                                 "(https://docs.google.com/spreadsheets/d/...)")
    set_setting(db, "cases.sheet_link", body.link.strip(), user_id=admin.id)
    db.flush()
    run = sync_from_sheets(db, triggered_by=f"user:{admin.id}")
    audit(db, "cases.source_link", actor_id=admin.id, entity="sheet_sync_run", entity_id=run.id, status=run.status)
    db.commit()
    return _run_out(run)


@router.delete("/cases/source")
def clear_source(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    set_setting(db, "cases.sheet_link", "", user_id=admin.id)
    audit(db, "cases.source_cleared", actor_id=admin.id, entity="app_setting", entity_id=None)
    db.commit()
    return {"ok": True}


@router.post("/cases/upload")
def upload_cases(file: UploadFile = File(...), db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    filename = PurePath(file.filename or "").name or "arquivo"
    if PurePath(filename).suffix.lower() != ".xlsx":
        raise HTTPException(422, "Envie a planilha em .xlsx (no Google Sheets: Arquivo → Fazer download → .xlsx)")
    limit = get_settings().max_upload_mb * 1024 * 1024
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"Arquivo acima do limite de {get_settings().max_upload_mb} MB")
    run = sync_from_upload(db, content, triggered_by=f"upload:user:{admin.id}")
    audit(db, "cases.upload", actor_id=admin.id, entity="sheet_sync_run", entity_id=run.id, status=run.status,
          filename=filename)
    db.commit()
    return _run_out(run)


@router.get("/arguments")
def list_arguments(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    rows = db.scalars(select(CommercialArgument).order_by(CommercialArgument.code))
    return [{"id": a.id, "code": a.code, "trigger": a.trigger, "category": a.category,
             "business_problem": a.business_problem, "hypothesis": a.hypothesis, "v4_solution": a.v4_solution,
             "validation_question": a.validation_question, "direction": a.direction,
             "restrictions": a.restrictions, "status": a.status} for a in rows]


@router.get("/icp-criteria")
def list_icp(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    rows = db.scalars(select(IcpCriterion).order_by(IcpCriterion.id))
    return [{"id": c.id, "criterion": c.criterion, "category": c.category, "condition": c.condition,
             "weight": c.weight, "eliminatory": c.eliminatory, "priority": c.priority,
             "required_confidence": c.required_confidence, "notes": c.notes, "status": c.status} for c in rows]


# ------------------------------------------------------------------ cases
@router.get("/cases")
def list_cases(segment: str | None = None, status: str | None = None, limit: int = Query(default=100, ge=1, le=500),
               db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    q = _visible_case_query(user).order_by(Case.case_code).limit(limit)
    if segment:
        q = q.where(Case.segment == segment)
    if status and _is_admin(user):
        q = q.where(Case.status == status)
    return [_case_out(c, db, user) for c in db.scalars(q)]


@router.get("/cases/{case_id}")
def get_case(case_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    case = db.scalar(_visible_case_query(user).where(Case.id == case_id))
    if case is None:
        raise HTTPException(404, "Case não encontrado")
    return _case_out(case, db, user)
