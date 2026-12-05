"""Sinais (notícias e vagas): RSS e DDGS substituídos por fixtures/monkeypatch; sem rede."""
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

import httpx
import pytest
from sqlalchemy import select

from app.enums import StageState
from app.models import CompanySignal, WebsitePage
from app.pipeline.stages import signals as signals_stage
from app.services import signals

FIX = Path(__file__).parent / "fixtures" / "html"
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class FakeDDGS:
    results: ClassVar[list] = []
    error: ClassVar[Exception | None] = None

    def text(self, query, **kwargs):
        assert "vaga" in query and "site:gupy.io" in query
        if FakeDDGS.error is not None:
            raise FakeDDGS.error
        return FakeDDGS.results


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(signals.time, "sleep", lambda s: None)
    FakeDDGS.results, FakeDDGS.error = [], None
    monkeypatch.setattr(signals, "DDGS", FakeDDGS)


@pytest.fixture
def company(make_company):
    return make_company(name="Metalúrgica Exemplo Ltda", domain="exemplo.com.br", state="SP")


def news_response(url, **_kw):
    body = (FIX / "news_google_rss.xml").read_bytes()
    return httpx.Response(200, content=body, request=httpx.Request("GET", url))


def test_name_similarity_filters_homonyms():
    assert signals.name_similarity("Metalúrgica Exemplo Ltda", "Metalúrgica Exemplo inaugura fábrica") >= 85
    assert signals.name_similarity("Metalúrgica Exemplo Ltda", "Exemplo Esporte Clube vence") < 85
    assert signals.name_similarity("AB", "AB Brasil notícias") == 0  # nome curto demais


def test_categories_are_assigned_by_keywords():
    assert signals.categorize_news("Empresa inaugura nova fábrica em Sorocaba")[0] == "expansao"
    assert signals.categorize_news("Companhia recebe aporte de R$ 10 milhões")[0] == "investimento"
    assert signals.categorize_news("Nomeia novo diretor comercial")[0] == "lideranca"
    assert signals.categorize_news("Texto sem gatilho algum")[0] == "geral"


def test_collect_news_keeps_only_company_items_and_categorizes(db, company, monkeypatch):
    monkeypatch.setattr(signals.httpx, "get", news_response)
    res = signals.collect_news(db, company, now=NOW)
    assert res.status == signals.OK
    titles = [i["title"] for i in res.items]
    assert all("Esporte" not in t for t in titles)  # homônimo descartado
    assert len(res.items) == 3
    by_cat = {i["category"]: i for i in res.items}
    assert {"expansao", "lideranca", "comercial"} <= set(by_cat)
    # notícia recente de expansão pesa mais que a antiga de licitação
    assert res.items[0]["category"] == "expansao"
    assert by_cat["comercial"]["relevance"] < by_cat["expansao"]["relevance"]


def test_news_upsert_is_idempotent(db, company, monkeypatch):
    monkeypatch.setattr(signals.httpx, "get", news_response)
    stage_out = signals_stage.run(db, company, None)
    db.commit()
    count = len(db.scalars(select(CompanySignal).where(CompanySignal.company_id == company.id)).all())
    signals_stage.run(db, company, None)
    db.commit()
    again = len(db.scalars(select(CompanySignal).where(CompanySignal.company_id == company.id)).all())
    assert count == again and count >= 3
    assert stage_out.data["noticias"]["status"] == "ok"


def test_ddgs_failure_is_not_empty_result(db, company, monkeypatch):
    FakeDDGS.error = RuntimeError("bloqueado por volume")
    res = signals.jobs_from_search(db, company)
    assert res.status == signals.FALHA and res.items == []
    FakeDDGS.error = None
    FakeDDGS.results = []
    assert signals.jobs_from_search(db, company).status == signals.SEM_RESULTADOS


def test_stage_fails_only_when_every_research_source_fails(db, company, monkeypatch):
    def boom(url, **kw):
        raise httpx.ConnectError("sem rede")

    monkeypatch.setattr(signals.httpx, "get", boom)
    FakeDDGS.error = RuntimeError("falhou")
    out = signals_stage.run(db, company, None)
    assert out.state == StageState.falha
    assert out.data["noticias"]["status"] == signals.FALHA
    assert out.data["vagas"]["busca"] == signals.FALHA


def test_stage_zero_results_is_concluded_not_failed(db, company, monkeypatch):
    monkeypatch.setattr(signals.httpx, "get", lambda url, **kw: httpx.Response(
        200, content=b"<rss><channel></channel></rss>", request=httpx.Request("GET", url)))
    out = signals_stage.run(db, company, None)
    assert out.state == StageState.concluida
    assert out.data["noticias"]["status"] == signals.SEM_RESULTADOS
    assert out.data["vagas"]["busca"] == signals.SEM_RESULTADOS


def test_job_search_keeps_company_match_and_neutral_wording(db, company):
    FakeDDGS.results = [
        {"title": "Analista de Marketing - Metalúrgica Exemplo", "href": "https://www.gupy.io/vagas/1",
         "body": "Vaga na Metalúrgica Exemplo em Sorocaba."},
        {"title": "Vendedor - Outra Empresa", "href": "https://vagas.com.br/2", "body": "Vaga em outra empresa."},
    ]
    res = signals.jobs_from_search(db, company)
    assert res.status == signals.OK and len(res.items) == 1
    job = res.items[0]
    assert job["category"] == "vaga_comercial"
    assert "não indica crescimento" in job["summary"].lower()


def test_jobs_from_careers_page(db, company):
    db.add(WebsitePage(company_id=company.id, url="https://exemplo.com.br/trabalhe-conosco",
                       page_type="carreiras", status_code=200, title="Trabalhe conosco",
                       headings={"h1": ["Trabalhe conosco"], "h2": ["Vagas abertas"]},
                       text_excerpt="Analista de Marketing Digital - São Paulo. Vendedor Externo - Minas Gerais. "
                                    "Auxiliar de Produção - Sorocaba. Nossa cultura valoriza a segurança.",
                       fetched_at=datetime.now(UTC), method="http"))
    db.flush()
    jobs = signals.jobs_from_careers(db, company)
    titles = [j["title"] for j in jobs]
    assert any("Analista de Marketing" in t for t in titles)
    assert not any("cultura" in t.lower() for t in titles)
    cats = {j["title"]: j["category"] for j in jobs}
    assert cats[next(t for t in titles if "Vendedor" in t)] == "vaga_comercial"
    assert cats[next(t for t in titles if "Auxiliar" in t)] == "vaga_outras_areas"


def test_rate_limit_waits_between_calls(db, company, monkeypatch):
    sleeps: list[float] = []
    monkeypatch.setattr(signals.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(signals.httpx, "get", news_response)
    signals.collect_news(db, company, now=NOW)
    db.flush()
    signals.collect_news(db, company, now=NOW)
    assert sleeps and 0 < sleeps[0] <= signals.MIN_INTERVAL_S
