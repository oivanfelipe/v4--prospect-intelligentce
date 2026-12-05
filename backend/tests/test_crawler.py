"""Crawler, negócio, SEO, PageSpeed e estágio website — sem rede (safe_get substituído por fixtures)."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.config import get_settings
from app.enums import StageState
from app.models import Evidence, WebsitePage
from app.pipeline.stages import website
from app.services import crawler, pagespeed
from app.services.business_extract import extract_business
from app.services.crawler import (
    TransientSiteError,
    audit_seo,
    classify_page,
    discover_links,
    registrable_domain,
)
from app.services.http import QuotaExceeded, UnsafeUrlError, safe_get

FIX = Path(__file__).parent / "fixtures" / "html"
HTML = "text/html; charset=utf-8"
HOME = "https://exemplo.com.br/"


def load(name: str) -> bytes:
    return (FIX / name).read_bytes()


def simple_page(title: str, text: str) -> bytes:
    return (f"<!DOCTYPE html><html><head><title>{title}</title></head><body><h1>{title}</h1>"
            f"<p>{text}</p></body></html>").encode()


class FakeSite:
    """Substitui safe_get: serve rotas por caminho e registra cada chamada."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, url, **_kw):
        path = urlsplit(url).path or "/"
        self.calls.append(path)
        spec = self.routes.get(path, (404, b"nao encontrado", HTML))
        if isinstance(spec, Exception):
            raise spec
        status, body, ctype = spec
        return httpx.Response(status, content=body, headers={"content-type": ctype},
                              request=httpx.Request("GET", url))


def default_routes() -> dict:
    return {
        "/": (200, load("home_gtm_ga4_meta_whatsapp.html"), HTML),
        "/sobre": (200, simple_page("Sobre nós", "Empresa fundada para atender a indústria com qualidade e "
                                                 "responsabilidade. Nossa história começa em 1998."), HTML),
        "/produtos": (200, load("pagina_produtos.html"), HTML),
        "/clientes": (200, load("pagina_clientes.html"), HTML),
        "/contato": (200, simple_page("Contato", "Fale conosco pelo telefone (11) 3333-4444 ou pelo "
                                                 "formulário. Atendimento de segunda a sexta."), HTML),
        "/trabalhe-conosco": (200, load("pagina_carreiras.html"), HTML),
        "/blog": (200, simple_page("Blog", "Artigos sobre usinagem e estamparia para a indústria."), HTML),
        "/politica-de-privacidade": (200, simple_page("Privacidade", "Política de privacidade e LGPD."), HTML),
        "/robots.txt": (404, b"", "text/plain"),
    }


@pytest.fixture
def site(monkeypatch):
    def install(routes: dict | None = None) -> FakeSite:
        fake = FakeSite(routes or default_routes())
        monkeypatch.setattr(crawler, "safe_get", fake)
        return fake
    return install


@pytest.fixture
def company(make_company):
    return make_company(name="Metalúrgica Exemplo Ltda", domain="exemplo.com.br", state="SP", city="Sorocaba",
                        segment="metalurgia")


# ------------------------------------------------------------------ utilidades puras
def test_registrable_domain_accepts_subdomains_and_br_suffixes():
    assert registrable_domain("loja.exemplo.com.br") == "exemplo.com.br"
    assert registrable_domain("www.exemplo.com.br") == "exemplo.com.br"
    assert registrable_domain("exemplo.com") == "exemplo.com"


def test_classify_page_priority_keywords():
    assert classify_page("https://exemplo.com.br/quem-somos") == "sobre"
    assert classify_page("https://exemplo.com.br/o-que-fazemos") == "produtos"
    assert classify_page("https://exemplo.com.br/servicos/usinagem") == "servicos"
    assert classify_page("https://exemplo.com.br/fale-conosco") == "contato"
    assert classify_page("https://exemplo.com.br/trabalhe-conosco") == "carreiras"
    assert classify_page("https://exemplo.com.br/politica-de-privacidade") == "privacidade"
    assert classify_page("https://exemplo.com.br/xyz", "Nossos cases") == "clientes"
    assert classify_page("https://exemplo.com.br/xyz", "Abc") == "outro"


def test_discover_links_keeps_same_registrable_domain_only():
    html = ('<a href="/produtos">P</a><a href="https://loja.exemplo.com.br/item">Loja</a>'
            '<a href="https://instagram.com/x">IG</a><a href="mailto:a@b.com">m</a>'
            '<a href="/arquivo.pdf">pdf</a><a href="/produtos?x=1#topo">dup</a>')
    links = discover_links(html, HOME, "exemplo.com.br")
    urls = [u for u, _ in links]
    assert "https://exemplo.com.br/produtos" in urls
    assert "https://loja.exemplo.com.br/item" in urls
    assert all("instagram" not in u and "pdf" not in u for u in urls)
    assert urls.count("https://exemplo.com.br/produtos") == 1


def test_ssrf_guard_blocks_private_addresses_without_network():
    with pytest.raises(UnsafeUrlError):
        safe_get("http://127.0.0.1/")
    with pytest.raises(UnsafeUrlError):
        safe_get("http://169.254.169.254/latest/meta-data/")


def test_audit_seo_checks_home_and_robots():
    res = crawler.CrawlResult(sitemap_found=False, robots_present=True, robots_blocks_all=False)
    home = load("home_gtm_ga4_meta_whatsapp.html").decode()
    seo = audit_seo(home, HOME, res)
    assert seo["checks"]["https"] and seo["checks"]["h1_unico"] and seo["checks"]["canonical"]
    assert seo["checks"]["viewport"] and not seo["checks"]["sitemap"]
    assert 0 < seo["score"] < 1


# ------------------------------------------------------------------ crawl
def test_crawl_collects_home_and_internal_pages_by_priority(db, company, site):
    fake = site()
    result = crawler.crawl(db, company)
    assert [p.page_type for p in result.pages] == [
        "home", "sobre", "produtos", "clientes", "contato", "carreiras", "blog", "privacidade"]
    home = result.pages[0]
    assert home.title and "Metalúrgica Exemplo" in home.title
    assert home.headings["h1"] and home.headings["h1"][0].startswith("Peças industriais")
    assert home.text_excerpt and len(home.text_excerpt) > 100
    assert result.final_home_url == HOME and HOME in result.html_by_url
    assert "/" in fake.calls and "/produtos" in fake.calls
    saved = db.scalars(select(WebsitePage).where(WebsitePage.company_id == company.id)).all()
    assert len(saved) == len(result.pages)


def test_crawl_respects_page_limit(db, company, site, monkeypatch):
    monkeypatch.setattr(get_settings(), "crawler_max_pages", 3)
    fake = site()
    result = crawler.crawl(db, company)
    assert len(result.pages) == 3
    assert [p.page_type for p in result.pages] == ["home", "sobre", "produtos"]
    assert "/blog" not in fake.calls


def test_crawl_respects_robots_disallow(db, company, site):
    routes = default_routes()
    routes["/robots.txt"] = (200, load("robots_parcial.txt"), "text/plain")
    fake = site(routes)
    result = crawler.crawl(db, company)
    assert "/produtos" not in fake.calls
    assert "/produtos" not in [p.page_type for p in result.pages]
    assert result.robots_present is True
    assert result.sitemap_found is False  # sitemap listado no robots não existe nas rotas de teste


def test_crawl_stops_when_robots_blocks_everything(db, company, site):
    routes = default_routes()
    routes["/robots.txt"] = (200, load("robots_bloqueando.txt"), "text/plain")
    fake = site(routes)
    result = crawler.crawl(db, company)
    assert result.blocked_by_robots is True
    assert result.pages == []
    assert "/" not in fake.calls


def test_robots_unreachable_proceeds_conservatively(db, company, site):
    routes = default_routes()
    routes["/robots.txt"] = httpx.ConnectTimeout("sem resposta")
    site(routes)
    result = crawler.crawl(db, company)
    assert result.robots_unknown is True
    assert len(result.pages) == 3  # limite conservador


def test_fresh_pages_are_reused_and_stale_ones_refetched(db, company, site):
    now = datetime.now(UTC)
    db.add_all([
        WebsitePage(company_id=company.id, url="https://exemplo.com.br/contato", page_type="contato",
                    status_code=200, title="Contato antigo", text_excerpt="Texto reaproveitado do contato",
                    headings={"h1": [], "h2": []}, fetched_at=now - timedelta(days=1), method="http"),
        WebsitePage(company_id=company.id, url="https://exemplo.com.br/sobre", page_type="sobre",
                    status_code=200, title="Sobre velho", text_excerpt="velho", headings={"h1": [], "h2": []},
                    fetched_at=now - timedelta(days=60), method="http"),
    ])
    db.commit()
    fake = site()
    result = crawler.crawl(db, company)
    assert "/contato" not in fake.calls and "/sobre" in fake.calls
    assert "https://exemplo.com.br/contato" in result.reused_urls
    contato = next(p for p in result.pages if p.url.endswith("/contato"))
    assert contato.text_excerpt == "Texto reaproveitado do contato"
    assert contato.fetched_at is not None


def test_recrawl_replaces_pages_without_duplicates(db, company, site):
    site()
    first = crawler.crawl(db, company)
    db.commit()
    fake = site()
    second = crawler.crawl(db, company)
    db.commit()
    rows = db.scalars(select(WebsitePage).where(WebsitePage.company_id == company.id)).all()
    assert len(rows) == len(first.pages) == len(second.pages)
    assert "/sobre" not in fake.calls  # reaproveitada: fresca da primeira execução


def test_transient_network_failure_raises_for_retry(db, company, site):
    routes = default_routes()
    routes["/"] = httpx.ReadTimeout("tempo esgotado")
    site(routes)
    with pytest.raises(TransientSiteError):
        crawler.crawl(db, company)


def test_home_404_is_not_transient(db, company, site):
    routes = default_routes()
    routes["/"] = (404, b"", HTML)
    site(routes)
    result = crawler.crawl(db, company)
    assert result.pages == []
    assert result.errors and result.errors[0]["kind"] == "http"


# ------------------------------------------------------------------ negócio
def test_business_extraction_from_crawled_pages(db, company, site):
    site()
    result = crawler.crawl(db, company)
    business = extract_business(db, company, result.pages, result.html_by_url)
    assert "Usinagem CNC sob medida" in business["products"]
    assert business["audience"]["valor"] == "B2B"
    assert company.business_model == "B2B"
    assert "SP" in business["regions"] and "MG" in business["regions"]
    assert "ISO 9001" in business["certifications"] and "ISO 14001" in business["certifications"]
    assert {"formulário", "whatsapp", "telefone"} <= set(business["conversion_model"])
    assert any("Solicite" in c for c in business["ctas"])
    assert any(s["tipo"] == "volume" for s in business["size_indicators"])
    assert any(s["tipo"] == "fundacao" and s["valor"] == "1998" for s in business["size_indicators"])
    assert business["has_blog"] is True
    evid = db.scalars(select(Evidence).where(Evidence.company_id == company.id,
                                             Evidence.field == "negocio:produtos")).all()
    assert len(evid) == 1 and evid[0].source_url and "produtos" in evid[0].source_url


def test_business_model_is_not_overwritten_when_set(db, company, site):
    company.business_model = "B2C"
    site()
    result = crawler.crawl(db, company)
    extract_business(db, company, result.pages, result.html_by_url)
    assert company.business_model == "B2C"


# ------------------------------------------------------------------ PageSpeed
def test_pagespeed_is_optional_without_key(db):
    assert pagespeed.run_pagespeed(db, HOME, None) is None


def test_pagespeed_quota_and_cache(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "pagespeed_api_key", SecretStr("chave-de-teste"))
    calls: list[int] = []
    payload = {"lighthouseResult": {"categories": {"performance": {"score": 0.91}, "seo": {"score": 0.8}},
                                    "audits": {"largest-contentful-paint": {"numericValue": 2100.0},
                                               "cumulative-layout-shift": {"numericValue": 0.02},
                                               "total-blocking-time": {"numericValue": 120.0}}}}
    status = {"code": 429}

    def fake_get(url, params=None, timeout=None):
        calls.append(1)
        assert ("strategy", "mobile") in params and ("category", "seo") in params
        return httpx.Response(status["code"], json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(pagespeed.httpx, "get", fake_get)
    with pytest.raises(QuotaExceeded):
        pagespeed.run_pagespeed(db, HOME, None)
    status["code"] = 200
    res = pagespeed.run_pagespeed(db, HOME, None)
    assert res["performance"] == 91 and res["seo"] == 80 and res["lcp_ms"] == 2100.0
    again = pagespeed.run_pagespeed(db, HOME, None)
    assert again == res and len(calls) == 2  # segunda leitura vem do cache


# ------------------------------------------------------------------ estágio website
def test_stage_website_end_to_end(db, company, site):
    site()
    out = website.run(db, company, None)
    assert out.state == StageState.concluida
    assert company.marketing_maturity == 3
    m = company.profile.marketing
    assert m["level"] == 3 and m["reasons"][0].startswith("Nível 3")
    assert m["seo"]["checks"]["https"] is True
    assert m["pagespeed"]["status"] == "nao_analisado"
    assert company.profile.business["products"]
    assert out.data["maturidade"] == 3 and "gtm" in out.data["tecnologias_detectadas"]
    assert {e.field for e in db.scalars(select(Evidence).where(Evidence.company_id == company.id))} >= {
        "tech:gtm", "maturidade", "negocio:produtos"}


def test_stage_website_inaccessible_site_is_not_a_failure(db, company, site):
    routes = default_routes()
    routes["/"] = (404, b"", HTML)
    site(routes)
    out = website.run(db, company, None)
    assert out.state == StageState.concluida and out.message == "site inacessível"
    assert company.marketing_maturity == 0
    assert company.profile.marketing["site_acessivel"] is False


def test_stage_website_robots_block_is_not_scored_as_zero(db, company, site):
    routes = default_routes()
    routes["/robots.txt"] = (200, load("robots_bloqueando.txt"), "text/plain")
    site(routes)
    out = website.run(db, company, None)
    assert out.message == "bloqueado por robots.txt"
    assert company.marketing_maturity is None


def test_stage_website_transient_error_is_retried(db, company, site):
    routes = default_routes()
    routes["/"] = httpx.ConnectTimeout("sem resposta")
    site(routes)
    with pytest.raises(TransientSiteError):
        website.run(db, company, None)


def test_stage_website_browser_failure_falls_back_to_http(db, company, site, monkeypatch):
    monkeypatch.setattr(get_settings(), "use_browser", True)

    def no_playwright(url, *a, **k):
        raise ImportError("playwright ausente")

    monkeypatch.setattr(website, "render_with_browser", no_playwright)
    site()
    out = website.run(db, company, None)
    assert out.state == StageState.concluida
    assert out.data["navegador"].startswith("indisponível")
    assert company.marketing_maturity == 3


def test_crawler_falls_back_to_www_when_apex_fails(db, make_company, monkeypatch):
    """Domínio sem www que não responde: o crawler deve tentar www.<domínio>."""
    import httpx

    from app.services import crawler

    html = "<html><head><title>Home</title></head><body><h1>Empresa</h1><p>" + "texto " * 100 + "</p></body></html>"

    def fake_get(url, **kw):
        if "://www." in url:
            if url.endswith("robots.txt"):
                return httpx.Response(404, request=httpx.Request("GET", url))
            return httpx.Response(200, headers={"content-type": "text/html"}, content=html.encode(),
                                  request=httpx.Request("GET", url))
        raise httpx.ConnectTimeout("timeout", request=httpx.Request("GET", url))

    monkeypatch.setattr(crawler, "safe_get", fake_get)
    c = make_company(name="Apex", domain="apex-exemplo.com.br")
    result = crawler.crawl(db, c)
    assert result.final_home_url and "www.apex-exemplo.com.br" in result.final_home_url
    assert result.pages
