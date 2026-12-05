"""Estágio signals: notícias (Google News RSS), vagas da página de carreiras e busca de vagas (DDGS).

Falha de todas as fontes de pesquisa => StageState.falha (registrada). Zero resultados => concluída.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.enums import Stage, StageState
from app.models import Company, Task
from app.pipeline.registry import StageResult, stage
from app.services import signals as sig


@stage(Stage.signals)
def run(db: Session, company: Company, task: Task) -> StageResult:
    if not company.name:
        return StageResult(StageState.ignorada, "sem nome para pesquisa")

    news = sig.collect_news(db, company)
    for item in news.items:
        sig.upsert_signal(db, company.id, item)

    careers = sig.jobs_from_careers(db, company)
    search = sig.jobs_from_search(db, company)
    jobs = sorted(careers + search.items, key=lambda x: -x["relevance"])
    seen_urls: set[str] = set()
    kept: list[dict] = []
    for job in jobs:
        if job["url"] in seen_urls:
            continue
        seen_urls.add(job["url"])
        kept.append(job)
        if len(kept) >= sig.MAX_JOBS:
            break
    for job in kept:
        sig.upsert_signal(db, company.id, job)

    all_failed = news.status == sig.FALHA and search.status == sig.FALHA and not careers
    state = StageState.falha if all_failed else StageState.concluida
    data = {
        "noticias": {"status": news.status, "encontradas": len(news.items)},
        "vagas": {"carreiras": len(careers), "busca": search.status, "encontradas": len(kept)},
    }
    return StageResult(state, f"notícias: {news.status}; vagas: {len(kept)} ({search.status})", data=data)
