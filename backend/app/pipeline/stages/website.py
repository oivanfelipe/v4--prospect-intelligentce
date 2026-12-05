"""Estágio website: crawl -> detecção de tags (browser opcional na home) -> negócio -> SEO -> PageSpeed -> maturidade.

Site inacessível não é falha do pipeline: StageResult(concluida, "site inacessível") com maturidade 0.
Bloqueio por robots.txt também não é falha, mas a maturidade fica indeterminada (None), pois não há como avaliar.
Falhas de rede transitórias em todas as páginas levantam TransientSiteError (o worker reagenda).
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.enums import Stage, StageState
from app.models import Company, CompanyProfile, Task
from app.pipeline.registry import StageResult, stage
from app.services.business_extract import extract_business
from app.services.crawler import (
    CrawlResult,
    add_evidence,
    audit_seo,
    clear_evidence,
    crawl,
    render_with_browser,
)
from app.services.http import QuotaExceeded
from app.services.maturity import classify_maturity, maturity_points
from app.services.pagespeed import run_pagespeed
from app.services.techdetect import detect_technologies, save_technologies

log = logging.getLogger(__name__)
EVIDENCE_PREFIXES = ("tech:", "negocio:", "maturidade", "site")


def _write_marketing(company: Company, marketing: dict[str, Any]) -> None:
    company.profile.marketing = marketing  # reatribuição: o JSONB precisa ser detectado como alterado


def _unassessable_by_robots(db: Session, company: Company, crawl_result: CrawlResult) -> StageResult:
    save_technologies(db, company, detect_technologies({}))
    company.marketing_maturity = None
    _write_marketing(company, {
        "level": None, "reasons": ["não avaliável: robots.txt bloqueia a coleta automatizada"],
        "site_acessivel": None, "seo": {}, "pagespeed": {"status": "nao_analisado"}, "ctas": [],
    })
    clear_evidence(db, company.id, "website", EVIDENCE_PREFIXES)
    add_evidence(db, company.id, stage="website", field="site", value={"acessivel": None, "motivo": "robots.txt"},
                 source_type="site", source_url=crawl_result.final_home_url or f"https://{company.domain}/",
                 excerpt="robots.txt bloqueia a coleta", confidence=0.9)
    return StageResult(StageState.concluida, "bloqueado por robots.txt",
                       data={"paginas": 0, "maturidade": None, "motivo": "robots.txt"})


def _inaccessible(db: Session, company: Company, crawl_result: CrawlResult) -> StageResult:
    save_technologies(db, company, detect_technologies({}))
    detail = "; ".join(f"{e['kind']}: {e['detail']}" for e in crawl_result.errors)[:500] or "sem resposta"
    company.marketing_maturity = 0
    _write_marketing(company, {
        "level": 0, "reasons": [f"site inacessível: {detail}"], "site_acessivel": False,
        "seo": {}, "pagespeed": {"status": "nao_analisado"}, "ctas": [],
    })
    clear_evidence(db, company.id, "website", EVIDENCE_PREFIXES)
    add_evidence(db, company.id, stage="website", field="site", value={"acessivel": False},
                 source_type="site", source_url=f"https://{company.domain}/", excerpt=detail, confidence=0.8)
    return StageResult(StageState.concluida, "site inacessível",
                       data={"paginas": 0, "maturidade": 0, "erros": crawl_result.errors[:5]})


def _pagespeed(db: Session, company: Company, home_url: str) -> dict[str, Any]:
    if not get_settings().pagespeed_api_key:
        return {"status": "nao_analisado", "motivo": "PageSpeed sem chave de API configurada"}
    try:
        return run_pagespeed(db, home_url, company.id) or {"status": "nao_analisado"}
    except QuotaExceeded as e:  # opcional: cota esgotada não bloqueia a maturidade
        return {"status": "cota_esgotada", "retry_at": e.retry_at.isoformat()}


def _detection_inputs(crawl_result: CrawlResult, home: str) -> tuple[dict[str, str], list[str] | None, str]:
    """HTML e requisições usados na detecção de tags. Com use_browser, a home vem do DOM renderizado."""
    detect_html = dict(crawl_result.html_by_url)
    if not get_settings().use_browser:
        return detect_html, None, "desligado"
    try:
        dom, requests_seen = render_with_browser(home)
    except Exception as e:  # noqa: BLE001 — browser é opcional; falha cai no HTML HTTP
        log.warning("browser indisponível para detecção de tags: %s", type(e).__name__)
        return detect_html, None, f"indisponível: {type(e).__name__}"
    if dom:
        detect_html[home] = dom
    return detect_html, requests_seen, "ok"


@stage(Stage.website)
def run(db: Session, company: Company, task: Task) -> StageResult:
    if not company.domain:
        return StageResult(StageState.ignorada, "sem domínio conhecido")
    if company.profile is None:
        company.profile = CompanyProfile(company_id=company.id)

    crawl_result = crawl(db, company)
    if crawl_result.blocked_by_robots:
        return _unassessable_by_robots(db, company, crawl_result)
    if not crawl_result.pages or crawl_result.final_home_url is None:
        return _inaccessible(db, company, crawl_result)

    home = crawl_result.final_home_url
    detect_html, requests_seen, browser_note = _detection_inputs(crawl_result, home)
    hits = detect_technologies(detect_html, requests_seen)
    save_technologies(db, company, hits)
    tech_status = {h.tech_key: h.status for h in hits}

    business = extract_business(db, company, crawl_result.pages, crawl_result.html_by_url)
    seo = audit_seo(crawl_result.html_by_url.get(home), home, crawl_result)
    pagespeed = _pagespeed(db, company, home)

    level, reasons = classify_maturity(tech_status, business, seo, pagespeed, site_accessible=True)
    points = maturity_points(tech_status, business, seo, pagespeed, site_accessible=True)
    company.marketing_maturity = level
    _write_marketing(company, {
        "level": level, "reasons": reasons, "points": points, "seo": seo, "pagespeed": pagespeed,
        "ctas": business.get("ctas", []), "site_acessivel": True,
        "analisado_em": datetime.now(UTC).isoformat(),
    })
    clear_evidence(db, company.id, "website", ("maturidade",))
    add_evidence(db, company.id, stage="website", field="maturidade", value={"level": level, "points": points},
                 source_type="site", source_url=home, method="regras_v1", excerpt="; ".join(reasons)[:1000],
                 confidence=0.7)

    detected = sorted(h.tech_key for h in hits if h.status == "detectada")
    msg = f"{len(crawl_result.pages)} página(s); maturidade {level}"
    return StageResult(StageState.concluida, msg, data={
        "paginas": len(crawl_result.pages), "reutilizadas": len(crawl_result.reused_urls),
        "tecnologias_detectadas": detected, "maturidade": level, "pontos": points,
        "navegador": browser_note, "pagespeed": pagespeed.get("status"),
        "sitemap": crawl_result.sitemap_found,
    })
