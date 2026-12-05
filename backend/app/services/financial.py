"""Qualificação financeira por regras (sem IA). Ver docs/SCORING.md.

Ordem de decisão (a primeira que se aplica define o status):
  1. faturamento mensal MANUAL CONFIRMADO (is_verified ou kind=confirmada) -> elegível/inelegível confirmado;
  2. regulatório: MEI ativo (teto legal R$ 81 mil/ano) ou situação cadastral != ATIVA -> política configurável;
  3. faturamento mensal manual não confirmado (relato/estimativa) -> provavelmente elegível/inelegível;
  4. indicadores: porte ME -> provavelmente inelegível; EPP -> indeterminado; DEMAIS -> provavelmente elegível.
Sinais fracos (capital social, idade, grupo com filiais) só ajustam o porte ME para indeterminado quando combinados.
Capital social NUNCA é tratado como faturamento.
Divergência entre dado automático e manual gera Evidence field="conflito:faturamento" (o manual vence).
"""
from datetime import date
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.enums import FinancialStatus, ManualInfoKind
from app.models import Company, CompanyProfile, Evidence, ManualInformation
from app.pipeline.orchestrator import set_status
from app.services.normalize import clean_cnpj
from app.services.settings_store import get_setting

RULE_VERSION = "fin-1.0"
ELEGIVEL = {FinancialStatus.elegivel_confirmado.value, FinancialStatus.provavelmente_elegivel.value}
INELEGIVEL = {FinancialStatus.inelegivel_confirmado.value, FinancialStatus.provavelmente_inelegivel.value}
_SEVERITY = [  # do mais grave para o menos grave
    FinancialStatus.inelegivel_confirmado.value, FinancialStatus.provavelmente_inelegivel.value,
    FinancialStatus.indeterminado.value, FinancialStatus.provavelmente_elegivel.value,
    FinancialStatus.elegivel_confirmado.value,
]


def _elegibilidade(status: str) -> bool | None:
    if status in ELEGIVEL:
        return True
    if status in INELEGIVEL:
        return False
    return None


def _manual_revenue(db: Session, company: Company) -> dict[str, Any] | None:
    """Melhor informação manual de faturamento mensal: confirmadas primeiro, depois a mais recente."""
    rows = db.scalars(select(ManualInformation).where(
        ManualInformation.company_id == company.id, ManualInformation.active.is_(True),
        ManualInformation.category == "faturamento").order_by(ManualInformation.id.desc())).all()
    best: dict[str, Any] | None = None
    for r in rows:
        value = (r.structured or {}).get("monthly_revenue")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        confirmed = bool(r.is_verified) or r.kind == ManualInfoKind.confirmada.value
        cand = {"row_id": r.id, "value": float(value), "confirmed": confirmed, "kind": r.kind,
                "verified": bool(r.is_verified)}
        if best is None or (confirmed and not best["confirmed"]):
            best = cand
    return best


def _manual_status(value: float, min_revenue: float, confirmed: bool) -> str:
    eleg = value >= min_revenue
    if confirmed:
        return FinancialStatus.elegivel_confirmado.value if eleg else FinancialStatus.inelegivel_confirmado.value
    return FinancialStatus.provavelmente_elegivel.value if eleg else FinancialStatus.provavelmente_inelegivel.value


def _policy(db: Session, key: str, default: str) -> str:
    value = get_setting(db, key)
    return value if value in {s.value for s in FinancialStatus} else default


def _years_since(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return None
    return round((date.today() - d).days / 365.25, 1)


def _regulatory(db: Session, cad: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if cad.get("opcao_mei") or cad.get("porte") == "MEI":
        out.append((_policy(db, "qualification.mei_policy", FinancialStatus.inelegivel_confirmado.value),
                    "MEI: teto legal de R$ 81 mil/ano de faturamento"))
    sit = cad.get("situacao_cadastral")
    if sit and sit != "ATIVA":
        out.append((_policy(db, "qualification.inactive_policy", FinancialStatus.inelegivel_confirmado.value),
                    f"situação cadastral {sit} (não ativa)"))
    return out


def _grupo_filiais(db: Session, company: Company) -> int:
    """Outras empresas da base com a mesma raiz de CNPJ (mesmo grupo/matriz)."""
    v = clean_cnpj(company.cnpj)
    if not v:
        return 0
    return int(db.scalar(select(func.count(Company.id)).where(
        Company.cnpj.like(f"{v[:8]}%"), Company.id != company.id, Company.merged_into_id.is_(None))) or 0)


def _indicator(db: Session, company: Company, cad: dict[str, Any], signals: dict[str, Any]) -> tuple[str, list[str]]:
    porte = cad.get("porte")
    reasons: list[str] = []
    if porte == "ME":
        status = FinancialStatus.provavelmente_inelegivel.value
        reasons.append("porte ME declarado (faixa até R$ 360 mil/ano; pode estar desatualizado)")
    elif porte == "EPP":
        status = FinancialStatus.indeterminado.value
        reasons.append("porte EPP: faixa cruza o corte de R$ 1,2 mi/ano")
    elif porte == "DEMAIS":
        status = FinancialStatus.provavelmente_elegivel.value
        reasons.append("porte 'demais' (fora de ME/EPP/MEI)")
    else:
        status = FinancialStatus.indeterminado.value
        reasons.append("porte não informado na base cadastral")

    if porte == "ME":
        capital = cad.get("capital_social")
        idade = _years_since(cad.get("data_inicio_atividade"))
        filiais = _grupo_filiais(db, company)
        signals.update({"capital_social": capital, "idade_anos": idade, "filiais_conhecidas": filiais})
        cap_min = float(get_setting(db, "financial.signal_capital_min"))
        age_min = float(get_setting(db, "financial.signal_min_age_years"))
        combo_capital = bool(capital and capital >= cap_min and idade and idade >= age_min)
        if combo_capital or filiais >= 1:
            status = FinancialStatus.indeterminado.value
            motivo = []
            if combo_capital:
                motivo.append("capital social ≥ R$ 1 mi com ≥ 5 anos de atividade")
            if filiais >= 1:
                motivo.append(f"{filiais} outra(s) empresa(s) do mesmo grupo na base")
            reasons.append("sinais fracos (" + "; ".join(motivo) + ") elevam ME para indeterminado")
    if cad.get("opcao_simples") is not None:
        signals["optante_simples"] = cad.get("opcao_simples")  # sinal informativo: não define porte
    signals.setdefault("qsa_count", cad.get("qsa_count"))
    return status, reasons


def classify_financial(db: Session, company: Company) -> dict[str, Any]:
    """Classifica e grava financial_status, revenue_confirmed, profile.financial e Evidence. Não faz commit."""
    db.flush()
    min_revenue = float(get_setting(db, "qualification.min_monthly_revenue"))
    cad: dict[str, Any] = dict(company.profile.cadastral or {}) if company.profile else {}
    signals: dict[str, Any] = {}
    manual = _manual_revenue(db, company)
    manual_status = _manual_status(manual["value"], min_revenue, manual["confirmed"]) if manual else None

    reg = _regulatory(db, cad) if cad else []
    reg_status = min((s for s, _ in reg), key=_SEVERITY.index) if reg else None
    if cad:
        ind_status, ind_reasons = _indicator(db, company, cad, signals)
    else:
        ind_status, ind_reasons = FinancialStatus.indeterminado.value, ["sem CNPJ identificado"]
    automatic = reg_status or ind_status

    reasons: list[str] = []
    revenue_confirmed = False
    if manual and manual["confirmed"]:  # 1. manual confirmado vence tudo
        status = manual_status
        revenue_confirmed = True
        reasons.append(f"faturamento mensal confirmado manualmente: R$ {manual['value']:,.2f}")
    elif reg_status:  # 2. regulatório (MEI, situação cadastral)
        status = reg_status
        reasons.extend(m for _, m in reg)
    elif manual:  # 3. relato/estimativa
        status = manual_status
        reasons.append(f"faturamento mensal informado sem confirmação: R$ {manual['value']:,.2f}")
    else:  # 4. indicadores de porte
        status = ind_status
        reasons.extend(ind_reasons)
        if not cad and not manual:
            reasons.append("sem CNPJ identificado e sem faturamento informado")

    db.execute(delete(Evidence).where(Evidence.company_id == company.id, Evidence.stage == "qualify_financial"))
    if manual is not None and _elegibilidade(manual_status) != _elegibilidade(automatic) \
            and _elegibilidade(manual_status) is not None and _elegibilidade(automatic) is not None:
        db.add(Evidence(company_id=company.id, stage="qualify_financial", field="conflito:faturamento",
                        value={"manual": manual_status, "automatico": automatic,
                               "manual_confirmado": manual["confirmed"]},
                        source_type="manual", method="regra", confidence=0.9,
                        excerpt="dado automático contradiz informação manual; o manual prevalece"))
    db.add(Evidence(company_id=company.id, stage="qualify_financial", field="faturamento",
                    value={"status": status, "revenue_confirmed": revenue_confirmed},
                    source_type="manual" if revenue_confirmed else ("brasilapi" if cad else "regra"),
                    method=f"regra {RULE_VERSION}", confidence=0.9 if revenue_confirmed else 0.6,
                    excerpt="; ".join(reasons)[:1000] or None))

    set_status(db, company, "financial_status", status, reason="qualificação financeira")
    company.revenue_confirmed = revenue_confirmed
    if company.profile is None:
        company.profile = CompanyProfile()
    result: dict[str, Any] = {
        "status": status, "revenue_confirmed": revenue_confirmed, "reasons": reasons, "signals": signals,
        "rule_version": RULE_VERSION, "manual_revenue": manual["value"] if manual else None,
        "min_monthly_revenue": min_revenue,
    }
    company.profile.financial = result
    return result
