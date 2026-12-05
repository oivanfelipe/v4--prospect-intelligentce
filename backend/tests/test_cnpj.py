"""CNPJ: consulta cadastral (respx), mapeamento, descoberta pelo site e pela busca, aceite e candidatos, limiter."""
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from sqlalchemy import select

from app.models import ApiUsage, CnpjCandidate, CompanyAddress, CompanyIdentifier, Evidence
from app.services import cnpj as cnpj_mod
from app.services import rate_limit
from app.services.http import QuotaExceeded
from app.services.normalize import _W1, _W2, _dv, is_valid_cnpj

BRASILAPI = "https://brasilapi.com.br/api/cnpj/v1/{}"
MINHARECEITA = "https://minhareceita.org/{}"


def make_cnpj(base12: str) -> str:
    """CNPJ com dígitos verificadores corretos (para testes)."""
    d1 = _dv(base12, _W1)
    d2 = _dv(base12 + str(d1), _W2)
    return f"{base12}{d1}{d2}"


CNPJ_A = make_cnpj("112223330001")
CNPJ_B = make_cnpj("998877660001")
CNPJ_C = make_cnpj("445566770001")


def cadastro(cnpj: str, **over) -> dict:
    base = {
        "cnpj": cnpj, "razao_social": "ACME COMERCIO DE PRODUTOS LTDA", "nome_fantasia": "ACME",
        "descricao_situacao_cadastral": "ATIVA", "porte": "DEMAIS", "opcao_pelo_mei": False,
        "opcao_pelo_simples": True, "capital_social": 50000.0, "cnae_fiscal": 4751201,
        "cnae_fiscal_descricao": "Comércio varejista de equipamentos de informática",
        "cnaes_secundarios": [{"codigo": 4751202, "descricao": "Comércio de peças"}],
        "municipio": "SAO PAULO", "uf": "SP", "cep": "01310100", "logradouro": "AV PAULISTA", "numero": "1000",
        "bairro": "BELA VISTA", "ddd_telefone_1": "(11) 3333-4444", "email": "CONTATO@ACME.COM.BR",
        "qsa": [{"nome": "X"}], "identificador_matriz_filial": 1, "data_inicio_atividade": "2010-03-01",
    }
    return base | over


@pytest.fixture
def rx():
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    """Nunca dormir de verdade nos testes do limiter."""
    slept: list[float] = []
    monkeypatch.setattr(rate_limit, "_sleep", lambda s: slept.append(s))
    return slept


# ---------------------------------------------------------------- mapeador
def test_normalize_cadastro_maps_real_field_names():
    out = cnpj_mod.normalize_cadastro(cadastro(CNPJ_A), CNPJ_A)
    assert out["situacao_cadastral"] == "ATIVA"
    assert out["porte"] == "DEMAIS"
    assert out["opcao_simples"] is True and out["opcao_mei"] is False
    assert out["cnae_principal"]["codigo"] == "4751201"
    assert out["cnaes_secundarios"][0]["codigo"] == "4751202"
    assert out["telefones"] == ["551133334444"]
    assert out["email"] == "contato@acme.com.br"
    assert out["matriz_filial"] == "matriz" and out["qsa_count"] == 1
    assert out["cep"] == "01310100" and out["capital_social"] == 50000.0


def test_normalize_cadastro_tolerates_missing_and_alternative_fields():
    out = cnpj_mod.normalize_cadastro({"razao_social": "X", "situacao_cadastral": 8, "porte": "MICRO EMPRESA",
                                       "opcao_pelo_mei": "S", "capital_social": "1.500.000,00"}, CNPJ_B)
    assert out["situacao_cadastral"] == "BAIXADA"
    assert out["porte"] == "MEI" and out["opcao_mei"] is True
    assert out["capital_social"] == 1_500_000.0
    assert out["telefones"] == [] and out["qsa_count"] == 0 and out["uf"] is None


@pytest.mark.parametrize("raw,mei,expected", [("MICRO EMPRESA", False, "ME"), ("EMPRESA DE PEQUENO PORTE", False, "EPP"),
                                              ("DEMAIS", False, "DEMAIS"), ("00", False, None), (None, True, "MEI")])
def test_map_porte(raw, mei, expected):
    assert cnpj_mod.map_porte(raw, mei) == expected


# ---------------------------------------------------------------- consulta com respx
def test_lookup_brasilapi_ok_and_cached(db, make_company, rx):
    c = make_company()
    route = rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    data = cnpj_mod.lookup_cnpj(db, CNPJ_A, company_id=c.id)
    db.commit()
    assert data["razao_social"].startswith("ACME") and data["fonte"] == "brasilapi"
    again = cnpj_mod.lookup_cnpj(db, CNPJ_A, company_id=c.id)
    db.commit()
    assert again == data and route.call_count == 1  # segunda leitura veio do cache
    assert db.scalar(select(ApiUsage.cached).where(ApiUsage.cached.is_(True))) is True


def test_lookup_404_is_cached_as_nonexistent(db, rx):
    route = rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(404, json={"message": "nf"}))
    assert cnpj_mod.lookup_cnpj(db, CNPJ_A) is None
    db.commit()
    assert cnpj_mod.lookup_cnpj(db, CNPJ_A) is None
    assert route.call_count == 1


def test_lookup_429_falls_back_to_minhareceita(db, make_company, rx):
    c = make_company()
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(429, headers={"retry-after": "30"}))
    rx.get(MINHARECEITA.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    data = cnpj_mod.lookup_cnpj(db, CNPJ_A, company_id=c.id)
    db.commit()
    assert data["fonte"] == "minhareceita"
    state = rate_limit.snapshot(db)
    assert any(s["key"] == "brasilapi" and s["blocked_until"] for s in state)


def test_lookup_both_providers_failing_raises_quota(db, rx):
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(500))
    rx.get(MINHARECEITA.format(CNPJ_A)).mock(return_value=httpx.Response(429))
    with pytest.raises(QuotaExceeded) as exc:
        cnpj_mod.lookup_cnpj(db, CNPJ_A)
    assert exc.value.provider == "cnpj"
    delta = exc.value.retry_at - datetime.now(UTC)
    assert timedelta(minutes=9) < delta <= timedelta(minutes=11)


def test_invalid_cnpj_is_not_queried(db):
    assert cnpj_mod.lookup_cnpj(db, "00000000000000") is None


# ---------------------------------------------------------------- limiter
def test_acquire_sleeps_short_interval(db, _no_sleep):
    rate_limit.acquire(db, "prov-x", min_interval_s=2.0)
    db.commit()
    rate_limit.acquire(db, "prov-x", min_interval_s=2.0)
    assert _no_sleep and 1.9 <= _no_sleep[-1] <= 2.0 + rate_limit.JITTER_MAX_S


def test_acquire_per_day_exhausted_raises_quota(db):
    for _ in range(3):
        db.add(ApiUsage(provider="prov-d", cached=False))
    db.commit()
    with pytest.raises(QuotaExceeded) as exc:
        rate_limit.acquire(db, "prov-d", min_interval_s=0, per_day=3)
    assert exc.value.retry_at > datetime.now(UTC) + timedelta(hours=23)


def test_acquire_per_minute_waits_for_window(db, _no_sleep):
    """Uma chamada na última janela de 60 s com limite 1 => espera quase toda a janela (ainda <= MAX_WAIT_S)."""
    db.add(ApiUsage(provider="prov-m", cached=False))
    db.commit()
    slept = rate_limit.acquire(db, "prov-m", min_interval_s=0, per_minute=1)
    assert 50 < slept <= rate_limit.MAX_WAIT_S + rate_limit.JITTER_MAX_S


def test_cached_rows_do_not_count_against_limits(db):
    db.add(ApiUsage(provider="prov-c", cached=True))
    db.add(ApiUsage(provider="prov-c", cached=True))
    db.commit()
    rate_limit.acquire(db, "prov-c", min_interval_s=0, per_minute=1, per_day=1)


def test_block_holds_until_expiry(db, _no_sleep):
    rate_limit.block(db, "prov-b", datetime.now(UTC) + timedelta(seconds=30))
    db.commit()
    assert rate_limit.is_blocked(db, "prov-b") is not None
    rate_limit.acquire(db, "prov-b", min_interval_s=0)
    assert _no_sleep and 29 <= _no_sleep[-1] <= 31 + rate_limit.JITTER_MAX_S


def test_block_long_raises_quota(db):
    rate_limit.block(db, "prov-l", datetime.now(UTC) + timedelta(hours=2))
    with pytest.raises(QuotaExceeded):
        rate_limit.acquire(db, "prov-l", min_interval_s=0)


# ---------------------------------------------------------------- confiança
def test_score_candidate_rules(db, make_company):
    c = make_company(name="ACME", city="São Paulo", state="SP", phone="551133334444", domain="acme.com.br")
    cad = cnpj_mod.normalize_cadastro(cadastro(CNPJ_A), CNPJ_A)
    full = cnpj_mod.score_candidate(c, cad, ["site:home"])
    assert full == pytest.approx(0.5 + 0.25 + 0.15 + 0.1)
    no_site = cnpj_mod.score_candidate(c, cad, ["busca:ddgs"])
    assert no_site == pytest.approx(0.5)
    inactive = cnpj_mod.score_candidate(c, cad | {"situacao_cadastral": "BAIXADA"}, ["site:home"])
    assert inactive == pytest.approx(0.5 + 0.25 + 0.15 + 0.1 - 0.3)
    other = cnpj_mod.score_candidate(make_company(name="Padaria Sol"), cad, ["busca:ddgs"])
    assert other < 0.5


# ---------------------------------------------------------------- descoberta e resolução
SITE_HOME = """<html><head><title>ACME | Home</title><meta name="description" content="Distribuidora ACME">
<script>var x = 1;</script></head><body><h1>ACME Distribuidora</h1>
<a href="/fale-conosco">Fale conosco</a><a href="/produtos">Produtos</a>
<footer>ACME COMERCIO DE PRODUTOS LTDA - CNPJ {cnpj}</footer></body></html>"""


def _html_response(url: str, html: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=html.encode(),
                          request=httpx.Request("GET", url))


@pytest.fixture
def fake_site(monkeypatch):
    """Substitui safe_get: mapeia URL -> HTML. Qualquer URL não mapeada vira 404."""
    pages: dict[str, str] = {}

    def fake(url, **kw):
        if url in pages:
            return _html_response(url, pages[url])
        return httpx.Response(404, request=httpx.Request("GET", url))

    monkeypatch.setattr(cnpj_mod, "safe_get", fake)
    return pages


def test_identify_via_site_accepts_automatically(db, make_company, fake_site, rx):
    c = make_company(name="ACME", domain="acme.com.br", city="São Paulo", state="SP")
    fake_site["https://acme.com.br/"] = SITE_HOME.format(cnpj=CNPJ_A)
    fake_site["https://acme.com.br/fale-conosco"] = "<html><title>Contato</title><body>Telefone (11) 3333-4444</body></html>"
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    db.commit()

    res = cnpj_mod.identify_company(db, c)
    db.commit()
    assert res["status"] == "aceito" and res["cnpj"] == CNPJ_A
    assert c.cnpj == CNPJ_A and c.legal_name.startswith("ACME COMERCIO")
    assert c.profile.cadastral["porte"] == "DEMAIS"
    assert db.scalar(select(CompanyIdentifier.value).where(CompanyIdentifier.company_id == c.id)) == CNPJ_A
    addr = db.scalar(select(CompanyAddress).where(CompanyAddress.company_id == c.id, CompanyAddress.source == "receita"))
    assert addr is not None and addr.city == "SAO PAULO"
    ev = db.scalars(select(Evidence).where(Evidence.company_id == c.id, Evidence.field == "cnpj")).all()
    assert ev and ev[0].source_type == "site" and ev[0].confidence >= 0.75
    pages = db.scalars(select(cnpj_mod.WebsitePage).where(cnpj_mod.WebsitePage.company_id == c.id)).all()
    assert {p.page_type for p in pages} >= {"home", "contato"}


def test_multiple_candidates_go_to_review(db, make_company, monkeypatch, rx):
    c = make_company(name="ACME", domain="acme.com.br")
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    rx.get(BRASILAPI.format(CNPJ_B)).mock(return_value=httpx.Response(200, json=cadastro(
        CNPJ_B, razao_social="ACME LOGISTICA SA", municipio="CURITIBA", uf="PR")))
    monkeypatch.setattr(cnpj_mod, "_ddgs_text", lambda q: [])
    cands = [
        cnpj_mod._build_candidate(db, c, CNPJ_A, ["busca:ddgs"]),
        cnpj_mod._build_candidate(db, c, CNPJ_B, ["busca:ddgs"]),
    ]
    res = cnpj_mod.resolve_identity(db, c, cands)
    db.commit()
    assert res["status"] == "revisao" and c.cnpj is None
    rows = db.scalars(select(CnpjCandidate).where(CnpjCandidate.company_id == c.id)).all()
    assert {r.cnpj for r in rows} == {CNPJ_A, CNPJ_B} and all(r.status == "candidato" for r in rows)


def test_single_strong_candidate_without_site_is_not_auto_accepted(db, make_company, rx):
    c = make_company(name="ACME", city="São Paulo", state="SP")
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    cand = cnpj_mod._build_candidate(db, c, CNPJ_A, ["busca:ddgs"])
    assert cand["confidence"] < 0.75
    assert cnpj_mod.resolve_identity(db, c, [cand])["status"] == "revisao"


def test_informed_cnpj_is_kept_and_validated(db, make_company, rx):
    c = make_company(name="ACME", cnpj=CNPJ_A)
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    res = cnpj_mod.identify_company(db, c)
    db.commit()
    assert res["status"] == "ja_informado" and c.cnpj == CNPJ_A and c.profile.cadastral["razao_social"]


def test_same_domain_existing_company_is_candidate_source(db, make_company, rx):
    make_company(name="ACME Matriz", domain="acme.com.br", cnpj=CNPJ_C)
    c = make_company(name="ACME Filial", domain="acme.com.br")
    rx.get(BRASILAPI.format(CNPJ_C)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_C)))
    cands = cnpj_mod.discover_cnpj(db, c)
    assert [x["cnpj"] for x in cands] == [CNPJ_C] and cands[0]["found_in"] == ["empresa_existente"]


def test_web_search_failure_is_recorded_not_zero_results(db, make_company, monkeypatch):
    c = make_company(name="ACME", city="São Paulo")

    def boom(q):
        raise RuntimeError("bloqueado")

    monkeypatch.setattr(cnpj_mod, "_ddgs_text", boom)
    diag: dict = {}
    assert cnpj_mod.discover_cnpj(db, c, diag=diag) == []
    assert diag["busca"]["falhas"] == 1 and diag["erros_busca"]
    assert diag["busca"]["resultados"] == 0


def test_web_search_snippet_yields_candidate(db, make_company, monkeypatch, rx):
    c = make_company(name="ACME", city="São Paulo", state="SP")
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    monkeypatch.setattr(cnpj_mod, "_ddgs_text", lambda q: [{"title": "ACME CNPJ", "body": f"CNPJ {CNPJ_A}"}])
    diag: dict = {}
    cands = cnpj_mod.discover_cnpj(db, c, diag=diag)
    assert cands and cands[0]["cnpj"] == CNPJ_A and cands[0]["found_in"] == ["busca:ddgs"]
    assert diag["busca"]["consultas"] >= 1 and diag["busca"]["falhas"] == 0


def test_is_valid_cnpj_helper_matches_generator():
    assert all(is_valid_cnpj(x) for x in (CNPJ_A, CNPJ_B, CNPJ_C))
    assert not is_valid_cnpj(CNPJ_A[:-1] + ("0" if CNPJ_A[-1] != "0" else "1"))


def test_accept_candidate_by_human_review(db, make_company, rx):
    c = make_company(name="ACME", city="São Paulo", state="SP")
    rx.get(BRASILAPI.format(CNPJ_A)).mock(return_value=httpx.Response(200, json=cadastro(CNPJ_A)))
    cand = cnpj_mod._build_candidate(db, c, CNPJ_A, ["busca:ddgs"])
    cnpj_mod.resolve_identity(db, c, [cand])
    db.commit()
    row = db.scalar(select(CnpjCandidate).where(CnpjCandidate.company_id == c.id))
    cnpj_mod.accept_candidate(db, c, row, actor_id=None)
    db.commit()
    assert c.cnpj == CNPJ_A and row.status == "aceito" and c.profile.cadastral["porte"] == "DEMAIS"
