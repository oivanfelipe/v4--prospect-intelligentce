"""Configurações administrativas com defaults. Use get_setting(db, key)."""
from copy import deepcopy
from typing import Any

from sqlalchemy.orm import Session

from app.models import AppSetting

DEFAULTS: dict[str, Any] = {
    "qualification.min_monthly_revenue": 100_000,
    "qualification.mei_policy": "inelegivel_confirmado",
    "qualification.inactive_policy": "inelegivel_confirmado",  # situação cadastral != ATIVA
    # natureza jurídica excluída do ICP (1 = administração pública, 3 = sem fins lucrativos, 5 = org. internacionais)
    "qualification.excluded_legal_nature_groups": ["1", "3", "5"],
    "qualification.excluded_legal_nature_codes": [],  # códigos específicos, ex.: "2011" (empresa pública)
    "qualification.legal_nature_policy": "inelegivel_confirmado",
    "qualification.probably_ineligible_policy": "suspender",  # suspender | revisar | continuar
    "score.weights": {"financeiro": 30, "ticket": 25, "maturidade": 20, "icp": 10, "case": 10, "momento": 5},
    "score.maturity_points": {"0": 0.2, "1": 0.4, "2": 1.0, "3": 1.0, "4": 0.7},  # fração do peso
    "score.financial_points": {"elegivel_confirmado": 1.0, "provavelmente_elegivel": 0.75, "indeterminado": 0.4,
                               "provavelmente_inelegivel": 0.1, "inelegivel_confirmado": 0.0},
    "score.ticket_points": {"muito_alto": 1.0, "alto": 0.8, "medio": 0.5, "baixo": 0.2},
    "score.priority_bands": {"A": 80, "B": 60, "C": 40},
    "score.min_completeness_for_A": 0.6,
    "processing.aging_points_per_day": 1.0,
    "processing.manual_boost": 30,
    "processing.daily_ready_target": 150,
    "processing.paused": False,
    "processing.preferred_hours": [],  # vazio = 24h
    "processing.min_priority_for_signals": 40,
    "processing.min_priority_for_demand": 50,
    "processing.min_priority_for_intelligence": 0,
    "llm.max_input_tokens": 3500,
    "llm.max_output_tokens": 2400,
    "llm.max_output_tokens_retry": 3600,  # nova tentativa quando a resposta vem truncada (finish_reason=length)
    "llm.safety_margin": 0.15,
    # catálogo oficial (site v4company.com/solucoes, coletado em 2026-12-05). A IA só pode citar estes nomes.
    "v4.solutions": ["Assessoria de marketing digital", "Mídia Paga", "Criativos", "Páginas", "CRM",
                     "Consultoria de vendas"],
    "llm.daily_token_budget_per_model": 200_000,
    "llm.default_tpm": 8000,  # limite de tokens/minuto usado até o primeiro header da Groq
    "llm.default_rpd": 1000,  # limite de requisições/dia usado até o primeiro header da Groq
    "llm.reasoning_effort": "low",  # gpt-oss: reduz raciocínio oculto (que também consome max_tokens)
    "lab.min_sample_for_conclusions": 30,
    "lab.auto_sample_score": 80,
    "lab.new_prompt_sample_size": 5,
    "export.max_rows": 5000,
    "cache.keyword_days": 90,
    "cache.cnpj_days": 180,
    "cache.website_days": 30,
    "demand.uf_geo_targets": {},  # UF -> geoTargetConstant id do Google Ads (ex.: {"SP": 1234}); vazio = só Brasil
    "lab.sample_rate": 0.10,
    "cases.sheet_link": "",  # link do Google Sheets compartilhado por link (leitor); vazio = upload/service account
    "cases.sync_interval_hours": 6,  # 0 desativa a sincronização automática
    "matching.weights": {"desafio": 30, "modelo": 25, "segmento": 20, "solucao": 15, "resultados": 10},
    "matching.min_score": 45,
    # módulo B (identificação, financeiro, ticket)
    "identify.min_confidence": 0.75,  # aceite automático de CNPJ
    "identify.min_margin": 0.25,  # vantagem sobre o 2º candidato
    "financial.signal_capital_min": 1_000_000,  # sinal fraco (nunca faturamento)
    "financial.signal_min_age_years": 5,
    "ticket.avg_ticket_thresholds": {"muito_alto": 50_000, "alto": 10_000, "medio": 1_000},
}


def get_setting(db: Session, key: str) -> Any:
    row = db.get(AppSetting, key)
    if row is not None:
        return row.value
    if key in DEFAULTS:
        return deepcopy(DEFAULTS[key])
    raise KeyError(key)


def set_setting(db: Session, key: str, value: Any, user_id=None) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value, updated_by=user_id))
    else:
        row.value = value
        row.updated_by = user_id


def all_settings(db: Session) -> dict[str, Any]:
    out = deepcopy(DEFAULTS)
    for row in db.query(AppSetting).all():
        out[row.key] = row.value
    return out
