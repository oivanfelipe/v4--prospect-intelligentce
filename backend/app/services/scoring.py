"""Score comercial, completude, prioridade A–D e prioridade de processamento. Ver docs/SCORING.md.

Regras centrais:
- critério não avaliado NÃO penaliza: fica fora do denominador do score e aparece em ``max_possible``;
- score = 100 x soma(peso x fração) / soma(pesos avaliados); completude = soma(pesos avaliados) / soma(pesos);
- inelegível confirmado é prioridade D, sem exceção;
- A exige score >= banda A e completude >= ``score.min_completeness_for_A`` (senão B, provisória);
- ``processing_priority`` é separada do score e NÃO usa o critério de case.
"""
import hashlib
import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.enums import FinancialStatus, Stage, StageState
from app.models import CaseMatch, Company, CompanyScoreHistory, CompanySignal
from app.services.settings_store import get_setting
from app.services.ticket import find_reference

CRITERIA = ("financeiro", "ticket", "maturidade", "icp", "case", "momento")
SIGNAL_MIN_RELEVANCE = 0.6
MANUAL_BOOST_KEY = "processing.manual_boost"


def _stage_done(company: Company, stage: Stage) -> bool:
    return (company.stage_states or {}).get(stage.value, {}).get("state") == StageState.concluida.value


def _criterio(peso: float, avaliado: bool, fracao: float, motivo: str) -> dict[str, Any]:
    fracao = round(min(1.0, max(0.0, fracao)), 4) if avaliado else 0.0
    return {"peso": peso, "avaliado": avaliado, "fracao": fracao,
            "pontos": round(peso * fracao, 4) if avaliado else 0.0, "motivo": motivo}


def _financeiro(db: Session, company: Company, peso: float) -> dict[str, Any]:
    pts = get_setting(db, "score.financial_points")
    fs = company.financial_status
    if fs == FinancialStatus.indeterminado.value and not _stage_done(company, Stage.qualify_financial):
        return _criterio(peso, False, 0.0, "financeiro ainda não qualificado")
    if fs not in pts:
        return _criterio(peso, False, 0.0, f"status financeiro desconhecido: {fs}")
    motivo = f"status {fs}" + (" (fração parcial)" if fs == FinancialStatus.indeterminado.value else "")
    return _criterio(peso, True, float(pts[fs]), motivo)


def _ticket(db: Session, company: Company, peso: float) -> dict[str, Any]:
    pts = get_setting(db, "score.ticket_points")
    pot = company.ticket_potential
    if not pot or pot == "indeterminado":
        return _criterio(peso, False, 0.0, "potencial de ticket indeterminado (não avaliado)")
    return _criterio(peso, True, float(pts.get(pot, 0.0)), f"potencial {pot}")


def _maturidade(db: Session, company: Company, peso: float) -> dict[str, Any]:
    level = company.marketing_maturity
    if level is None:
        return _criterio(peso, False, 0.0, "maturidade digital não medida")
    pts = get_setting(db, "score.maturity_points")
    return _criterio(peso, True, float(pts.get(str(level), 0.0)), f"maturidade nível {level}")


def _icp(db: Session, company: Company, peso: float) -> dict[str, Any]:
    cad = (company.profile.cadastral if company.profile else None) or {}
    if not cad:
        return _criterio(peso, False, 0.0, "cadastro ausente (ICP não avaliado)")
    ref, _ = find_reference(db, company)
    criterios = {
        "situacao_ativa": cad.get("situacao_cadastral") == "ATIVA",
        "segmento_alvo": ref is not None,
        "modelo_negocio": company.business_model in ("B2B", "B2C", "B2B2C"),
        "uf_presente": bool(company.state),
    }
    met = sum(1 for v in criterios.values() if v)
    faltam = [k for k, v in criterios.items() if not v]
    motivo = f"{met}/{len(criterios)} critérios de ICP atendidos" + (f"; faltam: {', '.join(faltam)}" if faltam else "")
    return _criterio(peso, True, met / len(criterios), motivo)


def _case(db: Session, company: Company, peso: float) -> dict[str, Any]:
    if not _stage_done(company, Stage.match_cases):
        return _criterio(peso, False, 0.0, "matching de cases ainda não executado")
    best = db.scalar(select(func.max(CaseMatch.score)).where(CaseMatch.company_id == company.id))
    if best is None:
        return _criterio(peso, True, 0.0, "nenhum case compatível")
    return _criterio(peso, True, min(1.0, float(best) / 100.0), f"melhor case compatível: {best:.0f}/100")


def _momento(db: Session, company: Company, peso: float) -> dict[str, Any]:
    if not _stage_done(company, Stage.signals):
        return _criterio(peso, False, 0.0, "sinais ainda não coletados")
    rows = db.scalars(select(CompanySignal).where(CompanySignal.company_id == company.id)).all()
    qualifying = [s for s in rows if s.relevance >= SIGNAL_MIN_RELEVANCE
                  or (s.kind == "vaga" and s.category in ("comercial", "marketing"))]
    n = len(qualifying)
    fracao = 0.0 if n == 0 else 0.5 if n == 1 else 1.0
    return _criterio(peso, True, fracao, f"{n} sinal(is) relevante(s) (notícias/vagas comerciais)")


def _processing_priority(db: Session, company: Company) -> float:
    if company.financial_status == FinancialStatus.inelegivel_confirmado.value:
        return 0.0
    pts = get_setting(db, "score.financial_points")
    mat_pts = get_setting(db, "score.maturity_points")
    tic_pts = get_setting(db, "score.ticket_points")
    f_fin = float(pts.get(company.financial_status, 0.4))
    f_tic = float(tic_pts.get(company.ticket_potential, 0.5)) if company.ticket_potential != "indeterminado" else 0.5
    f_mat = float(mat_pts.get(str(company.marketing_maturity), 0.5)) if company.marketing_maturity is not None else 0.5
    value = 100 * (0.4 * f_fin + 0.3 * f_tic + 0.3 * f_mat)
    if company.manual_priority:
        value += float(get_setting(db, MANUAL_BOOST_KEY))
    return round(min(100.0, max(0.0, value)), 2)


def recompute_scores(db: Session, company: Company, reason: str) -> None:
    """Recalcula score, completude, prioridade e processing_priority. Grava histórico se mudou. Não faz commit."""
    db.flush()  # enxerga linhas recém-adicionadas pelo handler do estágio (sessão sem autoflush)
    weights: dict[str, float] = get_setting(db, "score.weights")
    peso = {k: float(weights.get(k, 0)) for k in CRITERIA}
    total_w = sum(peso.values())

    crit = {
        "financeiro": _financeiro(db, company, peso["financeiro"]),
        "ticket": _ticket(db, company, peso["ticket"]),
        "maturidade": _maturidade(db, company, peso["maturidade"]),
        "icp": _icp(db, company, peso["icp"]),
        "case": _case(db, company, peso["case"]),
        "momento": _momento(db, company, peso["momento"]),
    }
    peso_av = sum(c["peso"] for c in crit.values() if c["avaliado"])
    pontos = sum(c["pontos"] for c in crit.values() if c["avaliado"])
    score = round(100 * pontos / peso_av, 1) if peso_av > 0 else None
    completeness = round(peso_av / total_w, 3) if total_w > 0 else 0.0
    max_possible = round(100 * (pontos + (total_w - peso_av)) / total_w, 1) if total_w > 0 else 0.0

    min_comp = float(get_setting(db, "score.min_completeness_for_A"))
    bands = get_setting(db, "score.priority_bands")
    prio_motivo = ""
    if company.financial_status == FinancialStatus.inelegivel_confirmado.value:
        priority, prio_motivo = "D", "inelegível confirmado: prioridade D fixa"
    elif score is None:
        priority, prio_motivo = None, "nenhum critério avaliado ainda"
    elif score >= bands["A"] and completeness >= min_comp:
        priority = "A"
    elif score >= bands["A"]:
        priority, prio_motivo = "B", f"score alto, mas completude {completeness:.0%} abaixo de {min_comp:.0%}: provisória"
    elif score >= bands["B"]:
        priority = "B"
    elif score >= bands["C"]:
        priority = "C"
    else:
        priority = "D"

    if score is None or completeness < 0.5:
        confidence = "baixa"
    elif completeness >= 0.8 and (company.revenue_confirmed or (
            company.financial_status == FinancialStatus.provavelmente_elegivel.value and bool(company.cnpj))):
        confidence = "alta"
    else:
        confidence = "media"

    prev = (company.score, round(company.completeness or 0.0, 3), company.priority)
    company.score = score
    company.completeness = completeness
    company.confidence = confidence
    company.priority = priority
    company.priority_is_final = _stage_done(company, Stage.intelligence)
    company.processing_priority = _processing_priority(db, company)
    breakdown = {
        "criterios": crit,
        "max_possible": max_possible,
        "peso_total": total_w,
        "peso_avaliado": peso_av,
        "prioridade": {"valor": priority, "motivo": prio_motivo or None, "definitiva": company.priority_is_final},
    }
    company.score_breakdown = breakdown

    changed = (prev[0] != score or prev[1] != completeness or prev[2] != priority)
    if changed:
        digest = hashlib.sha1(json.dumps(weights, sort_keys=True).encode()).hexdigest()[:10]
        db.add(CompanyScoreHistory(company_id=company.id, score=score, completeness=completeness, priority=priority,
                                   breakdown=breakdown, weights_version=f"pesos-{digest}", reason=reason[:120]))
