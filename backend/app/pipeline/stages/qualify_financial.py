"""Estágio qualify_financial: classificação financeira por regras. O gate é aplicado pelo orquestrador."""
from sqlalchemy.orm import Session

from app.enums import Stage, StageState
from app.models import Company, Task
from app.pipeline.registry import StageResult, stage
from app.services.financial import classify_financial


@stage(Stage.qualify_financial)
def run(db: Session, company: Company, task: Task) -> StageResult:
    res = classify_financial(db, company)
    return StageResult(StageState.concluida, f"financeiro: {res['status']}",
                       data={"status": res["status"], "revenue_confirmed": res["revenue_confirmed"],
                             "rule_version": res["rule_version"]})
