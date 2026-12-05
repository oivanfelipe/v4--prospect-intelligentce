"""Estágio ticket: potencial de ticket por manual, referência de segmento e heurísticas."""
from sqlalchemy.orm import Session

from app.enums import Stage, StageState
from app.models import Company, Task
from app.pipeline.registry import StageResult, stage
from app.services.ticket import classify_ticket


@stage(Stage.ticket)
def run(db: Session, company: Company, task: Task) -> StageResult:
    res = classify_ticket(db, company)
    return StageResult(StageState.concluida, f"potencial de ticket: {res['potential']}",
                       data={"potential": res["potential"], "matched_by": res["matched_by"],
                             "reference_id": res["reference_id"]})
