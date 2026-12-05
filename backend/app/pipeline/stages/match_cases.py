"""Estágio match_cases: ranking de cases compatíveis com a empresa (regras + RapidFuzz, sem IA)."""
from sqlalchemy.orm import Session

from app.enums import Stage, StageState
from app.models import Company, Task
from app.pipeline.registry import StageResult, stage
from app.services.case_matching import match_company


@stage(Stage.match_cases)
def run(db: Session, company: Company, task: Task) -> StageResult:
    matches = match_company(db, company)
    if not matches:
        return StageResult(state=StageState.concluida, message="Nenhum case suficientemente compatível",
                           data={"matches": 0})
    return StageResult(state=StageState.concluida, message=f"{len(matches)} case(s) compatível(is)",
                       data={"matches": len(matches), "case_ids": [m.case_id for m in matches]})
