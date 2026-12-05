"""Google PageSpeed Insights (API v5, estratégia mobile). Opcional: sem chave, o módulo não roda.

Chave gratuita em settings.pagespeed_api_key (V4SI_PAGESPEED_API_KEY). Cota 429 => QuotaExceeded.
A chave nunca é gravada em cache, log ou evidência.
"""
from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.services.http import QuotaExceeded, cache_get, cache_put, record_usage

PSI_URL = "https://pagespeedonline.googleapis.com/pagespeedonline/v5/runPagespeed"
CACHE_DAYS = 30
TIMEOUT_S = 60.0
CACHE_KEY = "{url}|mobile|performance,seo"


def _next_quota_reset() -> datetime:
    """Cota diária do PageSpeed reinicia à meia-noite do Pacífico (~03:00 UTC)."""
    now = datetime.now(UTC)
    reset = now.replace(hour=3, minute=0, second=0, microsecond=0)
    return reset if reset > now else reset + timedelta(days=1)


def parse_pagespeed(data: dict[str, Any]) -> dict[str, Any]:
    lr = data.get("lighthouseResult") or {}
    cats = lr.get("categories") or {}
    audits = lr.get("audits") or {}

    def score(cat: str) -> int | None:
        v = (cats.get(cat) or {}).get("score")
        return round(v * 100) if isinstance(v, (int, float)) else None

    def num(audit: str) -> float | None:
        v = (audits.get(audit) or {}).get("numericValue")
        return float(v) if isinstance(v, (int, float)) else None

    return {
        "status": "analisado", "strategy": "mobile",
        "performance": score("performance"), "seo": score("seo"),
        "lcp_ms": num("largest-contentful-paint"), "cls": num("cumulative-layout-shift"),
        "tbt_ms": num("total-blocking-time"), "analisado_em": datetime.now(UTC).isoformat(),
    }


def run_pagespeed(db: Session, url: str, company_id: UUID | None) -> dict[str, Any] | None:
    """Retorna métricas (status='analisado'), dict de erro não cacheado, ou None sem chave configurada."""
    key_secret = get_settings().pagespeed_api_key
    if key_secret is None:
        return None
    cache_req = CACHE_KEY.format(url=url)
    cached = cache_get(db, "pagespeed", cache_req)
    if cached is not None:
        return cached
    params = [("url", url), ("strategy", "mobile"), ("category", "performance"), ("category", "seo"),
              ("key", key_secret.get_secret_value())]
    started = time.monotonic()
    try:
        resp = httpx.get(PSI_URL, params=params, timeout=TIMEOUT_S)
    except httpx.HTTPError as e:
        record_usage(db, "pagespeed", company_id=company_id, stage="website", started=started)
        return {"status": "erro", "detalhe": type(e).__name__}
    record_usage(db, "pagespeed", company_id=company_id, stage="website", status_code=resp.status_code,
                 started=started)
    if resp.status_code == 429:
        raise QuotaExceeded("pagespeed", _next_quota_reset(), "cota diária do PageSpeed")
    if resp.status_code != 200:
        return {"status": "erro", "codigo": resp.status_code}
    result = parse_pagespeed(resp.json())
    cache_put(db, "pagespeed", cache_req, result, days=CACHE_DAYS)
    db.flush()  # sem flush, a leitura seguinte da mesma transação não enxerga o cache
    return result
