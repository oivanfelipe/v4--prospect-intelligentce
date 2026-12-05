"""Cases, indicadores, argumentos, ICP (espelho local do Google Sheets) e matching."""
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Computed, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models._base import Timestamps
from app.models.knowledge import TSV


class Case(Timestamps, Base):
    __tablename__ = "cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    case_code: Mapped[str] = mapped_column(String(40), unique=True)  # "ID do case" da planilha
    client_name: Mapped[str] = mapped_column(String(255))  # interno
    public_name: Mapped[str | None] = mapped_column(String(255))  # nome autorizado para divulgação
    website: Mapped[str | None] = mapped_column(String(500))
    segment: Mapped[str | None] = mapped_column(String(120), index=True)
    subsegment: Mapped[str | None] = mapped_column(String(120))
    business_model: Mapped[str | None] = mapped_column(String(10))
    products: Mapped[str | None] = mapped_column(Text)
    target_audience: Mapped[str | None] = mapped_column(Text)
    avg_ticket: Mapped[str | None] = mapped_column(String(60))
    sales_cycle: Mapped[str | None] = mapped_column(String(60))
    region: Mapped[str | None] = mapped_column(String(120))
    initial_scenario: Mapped[str | None] = mapped_column(Text)
    main_problem: Mapped[str | None] = mapped_column(Text)
    bottleneck: Mapped[str | None] = mapped_column(Text)
    objective: Mapped[str | None] = mapped_column(Text)
    strategy: Mapped[str | None] = mapped_column(Text)
    v4_solutions: Mapped[list[str]] = mapped_column(JSONB, default=list)
    channels: Mapped[list[str]] = mapped_column(JSONB, default=list)
    period: Mapped[str | None] = mapped_column(String(60))
    executive_summary: Mapped[str | None] = mapped_column(Text)
    commercial_argument: Mapped[str | None] = mapped_column(Text)
    evidence_url: Mapped[str | None] = mapped_column(String(1000))
    disclosure_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    owner: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20), default="ativo")  # ativo|inativo|rascunho
    sheet_updated_at: Mapped[date | None] = mapped_column(Date)
    is_fictitious: Mapped[bool] = mapped_column(Boolean, default=False)
    validation_errors: Mapped[list[str]] = mapped_column(JSONB, default=list)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(TSV.format(col="coalesce(segment,'') || ' ' || coalesce(subsegment,'') || ' ' || coalesce(main_problem,'') "
                              "|| ' ' || coalesce(bottleneck,'') || ' ' || coalesce(strategy,'') || ' ' || coalesce(products,'')"),
                 persisted=True),
    )
    __table_args__ = (Index("ix_cases_tsv", "tsv", postgresql_using="gin"),)


class CaseMetric(Base):
    __tablename__ = "case_metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    metric_code: Mapped[str] = mapped_column(String(40), unique=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(30))  # aquisicao|qualificacao|comercial|financeiro|ecommerce|retencao
    name: Mapped[str] = mapped_column(String(120))
    definition: Mapped[str | None] = mapped_column(Text)
    initial_value: Mapped[float | None] = mapped_column(Float)
    final_value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(20))  # R$ | % | un | x | dias
    initial_numerator: Mapped[float | None] = mapped_column(Float)
    initial_denominator: Mapped[float | None] = mapped_column(Float)
    final_numerator: Mapped[float | None] = mapped_column(Float)
    final_denominator: Mapped[float | None] = mapped_column(Float)
    initial_period: Mapped[str | None] = mapped_column(String(60))
    final_period: Mapped[str | None] = mapped_column(String(60))
    # calculados deterministicamente (nunca copiados da planilha)
    abs_change: Mapped[float | None] = mapped_column(Float)
    pct_change: Mapped[float | None] = mapped_column(Float)
    pp_change: Mapped[float | None] = mapped_column(Float)
    calc_notes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    source: Mapped[str | None] = mapped_column(String(255))
    evidence_url: Mapped[str | None] = mapped_column(String(1000))
    notes: Mapped[str | None] = mapped_column(Text)
    disclosure_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    validation_status: Mapped[str] = mapped_column(String(20), default="pendente")  # validado|pendente|invalido
    validation_errors: Mapped[list[str]] = mapped_column(JSONB, default=list)


class CommercialArgument(Timestamps, Base):
    __tablename__ = "commercial_arguments"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    trigger: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(String(60))
    business_problem: Mapped[str | None] = mapped_column(Text)
    hypothesis: Mapped[str | None] = mapped_column(Text)
    v4_solution: Mapped[str | None] = mapped_column(String(255))
    validation_question: Mapped[str | None] = mapped_column(Text)
    direction: Mapped[str | None] = mapped_column(Text)
    restrictions: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ativo")


class IcpCriterion(Timestamps, Base):
    __tablename__ = "icp_criteria"
    id: Mapped[int] = mapped_column(primary_key=True)
    criterion: Mapped[str] = mapped_column(String(120))
    category: Mapped[str | None] = mapped_column(String(60))
    condition: Mapped[str] = mapped_column(Text)
    weight: Mapped[float] = mapped_column(Float, default=1)
    eliminatory: Mapped[bool] = mapped_column(Boolean, default=False)
    priority: Mapped[str | None] = mapped_column(String(20))
    required_confidence: Mapped[str | None] = mapped_column(String(10))
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="ativo")


class SheetSyncRun(Base):
    __tablename__ = "sheet_sync_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default="running")
    stats: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # por aba: importados/alterados/invalidos
    errors: Mapped[list[str]] = mapped_column(JSONB, default=list)
    triggered_by: Mapped[str | None] = mapped_column(String(64))


class CaseMatch(Base):
    __tablename__ = "case_matches"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"))
    score: Mapped[float] = mapped_column(Float)
    breakdown: Mapped[dict[str, float]] = mapped_column(JSONB, default=dict)
    reason: Mapped[str | None] = mapped_column(Text)
    limitations: Mapped[str | None] = mapped_column(Text)
    rank: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("company_id", "case_id"),)
