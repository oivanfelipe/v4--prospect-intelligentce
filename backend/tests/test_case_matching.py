"""Matching de cases: ranking, exclusões (fictício, não autorizado, inativo), limiar, idempotência e estágio."""
from app.models import Case, CaseMatch, CaseMetric, CompanyTechnology, SegmentReference
from app.pipeline.stages.match_cases import run as match_stage
from app.services import case_matching as cm
from app.services.settings_store import set_setting

PROBLEM = "Falta de mensuração e geração de demanda para cursos"
BOTTLENECK = "Sem medição de venda por canal"
OBJECTIVE = "Gerar demanda qualificada"


def mk_case(db, code, **over):
    values = dict(case_code=code, client_name=f"Cliente interno {code}", public_name=f"Público {code}",
                  segment="Educação online", business_model="B2C", main_problem=PROBLEM, bottleneck=BOTTLENECK,
                  objective=OBJECTIVE, v4_solutions=["Mídia Paga", "Criativos"], disclosure_authorized=True,
                  status="ativo", is_fictitious=False, period="jan/2025 a jun/2025")
    values.update(over)
    case = Case(**values)
    db.add(case)
    db.flush()
    return case


def mk_metric(db, case, code, validated=True, evidence="https://evidencia.test/m"):
    db.add(CaseMetric(case_id=case.id, metric_code=code, category="aquisicao", name="CPL", unit="R$",
                      initial_value=85, final_value=42.5, initial_period="jan/2025", final_period="jun/2025",
                      abs_change=-42.5, pct_change=-50.0, disclosure_authorized=True,
                      validation_status="validado" if validated else "pendente", evidence_url=evidence,
                      calc_notes=[], validation_errors=[]))
    db.flush()


def build_cases(db):
    strong = mk_case(db, "CASE-A", segment="Educação online")
    mk_metric(db, strong, "CASE-A-1")
    mk_metric(db, strong, "CASE-A-2")
    partial = mk_case(db, "CASE-B", segment="Varejo de moda")
    mk_metric(db, partial, "CASE-B-1")
    mk_case(db, "CASE-C", is_fictitious=True, client_name="EXEMPLO FICTÍCIO — apagar")  # excluído
    mk_case(db, "CASE-D", disclosure_authorized=False)  # sem autorização: excluído
    mk_case(db, "CASE-E", status="inativo")  # inativo: excluído
    mk_case(db, "CASE-F", business_model="B2B", main_problem="Gestão de estoque e logística de armazém",
            bottleneck="Ruptura de itens", objective="Reduzir perdas", segment="Logística",
            v4_solutions=["CRM"])  # desafio e solução não compatíveis: excluído
    db.commit()
    return strong, partial


def test_ranking_orders_best_first_and_excludes_ineligible(db, make_company):
    strong, partial = build_cases(db)
    company = make_company(name="Escola de idiomas", segment="Educação online", business_model="B2C",
                           marketing_maturity=2)
    matches = cm.match_company(db, company)
    db.commit()
    assert [m.case_id for m in matches] == [strong.id, partial.id]
    assert [m.rank for m in matches] == [1, 2]
    assert matches[0].score > matches[1].score >= 45
    assert company.cases_available == 2
    assert abs(sum(matches[0].breakdown.values()) - matches[0].score) < 0.05
    assert "segmento compatível" in matches[0].reason and "modelo de negócio compatível" in matches[0].reason
    assert "segmento diferente" in matches[1].limitations
    assert "ticket não informado" in matches[0].limitations
    excluded = db.query(CaseMatch).filter(CaseMatch.case_id.in_(
        db.query(Case.id).filter(Case.case_code.in_(["CASE-C", "CASE-D", "CASE-E", "CASE-F"])))).count()
    assert excluded == 0


def test_no_compatible_case_returns_empty_and_stage_message(db, make_company):
    build_cases(db)
    company = make_company(name="Agro", segment="Agronegócio", business_model="B2B", marketing_maturity=0)
    assert cm.match_company(db, company) == []
    assert company.cases_available == 0
    db.commit()
    result = match_stage(db, company, task=None)
    assert result.message == "Nenhum case suficientemente compatível" and result.data == {"matches": 0}


def test_stage_reports_matches_and_is_idempotent(db, make_company):
    strong, partial = build_cases(db)
    company = make_company(name="Escola", segment="Educação online", business_model="B2C", marketing_maturity=2)
    first = match_stage(db, company, task=None)
    db.commit()
    second = match_stage(db, company, task=None)
    db.commit()
    assert first.data["matches"] == 2 and second.data["matches"] == 2
    assert db.query(CaseMatch).filter(CaseMatch.company_id == company.id).count() == 2


def test_min_score_setting_is_respected(db, make_company):
    build_cases(db)
    set_setting(db, "matching.min_score", 100)
    db.commit()
    company = make_company(name="Escola", segment="Educação online", business_model="B2C", marketing_maturity=2)
    assert cm.match_company(db, company) == []


def test_needs_use_technology_evidence_only_when_analyzed(db, make_company):
    company = make_company(name="Sem análise", marketing_maturity=2)
    needs, notes = cm.company_needs(db, company)
    assert needs == ["mensuração e geração de demanda"]
    assert any("tecnologias não analisadas" in n for n in notes)

    db.add_all([
        CompanyTechnology(company_id=company.id, tech_key="rd_station", name="RD Station", category="crm",
                          status="detectada"),
        CompanyTechnology(company_id=company.id, tech_key="meta_pixel", name="Meta Pixel", category="ads",
                          status="detectada"),
    ])
    db.commit()
    needs, _ = cm.company_needs(db, company)
    assert needs == ["mensuração e geração de demanda"]  # CRM e pixel presentes: nenhuma lacuna deduzida

    other = make_company(name="Sem CRM", marketing_maturity=2)
    db.add(CompanyTechnology(company_id=other.id, tech_key="ga4", name="GA4", category="analytics",
                             status="detectada"))
    db.commit()
    needs_other, _ = cm.company_needs(db, other)
    assert "gestão comercial e CRM" in needs_other


def test_segment_match_via_cnae_prefix(db, make_company):
    case = mk_case(db, "CASE-CNAE", segment="Varejo de moda", subsegment=None)
    db.add(SegmentReference(segment="Varejo de moda", cnae_prefixes=["4781"], ticket_potential="medio",
                            active=True))
    company = make_company(name="Loja", segment="Vestuário", business_model="B2C")
    company.profile.cadastral = {"cnae_principal": "4781-4/00"}
    db.commit()
    score, notes = cm._score_segmento(db, company, case)
    assert score == 0.6 and "segmento diferente" not in notes


def test_resultados_requires_validated_authorized_evidence(db, make_company):
    case = mk_case(db, "CASE-R")
    mk_metric(db, case, "R-1", validated=False)
    mk_metric(db, case, "R-2", evidence=None)
    db.commit()
    score, _, _ = cm._score_resultados(db, case)
    assert score == 0.0
