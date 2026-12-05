"""Importação, empresas, perfis, evidências, sinais e score."""
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models._base import Timestamps, uuid_pk


# ---------------------------------------------------------------- importação
class ImportBatch(Timestamps, Base):
    __tablename__ = "import_batches"
    id: Mapped[uuid.UUID] = uuid_pk()
    filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))  # csv | xlsx | xls | gsheet | manual
    sheet_name: Mapped[str | None] = mapped_column(String(120))
    origin_label: Mapped[str | None] = mapped_column(String(120))  # ex.: "Feira X 2026"
    headers: Mapped[list[str]] = mapped_column(JSONB, default=list)
    mapping: Mapped[dict[str, str | None]] = mapped_column(JSONB, default=dict)  # header -> campo padrão
    status: Mapped[str] = mapped_column(String(20), default="uploaded")  # uploaded|mapped|imported|failed
    total_rows: Mapped[int] = mapped_column(default=0)
    imported_rows: Mapped[int] = mapped_column(default=0)
    duplicate_rows: Mapped[int] = mapped_column(default=0)
    invalid_rows: Mapped[int] = mapped_column(default=0)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class ImportRawRecord(Base):
    """Linha original preservada integralmente."""
    __tablename__ = "import_raw_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), index=True)
    row_number: Mapped[int] = mapped_column(Integer)
    raw: Mapped[dict[str, Any]] = mapped_column(JSONB)
    normalized: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    company_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id", ondelete="SET NULL"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|created|matched|invalid|duplicate
    errors: Mapped[list[str]] = mapped_column(JSONB, default=list)


# ---------------------------------------------------------------- empresas
class Company(Timestamps, Base):
    __tablename__ = "companies"
    id: Mapped[uuid.UUID] = uuid_pk()
    name: Mapped[str] = mapped_column(String(255), index=True)  # nome fantasia / exibição
    legal_name: Mapped[str | None] = mapped_column(String(255))
    cnpj: Mapped[str | None] = mapped_column(String(14), index=True)  # 14 chars, sem máscara (aceita alfanumérico)
    domain: Mapped[str | None] = mapped_column(String(255), index=True)
    website: Mapped[str | None] = mapped_column(String(500))
    phone: Mapped[str | None] = mapped_column(String(20))  # principal, E.164 sem '+'
    city: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(2), index=True)
    segment: Mapped[str | None] = mapped_column(String(120), index=True)
    subsegment: Mapped[str | None] = mapped_column(String(120))
    business_model: Mapped[str | None] = mapped_column(String(10))  # B2B | B2C | B2B2C
    origin: Mapped[str | None] = mapped_column(String(60))  # lista | indicacao | evento | manual | pesquisa ...
    origin_detail: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("companies.id"))

    # estados (separados)
    processing_status: Mapped[str] = mapped_column(String(30), default="importada", index=True)
    qualification_status: Mapped[str] = mapped_column(String(30), default="pendente", index=True)
    stage_states: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # {stage: {state, at, error}}

    # qualificação (desnormalizado para a tabela operacional)
    financial_status: Mapped[str] = mapped_column(String(30), default="indeterminado", index=True)
    revenue_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    ticket_potential: Mapped[str] = mapped_column(String(20), default="indeterminado", index=True)
    marketing_maturity: Mapped[int | None] = mapped_column(Integer)  # 0..4
    primary_opportunity: Mapped[str | None] = mapped_column(Text)
    cases_available: Mapped[int] = mapped_column(Integer, default=0)

    # score
    score: Mapped[float | None] = mapped_column(Float, index=True)  # 0..100 normalizado nos critérios avaliados
    completeness: Mapped[float] = mapped_column(Float, default=0)  # 0..1
    confidence: Mapped[str | None] = mapped_column(String(10))
    priority: Mapped[str | None] = mapped_column(String(1), index=True)  # A..D
    priority_is_final: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_priority: Mapped[float] = mapped_column(Float, default=50, index=True)
    manual_priority: Mapped[bool] = mapped_column(Boolean, default=False)
    score_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))

    profile: Mapped["CompanyProfile"] = relationship(back_populates="company", uselist=False, cascade="all, delete-orphan")

    __table_args__ = (Index("ix_companies_legal_name", "legal_name"),)


class CompanyIdentifier(Base):
    """Identificadores normalizados para dedup (cnpj, domain, phone, email, name_key)."""
    __tablename__ = "company_identifiers"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(255))
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str | None] = mapped_column(String(60))
    __table_args__ = (
        UniqueConstraint("company_id", "kind", "value"),
        Index("ix_identifiers_kind_value", "kind", "value"),
    )


class CompanyContact(Timestamps, Base):
    """Contato profissional (minimização LGPD: só dados profissionais)."""
    __tablename__ = "company_contacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str | None] = mapped_column(String(255))
    role: Mapped[str | None] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(20))
    source: Mapped[str | None] = mapped_column(String(60))


class CompanyAddress(Base):
    __tablename__ = "company_addresses"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    street: Mapped[str | None] = mapped_column(String(255))
    number: Mapped[str | None] = mapped_column(String(30))
    district: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(2))
    zip: Mapped[str | None] = mapped_column(String(8))
    source: Mapped[str | None] = mapped_column(String(60))


class CompanyProfile(Timestamps, Base):
    """Perfil 1:1 consolidado: cadastral, financeiro, ticket, marketing, negócio."""
    __tablename__ = "company_profiles"
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True)
    cadastral: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # resposta normalizada BrasilAPI/MinhaReceita
    financial: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # {status, reasons[], signals{}, rule_version}
    ticket: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # {potential, reasons[], reference_id, prices[]}
    marketing: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # {level, reasons[], seo{}, pagespeed{}, ctas[]}
    business: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # {products[], audience, regions[], value_prop...}
    company: Mapped[Company] = relationship(back_populates="profile")


class CnpjCandidate(Timestamps, Base):
    __tablename__ = "cnpj_candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    cnpj: Mapped[str] = mapped_column(String(14))
    legal_name: Mapped[str | None] = mapped_column(String(255))
    confidence: Mapped[float] = mapped_column(Float, default=0)
    found_in: Mapped[list[str]] = mapped_column(JSONB, default=list)  # ex.: ["site:rodape", "busca:ddgs"]
    status: Mapped[str] = mapped_column(String(20), default="candidato")  # candidato|aceito|rejeitado
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("company_id", "cnpj"),)


class DuplicateCandidate(Timestamps, Base):
    __tablename__ = "duplicate_candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_a_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    company_b_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    similarity: Mapped[float] = mapped_column(Float)
    reasons: Mapped[list[str]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="pendente")
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    __table_args__ = (UniqueConstraint("company_a_id", "company_b_id"),)


class ManualInformation(Timestamps, Base):
    __tablename__ = "company_manual_information"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(40))  # faturamento|ticket|equipe|midia|contexto|dor|expansao|outro
    content: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="relato")  # enums.ManualInfoKind
    source: Mapped[str | None] = mapped_column(String(255))
    info_date: Mapped[date | None] = mapped_column(Date)
    confidence: Mapped[str] = mapped_column(String(10), default="media")
    evidence_url: Mapped[str | None] = mapped_column(String(500))
    classification: Mapped[str] = mapped_column(String(30), default="interno")  # enums.ContentClassification
    external_use_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_use_allowed: Mapped[bool] = mapped_column(Boolean, default=True)
    structured: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)  # ex.: {"monthly_revenue": 300000}
    is_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class Evidence(Base):
    """Toda afirmação coletada: o quê, de onde, como, quando, com que confiança."""
    __tablename__ = "evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(30))
    field: Mapped[str] = mapped_column(String(80))  # ex.: cnpj, porte, tech:gtm, produto
    value: Mapped[Any] = mapped_column(JSONB)
    source_type: Mapped[str] = mapped_column(String(30))  # brasilapi|site|busca|manual|planilha|google_ads|ia
    source_url: Mapped[str | None] = mapped_column(String(1000))
    method: Mapped[str | None] = mapped_column(String(80))
    excerpt: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    superseded: Mapped[bool] = mapped_column(Boolean, default=False)


class WebsitePage(Base):
    __tablename__ = "website_pages"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(1000))
    page_type: Mapped[str | None] = mapped_column(String(30))  # home|sobre|produtos|contato|carreiras|blog|privacidade...
    status_code: Mapped[int | None] = mapped_column(Integer)
    title: Mapped[str | None] = mapped_column(String(500))
    meta_description: Mapped[str | None] = mapped_column(Text)
    headings: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    text_excerpt: Mapped[str | None] = mapped_column(Text)  # limitado (~30k chars)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    method: Mapped[str] = mapped_column(String(20), default="http")  # http|browser


class CompanyTechnology(Base):
    __tablename__ = "company_technologies"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    tech_key: Mapped[str] = mapped_column(String(40), index=True)  # gtm|ga4|google_ads|meta_pixel|clarity|hotjar|rd_station|hubspot|whatsapp|...
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40))  # analytics|ads|crm|automacao|ecommerce|chat|cms
    status: Mapped[str] = mapped_column(String(20))  # enums.TechStatus
    evidence: Mapped[str | None] = mapped_column(Text)
    page_url: Mapped[str | None] = mapped_column(String(1000))
    method: Mapped[str | None] = mapped_column(String(30))  # html|dom|network
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("company_id", "tech_key"),)


class CompanySignal(Base):
    __tablename__ = "company_signals"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # noticia | vaga
    category: Mapped[str | None] = mapped_column(String(40))  # expansao|investimento|lancamento|lideranca|comercial|marketing...
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str] = mapped_column(String(1000))
    source: Mapped[str | None] = mapped_column(String(80))
    location: Mapped[str | None] = mapped_column(String(120))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    relevance: Mapped[float] = mapped_column(Float, default=0.5)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("company_id", "url"),)


class KeywordMetric(Base):
    """Cache reutilizável de métricas de palavra-chave (Keyword Planner)."""
    __tablename__ = "keyword_metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    keyword: Mapped[str] = mapped_column(String(255))
    geo: Mapped[str] = mapped_column(String(40))  # geoTargetConstants/2076 etc.
    language: Mapped[str] = mapped_column(String(10), default="1014")  # pt
    avg_monthly_searches: Mapped[int | None] = mapped_column(Integer)
    range_low: Mapped[int | None] = mapped_column(Integer)
    range_high: Mapped[int | None] = mapped_column(Integer)
    monthly: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    competition: Mapped[str | None] = mapped_column(String(20))
    competition_index: Mapped[int | None] = mapped_column(Integer)
    low_bid_micros: Mapped[int | None] = mapped_column(Numeric(18, 0))
    high_bid_micros: Mapped[int | None] = mapped_column(Numeric(18, 0))
    source: Mapped[str] = mapped_column(String(30), default="google_ads")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("keyword", "geo", "language"),)


class CompanySearchDemand(Base):
    __tablename__ = "company_search_demand"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    keyword_metric_id: Mapped[int] = mapped_column(ForeignKey("keyword_metrics.id", ondelete="CASCADE"))
    product: Mapped[str | None] = mapped_column(String(255))
    intent: Mapped[str | None] = mapped_column(String(30))  # transacional|comercial|informacional
    relevance: Mapped[float] = mapped_column(Float, default=0.5)
    __table_args__ = (UniqueConstraint("company_id", "keyword_metric_id"),)


class CompanyScoreHistory(Base):
    __tablename__ = "company_score_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    score: Mapped[float | None] = mapped_column(Float)
    completeness: Mapped[float] = mapped_column(Float)
    priority: Mapped[str | None] = mapped_column(String(1))
    breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB)
    weights_version: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(String(120))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CompanyStatusHistory(Base):
    __tablename__ = "company_status_history"
    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str | None] = mapped_column(String(60))
    new_value: Mapped[str | None] = mapped_column(String(60))
    reason: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SegmentReference(Timestamps, Base):
    """Tabela administrativa de referência de ticket por segmento (também sincronizável da aba REFERÊNCIAS)."""
    __tablename__ = "segment_references"
    id: Mapped[int] = mapped_column(primary_key=True)
    segment: Mapped[str] = mapped_column(String(120), index=True)
    subsegment: Mapped[str | None] = mapped_column(String(120))
    business_model: Mapped[str | None] = mapped_column(String(10))
    keywords: Mapped[list[str]] = mapped_column(JSONB, default=list)  # termos para classificar por regra
    cnae_prefixes: Mapped[list[str]] = mapped_column(JSONB, default=list)
    ticket_potential: Mapped[str] = mapped_column(String(20))
    ticket_min: Mapped[float | None] = mapped_column(Float)
    ticket_max: Mapped[float | None] = mapped_column(Float)
    characteristics: Mapped[str | None] = mapped_column(Text)
    arguments: Mapped[str | None] = mapped_column(Text)
    solutions: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
