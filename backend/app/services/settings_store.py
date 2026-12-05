"""Configurações administrativas com defaults. Use get_setting(db, key)."""
from copy import deepcopy
from typing import Any

from sqlalchemy.orm import Session

from app.models import AppSetting

DEFAULTS: dict[str, Any] = {
    "qualification.min_monthly_revenue": 100_000,
    "qualification.mei_policy": "inelegivel_confirmado",
    "qualification.inactive_policy": "inelegivel_confirmado",  # situação cadastral != ATIVA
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
    "llm.max_output_tokens": 1400,
    "llm.safety_margin": 0.15,
    "llm.daily_token_budget_per_model": 200_000,
    "cache.keyword_days": 90,
    "cache.cnpj_days": 180,
    "cache.website_days": 30,
    "lab.sample_rate": 0.10,
    "matching.weights": {"desafio": 30, "modelo": 25, "segmento": 20, "solucao": 15, "resultados": 10},
    "matching.min_score": 45,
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
