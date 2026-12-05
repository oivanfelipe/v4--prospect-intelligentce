"""Demanda de busca via Google Ads Keyword Planner (somente leitura). Volume de buscas, não de compradores.

- Sementes determinísticas a partir de produtos/serviços, segmento e cidade (máx. 15, sem variantes duplicadas).
- Cache em keyword_metrics por (keyword, geo, idioma) válido por cache.keyword_days; só termos ausentes ou
  vencidos geram chamada. No máximo 1 chamada por empresa (até 15 sementes por requisição).
- Geo: estado da empresa se houver mapeamento em `demand.uf_geo_targets` (admin); senão Brasil (2076).
  Um único geo por requisição: o Keyword Planner devolve volume agregado, então não se soma geos.
- Erro de cota (RESOURCE_EXHAUSTED) => QuotaExceeded (+1 h). Outros erros => DemandError (falha registrada).
"""
from __future__ import annotations

import logging
import math
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Company, CompanySearchDemand, KeywordMetric
from app.services.http import QuotaExceeded, record_usage
from app.services.normalize import strip_accents
from app.services.settings_store import get_setting

log = logging.getLogger(__name__)

BRAZIL_GEO = "geoTargetConstants/2076"
PT_LANGUAGE = "languageConstants/1014"
LANG_KEY = "1014"
MAX_SEEDS = 15
MAX_ASSOCIATED = 15
MAX_IDEAS_STORED = 100
MIN_SIMILARITY = 60  # token_set_ratio (0..100) mínimo para associar um termo às sementes
QUOTA_RETRY = timedelta(hours=1)
STOPWORDS = {"de", "da", "do", "das", "dos", "em", "para", "a", "o", "e", "um", "uma", "com", "por", "no", "na"}
GENERIC_PRODUCTS = {"contato", "sobre", "home", "inicio", "blog", "saiba mais", "clientes", "produtos", "servicos"}
RENT_RE = re.compile(r"aluguel|locacao|alugar|locar|\baluga\b")
INTENT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("transacional", re.compile(r"\b(comprar|compra|preco|precos|orcamento|orcamentos|contratar|contratacao|"
                                r"aluguel|locacao|loja|perto de mim|valor|cotacao|cotar|barato|barata)\b")),
    ("comercial", re.compile(r"\b(melhor|melhores|empresa de|empresas de|fornecedor|fornecedores|fabricante|"
                             r"fabricantes|distribuidor|distribuidora|top)\b")),
    ("informacional", re.compile(r"\b(o que e|como|porque|por que|quando|dicas|significado|tutorial|exemplos?|"
                                 r"passo a passo)\b")),
]
NOTE = "Volume de buscas mensais estimado. Não equivale a número de compradores nem a potencial de venda."


class DemandError(RuntimeError):
    """Erro não relacionado a cota na integração Google Ads (registrado como falha do estágio)."""


def is_configured() -> bool:
    s = get_settings()
    return bool(s.google_ads_config_file and s.google_ads_customer_id)


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(text or "")).lower().strip()


def normalize_keyword(text: str) -> str:
    """Chave de variantes: minúsculas, sem acento/pontuação, tokens ordenados, sem stopwords."""
    tokens = re.sub(r"[^a-z0-9 ]+", " ", _plain(text)).split()
    return " ".join(sorted({t for t in tokens if t not in STOPWORDS}))


def _clean_product(p: str) -> str | None:
    text = re.sub(r"\s+", " ", p or "").strip(" .,:;-|»").lower()
    if not (3 <= len(text) <= 60) or len(text.split()) > 6 or _plain(text) in GENERIC_PRODUCTS:
        return None
    return text


def build_seed_keywords(products: list[str], segment: str | None = None,
                        city: str | None = None) -> list[tuple[str, str]]:
    """Retorna [(termo, produto_base)], máx. MAX_SEEDS, sem duplicatas normalizadas."""
    bases = [b for b in (_clean_product(p) for p in products) if b]
    if not bases and segment and _clean_product(segment):
        bases = [_clean_product(segment)]  # type: ignore[list-item]
    if not bases:
        return []
    rent_bases = [b for b in bases if RENT_RE.search(_plain(b))]
    templates = ["{p} preço", "{p} orçamento", "comprar {p}", "contratar {p}", "empresa de {p}"]
    rent_templates = ["aluguel de {p}", "locação de {p}"]
    city_clean = _clean_product(city) if city else None
    plan: list[tuple[str, list[str]]] = [(t, bases) for t in templates]
    plan += [(t, rent_bases) for t in rent_templates]
    if city_clean:
        plan.append(("{p} " + city_clean, bases))
    seeds: list[tuple[str, str]] = []
    seen: set[str] = set()
    for tpl, targets in plan:
        for base in targets:
            kw = tpl.format(p=base)
            key = normalize_keyword(kw)
            if not key or key in seen:
                continue
            seen.add(key)
            seeds.append((kw, base))
            if len(seeds) >= MAX_SEEDS:
                return seeds
    return seeds


def classify_intent(keyword: str) -> str | None:
    plain = _plain(keyword)
    for name, rx in INTENT_RULES:
        if rx.search(plain):
            return name
    return None


def resolve_geo(db: Session, state: str | None) -> tuple[str, str]:
    """Retorna (geoTargetConstant, rótulo). Mapeamento UF -> id vem de `demand.uf_geo_targets` (vazio por padrão)."""
    mapping = get_setting(db, "demand.uf_geo_targets") or {}
    uf = (state or "").upper()
    if uf and mapping.get(uf):
        return f"geoTargetConstants/{int(mapping[uf])}", uf
    return BRAZIL_GEO, "Brasil"


# ------------------------------------------------------------------ cliente Google Ads (isolado para teste)
def _load_client() -> Any:
    from google.ads.googleads.client import GoogleAdsClient  # dependência opcional (extra "ads")

    return GoogleAdsClient.load_from_storage(get_settings().google_ads_config_file)


def _is_quota_error(ex: Exception) -> bool:
    text = str(ex)
    if "RESOURCE_EXHAUSTED" in text or "QUOTA_ERROR" in text:
        return True
    try:
        return any("RESOURCE_EXHAUSTED" in str(err.error_code) for err in ex.failure.errors)  # type: ignore[attr-defined]
    except AttributeError:
        return False


def _short_error(ex: Exception) -> str:
    try:
        return str(ex.failure.errors[0].message)[:200]  # type: ignore[attr-defined]
    except (AttributeError, IndexError):
        return type(ex).__name__


def extract_idea(idea: Any) -> dict[str, Any]:
    m = idea.keyword_idea_metrics
    monthly = [{"ano": v.year, "mes": getattr(v.month, "name", str(v.month)), "buscas": v.monthly_searches}
               for v in m.monthly_search_volumes]
    vols = [x["buscas"] for x in monthly if x["buscas"] is not None]
    return {
        "keyword": str(idea.text).lower(), "avg": int(m.avg_monthly_searches),
        "low": min(vols) if vols else None, "high": max(vols) if vols else None, "monthly": monthly,
        "competition": getattr(m.competition, "name", None), "competition_index": int(m.competition_index),
        "low_bid": int(m.low_top_of_page_bid_micros) or None, "high_bid": int(m.high_top_of_page_bid_micros) or None,
    }


def _call_keyword_planner(client: Any, seeds: list[str], geo: str) -> list[dict[str, Any]]:
    from google.ads.googleads.errors import GoogleAdsException  # dependência opcional (extra "ads")

    service = client.get_service("KeywordPlanIdeaService")
    request = client.get_type("GenerateKeywordIdeasRequest")
    request.customer_id = str(get_settings().google_ads_customer_id).replace("-", "")
    request.language = PT_LANGUAGE
    request.geo_target_constants.append(geo)
    request.keyword_plan_network = client.enums.KeywordPlanNetworkEnum.GOOGLE_SEARCH
    request.include_adult_keywords = False
    request.keyword_seed.keywords.extend(seeds[:20])
    try:
        return [extract_idea(i) for i in service.generate_keyword_ideas(request=request)]
    except GoogleAdsException as ex:
        if _is_quota_error(ex):
            raise QuotaExceeded("google_ads", datetime.now(UTC) + QUOTA_RETRY, "RESOURCE_EXHAUSTED") from ex
        raise DemandError(f"Google Ads: {_short_error(ex)}") from ex


def _fetch_ideas(db: Session, company: Company, seeds: list[str], geo: str) -> list[dict[str, Any]]:
    started = time.monotonic()
    try:
        client = _load_client()
    except Exception as e:
        raise DemandError(f"credenciais Google Ads indisponíveis ({type(e).__name__})") from e
    try:
        ideas = _call_keyword_planner(client, seeds, geo)
    except QuotaExceeded:
        record_usage(db, "google_ads", company_id=company.id, stage="demand", status_code=429, started=started)
        raise
    record_usage(db, "google_ads", company_id=company.id, stage="demand", status_code=200, started=started)
    return ideas


# ------------------------------------------------------------------ cache e associação
def _upsert_metric(db: Session, keyword: str, geo: str, data: dict[str, Any]) -> KeywordMetric:
    row = db.scalar(select(KeywordMetric).where(KeywordMetric.keyword == keyword[:255], KeywordMetric.geo == geo,
                                                KeywordMetric.language == LANG_KEY))
    if row is None:
        row = KeywordMetric(keyword=keyword[:255], geo=geo, language=LANG_KEY)
        db.add(row)
    row.avg_monthly_searches = data.get("avg")
    row.range_low, row.range_high = data.get("low"), data.get("high")
    row.monthly = data.get("monthly", [])
    row.competition, row.competition_index = data.get("competition"), data.get("competition_index")
    row.low_bid_micros, row.high_bid_micros = data.get("low_bid"), data.get("high_bid")
    row.source = "google_ads"
    row.fetched_at = datetime.now(UTC)
    return row


def _store_metrics(db: Session, ideas: list[dict[str, Any]], seeds: list[str], geo: str) -> None:
    rows: dict[str, dict[str, Any]] = {}
    for idea in sorted(ideas, key=lambda x: -(x.get("avg") or 0))[:MAX_IDEAS_STORED]:
        rows[idea["keyword"]] = idea
    for s in seeds:  # sementes sem resultado também entram no cache (evita consulta repetida)
        rows.setdefault(s.lower(), {})
    for kw, data in rows.items():
        _upsert_metric(db, kw, geo, data)
    db.flush()


def _summarize(top: list[tuple[float, KeywordMetric, str]], geo_label: str, api_calls: int,
               seeds: list[tuple[str, str]], cache_hits: int) -> dict[str, Any]:
    groups: dict[str, int | None] = {}
    for _rel, row, _product in top:
        key = normalize_keyword(row.keyword)
        vol = row.avg_monthly_searches
        if vol is None:
            groups.setdefault(key, None)
            continue
        groups[key] = max(vol, groups.get(key) or 0)
    known = [v for v in groups.values() if v is not None]
    total = sum(known) if known else None
    return {
        "geo": geo_label, "sementes": len(seeds), "consultas_api": api_calls, "cache_hits": cache_hits,
        "associadas": len(top), "grupos_variantes": len(groups), "demanda_total_estimada": total,
        "metodo": "soma do maior volume de cada grupo de variantes (sem stopwords)",
        "aviso": NOTE,
        "principais": [{"palavra_chave": r.keyword, "volume_medio": r.avg_monthly_searches,
                        "concorrencia": r.competition, "intencao": classify_intent(r.keyword)}
                       for _rel, r, _p in top[:5]],
        "consultado_em": datetime.now(UTC).isoformat(),
    }


def run_keyword_demand(db: Session, company: Company, seeds: list[tuple[str, str]]) -> dict[str, Any]:
    """Consulta (cache primeiro), associa termos à empresa e devolve o resumo de demanda."""
    geo, geo_label = resolve_geo(db, company.state)
    cutoff = datetime.now(UTC) - timedelta(days=float(get_setting(db, "cache.keyword_days")))
    seed_kws = [kw.lower() for kw, _ in seeds]

    def fresh_rows() -> list[KeywordMetric]:
        return list(db.scalars(select(KeywordMetric).where(
            KeywordMetric.geo == geo, KeywordMetric.language == LANG_KEY,
            KeywordMetric.fetched_at >= cutoff)).all())

    cached = {r.keyword for r in fresh_rows()}
    missing = [kw for kw in seed_kws if kw not in cached]
    api_calls = 0
    if missing:
        ideas = _fetch_ideas(db, company, missing, geo)
        api_calls = 1
        _store_metrics(db, ideas, missing, geo)
    rows = fresh_rows()

    scored: list[tuple[float, KeywordMetric, str]] = []
    for row in rows:
        rk = _plain(row.keyword)
        sim, product = max(((fuzz.token_set_ratio(rk, _plain(kw)), base) for kw, base in seeds),
                           default=(0, ""))
        if sim < MIN_SIMILARITY:
            continue
        vol = row.avg_monthly_searches or 0
        rel = round(0.6 * sim / 100 + 0.4 * min(1.0, math.log10(vol + 1) / 4), 3)
        scored.append((rel, row, product))
    scored.sort(key=lambda t: (-t[0], t[1].keyword))
    top = scored[:MAX_ASSOCIATED]

    db.execute(delete(CompanySearchDemand).where(CompanySearchDemand.company_id == company.id))
    for rel, row, product in top:
        db.add(CompanySearchDemand(company_id=company.id, keyword_metric_id=row.id, product=product[:255] or None,
                                   intent=classify_intent(row.keyword), relevance=rel))
    db.flush()
    return _summarize(top, geo_label, api_calls, seeds, cache_hits=len(seeds) - len(missing))
