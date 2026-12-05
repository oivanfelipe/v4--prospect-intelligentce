"""Fila persistente em PostgreSQL, tentativas, consumo de APIs e cache HTTP."""
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models._base import Timestamps


class Task(Timestamps, Base):
    """Uma tarefa = (empresa, estágio). Claim via SELECT ... FOR UPDATE SKIP LOCKED com lease."""
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(30))  # enums.Stage ou tarefas de sistema (sheets_sync, import...)
    status: Mapped[str] = mapped_column(String(20), default="queued")  # enums.TaskStatus
    priority: Mapped[float] = mapped_column(Float, default=50)  # maior = antes
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_by: Mapped[str | None] = mapped_column(String(80))
    input_hash: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_error: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str | None] = mapped_column(String(64))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_tasks_claim", "status", "run_after", "priority"),
        # no máximo uma tarefa ativa por (empresa, estágio) => idempotência de enfileiramento
        Index(
            "uq_tasks_active_company_stage", "company_id", "stage", unique=True,
            postgresql_where=text("status IN ('queued','running','waiting_quota')"),
        ),
    )


class TaskAttempt(Base):
    __tablename__ = "task_attempts"
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"), index=True)
    worker: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(20))  # ok|retry|failed|quota
    error: Mapped[str | None] = mapped_column(Text)
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class ApiUsage(Base):
    """Uma linha por chamada externa relevante (IA, Ads, PageSpeed, CNPJ, busca)."""
    __tablename__ = "api_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    provider: Mapped[str] = mapped_column(String(30), index=True)  # groq|brasilapi|minhareceita|ddgs|gnews|google_ads|pagespeed|sheets
    model: Mapped[str | None] = mapped_column(String(80))
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), index=True)
    stage: Mapped[str | None] = mapped_column(String(30))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    status_code: Mapped[int | None] = mapped_column(Integer)
    cached: Mapped[bool] = mapped_column(default=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class RateLimitState(Base):
    """Estado persistido do rate limiter por (provedor, modelo)."""
    __tablename__ = "rate_limit_state"
    key: Mapped[str] = mapped_column(String(120), primary_key=True)  # ex.: groq:openai/gpt-oss-120b
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    remaining_requests: Mapped[int | None] = mapped_column(Integer)
    remaining_tokens: Mapped[int | None] = mapped_column(Integer)
    learned_daily_tokens: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class HttpCache(Base):
    __tablename__ = "http_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)  # sha256(provider + url/params)
    provider: Mapped[str] = mapped_column(String(30), index=True)
    request: Mapped[str] = mapped_column(Text)
    status_code: Mapped[int | None] = mapped_column(Integer)
    body: Mapped[Any] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
