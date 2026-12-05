"""Orquestração do pipeline progressivo: estado por estágio, gates de elegibilidade e próximo estágio.

Regra central: estágios baratos rodam para todos; estágios caros só para quem passou nos gates, na ordem
de prioridade de processamento. Prioridade comercial (score) e prioridade de processamento são distintas.
"""
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.config import get_settings
from app.enums import FinancialStatus, ProcessingStatus, QualificationStatus, STAGE_ORDER, Stage, StageState
from app.models import Company, CompanyStatusHistory
from app.pipeline import queue
from app.pipeline.registry import StageResult
from app.services.settings_store import get_setting


def set_status(db: Session, company: Company, field: str, value: str, reason: str | None = None,
               actor: str | None = "system") -> None:
    old = getattr(company, field)
    if old == value:
        return
    setattr(company, field, value)
    db.add(CompanyStatusHistory(company_id=company.id, field=field, old_value=old, new_value=value,
                                reason=reason, actor=actor))


def set_stage_state(company: Company, stage: Stage | str, state: StageState, message: str | None = None) -> None:
    key = stage.value if isinstance(stage, Stage) else stage
    states = dict(company.stage_states or {})
    states[key] = {"state": state.value, "at": datetime.now(UTC).isoformat(), "message": message}
    company.stage_states = states  # reatribui para o SQLAlchemy detectar mudança no JSONB


def _integration_enabled(stage: Stage) -> bool:
    s = get_settings()
    if stage == Stage.demand:
        return bool(s.google_ads_config_file and s.google_ads_customer_id)
    if stage == Stage.intelligence:
        return s.groq_api_key is not None
    return True


def _gate(db: Session, company: Company, stage: Stage) -> tuple[bool, str | None]:
    """Retorna (executar?, motivo_se_ignorado)."""
    # prioridade manual NÃO ignora critérios eliminatórios: só a reclassificação (nova evidência/decisão admin) libera
    if company.qualification_status in (QualificationStatus.desqualificada.value, QualificationStatus.suspensa.value) \
            and stage not in (Stage.identify, Stage.qualify_financial):
        return False, f"empresa {company.qualification_status}"
    if stage == Stage.website and not company.domain:
        return False, "sem domínio conhecido"
    if stage == Stage.signals and company.processing_priority < float(get_setting(db, "processing.min_priority_for_signals")) \
            and not company.manual_priority:
        return False, "prioridade abaixo do limiar de sinais"
    if stage == Stage.demand:
        if not _integration_enabled(stage):
            return False, "integração Google Ads não configurada"
        if company.processing_priority < float(get_setting(db, "processing.min_priority_for_demand")) \
                and not company.manual_priority:
            return False, "prioridade abaixo do limiar de demanda"
    if stage == Stage.intelligence and not _has_minimum_data(db, company):
        return False, "dados insuficientes para análise (sem cadastro e sem site analisado)"
    return True, None


def _has_minimum_data(db: Session, company: Company) -> bool:
    """Evita gastar cota de IA sem matéria-prima: exige dados cadastrais ou páginas do site coletadas."""
    from sqlalchemy import exists, select

    from app.models import WebsitePage
    if company.profile is not None and (company.profile.cadastral or {}):
        return True
    return bool(db.scalar(select(exists().where(WebsitePage.company_id == company.id,
                                                  WebsitePage.text_excerpt.is_not(None)))))


def _apply_financial_gate(db: Session, company: Company) -> bool:
    """Depois da qualificação financeira. Retorna True se pode seguir."""
    fs = company.financial_status
    if fs == FinancialStatus.inelegivel_confirmado.value:
        set_status(db, company, "qualification_status", QualificationStatus.desqualificada.value,
                   "inelegível confirmado (faturamento)")
        queue.cancel_company_tasks(db, company.id)
        return False  # nunca segue automaticamente; reversão exige ação administrativa explícita
    if fs == FinancialStatus.provavelmente_inelegivel.value:
        policy = get_setting(db, "qualification.probably_ineligible_policy")
        if policy in ("suspender", "revisar") and not company.manual_priority:
            set_status(db, company, "qualification_status", QualificationStatus.suspensa.value,
                       "provavelmente inelegível — aguardando revisão")
            return False
    set_status(db, company, "qualification_status", QualificationStatus.qualificada.value, f"financeiro: {fs}")
    return True


def next_stage_after(stage: Stage) -> Stage | None:
    i = STAGE_ORDER.index(stage)
    return STAGE_ORDER[i + 1] if i + 1 < len(STAGE_ORDER) else None


def enqueue_stage(db: Session, company: Company, stage: Stage, requested_by: str | None = None) -> None:
    """Enfileira o estágio, pulando (e marcando) os que não passam no gate."""
    current: Stage | None = stage
    while current is not None:
        ok, reason = _gate(db, company, current)
        if ok:
            queue.enqueue(db, company.id, current, priority=company.processing_priority, requested_by=requested_by)
            set_stage_state(company, current, StageState.pendente)
            set_status(db, company, "processing_status", ProcessingStatus.em_fila.value)
            return
        state = StageState.indisponivel if "integração" in (reason or "") else StageState.ignorada
        set_stage_state(company, current, state, reason)
        if company.qualification_status in (QualificationStatus.desqualificada.value,
                                             QualificationStatus.suspensa.value):
            set_status(db, company, "processing_status", ProcessingStatus.analise_parcial.value, reason)
            return
        current = next_stage_after(current)
    _finish(db, company)


def _finish(db: Session, company: Company) -> None:
    has_intel = (company.stage_states or {}).get(Stage.intelligence.value, {}).get("state") == StageState.concluida.value
    if has_intel:
        set_status(db, company, "processing_status", ProcessingStatus.pronta.value)
        company.ready_at = datetime.now(UTC)
    else:
        set_status(db, company, "processing_status", ProcessingStatus.analise_parcial.value)


def start_pipeline(db: Session, company: Company, requested_by: str | None = None) -> None:
    from app.services import scoring
    scoring.recompute_scores(db, company, reason="inicio")
    enqueue_stage(db, company, Stage.identify, requested_by)


def advance(db: Session, company: Company, stage: Stage, result: StageResult) -> None:
    """Chamado pelo worker após um handler concluir com sucesso."""
    from app.services import scoring
    set_stage_state(company, stage, result.state, result.message)
    scoring.recompute_scores(db, company, reason=f"estagio:{stage.value}")
    if stage == Stage.qualify_financial and not _apply_financial_gate(db, company):
        set_status(db, company, "processing_status", ProcessingStatus.analise_parcial.value)
        return
    nxt = next_stage_after(stage)
    if nxt is None:
        _finish(db, company)
    else:
        enqueue_stage(db, company, nxt)


# estágios impactados por tipo de alteração manual (reprocessamento parcial, sem repetir coletas externas)
REPROCESS_MAP: dict[str, list[Stage]] = {
    "faturamento": [Stage.qualify_financial, Stage.match_cases, Stage.intelligence],
    "ticket": [Stage.ticket, Stage.match_cases, Stage.intelligence],
    "midia": [Stage.intelligence],
    "default": [Stage.match_cases, Stage.intelligence],
}


def request_reprocess(db: Session, company: Company, stages: list[Stage], requested_by: str | None = None) -> None:
    """Reprocessamento parcial: enfileira só os estágios pedidos (o primeiro deles; os seguintes seguem o fluxo)."""
    from app.services import scoring
    scoring.recompute_scores(db, company, reason="reprocessamento")
    if not stages:
        return
    first = min(stages, key=STAGE_ORDER.index)
    set_status(db, company, "processing_status", ProcessingStatus.reprocessamento.value, f"a partir de {first.value}")
    enqueue_stage(db, company, first, requested_by)


def request_manual_priority(db: Session, company: Company, user_id: str) -> None:
    company.manual_priority = True
    from app.services import scoring
    scoring.recompute_scores(db, company, reason="prioridade_manual")
    from app.models import Task
    from sqlalchemy import select
    for t in db.scalars(select(Task).where(Task.company_id == company.id, Task.status.in_(queue.ACTIVE))):
        t.priority = max(t.priority, company.processing_priority + queue.STAGE_BONUS.get(t.stage, 0))
