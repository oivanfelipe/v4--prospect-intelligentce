"""Estágio intelligence: gera o relatório de inteligência (uma chamada de IA por empresa).

Idempotência: cada execução gera uma NOVA versão (is_current) — a anterior é preservada para auditoria.
Cota esgotada levanta QuotaExceeded e o worker reagenda a tarefa.
"""
from sqlalchemy.orm import Session

from app.config import get_settings
from app.enums import Stage, StageState
from app.models import Company, Task
from app.pipeline.registry import StageResult, stage
from app.services import intelligence


@stage(Stage.intelligence)
def run(db: Session, company: Company, task: Task) -> StageResult:
    if get_settings().groq_api_key is None:
        return StageResult(state=StageState.indisponivel, message="IA (Groq) não configurada")
    payload = task.payload or {}
    report = intelligence.generate_report(
        db, company, created_by=str(task.requested_by or "system"),
        corrections=payload.get("corrections"), parent_report_id=payload.get("parent_report_id"),
    )
    return StageResult(
        state=StageState.concluida,
        message=f"relatório v{report.version}",
        data={"report_id": report.id, "version": report.version, "model": report.model,
              "tokens_in": report.tokens_in, "tokens_out": report.tokens_out,
              "confidence": report.content.get("confidence"), "in_sample": report.in_sample},
    )
