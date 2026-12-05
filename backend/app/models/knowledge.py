"""Base de conhecimento, instruções versionadas, regras estratégicas e aprendizado."""
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, Computed, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models._base import Timestamps, uuid_pk

TSV = "to_tsvector('portuguese'::regconfig, immutable_unaccent(coalesce({col}, '')))"


class KnowledgeDocument(Timestamps, Base):
    __tablename__ = "knowledge_documents"
    id: Mapped[uuid.UUID] = uuid_pk()
    title: Mapped[str] = mapped_column(String(255))
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    category: Mapped[str] = mapped_column(String(40), index=True)  # institucional|produtos|servicos|...
    classification: Mapped[str] = mapped_column(String(30), default="interno")
    source_url: Mapped[str | None] = mapped_column(String(1000))
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    file_type: Mapped[str] = mapped_column(String(10), default="md")
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    tags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class KnowledgeDocumentVersion(Base):
    __tablename__ = "knowledge_document_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)  # texto extraído (markdown)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    storage_path: Mapped[str | None] = mapped_column(String(500))
    sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    ordinal: Mapped[int] = mapped_column(Integer)
    heading: Mapped[str | None] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(Text)
    token_estimate: Mapped[int] = mapped_column(Integer, default=0)
    tsv: Mapped[Any] = mapped_column(TSVECTOR, Computed(TSV.format(col="coalesce(heading, '') || ' ' || text"), persisted=True))
    __table_args__ = (Index("ix_knowledge_chunks_tsv", "tsv", postgresql_using="gin"),)


class PromptVersion(Base):
    """Instruções globais versionadas (identidade, tom, regras). Apenas uma ativa por name."""
    __tablename__ = "prompt_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), index=True)  # global_instructions | intelligence_system ...
    version: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))


class StrategyRule(Timestamps, Base):
    __tablename__ = "strategy_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(255))
    rule: Mapped[str] = mapped_column(Text)
    context: Mapped[str | None] = mapped_column(Text)  # quando aplicar (segmento, maturidade...)
    segments: Mapped[list[str]] = mapped_column(JSONB, default=list)
    status: Mapped[str] = mapped_column(String(20), default="sugerida")  # sugerida|ativa|inativa
    origin: Mapped[str] = mapped_column(String(20), default="admin")  # admin|ia|feedback
    origin_review_id: Mapped[int | None] = mapped_column(ForeignKey("intelligence_reviews.id", ondelete="SET NULL"))
    approved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LearningExample(Timestamps, Base):
    __tablename__ = "learning_examples"
    id: Mapped[int] = mapped_column(primary_key=True)
    review_id: Mapped[int | None] = mapped_column(ForeignKey("intelligence_reviews.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(20))  # positivo | negativo_corrigido
    segment: Mapped[str | None] = mapped_column(String(120), index=True)
    dimension: Mapped[str | None] = mapped_column(String(40))
    situation: Mapped[str] = mapped_column(Text)  # resumo do contexto da empresa
    bad_output: Mapped[str | None] = mapped_column(Text)
    good_output: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed(TSV.format(col="coalesce(segment,'') || ' ' || situation || ' ' || good_output"), persisted=True)
    )
    __table_args__ = (Index("ix_learning_examples_tsv", "tsv", postgresql_using="gin"),)
