"""Demanda (Google Ads Keyword Planner): sementes, cache, intenção, variantes e falhas — sem chamada real à API."""
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.enums import StageState
from app.models import CompanySearchDemand
from app.pipeline.stages import demand as demand_stage
from app.services import demand
from app.services.http import QuotaExceeded
from app.services.settings_store import set_setting


def idea(text, avg, competition="LOW"):
    return {"keyword": text.lower(), "avg": avg, "low": avg, "high": avg, "monthly": [], "competition": competition,
            "competition_index": 10, "low_bid": 1000, "high_bid": 2000}


@pytest.fixture
def ads_configured(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "google_ads_config_file", "/segredos/google-ads.yaml")
    monkeypatch.setattr(s, "google_ads_customer_id", "1234567890")
    monkeypatch.setattr(demand, "_load_client", lambda: SimpleNamespace())
    return s


@pytest.fixture
def planner(monkeypatch):
    """Substitui a chamada ao Keyword Planner e conta quantas vezes ela ocorreu."""
    state = {"calls": 0, "ideas": [], "error": None}

    def fake(client, seeds, geo):
        state["calls"] += 1
        state["seeds_sent"] = list(seeds)
        state["geo"] = geo
        if state["error"] is not None:
            raise state["error"]
        return state["ideas"]

    monkeypatch.setattr(demand, "_call_keyword_planner", fake)
    return state


@pytest.fixture
def company(make_company):
    return make_company(name="Afiados Exemplo", domain="afiados.com.br", state="SP", segment="ferramentas")


def test_seed_keywords_are_deduplicated_and_capped():
    seeds = demand.build_seed_keywords(["Cortador de Metais", "cortador de metais", "Serra de Fita"], "x", "Sorocaba")
    keys = [demand.normalize_keyword(k) for k, _ in seeds]
    assert len(keys) == len(set(keys))
    assert len(seeds) <= demand.MAX_SEEDS
    assert ("comprar cortador de metais", "cortador de metais") in seeds
    assert any(k.endswith("sorocaba") for k, _ in seeds)


def test_rent_modifiers_only_when_product_suggests_rent():
    no_rent = [k for k, _ in demand.build_seed_keywords(["Torno CNC"])]
    assert not any("aluguel" in k or "locação" in k for k in no_rent)
    rent = [k for k, _ in demand.build_seed_keywords(["Aluguel de empilhadeiras"])]
    assert any(k.startswith("aluguel de") for k in rent)


def test_normalized_variants_collapse():
    assert demand.normalize_keyword("preço cortador de metais") == demand.normalize_keyword("cortador metais preço")


def test_intent_classification():
    assert demand.classify_intent("comprar cortador de metais") == "transacional"
    assert demand.classify_intent("preço de torno cnc") == "transacional"
    assert demand.classify_intent("melhor fornecedor de peças") == "comercial"
    assert demand.classify_intent("o que é usinagem") == "informacional"
    assert demand.classify_intent("xyz") is None


def test_not_configured_is_unavailable_and_makes_no_call(db, company, monkeypatch, planner):
    s = get_settings()
    monkeypatch.setattr(s, "google_ads_config_file", None)
    monkeypatch.setattr(s, "google_ads_customer_id", None)
    assert demand.is_configured() is False
    out = demand_stage.run(db, company, None)
    assert out.state == StageState.indisponivel and out.message == "Google Ads não configurado"
    assert planner["calls"] == 0


def test_stage_ignored_without_products_or_segment(db, make_company, ads_configured, planner):
    company = make_company(name="Sem Produto", domain="semproduto.com.br", segment=None)
    out = demand_stage.run(db, company, None)
    assert out.state == StageState.ignorada and planner["calls"] == 0


def test_first_run_calls_api_once_and_second_run_uses_cache(db, company, ads_configured, planner):
    planner["ideas"] = [idea("cortador de metais preço", 1000), idea("comprar cortador de metais", 500),
                        idea("cortador de metais", 2000)]
    seeds = demand.build_seed_keywords(["cortador de metais"], "ferramentas")
    summary = demand.run_keyword_demand(db, company, seeds)
    assert planner["calls"] == 1 and summary["consultas_api"] == 1
    assert planner["geo"] == "geoTargetConstants/2076"  # sem mapeamento UF -> Brasil
    assert summary["associadas"] >= 2
    assocs = db.scalars(select(CompanySearchDemand).where(CompanySearchDemand.company_id == company.id)).all()
    assert len(assocs) == summary["associadas"]

    again = demand.run_keyword_demand(db, company, seeds)
    assert planner["calls"] == 1  # cache hit: nenhuma chamada nova
    assert again["consultas_api"] == 0 and again["cache_hits"] == len(seeds)


def test_variant_duplicates_are_not_summed(db, company, ads_configured, planner):
    planner["ideas"] = [idea("cortador de metais preço", 1000), idea("preço cortador de metais", 1000)]
    seeds = demand.build_seed_keywords(["cortador de metais"])
    summary = demand.run_keyword_demand(db, company, seeds)
    # as duas variantes ("X preço" e "preço X") pertencem ao mesmo grupo: soma = maior volume (1000), não 2000
    assert summary["demanda_total_estimada"] == 1000
    assert "compradores" in summary["aviso"]


def test_quota_error_propagates_as_quota_exceeded(db, company, ads_configured, planner):
    planner["error"] = QuotaExceeded("google_ads", datetime_later(), "RESOURCE_EXHAUSTED")
    with pytest.raises(QuotaExceeded):
        demand.run_keyword_demand(db, company, demand.build_seed_keywords(["torno cnc"]))


def datetime_later():
    from datetime import UTC, datetime, timedelta
    return datetime.now(UTC) + timedelta(hours=1)


def test_api_error_is_recorded_as_stage_failure_not_crash(db, company, ads_configured, planner):
    planner["error"] = demand.DemandError("Google Ads: CUSTOMER_NOT_ENABLED")
    out = demand_stage.run(db, company, None)
    assert out.state == StageState.falha and "CUSTOMER_NOT_ENABLED" in out.message


def test_credential_failure_is_recorded_as_stage_failure(db, company, monkeypatch, ads_configured, planner):
    def no_creds():
        raise OSError("arquivo ausente")

    monkeypatch.setattr(demand, "_load_client", no_creds)
    out = demand_stage.run(db, company, None)
    assert out.state == StageState.falha and planner["calls"] == 0


def test_quota_detection_by_error_text():
    class Fake(Exception):
        pass

    assert demand._is_quota_error(Fake("RESOURCE_EXHAUSTED: limite diário"))
    assert not demand._is_quota_error(Fake("CUSTOMER_NOT_ENABLED"))


def test_uf_geo_target_mapping_is_used_when_configured(db, company, ads_configured, planner):
    set_setting(db, "demand.uf_geo_targets", {"SP": 21167})
    db.flush()
    geo, label = demand.resolve_geo(db, "SP")
    assert geo == "geoTargetConstants/21167" and label == "SP"
    assert demand.resolve_geo(db, "RJ") == ("geoTargetConstants/2076", "Brasil")
