"""Estágio demand: demanda de busca (Google Ads Keyword Planner, somente leitura).

- Sem configuração Google Ads => indisponivel ("Google Ads não configurado").
- Erro de cota => QuotaExceeded (o worker reagenda a tarefa).
- Outro erro da API => falha registrada, sem derrubar o pipeline.
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.enums import Stage, StageState
from app.models import Company, CompanyProfile, Task
from app.pipeline.registry import StageResult, stage
from app.services import demand
from app.services.crawler import add_evidence, clear_evidence


@stage(Stage.demand)
def run(db: Session, company: Company, task: Task) -> StageResult:
    if not demand.is_configured():
        return StageResult(StageState.indisponivel, "Google Ads não configurado")
    if company.profile is None:
        company.profile = CompanyProfile(company_id=company.id)
    business: dict[str, Any] = company.profile.business or {}
    products = [p for p in business.get("products", []) if isinstance(p, str)]
    seeds = demand.build_seed_keywords(products, company.segment, company.city)
    if not seeds:
        return StageResult(StageState.ignorada, "sem produtos/serviços para gerar termos")

    try:
        summary = demand.run_keyword_demand(db, company, seeds)
    except demand.DemandError as e:
        return StageResult(StageState.falha, f"falha Google Ads: {e}")
    # QuotaExceeded propaga para o worker (espera de cota)

    marketing = dict(company.profile.marketing or {})
    marketing["demand_summary"] = summary
    company.profile.marketing = marketing
    clear_evidence(db, company.id, "demand", ("demanda:",))
    add_evidence(db, company.id, stage="demand", field="demanda:resumo", value=summary, source_type="google_ads",
                 method="keyword_planner", excerpt=demand.NOTE, confidence=0.6)
    return StageResult(StageState.concluida, f"{summary['associadas']} termo(s) associado(s)", data={
        "sementes": summary["sementes"], "consultas_api": summary["consultas_api"],
        "associadas": summary["associadas"], "demanda_total_estimada": summary["demanda_total_estimada"],
        "consultado_em": datetime.now(UTC).isoformat(),
    })
