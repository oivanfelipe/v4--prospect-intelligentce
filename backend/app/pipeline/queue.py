"""Fila persistente em PostgreSQL: claim com FOR UPDATE SKIP LOCKED + lease, retry com backoff, espera de cota."""
import random
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.enums import Stage, TaskStatus
from app.models import Task, TaskAttempt
from app.services.settings_store import get_setting

ACTIVE = (TaskStatus.queued.value, TaskStatus.running.value, TaskStatus.waiting_quota.value)

# bônus por estágio: triagem barata de todo o lote antes do aprofundamento caro
STAGE_BONUS: dict[str, float] = {
    Stage.identify.value: 40, Stage.qualify_financial.value: 35, Stage.ticket.value: 30,
    Stage.website.value: 20, Stage.signals.value: 10, Stage.demand.value: 10,
    Stage.match_cases.value: 5, Stage.intelligence.value: 0,
}


def now() -> datetime:
    return datetime.now(UTC)


def enqueue(db: Session, company_id: uuid.UUID | None, stage: str, *, priority: float = 50,
            payload: dict[str, Any] | None = None, requested_by: str | None = None,
            run_after: datetime | None = None, max_attempts: int = 5) -> Task:
    """Idempotente: se já existe tarefa ativa (empresa, estágio), apenas eleva a prioridade."""
    stage = str(stage.value if isinstance(stage, Stage) else stage)
    prio = priority + STAGE_BONUS.get(stage, 0)
    stmt = (
        insert(Task)
        .values(company_id=company_id, stage=stage, status=TaskStatus.queued.value, priority=prio,
                payload=payload or {}, requested_by=requested_by, run_after=run_after or now(),
                max_attempts=max_attempts)
        .on_conflict_do_nothing(index_elements=["company_id", "stage"],
                                index_where=text("status IN ('queued','running','waiting_quota')"))
        .returning(Task.id)
    )
    new_id = db.execute(stmt).scalar()
    if new_id is not None:
        return db.get(Task, new_id)
    existing = db.scalar(select(Task).where(Task.company_id == company_id, Task.stage == stage,
                                            Task.status.in_(ACTIVE)))
    if existing and prio > existing.priority:
        existing.priority = prio
    return existing


def claim(db: Session, worker_id: str, stages: list[str] | None = None) -> Task | None:
    """Pega a próxima tarefa elegível (maior prioridade efetiva, com envelhecimento anti-starvation)."""
    aging = float(get_setting(db, "processing.aging_points_per_day"))
    lease = get_settings().task_lease_seconds
    stage_filter = "AND stage = ANY(:stages)" if stages else ""
    row = db.execute(text(f"""
        SELECT id FROM tasks
        WHERE ((status IN ('queued','waiting_quota') AND run_after <= now())
               OR (status = 'running' AND lease_until < now()))
          {stage_filter}
        ORDER BY priority + EXTRACT(EPOCH FROM (now() - created_at)) / 86400.0 * :aging DESC, id
        LIMIT 1
        FOR UPDATE SKIP LOCKED
    """), {"aging": aging, "stages": stages}).first()
    if not row:
        return None
    task = db.get(Task, row.id)
    task.status = TaskStatus.running.value
    task.attempts += 1
    task.locked_by = worker_id
    task.lease_until = now() + timedelta(seconds=lease)
    db.add(TaskAttempt(task_id=task.id, worker=worker_id))
    db.commit()
    return task


def _close_attempt(db: Session, task: Task, outcome: str, error: str | None = None) -> None:
    att = db.scalar(select(TaskAttempt).where(TaskAttempt.task_id == task.id, TaskAttempt.finished_at.is_(None))
                    .order_by(TaskAttempt.id.desc()))
    if att:
        att.finished_at = now()
        att.outcome = outcome
        att.error = (error or "")[:4000] or None
        att.duration_ms = int((att.finished_at - att.started_at).total_seconds() * 1000)


def complete(db: Session, task: Task, result: dict[str, Any] | None = None) -> None:
    task.status = TaskStatus.done.value
    task.result = result or {}
    task.finished_at = now()
    task.lease_until = None
    task.last_error = None
    _close_attempt(db, task, "ok")


def fail(db: Session, task: Task, error: str, *, retryable: bool = True) -> None:
    task.last_error = error[:4000]
    task.lease_until = None
    if retryable and task.attempts < task.max_attempts:
        delay = min(30 * 2 ** (task.attempts - 1), 6 * 3600) * random.uniform(0.8, 1.2)
        task.status = TaskStatus.queued.value
        task.run_after = now() + timedelta(seconds=delay)
        _close_attempt(db, task, "retry", error)
    else:
        task.status = TaskStatus.failed.value
        task.finished_at = now()
        _close_attempt(db, task, "failed", error)


def wait_quota(db: Session, task: Task, retry_at: datetime, detail: str = "") -> None:
    """Cota esgotada não conta como tentativa."""
    task.status = TaskStatus.waiting_quota.value
    task.run_after = retry_at
    task.attempts = max(0, task.attempts - 1)
    task.lease_until = None
    task.last_error = f"aguardando cota: {detail}"[:4000]
    _close_attempt(db, task, "quota", detail)


def cancel_company_tasks(db: Session, company_id: uuid.UUID) -> int:
    rows = db.scalars(select(Task).where(Task.company_id == company_id,
                                         Task.status.in_((TaskStatus.queued.value, TaskStatus.waiting_quota.value)))).all()
    for t in rows:
        t.status = TaskStatus.cancelled.value
        t.finished_at = now()
    return len(rows)


def recover_stale(db: Session) -> int:
    """Na inicialização: tarefas 'running' com lease vencido voltam para a fila."""
    res = db.execute(text("""UPDATE tasks SET status='queued', lease_until=NULL, locked_by=NULL
                             WHERE status='running' AND (lease_until IS NULL OR lease_until < now())"""))
    db.commit()
    return res.rowcount or 0
