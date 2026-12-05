"""Processamento: visão geral da fila, tarefas, pausa, consumo de APIs e configurações (somente administrador)."""
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import FinancialStatus, ProcessingStatus, QualificationStatus, Stage
from app.models import ApiUsage, Company, Task
from app.pipeline import queue
from app.pipeline.orchestrator import set_status
from app.security import require_admin
from app.services import rate_limit
from app.services.audit import audit
from app.services.settings_store import DEFAULTS, all_settings, get_setting, set_setting

router = APIRouter()
LOCAL_TZ = "America/Sao_Paulo"
CRITERIA = ("financeiro", "ticket", "maturidade", "icp", "case", "momento")
RETRYABLE = ("failed", "cancelled", "waiting_quota")
CANCELLABLE = ("queued", "waiting_quota")


def _start_of_today() -> datetime:
    try:
        tz = ZoneInfo(LOCAL_TZ)
    except Exception:  # noqa: BLE001 - zoneinfo sem base de fuso: cai para UTC
        tz = UTC
    return datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)


class TaskOut(BaseModel):
    id: int
    company_id: uuid.UUID | None
    company_name: str | None
    stage: str
    status: str
    priority: float
    attempts: int
    max_attempts: int
    run_after: datetime
    locked_by: str | None
    last_error: str | None
    finished_at: datetime | None
    created_at: datetime | None
    updated_at: datetime | None


def _task_out(task: Task, company_name: str | None) -> TaskOut:
    return TaskOut(id=task.id, company_id=task.company_id, company_name=company_name, stage=task.stage,
                   status=task.status, priority=task.priority, attempts=task.attempts,
                   max_attempts=task.max_attempts, run_after=task.run_after, locked_by=task.locked_by,
                   last_error=task.last_error, finished_at=task.finished_at, created_at=task.created_at,
                   updated_at=task.updated_at)


@router.get("/processing/overview")
def overview(db: Session = Depends(get_db), _=Depends(require_admin)) -> dict[str, Any]:
    tasks_by_status = {s: n for s, n in db.execute(select(Task.status, func.count(Task.id)).group_by(Task.status))}
    by_stage: dict[str, dict[str, int]] = {}
    for stage_name, status, n in db.execute(select(Task.stage, Task.status, func.count(Task.id))
                                            .group_by(Task.stage, Task.status)):
        by_stage.setdefault(stage_name, {})[status] = n
    companies_proc = {s: n for s, n in db.execute(select(Company.processing_status, func.count(Company.id))
                                                  .group_by(Company.processing_status))}
    companies_qual = {s: n for s, n in db.execute(select(Company.qualification_status, func.count(Company.id))
                                                  .group_by(Company.qualification_status))}
    ready_today = db.scalar(select(func.count(Company.id)).where(Company.ready_at >= _start_of_today())) or 0
    return {
        "paused": bool(get_setting(db, "processing.paused")),
        "tasks_by_status": tasks_by_status,
        "tasks_by_stage": by_stage,
        "companies_by_processing_status": companies_proc,
        "companies_by_qualification_status": companies_qual,
        "waiting_quota": tasks_by_status.get("waiting_quota", 0),
        "ready_today": ready_today,
        "daily_ready_target": int(get_setting(db, "processing.daily_ready_target")),
        "statuses": {"processing": [s.value for s in ProcessingStatus], "qualification": [s.value for s in QualificationStatus],
                     "stages": [s.value for s in Stage]},
    }


@router.get("/processing/tasks")
def list_tasks(status: str | None = None, stage: str | None = None, company_id: uuid.UUID | None = None,
               page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
               db: Session = Depends(get_db), _=Depends(require_admin)) -> dict[str, Any]:
    cond = []
    if status:
        cond.append(Task.status == status)
    if stage:
        cond.append(Task.stage == stage)
    if company_id:
        cond.append(Task.company_id == company_id)
    total = db.scalar(select(func.count(Task.id)).where(*cond)) or 0
    rows = db.execute(select(Task, Company.name).outerjoin(Company, Company.id == Task.company_id).where(*cond)
                      .order_by(Task.priority.desc(), Task.id.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_task_out(t, name).model_dump() for t, name in rows], "total": total, "page": page,
            "page_size": page_size}


def _get_task(db: Session, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Tarefa não encontrada")
    return task


@router.post("/processing/pause")
def pause(db: Session = Depends(get_db), user=Depends(require_admin)) -> dict[str, Any]:
    set_setting(db, "processing.paused", True, user.id)
    audit(db, "processing.pause", actor_id=user.id, entity="settings", entity_id="processing.paused")
    db.commit()
    return {"paused": True}


@router.post("/processing/resume")
def resume(db: Session = Depends(get_db), user=Depends(require_admin)) -> dict[str, Any]:
    set_setting(db, "processing.paused", False, user.id)
    audit(db, "processing.resume", actor_id=user.id, entity="settings", entity_id="processing.paused")
    db.commit()
    return {"paused": False}


@router.post("/processing/tasks/{task_id}/retry")
def retry_task(task_id: int, db: Session = Depends(get_db), user=Depends(require_admin)) -> TaskOut:
    task = _get_task(db, task_id)
    if task.status not in RETRYABLE:
        raise HTTPException(409, f"tarefa em estado '{task.status}' não pode ser reexecutada")
    concorrente = db.scalar(select(Task.id).where(
        Task.company_id == task.company_id, Task.stage == task.stage, Task.id != task.id,
        Task.status.in_(queue.ACTIVE)))
    if concorrente is not None:
        raise HTTPException(409, "já existe tarefa ativa para esta empresa e estágio")
    task.status = "queued"
    task.run_after = queue.now()
    task.attempts = 0
    task.lease_until = None
    task.locked_by = None
    task.finished_at = None
    company = db.get(Company, task.company_id) if task.company_id else None
    if company is not None:
        set_status(db, company, "processing_status", ProcessingStatus.em_fila.value, reason="reexecução manual",
                   actor=str(user.id))
    audit(db, "processing.task.retry", actor_id=user.id, entity="task", entity_id=task.id, stage=task.stage)
    db.commit()
    return _task_out(task, company.name if company else None)


@router.post("/processing/tasks/{task_id}/cancel")
def cancel_task(task_id: int, db: Session = Depends(get_db), user=Depends(require_admin)) -> TaskOut:
    task = _get_task(db, task_id)
    if task.status not in CANCELLABLE:
        raise HTTPException(409, f"tarefa em estado '{task.status}' não pode ser cancelada")
    task.status = "cancelled"
    task.finished_at = queue.now()
    audit(db, "processing.task.cancel", actor_id=user.id, entity="task", entity_id=task.id, stage=task.stage)
    db.commit()
    company = db.get(Company, task.company_id) if task.company_id else None
    return _task_out(task, company.name if company else None)


@router.get("/processing/usage")
def usage(db: Session = Depends(get_db), _=Depends(require_admin)) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=14)
    dia = func.date(ApiUsage.at)
    rows = db.execute(select(
        dia.label("dia"), ApiUsage.provider, ApiUsage.model, func.count(ApiUsage.id),
        func.coalesce(func.sum(ApiUsage.tokens_in), 0), func.coalesce(func.sum(ApiUsage.tokens_out), 0),
        func.sum(case((ApiUsage.status_code == 429, 1), else_=0)),
        func.sum(case((ApiUsage.cached.is_(True), 1), else_=0)),
    ).where(ApiUsage.at >= since).group_by(dia, ApiUsage.provider, ApiUsage.model)
        .order_by(dia.desc(), ApiUsage.provider)).all()
    return {
        "periodo_dias": 14,
        "consumo": [{"dia": str(d), "provedor": p, "modelo": m, "chamadas": int(c), "tokens_in": int(ti),
                     "tokens_out": int(to), "erros_429": int(e429 or 0), "cache": int(cache or 0)}
                    for d, p, m, c, ti, to, e429, cache in rows],
        "limiters": rate_limit.snapshot(db),
    }


# ---------------------------------------------------------------- configurações
_POLICY_VALUES = {
    "qualification.mei_policy": {s.value for s in FinancialStatus},
    "qualification.inactive_policy": {s.value for s in FinancialStatus},
    "qualification.probably_ineligible_policy": {"suspender", "revisar", "continuar"},
}
_UNIT_KEYS = {"score.min_completeness_for_A", "identify.min_confidence", "identify.min_margin"}


def _invalid(msg: str) -> HTTPException:
    return HTTPException(422, msg)


def validate_setting(key: str, value: Any) -> None:
    """Valida chave (deve existir em DEFAULTS), tipo compatível e regras de domínio específicas."""
    if key not in DEFAULTS:
        raise _invalid(f"configuração desconhecida: {key}")
    default = DEFAULTS[key]
    if isinstance(default, bool):
        ok = isinstance(value, bool)
    elif isinstance(default, (int, float)):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool)
    elif isinstance(default, str):
        ok = isinstance(value, str)
    elif isinstance(default, list):
        ok = isinstance(value, list)
    elif isinstance(default, dict):
        ok = isinstance(value, dict)
    else:
        ok = True
    if not ok:
        raise _invalid(f"tipo inválido para {key}: esperado {type(default).__name__}")
    if key in _POLICY_VALUES and value not in _POLICY_VALUES[key]:
        raise _invalid(f"valor inválido para {key}: use um de {sorted(_POLICY_VALUES[key])}")
    if key in _UNIT_KEYS and not 0 <= value <= 1:
        raise _invalid(f"{key} deve estar entre 0 e 1")
    if key == "score.weights":
        if set(value) != set(CRITERIA) or any(not isinstance(v, (int, float)) or v < 0 for v in value.values()):
            raise _invalid(f"score.weights deve ter exatamente {list(CRITERIA)} com valores >= 0")
        if sum(value.values()) <= 0:
            raise _invalid("a soma dos pesos deve ser positiva")
    if key == "score.priority_bands" and (set(value) != {"A", "B", "C"}
                                          or not (value["A"] >= value["B"] >= value["C"])):
        raise _invalid("score.priority_bands deve ter A >= B >= C")


class SettingIn(BaseModel):
    key: str
    value: Any


@router.get("/settings")
def get_settings_all(db: Session = Depends(get_db), _=Depends(require_admin)) -> dict[str, Any]:
    return all_settings(db)


@router.put("/settings")
def put_setting(body: SettingIn, db: Session = Depends(get_db), user=Depends(require_admin)) -> dict[str, Any]:
    validate_setting(body.key, body.value)
    antes = get_setting(db, body.key)
    set_setting(db, body.key, body.value, user.id)
    audit(db, "settings.update", actor_id=user.id, entity="settings", entity_id=body.key,
          antes=antes, depois=body.value)
    db.commit()
    return {"key": body.key, "value": body.value}
