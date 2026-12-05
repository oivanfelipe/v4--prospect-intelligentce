"""Matching de cases para uma empresa: ranking determinístico (0–100), até 3 cases, com razão e limitações.

Critérios e pesos (setting "matching.weights"; normalizados pela soma):
- desafio: similaridade (RapidFuzz token_set_ratio, reescalada de 50–100 para 0–1) entre as necessidades
  prováveis da empresa (maturidade, ausência de CRM/mensuração, vagas comerciais) e o desafio do case.
- modelo: igual = 1; B2B2C contra B2B ou B2C = 0,5; diferente = 0.
- segmento: igual = 1; nome parecido (RapidFuzz >= 80) = ratio; mesmo prefixo CNAE via SegmentReference = 0,6;
  subsegmento igual soma 0,2 (máx. 1).
- solucao: fração das soluções do case que são aplicáveis à maturidade da empresa.
- resultados: fração dos indicadores do case validados, autorizados, com evidência e variação calculável.

Ticket e ciclo comercial não são pontuados (os dados de empresa e de case não são comparáveis hoje);
a ausência de ticket aparece nas limitações.

Só entram cases ativos, com disclosure_authorized e não fictícios. Não faz commit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Case, CaseMatch, CaseMetric, Company, CompanySignal, CompanyTechnology, SegmentReference
from app.services.case_metrics import period_months
from app.services.knowledge import strip_accents
from app.services.settings_store import get_setting

COMPONENTS = ("desafio", "modelo", "segmento", "solucao", "resultados")
MAX_MATCHES = 3

MATURITY_NEEDS: dict[int, str] = {
    0: "estruturação e presença digital",
    1: "estruturação e presença digital",
    2: "mensuração e geração de demanda",
    3: "eficiência de mídia e conversão",
    4: "escala, rentabilidade e integração comercial",
}
# soluções (chaves canônicas) aplicáveis por maturidade
MATURITY_SOLUTIONS: dict[int, set[str]] = {
    0: {"paginas", "criativos", "assessoria-de-marketing-digital"},
    1: {"paginas", "criativos", "assessoria-de-marketing-digital"},
    2: {"midia-paga", "assessoria-de-marketing-digital"},
    3: {"crm", "consultoria-de-vendas"},
    4: {"consultoria-de-vendas", "crm"},
}
SOLUTION_ALIASES = {
    "marketing": "assessoria-de-marketing-digital",
    "assessoria": "assessoria-de-marketing-digital",
    "assessoria-de-marketing-digital": "assessoria-de-marketing-digital",
    "vendas": "consultoria-de-vendas",
    "consultoria-de-vendas": "consultoria-de-vendas",
    "midia-paga": "midia-paga",
    "paginas": "paginas",
    "criativos": "criativos",
    "crm": "crm",
}
CRM_CATEGORY = "crm"
PIXEL_KEYS = {"meta_pixel", "ga4", "gtm", "google_ads"}


@dataclass
class Scored:
    case: Case
    score: float
    breakdown: dict[str, float]
    reasons: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ utilidades
def _canon(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(value or "").lower()).strip("-")


def _solution_key(value: str) -> str:
    key = _canon(value)
    return SOLUTION_ALIASES.get(key, key)


def _cnae_digits(company: Company) -> str | None:
    cad = (company.profile.cadastral if company.profile else None) or {}
    raw = cad.get("cnae_principal") or cad.get("cnae_fiscal") or cad.get("cnae")
    if isinstance(raw, dict):
        raw = raw.get("codigo") or raw.get("code")
    digits = re.sub(r"\D", "", str(raw or ""))
    return digits or None


def company_needs(db: Session, company: Company) -> tuple[list[str], list[str]]:
    """Necessidades prováveis da empresa (texto) e notas de limitação. Só deduz ausência se houver análise técnica."""
    needs: list[str] = []
    notes: list[str] = []
    if company.marketing_maturity in MATURITY_NEEDS:
        needs.append(MATURITY_NEEDS[company.marketing_maturity])

    techs = list(db.scalars(select(CompanyTechnology).where(CompanyTechnology.company_id == company.id)))
    if techs:
        detected = {t.tech_key for t in techs if t.status == "detectada"}
        detected_categories = {t.category for t in techs if t.status == "detectada"}
        if CRM_CATEGORY not in detected_categories:
            needs.append("gestão comercial e CRM")
        if not (detected & PIXEL_KEYS):
            needs.append("mensuração de mídia")
    else:
        notes.append("tecnologias não analisadas: ausência de CRM e de pixel não foi considerada")

    vagas = db.scalar(select(CompanySignal.id).where(CompanySignal.company_id == company.id,
                                                     CompanySignal.kind == "vaga",
                                                     CompanySignal.category == "comercial").limit(1))
    if vagas is not None:
        needs.append("estruturação comercial")
    return needs, notes


def _company_ticket_known(company: Company) -> bool:
    return bool(company.ticket_potential) and company.ticket_potential != "indeterminado"


# ------------------------------------------------------------------ componentes (0..1)
def _score_desafio(needs: list[str], case: Case) -> tuple[float, list[str]]:
    case_text = " ".join(t for t in (case.main_problem, case.bottleneck, case.objective) if t)
    if not needs or not case_text:
        return 0.0, ["necessidades prováveis ou desafio do case insuficientes para comparar"]
    ratio = fuzz.token_set_ratio("; ".join(needs), case_text)
    return max(0.0, (ratio - 50) / 50), []


def _score_modelo(company: Company, case: Case) -> tuple[float, list[str]]:
    cm, km = company.business_model, case.business_model
    if not cm or not km:
        return 0.0, ["modelo de negócio não informado"]
    if cm == km:
        return 1.0, []
    if "B2B2C" in (cm, km) and {cm, km} & {"B2B", "B2C"}:
        return 0.5, ["modelo B2B2C parcialmente compatível"]
    return 0.0, ["modelo de negócio diferente"]


def _score_segmento(db: Session, company: Company, case: Case) -> tuple[float, list[str]]:
    if not case.segment:
        return 0.0, ["segmento do case não informado"]
    base = 0.0
    if company.segment and _canon(company.segment) == _canon(case.segment):
        base = 1.0
    elif company.segment:
        ratio = fuzz.token_set_ratio(company.segment, case.segment)
        base = ratio / 100 if ratio >= 80 else 0.0
    if base < 0.6:
        cnae = _cnae_digits(company)
        if cnae:
            for ref in db.scalars(select(SegmentReference).where(SegmentReference.active.is_(True))):
                if _canon(ref.segment) != _canon(case.segment):
                    continue
                if any(cnae.startswith(re.sub(r"\D", "", p)) for p in ref.cnae_prefixes or [] if re.sub(r"\D", "", p)):
                    base = max(base, 0.6)
                    break
    if company.subsegment and case.subsegment and _canon(company.subsegment) == _canon(case.subsegment):
        base = min(1.0, base + 0.2)
    notes = [] if base >= 0.6 else ["segmento diferente"]
    return round(base, 4), notes


def _score_solucao(company: Company, case: Case) -> tuple[float, list[str]]:
    case_solutions = {_solution_key(s) for s in case.v4_solutions or [] if s}
    if not case_solutions:
        return 0.0, ["soluções do case não informadas"]
    if company.marketing_maturity not in MATURITY_SOLUTIONS:
        return 0.0, ["maturidade não avaliada: soluções não comparadas"]
    applicable = MATURITY_SOLUTIONS[company.marketing_maturity]
    overlap = case_solutions & applicable
    if not overlap:
        return 0.0, ["soluções do case fora do momento atual da empresa"]
    return len(overlap) / len(case_solutions), []


def _score_resultados(db: Session, case: Case) -> tuple[float, list[str], list[str]]:
    metrics = list(db.scalars(select(CaseMetric).where(CaseMetric.case_id == case.id)))
    if not metrics:
        return 0.0, ["sem indicadores cadastrados no case"], []
    good = [m for m in metrics if m.disclosure_authorized and m.validation_status == "validado"
            and m.evidence_url and any(v is not None for v in (m.pct_change, m.pp_change, m.abs_change))]
    periods = [(period_months(m.initial_period), period_months(m.final_period)) for m in metrics]
    durations = [d for pair in periods for d in pair if d]
    notes = []
    if durations and max(durations) <= 1:
        notes.append("período curto")
    return len(good) / len(metrics), [], notes + (["poucos indicadores validados e autorizados com evidência"]
                                                  if len(good) / len(metrics) < 0.5 else [])


# ------------------------------------------------------------------ ranking
def _score_case(db: Session, company: Company, case: Case, needs: list[str], weights: dict[str, float]) -> Scored:
    total_w = sum(weights.get(k, 0) for k in COMPONENTS) or 1.0
    comps: dict[str, float] = {}
    notes: dict[str, list[str]] = {}
    comps["desafio"], notes["desafio"] = _score_desafio(needs, case)
    comps["modelo"], notes["modelo"] = _score_modelo(company, case)
    comps["segmento"], notes["segmento"] = _score_segmento(db, company, case)
    comps["solucao"], notes["solucao"] = _score_solucao(company, case)
    comps["resultados"], notes["resultados"], extra = _score_resultados(db, case)

    breakdown = {k: round(weights.get(k, 0) * comps[k] / total_w * 100, 2) for k in COMPONENTS}
    score = round(sum(breakdown.values()), 2)

    limitations: list[str] = []
    for k in COMPONENTS:
        limitations.extend(notes[k])
    limitations.extend(extra)
    if not _company_ticket_known(company):
        limitations.append("ticket não informado")
    if not case.avg_ticket:
        limitations.append("ticket do case não informado")
    limitations = list(dict.fromkeys(limitations))

    reasons: list[str] = []
    if comps["desafio"] > 0:
        reasons.append(f"desafio semelhante às necessidades prováveis ({', '.join(needs)})")
    if comps["modelo"] > 0:
        reasons.append(f"modelo de negócio compatível ({company.business_model} x {case.business_model})")
    if comps["segmento"] > 0:
        reasons.append(f"segmento compatível com {case.segment}")
    if comps["solucao"] > 0:
        reasons.append(f"soluções aplicáveis ao momento: {', '.join(s for s in case.v4_solutions or [])}")
    if comps["resultados"] > 0:
        reasons.append("indicadores validados, autorizados e com evidência")
    return Scored(case=case, score=score, breakdown=breakdown, reasons=reasons, limitations=limitations)


def match_company(db: Session, company: Company) -> list[CaseMatch]:
    """Calcula o ranking, grava CaseMatch (substitui os anteriores da empresa) e atualiza company.cases_available."""
    weights = {k: float(v) for k, v in dict(get_setting(db, "matching.weights")).items()}
    min_score = float(get_setting(db, "matching.min_score"))
    needs, global_notes = company_needs(db, company)

    candidates = list(db.scalars(select(Case).where(
        Case.status == "ativo", Case.disclosure_authorized.is_(True), Case.is_fictitious.is_(False))))
    scored = [_score_case(db, company, c, needs, weights) for c in candidates]
    scored = [s for s in scored if s.score >= min_score]
    scored.sort(key=lambda s: (-s.score, s.case.case_code))
    top = scored[:MAX_MATCHES]

    db.query(CaseMatch).filter(CaseMatch.company_id == company.id).delete(synchronize_session=False)
    db.flush()
    matches: list[CaseMatch] = []
    for rank, s in enumerate(top, start=1):
        limitations = list(dict.fromkeys(s.limitations + global_notes))
        row = CaseMatch(
            company_id=company.id, case_id=s.case.id, score=s.score, breakdown=s.breakdown,
            reason="; ".join(s.reasons) or "compatibilidade geral dentro do limiar mínimo",
            limitations="; ".join(limitations) or None, rank=rank,
        )
        db.add(row)
        matches.append(row)
    db.flush()
    company.cases_available = len(matches)
    return matches
