"""Schemas das rotas de empresas, importação e duplicidades (contrato: docs/API.md)."""
import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field

from app.enums import ManualInfoKind
from app.schemas.common import ORM

ManualCategory = Literal["faturamento", "ticket", "equipe", "midia", "contexto", "dor", "expansao", "crm", "outro"]
BusinessModel = Literal["B2B", "B2C", "B2B2C"]
SortKey = Literal["score", "-score", "priority", "-priority", "ticket", "-ticket", "updated_at", "name",
                  "processing_priority", "-processing_priority"]


# ---------------------------------------------------------------- empresas
class CompanyRow(ORM):
    id: uuid.UUID
    name: str
    legal_name: str | None = None
    cnpj: str | None = None
    domain: str | None = None
    website: str | None = None
    segment: str | None = None
    subsegment: str | None = None
    city: str | None = None
    state: str | None = None
    business_model: str | None = None
    financial_status: str
    revenue_confirmed: bool
    ticket_potential: str
    marketing_maturity: int | None = None
    primary_opportunity: str | None = None
    cases_available: int
    score: float | None = None
    completeness: float
    confidence: str | None = None
    priority: str | None = None
    priority_is_final: bool
    processing_priority: float
    manual_priority: bool
    processing_status: str
    qualification_status: str
    stage_states: dict[str, Any] = Field(default_factory=dict)
    has_manual_info: bool = False
    techs_detected: list[str] = Field(default_factory=list)
    updated_at: datetime | None = None


class ProfileOut(BaseModel):
    cadastral: dict[str, Any] = Field(default_factory=dict)
    financial: dict[str, Any] = Field(default_factory=dict)
    ticket: dict[str, Any] = Field(default_factory=dict)
    marketing: dict[str, Any] = Field(default_factory=dict)
    business: dict[str, Any] = Field(default_factory=dict)


class IdentifierOut(BaseModel):
    kind: str
    value: str
    is_primary: bool = False
    source: str | None = None


class ContactOut(BaseModel):
    name: str | None = None
    role: str | None = None
    email: str | None = None
    phone: str | None = None
    source: str | None = None


class AddressOut(BaseModel):
    street: str | None = None
    number: str | None = None
    district: str | None = None
    city: str | None = None
    state: str | None = None
    zip: str | None = None
    source: str | None = None


class TechnologyOut(BaseModel):
    tech_key: str
    name: str
    category: str
    status: str
    evidence: str | None = None
    page_url: str | None = None
    method: str | None = None
    confidence: float | None = None


class SignalOut(BaseModel):
    kind: str
    category: str | None = None
    title: str
    summary: str | None = None
    url: str
    source: str | None = None
    location: str | None = None
    published_at: datetime | None = None
    relevance: float | None = None


class SearchDemandOut(BaseModel):
    keyword: str
    avg_monthly_searches: int | None = None
    range_low: int | None = None
    range_high: int | None = None
    competition: str | None = None
    low_bid: float | None = None
    high_bid: float | None = None
    intent: str | None = None


class PageOut(BaseModel):
    url: str
    page_type: str | None = None
    title: str | None = None


class EvidenceOut(BaseModel):
    id: int
    stage: str
    field: str
    value: Any = None
    source_type: str
    source_url: str | None = None
    method: str | None = None
    confidence: float
    collected_at: datetime | None = None
    superseded: bool = False


class ManualInfoOut(ORM):
    id: int
    category: str
    content: str
    kind: str
    source: str | None = None
    info_date: date | None = None
    confidence: str
    evidence_url: str | None = None
    classification: str
    external_use_allowed: bool
    ai_use_allowed: bool
    structured: dict[str, Any] = Field(default_factory=dict)
    is_verified: bool
    active: bool
    created_at: datetime | None = None


class CaseMatchOut(BaseModel):
    case_id: int
    public_name: str | None = None
    score: float
    reason: str | None = None
    limitations: str | None = None
    metrics: list[dict[str, Any]] = Field(default_factory=list)


class CnpjCandidateOut(ORM):
    id: int
    cnpj: str
    legal_name: str | None = None
    confidence: float
    found_in: list[str] = Field(default_factory=list)
    status: str


class CompanyDetail(CompanyRow):
    origin: str | None = None
    origin_detail: str | None = None
    notes: str | None = None
    phone: str | None = None
    profile: ProfileOut = Field(default_factory=ProfileOut)
    score_breakdown: dict[str, Any] = Field(default_factory=dict)
    identifiers: list[IdentifierOut] = Field(default_factory=list)
    contacts: list[ContactOut] = Field(default_factory=list)
    addresses: list[AddressOut] = Field(default_factory=list)
    technologies: list[TechnologyOut] = Field(default_factory=list)
    signals: list[SignalOut] = Field(default_factory=list)
    search_demand: list[SearchDemandOut] = Field(default_factory=list)
    pages: list[PageOut] = Field(default_factory=list)
    evidence: list[EvidenceOut] = Field(default_factory=list)
    manual_info: list[ManualInfoOut] = Field(default_factory=list)
    case_matches: list[CaseMatchOut] = Field(default_factory=list)
    cnpj_candidates: list[CnpjCandidateOut] = Field(default_factory=list)
    current_report_id: int | None = None


class CompanyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    legal_name: str | None = None
    cnpj: str | None = None
    website: str | None = None
    phone: str | None = None
    email: EmailStr | None = None
    city: str | None = None
    state: str | None = Field(default=None, max_length=30)
    segment: str | None = None
    subsegment: str | None = None
    business_model: BusinessModel | None = None
    employees: int | None = Field(default=None, ge=0)
    address: str | None = None
    contact_name: str | None = None
    notes: str | None = None


class CompanyCreateIn(CompanyCreate):
    start_enrichment: bool = False
    force: bool = False  # ignora 409 de CNPJ/domínio já existente


class CompanyPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=255)
    legal_name: str | None = None
    cnpj: str | None = None
    website: str | None = None
    phone: str | None = None
    city: str | None = None
    state: str | None = None
    segment: str | None = None
    subsegment: str | None = None
    business_model: BusinessModel | None = None
    notes: str | None = None


class ManualInfoIn(BaseModel):
    category: ManualCategory
    content: str = Field(min_length=3, max_length=4000)
    kind: ManualInfoKind = ManualInfoKind.relato
    source: str | None = Field(default=None, max_length=255)
    info_date: date | None = None
    confidence: Literal["alta", "media", "baixa"] = "media"
    evidence_url: str | None = Field(default=None, max_length=500)
    classification: Literal["interno", "confidencial", "autorizado_comercial", "publico"] = "interno"
    external_use_allowed: bool = False
    ai_use_allowed: bool = True
    structured: dict[str, Any] | None = None


class ManualInfoPatch(BaseModel):
    category: ManualCategory | None = None
    content: str | None = Field(default=None, min_length=3, max_length=4000)
    kind: ManualInfoKind | None = None
    source: str | None = Field(default=None, max_length=255)
    info_date: date | None = None
    confidence: Literal["alta", "media", "baixa"] | None = None
    evidence_url: str | None = Field(default=None, max_length=500)
    classification: Literal["interno", "confidencial", "autorizado_comercial", "publico"] | None = None
    external_use_allowed: bool | None = None
    ai_use_allowed: bool | None = None
    structured: dict[str, Any] | None = None
    is_verified: bool | None = None  # somente administrador
    active: bool | None = None


class ReprocessIn(BaseModel):
    stages: list[str] | None = None


class BulkEnrichIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class CnpjResolveIn(BaseModel):
    action: Literal["accept", "reject"]


# ---------------------------------------------------------------- duplicidades
class CompanySummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    cnpj: str | None = None
    domain: str | None = None
    city: str | None = None
    state: str | None = None
    processing_status: str | None = None


class DuplicateOut(BaseModel):
    id: int
    similarity: float
    reasons: list[str]
    status: str
    company_a: CompanySummaryOut
    company_b: CompanySummaryOut
    created_at: datetime | None = None


class DuplicateResolveIn(BaseModel):
    action: Literal["merge", "distinct"]
    keep_id: uuid.UUID | None = None


# ---------------------------------------------------------------- importação
class ImportUploadOut(BaseModel):
    batch_id: uuid.UUID
    headers: list[str]
    sheets: list[str] | None = None
    preview_rows: list[dict[str, str]]
    suggested_mapping: dict[str, str | None]
    fields: list[str]


class ImportConfirmIn(BaseModel):
    mapping: dict[str, str | None]
    start_enrichment: bool = False


class ImportStatsOut(BaseModel):
    imported: int
    matched_existing: int
    duplicates_flagged: int
    invalid: int


class ImportBatchOut(ORM):
    id: uuid.UUID
    filename: str
    file_type: str
    sheet_name: str | None = None
    origin_label: str | None = None
    status: str
    headers: list[str] = Field(default_factory=list)
    mapping: dict[str, str | None] = Field(default_factory=dict)
    total_rows: int
    imported_rows: int
    duplicate_rows: int
    invalid_rows: int
    created_at: datetime | None = None


class ImportRowOut(BaseModel):
    row_number: int
    status: str
    errors: list[str] = Field(default_factory=list)
    company_id: uuid.UUID | None = None
    raw: dict[str, Any] = Field(default_factory=dict)
    normalized: dict[str, Any] | None = None


class ImportDetailOut(ImportBatchOut):
    rows: list[ImportRowOut] = Field(default_factory=list)
