"""Estágio identify: descobre e resolve o CNPJ da empresa (BrasilAPI/Minha Receita, site, busca web)."""
from sqlalchemy.orm import Session

from app.enums import Stage, StageState
from app.models import Company, Task
from app.pipeline.registry import StageResult, stage
from app.services.cnpj import identify_company


@stage(Stage.identify)
def run(db: Session, company: Company, task: Task) -> StageResult:
    if not (company.cnpj or company.domain or (company.name or "").strip()):
        return StageResult(StageState.concluida, "sem nome ou domínio: identificação não executada")
    res = identify_company(db, company)
    status = res["status"]
    if status in ("aceito", "ja_informado"):
        message = f"CNPJ identificado: {res['cnpj']}"
    elif status == "revisao":
        message = f"{res['candidatos']} candidato(s) a CNPJ aguardam revisão"
    else:
        message = "CNPJ não identificado"
    return StageResult(StageState.concluida, message,
                       data={"status": status, "cnpj": res["cnpj"], "candidatos": res["candidatos"],
                             "descoberta": res["descoberta"]})
