"""Sinais externos: notícias (Google News RSS) e vagas (página de carreiras + busca DDGS).

Regras:
- Homônimos: título (notícia) ou título+trecho (vaga) precisa conter o nome com RapidFuzz partial_ratio >= 85
  sobre name_key. Nomes com menos de 4 caracteres normalizados não geram sinais (não há como desambiguar).
- Categorias de notícia por palavras-chave; relevância = peso da categoria x recência x similaridade do nome.
- Vagas: categoria neutra. Vaga aberta NÃO comprova crescimento nem orçamento.
- "falha de pesquisa" (erro) é diferente de "sem resultados" (zero).
- Rate limit: 2 s entre chamadas ao mesmo provedor, medido em api_usage (vale entre processos).
"""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import feedparser
import httpx
from ddgs import DDGS
from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ApiUsage, Company, CompanySignal, WebsitePage
from app.services.http import record_usage
from app.services.normalize import name_key, strip_accents

log = logging.getLogger(__name__)

GNEWS_URL = "https://news.google.com/rss/search"
MIN_INTERVAL_S = 2.0
NAME_MATCH_MIN = 85
MAX_NEWS = 10
MAX_JOBS = 10
MIN_NAME_KEY = 4
FALHA = "falha de pesquisa"
SEM_RESULTADOS = "sem resultados"
OK = "ok"
JOB_NEUTRAL_NOTE = "Vaga publicada. Não indica crescimento nem orçamento disponível."

NEWS_CATEGORIES: list[tuple[str, re.Pattern[str], float]] = [
    ("expansao", re.compile(r"nova (?:unidade|loja|filial|fabrica|planta|sede|operacao)|inaugur|expande|expansao|"
                            r"abre (?:loja|filial|unidade|fabrica)|abertura de (?:loja|filial|unidade|fabrica)"), 0.9),
    ("investimento", re.compile(r"investe|investimento|aporte|rodada|capta|captacao|levanta (?:r\$|\d)"), 0.85),
    ("comercial", re.compile(r"contrato|licitacao|venc[ae] (?:a )?licitacao|fornecimento|venceu"), 0.8),
    ("lancamento", re.compile(r"lanca|lancamento|novo produto|nova linha|novo servico|lancou"), 0.6),
    ("lideranca", re.compile(r"novo (?:ceo|diretor|presidente|gerente|head|vice)|assume|nomeia|nomead[oa]"), 0.6),
    ("parceria", re.compile(r"parceria|parceir|acordo com|firma acordo"), 0.6),
    ("feira", re.compile(r"feira|exposicao|congresso|evento"), 0.5),
]
JOB_HIGH = re.compile(r"\b(sdr|bdr|vendedor(?:a)?|representante comercial|executivo de contas|gerente comercial|"
                      r"coordenador comercial|comercial|marketing|growth|crm|e-?commerce|performance|dados|bi)\b")
JOB_TITLE = re.compile(r"\b(analista|coordenador|gerente|vendedor(?:a)?|consultor|representante|desenvolvedor|"
                       r"assistente|especialista|estagi\w*|sdr|bdr|executivo|engenheiro|tecnico|auxiliar|"
                       r"supervisor|designer|marketing|comercial|operador)\b")
SEARCH_QUERY = '"{name}" vaga site:gupy.io OR site:vagas.com.br OR site:br.linkedin.com/jobs'


@dataclass
class SourceResult:
    status: str
    items: list[dict[str, Any]]


def _plain(text: str) -> str:
    return strip_accents(text or "").lower()


def name_similarity(company_name: str | None, text: str) -> int:
    """0..100. Nomes curtos demais (name_key < 4) retornam 0: sem sinal."""
    key = name_key(company_name)
    if not key or len(key) < MIN_NAME_KEY:
        return 0
    return int(fuzz.partial_ratio(key, name_key(text) or ""))


def categorize_news(text: str) -> tuple[str, float]:
    plain = _plain(text)
    best: tuple[str, float] | None = None
    for cat, rx, base in NEWS_CATEGORIES:
        if rx.search(plain) and (best is None or base > best[1]):
            best = (cat, base)
    return best or ("geral", 0.3)


def _recency(published: datetime | None, now: datetime) -> float:
    if published is None:
        return 0.6
    days = (now - published).days
    if days <= 90:
        return 1.0
    if days <= 180:
        return 0.85
    if days <= 365:
        return 0.7
    return 0.5


def classify_job(title: str) -> tuple[str, float]:
    return ("vaga_comercial", 0.7) if JOB_HIGH.search(_plain(title)) else ("vaga_outras_areas", 0.3)


def _throttle(db: Session, provider: str) -> None:
    last = db.scalar(select(func.max(ApiUsage.at)).where(ApiUsage.provider == provider))
    if last is None:
        return
    wait = MIN_INTERVAL_S - (datetime.now(UTC) - last).total_seconds()
    if wait > 0:
        time.sleep(wait)


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def _parse_date(struct: Any) -> datetime | None:
    if not struct:
        return None
    try:
        return datetime(*struct[:6], tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def collect_news(db: Session, company: Company, now: datetime | None = None) -> SourceResult:
    now = now or datetime.now(UTC)
    if len(name_key(company.name) or "") < MIN_NAME_KEY:
        return SourceResult("nome curto demais para desambiguar", [])
    _throttle(db, "gnews")
    params = {"q": f'"{company.name}" when:365d', "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
    started = time.monotonic()
    try:
        resp = httpx.get(GNEWS_URL, params=params, timeout=20.0, follow_redirects=True,
                         headers={"User-Agent": get_settings().crawler_user_agent})
    except httpx.HTTPError:
        record_usage(db, "gnews", company_id=company.id, stage="signals", started=started)
        return SourceResult(FALHA, [])
    record_usage(db, "gnews", company_id=company.id, stage="signals", status_code=resp.status_code,
                 started=started)
    if resp.status_code != 200:
        return SourceResult(FALHA, [])

    feed = feedparser.parse(resp.content)
    items: dict[str, dict[str, Any]] = {}
    for e in feed.entries:
        full_title, link = e.get("title") or "", e.get("link")
        if not full_title or not link:
            continue
        source = ((e.get("source") or {}).get("title") if isinstance(e.get("source"), dict) else None) or None
        title = full_title[: -len(" - " + source)] if source and full_title.endswith(" - " + source) else full_title
        sim = name_similarity(company.name, title)
        if sim < NAME_MATCH_MIN:
            continue
        summary = _strip_html(e.get("summary") or "")[:500]
        published = _parse_date(e.get("published_parsed"))
        category, base = categorize_news(f"{title} {summary}")
        relevance = round(base * _recency(published, now) * sim / 100, 3)
        items[link] = {"kind": "noticia", "url": link, "title": title, "summary": summary or None,
                       "category": category, "source": source, "published_at": published,
                       "relevance": relevance}
    if not items:
        return SourceResult(SEM_RESULTADOS, [])
    ranked = sorted(items.values(), key=lambda x: -x["relevance"])[:MAX_NEWS]
    return SourceResult(OK, ranked)


def jobs_from_careers(db: Session, company: Company) -> list[dict[str, Any]]:
    """Títulos de vagas extraídos das páginas de carreiras já coletadas pelo crawler."""
    pages = db.scalars(select(WebsitePage).where(WebsitePage.company_id == company.id,
                                                 WebsitePage.page_type == "carreiras")).all()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for p in pages:
        candidates = list((p.headings or {}).get("h2", [])) + [
            re.sub(r"\s+", " ", line).strip() for line in re.split(r"[\n\.|]", p.text_excerpt or "")]
        for cand in candidates:
            if not (3 <= len(cand) <= 100) or not JOB_TITLE.search(_plain(cand)) or cand.lower() in seen:
                continue
            seen.add(cand.lower())
            category, base = classify_job(cand)
            slug = re.sub(r"[^a-z0-9]+", "-", _plain(cand)).strip("-")[:60]
            out.append({"kind": "vaga", "url": f"{p.url}#vaga-{slug}", "title": cand, "category": category,
                        "source": "pagina_carreiras", "relevance": base, "summary": JOB_NEUTRAL_NOTE})
            if len(out) >= MAX_JOBS:
                return out
    return out


def jobs_from_search(db: Session, company: Company) -> SourceResult:
    """Uma consulta DDGS. Erro vira 'falha de pesquisa' (não 'sem resultados')."""
    _throttle(db, "ddgs")
    started = time.monotonic()
    try:
        results = DDGS().text(SEARCH_QUERY.format(name=company.name), region="br-pt", max_results=8)
    except Exception as e:  # noqa: BLE001 — qualquer falha do provedor é falha de pesquisa
        record_usage(db, "ddgs", company_id=company.id, stage="signals", started=started)
        log.warning("falha na busca de vagas: %s", type(e).__name__)
        return SourceResult(FALHA, [])
    record_usage(db, "ddgs", company_id=company.id, stage="signals", status_code=200, started=started)
    items: list[dict[str, Any]] = []
    for r in results or []:
        title, href, body = r.get("title") or "", r.get("href") or "", r.get("body") or ""
        if not title or not href:
            continue
        sim = name_similarity(company.name, f"{title} {body}")
        if sim < NAME_MATCH_MIN:
            continue
        category, base = classify_job(title)
        items.append({"kind": "vaga", "url": href, "title": title[:500], "category": category,
                      "source": "busca_ddgs", "relevance": round(base * sim / 100, 3), "summary": JOB_NEUTRAL_NOTE})
    return SourceResult(OK if items else SEM_RESULTADOS, items[:8])


def upsert_signal(db: Session, company_id: Any, item: dict[str, Any]) -> CompanySignal:
    url = item["url"][:1000]
    row = db.scalar(select(CompanySignal).where(CompanySignal.company_id == company_id, CompanySignal.url == url))
    if row is None:
        row = CompanySignal(company_id=company_id, url=url)
        db.add(row)
    row.kind = item["kind"]
    row.category = item.get("category")
    row.title = item["title"][:500]
    row.summary = item.get("summary")
    row.source = str(item["source"])[:80] if item.get("source") else None
    row.published_at = item.get("published_at")
    row.relevance = float(item.get("relevance", 0.5))
    row.collected_at = datetime.now(UTC)
    return row
