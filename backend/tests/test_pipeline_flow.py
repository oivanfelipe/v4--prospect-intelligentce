"""Fluxo do pipeline com o worker real (run_one): identify -> qualify_financial -> ticket -> ... (sem rede)."""
import httpx
import pytest
from sqlalchemy import select

from app.models import Company, Task
from app.pipeline import orchestrator, queue, worker
from app.pipeline.registry import HANDLERS, StageResult, load_all_stages
from app.services import cnpj as cnpj_mod
from app.services import rate_limit
from app.services.normalize import _W1, _W2, _dv
from app.services.settings_store import set_setting

BRASILAPI = "https://brasilapi.com.br/api/cnpj/v1/{}"
MINHARECEITA = "https://minhareceita.org/{}"


def make_cnpj(base12: str) -> str:
    d1 = _dv(base12, _W1)
    return f"{base12}{d1}{_dv(base12 + str(d1), _W2)}"


CNPJ = make_cnpj("112223330001")


def cadastro(**over) -> dict:
    base = {"razao_social": "ACME LTDA", "descricao_situacao_cadastral": "ATIVA", "porte": "DEMAIS",
            "opcao_pelo_mei": False, "opcao_pelo_simples": False, "capital_social": 10_000.0,
            "cnae_fiscal": 4751201, "cnae_fiscal_descricao": "Comércio varejista", "municipio": "SAO PAULO",
            "uf": "SP", "data_inicio_atividade": "2012-01-01"}
    return base | over


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(rate_limit, "_sleep", lambda s: None)


@pytest.fixture
def stubs(monkeypatch):
    """Estágios de outros módulos: handlers neutros, só para o fluxo progredir."""
    load_all_stages()
    for name in ("website", "signals", "demand", "match_cases", "intelligence"):
        monkeypatch.setitem(HANDLERS, name, lambda db, c, t: StageResult())


@pytest.fixture
def rx():
    import respx
    with respx.mock(assert_all_called=False) as router:
        yield router


def drain(limit: int = 50) -> int:
    n = 0
    while n < limit and worker.run_one("test-worker"):
        n += 1
    return n


def tasks_in_order(db, company: Company) -> list[tuple[str, str]]:
    rows = db.scalars(select(Task).where(Task.company_id == company.id).order_by(Task.id)).all()
    return [(t.stage, t.status) for t in rows]


def test_happy_path_progresses_through_all_stages(db, make_company, rx, stubs):
    rx.get(BRASILAPI.format(CNPJ)).mock(return_value=httpx.Response(200, json=cadastro()))
    c = make_company(name="ACME", cnpj=CNPJ, state="SP", business_model="B2B")
    orchestrator.start_pipeline(db, c)
    db.commit()
    drain()
    db.expire_all()
    c = db.get(Company, c.id)
    order = [s for s, st in tasks_in_order(db, c)]
    assert order[:3] == ["identify", "qualify_financial", "ticket"]
    assert set(order) >= {"identify", "qualify_financial", "ticket", "match_cases", "intelligence"}
    assert all(st == "done" for _, st in tasks_in_order(db, c))
    assert c.stage_states["identify"]["state"] == "concluida"
    assert c.stage_states["website"]["state"] == "ignorada"  # sem domínio
    assert c.financial_status == "provavelmente_elegivel" and c.qualification_status == "qualificada"
    assert c.processing_status == "pronta" and c.ready_at is not None
    assert c.score is not None and c.score_breakdown["criterios"]["financeiro"]["avaliado"]


def test_mei_is_disqualified_and_pipeline_stops(db, make_company, rx, stubs):
    rx.get(BRASILAPI.format(CNPJ)).mock(return_value=httpx.Response(200, json=cadastro(
        opcao_pelo_mei=True, porte="MICRO EMPRESA")))
    c = make_company(name="Mei Padaria", cnpj=CNPJ)
    orchestrator.start_pipeline(db, c)
    db.commit()
    drain()
    db.expire_all()
    c = db.get(Company, c.id)
    assert c.financial_status == "inelegivel_confirmado"
    assert c.qualification_status == "desqualificada"
    stages = [s for s, _ in tasks_in_order(db, c)]
    assert "ticket" not in stages and "match_cases" not in stages and "intelligence" not in stages
    assert c.processing_status == "analise_parcial"
    assert c.priority == "D"


def test_probably_ineligible_is_suspended(db, make_company, rx, stubs):
    rx.get(BRASILAPI.format(CNPJ)).mock(return_value=httpx.Response(200, json=cadastro(porte="MICRO EMPRESA")))
    c = make_company(name="ME Serviços", cnpj=CNPJ)
    orchestrator.start_pipeline(db, c)
    db.commit()
    drain()
    db.expire_all()
    c = db.get(Company, c.id)
    assert c.financial_status == "provavelmente_inelegivel" and c.qualification_status == "suspensa"
    assert "ticket" not in [s for s, _ in tasks_in_order(db, c)]


def test_no_cnpj_found_pipeline_continues_with_indeterminate(db, make_company, monkeypatch, stubs):
    monkeypatch.setattr(cnpj_mod, "_ddgs_text", lambda q: [])
    c = make_company(name="Sem CNPJ Ltda")
    orchestrator.start_pipeline(db, c)
    db.commit()
    drain()
    db.expire_all()
    c = db.get(Company, c.id)
    assert c.cnpj is None
    assert c.stage_states["identify"]["state"] == "concluida"
    assert "não identificado" in c.stage_states["identify"]["message"]
    assert c.financial_status == "indeterminado" and c.qualification_status == "qualificada"


def test_quota_during_identify_waits_and_does_not_count_attempt(db, make_company, rx, stubs):
    rx.get(BRASILAPI.format(CNPJ)).mock(return_value=httpx.Response(500))
    rx.get(MINHARECEITA.format(CNPJ)).mock(return_value=httpx.Response(429))
    c = make_company(name="Cota", cnpj=CNPJ)
    orchestrator.start_pipeline(db, c)
    db.commit()
    assert worker.run_one("test-worker") is True
    db.expire_all()
    t = db.scalar(select(Task).where(Task.company_id == c.id, Task.stage == "identify"))
    assert t.status == "waiting_quota" and t.attempts == 0
    c = db.get(Company, c.id)
    assert c.processing_status == "aguardando_cota"


def test_paused_pipeline_does_not_claim(db, make_company, stubs):
    c = make_company(name="Pausado")
    orchestrator.start_pipeline(db, c)
    set_setting(db, "processing.paused", True)
    db.commit()
    assert worker.run_one("test-worker") is False
    t = db.scalar(select(Task).where(Task.company_id == c.id, Task.stage == "identify"))
    assert t.status == "queued"


def test_manual_revenue_confirmed_overrides_and_rescoring_after_qualification(db, make_company, stubs):
    from app.models import ManualInformation
    c = make_company(name="Manual")
    db.add(ManualInformation(company_id=c.id, category="faturamento", content="faturou 400 mil",
                             kind="confirmada", is_verified=True, structured={"monthly_revenue": 400_000},
                             active=True))
    orchestrator.start_pipeline(db, c)
    db.commit()
    drain()
    db.expire_all()
    c = db.get(Company, c.id)
    assert c.financial_status == "elegivel_confirmado" and c.revenue_confirmed is True
    assert c.qualification_status == "qualificada"


def test_identify_is_idempotent_on_rerun(db, make_company, rx, stubs):
    rx.get(BRASILAPI.format(CNPJ)).mock(return_value=httpx.Response(200, json=cadastro()))
    c = make_company(name="ACME", cnpj=CNPJ)
    orchestrator.start_pipeline(db, c)
    db.commit()
    drain()
    db.expire_all()
    c = db.get(Company, c.id)
    from sqlalchemy import func

    from app.models import CompanyAddress, CompanyIdentifier
    n_ident = db.scalar(select(func.count(CompanyIdentifier.id)).where(CompanyIdentifier.company_id == c.id))
    queue.enqueue(db, c.id, "identify")
    db.commit()
    drain()
    db.expire_all()
    assert db.scalar(select(func.count(CompanyIdentifier.id)).where(CompanyIdentifier.company_id == c.id)) == n_ident
    assert db.scalar(select(func.count(CompanyAddress.id)).where(CompanyAddress.company_id == c.id)) <= 1


def test_intelligence_skipped_without_minimum_data(db, make_company, monkeypatch):
    from app.enums import Stage
    from app.pipeline import orchestrator
    c = make_company(name="Sem Dados")
    ok, reason = orchestrator._gate(db, c, Stage.intelligence)
    assert ok is False and "insuficientes" in reason
    c.profile.cadastral = {"cnpj": "19131243000197"}
    db.commit()
    assert orchestrator._gate(db, c, Stage.intelligence)[0] is True
