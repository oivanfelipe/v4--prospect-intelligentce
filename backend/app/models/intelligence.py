"""Relatórios de inteligência versionados e avaliações do Laboratório."""
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class IntelligenceReport(Base):
    __tablename__ = "intelligence_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)  # schemas.intelligence.IntelligenceOutput
    context_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # ids de chunks/cases/exemplos usados
    model: Mapped[str | None] = mapped_column(String(80))
    prompt_version: Mapped[str | None] = mapped_column(String(40))
    knowledge_version: Mapped[str | None] = mapped_column(String(40))
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    review_status: Mapped[str] = mapped_column(String(20), default="nao_revisada")  # nao_revisada|em_revisao|aprovada|parcial|reprovada
    in_sample: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    sample_reason: Mapped[str | None] = mapped_column(String(60))
    parent_report_id: Mapped[int | None] = mapped_column(ForeignKey("intelligence_reports.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[str | None] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("company_id", "version"),)


class IntelligenceReview(Base):
    __tablename__ = "intelligence_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("intelligence_reports.id", ondelete="CASCADE"), index=True)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    dimensions: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)  # dimensão -> enums.ReviewVerdict
    overall: Mapped[str] = mapped_column(String(30))
    feedback: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # motivo, info_incorreta, argumento_melhor, resposta_ideal...
    derived_rule: Mapped[str | None] = mapped_column(Text)
    application_context: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
