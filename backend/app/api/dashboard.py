"""Dashboard administrativo (somente administrador)."""
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.enums import FinancialStatus, ProcessingStatus, QualificationStatus, TaskStatus
from app.models import ApiUsage, Company, RateLimitState, Task
from app.security import require_admin
from app.services import learning
from app.services.settings_store import get_setting

router = APIRouter(dependencies=[Depends(require_admin)])
IN_PROCESS = (ProcessingStatus.em_fila.value, ProcessingStatus.processando.value,
              ProcessingStatus.reprocessamento.value, ProcessingStatus.aguardando_cota.value)
ELIGIBLE = (FinancialStatus.elegivel_confirmado.value, FinancialStatus.provavelmente_elegivel.value)


def _count(db: Session, *conditions) -> int:
    return db.scalar(select(func.count(Company.id)).where(Company.merged_into_id.is_(None), *conditions)) or 0


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    now = datetime.now(UTC)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    target = int(get_setting(db, "processing.daily_ready_target"))
    ready_today = _count(db, Company.ready_at >= day_start)

    by_priority = dict(db.execute(select(Company.priority, func.count(Company.id))
                                  .where(Company.merged_into_id.is_(None)).group_by(Company.priority)).all())
    top_segments = db.execute(select(Company.segment, func.count(Company.id))
                              .where(Company.merged_into_id.is_(None), Company.segment.is_not(None))
                              .group_by(Company.segment).order_by(func.count(Company.id).desc()).limit(10)).all()
    usage = db.execute(select(ApiUsage.provider, ApiUsage.model, func.count(ApiUsage.id),
                              func.coalesce(func.sum(ApiUsage.tokens_in), 0),
                              func.coalesce(func.sum(ApiUsage.tokens_out), 0))
                       .where(ApiUsage.at >= day_start)
                       .group_by(ApiUsage.provider, ApiUsage.model)).all()
    failed_since = now - timedelta(hours=24)
    failed_24h = db.scalar(select(func.count(Task.id)).where(Task.status == TaskStatus.failed.value,
                                                             Task.finished_at >= failed_since)) or 0
    recent_failures = db.execute(select(Task.stage, Task.last_error, Task.finished_at)
                                 .where(Task.status == TaskStatus.failed.value, Task.finished_at >= failed_since)
                                 .order_by(Task.finished_at.desc()).limit(5)).all()
    avg_seconds = db.scalar(select(func.avg(extract("epoch", Company.ready_at - Company.created_at)))
                            .where(Company.ready_at.is_not(None)))
    states = db.scalars(select(RateLimitState).where(RateLimitState.key.like("groq:%"))).all()
    lab = learning.metrics(db)
    return {
        "empresas": {
            "importadas": _count(db),
            "elegiveis": _count(db, Company.financial_status.in_(ELIGIBLE)),
            "desqualificadas": _count(db, Company.qualification_status == QualificationStatus.desqualificada.value),
        },
        "prontas": {"total": _count(db, Company.processing_status == ProcessingStatus.pronta.value),
                    "hoje": ready_today, "meta_diaria": target,
                    "percentual_da_meta": round(100 * ready_today / target, 1) if target else None},
        "em_processamento": _count(db, Company.processing_status.in_(IN_PROCESS)),
        "prioridade": {p or "sem_prioridade": n for p, n in by_priority.items()},
        "segmentos_top10": [{"segmento": s, "empresas": n} for s, n in top_segments],
        "consumo_hoje": [{"provedor": p, "modelo": m, "requisicoes": n, "tokens_in": int(ti), "tokens_out": int(to)}
                         for p, m, n, ti, to in usage],
        "limites_ia": [{"chave": s.key, "bloqueado_ate": s.blocked_until, "restante_requisicoes": s.remaining_requests,
                        "restante_tokens": s.remaining_tokens, "limite_diario_aprendido": s.learned_daily_tokens}
                       for s in states],
        "falhas_24h": {"total": failed_24h,
                       "recentes": [{"estagio": st, "erro": (err or "")[:200], "em": at} for st, err, at in recent_failures]},
        "tempo_medio_processamento_s": round(float(avg_seconds), 1) if avg_seconds is not None else None,
        "laboratorio": {"taxa_aprovacao": lab["taxa_aprovacao"], "total_revisoes": lab["total_revisoes"],
                        "aviso": lab["aviso"]},
    }
