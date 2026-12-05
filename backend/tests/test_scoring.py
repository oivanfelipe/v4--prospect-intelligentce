"""Score: desconhecido não penaliza, completude, A exige completude, inelegível = D, prioridade de processamento."""
import pytest
from sqlalchemy import func, select

from app.models import Case, CaseMatch, CompanyScoreHistory, CompanySignal
from app.services.scoring import recompute_scores
from app.services.settings_store import set_setting


def states(company, **done: str) -> None:
    company.stage_states = {k: {"state": v} for k, v in done.items()}


def recompute(db, company, reason: str = "teste") -> None:
    recompute_scores(db, company, reason)
    db.commit()


def test_nothing_evaluated_gives_no_score_and_no_penalty(db, make_company):
    c = make_company(name="Novo")
    recompute(db, c)
    assert c.score is None and c.completeness == 0 and c.priority is None
    assert c.score_breakdown["max_possible"] == 100.0
    assert c.processing_priority == pytest.approx(46.0)  # financeiro 0.4, ticket 0.5, maturidade 0.5 (desconhecidos)


def test_unknown_criteria_do_not_penalize(db, make_company):
    c = make_company(name="Só financeiro")
    c.financial_status = "elegivel_confirmado"
    recompute(db, c)
    crit = c.score_breakdown["criterios"]
    assert crit["ticket"]["avaliado"] is False and crit["maturidade"]["avaliado"] is False
    assert c.score == 100.0 and c.completeness == pytest.approx(0.3)
    assert c.priority == "B"  # score alto mas completude 30% < 60%: provisória
    assert "provisória" in c.score_breakdown["prioridade"]["motivo"]


def test_indeterminate_financial_counts_only_after_qualification(db, make_company):
    c = make_company(name="Financeiro indeterminado")
    recompute(db, c)
    assert c.score_breakdown["criterios"]["financeiro"]["avaliado"] is False
    states(c, qualify_financial="concluida")
    recompute(db, c)
    fin = c.score_breakdown["criterios"]["financeiro"]
    assert fin["avaliado"] is True and fin["fracao"] == pytest.approx(0.4)
    assert c.score == pytest.approx(40.0) and c.priority == "C"


def test_A_requires_completeness(db, make_company):
    c = make_company(name="Completo")
    c.financial_status = "elegivel_confirmado"
    c.ticket_potential = "muito_alto"
    c.marketing_maturity = 2
    recompute(db, c)
    assert c.score == 100.0 and c.completeness == pytest.approx(0.75)
    assert c.priority == "A"
    set_setting(db, "score.min_completeness_for_A", 0.9)
    db.commit()
    recompute(db, c)
    assert c.priority == "B"


def test_inelegivel_is_always_D(db, make_company):
    c = make_company(name="Inelegível")
    c.financial_status = "inelegivel_confirmado"
    c.ticket_potential = "muito_alto"
    c.marketing_maturity = 2
    recompute(db, c)
    assert c.score is not None and c.score >= 60  # score alto não muda a prioridade
    assert c.priority == "D"
    assert c.processing_priority == 0.0


def test_processing_priority_is_separate_and_manual_boost_applies(db, make_company):
    c = make_company(name="Manual")
    recompute(db, c)
    base = c.processing_priority
    c.manual_priority = True
    recompute(db, c)
    assert c.processing_priority == pytest.approx(min(100.0, base + 30))


def test_processing_priority_ignores_case(db, make_company):
    case = Case(case_code="C-1", client_name="Interno", status="ativo")
    db.add(case)
    db.flush()
    c = make_company(name="Com case")
    recompute(db, c)
    before = c.processing_priority
    db.add(CaseMatch(company_id=c.id, case_id=case.id, score=100, rank=1))
    states(c, match_cases="concluida")
    recompute(db, c)
    assert c.processing_priority == before  # case entra só no score comercial
    assert c.score_breakdown["criterios"]["case"]["avaliado"] is True


def test_momento_requires_signals_stage_and_relevance(db, make_company):
    c = make_company(name="Sinais")
    recompute(db, c)
    assert c.score_breakdown["criterios"]["momento"]["avaliado"] is False
    db.add(CompanySignal(company_id=c.id, kind="noticia", category="expansao", title="A", url="https://a.com/1",
                         relevance=0.8))
    states(c, signals="concluida")
    recompute(db, c)
    assert c.score_breakdown["criterios"]["momento"]["fracao"] == pytest.approx(0.5)
    db.add(CompanySignal(company_id=c.id, kind="vaga", category="comercial", title="Vaga", url="https://a.com/2",
                         relevance=0.2))
    db.commit()
    recompute(db, c)
    assert c.score_breakdown["criterios"]["momento"]["fracao"] == pytest.approx(1.0)


def test_icp_partial_fraction(db, make_company):
    c = make_company(name="ICP", state="SP", business_model="B2B")
    c.profile.cadastral = {"situacao_cadastral": "ATIVA"}  # sem segmento de referência => 3/4
    recompute(db, c)
    icp = c.score_breakdown["criterios"]["icp"]
    assert icp["avaliado"] is True and icp["fracao"] == pytest.approx(0.75)
    assert "segmento_alvo" in icp["motivo"]


def test_completeness_and_max_possible(db, make_company):
    c = make_company(name="Max")
    c.financial_status = "provavelmente_elegivel"
    recompute(db, c)
    bd = c.score_breakdown
    assert bd["peso_avaliado"] == 30 and bd["peso_total"] == 100
    # teto = (pontos + pesos não avaliados) / total: 22,5 + 70 = 92,5
    assert bd["max_possible"] == pytest.approx(92.5)
    assert c.score == pytest.approx(75.0)


def test_confidence_high_requires_revenue_or_accepted_cnpj(db, make_company):
    c = make_company(name="Confiança", cnpj="11222333000181")
    c.financial_status = "provavelmente_elegivel"
    c.ticket_potential = "alto"
    c.marketing_maturity = 2
    c.profile.cadastral = {"situacao_cadastral": "ATIVA"}
    c.state, c.business_model = "SP", "B2B"
    states(c, qualify_financial="concluida", match_cases="concluida", signals="concluida", intelligence="concluida")
    recompute(db, c)
    assert c.completeness >= 0.8 and c.confidence == "alta"
    assert c.priority_is_final is True


def test_confidence_low_without_evaluation(db, make_company):
    c = make_company(name="Sem dados")
    recompute(db, c)
    assert c.confidence == "baixa"


def test_history_only_when_score_priority_or_completeness_changes(db, make_company):
    c = make_company(name="Histórico")
    recompute(db, c, "inicio")  # nada avaliado: sem mudança em relação ao vazio, sem histórico
    assert db.scalar(select(func.count(CompanyScoreHistory.id)).where(CompanyScoreHistory.company_id == c.id)) == 0
    c.financial_status = "elegivel_confirmado"
    recompute(db, c, "estagio:qualify_financial")
    n1 = db.scalar(select(func.count(CompanyScoreHistory.id)).where(CompanyScoreHistory.company_id == c.id))
    recompute(db, c, "sem mudança")
    n2 = db.scalar(select(func.count(CompanyScoreHistory.id)).where(CompanyScoreHistory.company_id == c.id))
    assert n1 == 1 and n2 == 1
    rows = db.scalars(select(CompanyScoreHistory).where(CompanyScoreHistory.company_id == c.id)
                      .order_by(CompanyScoreHistory.id)).all()
    assert len(rows) == 1 and rows[-1].reason == "estagio:qualify_financial" and rows[-1].weights_version.startswith("pesos-")


def test_breakdown_shape(db, make_company):
    c = make_company(name="Forma")
    recompute(db, c)
    crit = c.score_breakdown["criterios"]
    assert set(crit) == {"financeiro", "ticket", "maturidade", "icp", "case", "momento"}
    assert set(crit["ticket"]) == {"peso", "avaliado", "fracao", "pontos", "motivo"}
