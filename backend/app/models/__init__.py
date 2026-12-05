"""Importa todos os modelos para o metadata (Alembic/autogenerate)."""
from app.models.core import ApiCredential, AppSetting, AuditLog, User  # noqa: F401
from app.models.companies import (  # noqa: F401
    CnpjCandidate, Company, CompanyAddress, CompanyContact, CompanyIdentifier, CompanyProfile,
    CompanyScoreHistory, CompanySearchDemand, CompanySignal, CompanyStatusHistory, CompanyTechnology,
    DuplicateCandidate, Evidence, ImportBatch, ImportRawRecord, KeywordMetric, ManualInformation,
    SegmentReference, WebsitePage,
)
from app.models.processing import ApiUsage, HttpCache, RateLimitState, Task, TaskAttempt  # noqa: F401
from app.models.knowledge import (  # noqa: F401
    KnowledgeChunk, KnowledgeDocument, KnowledgeDocumentVersion, LearningExample, PromptVersion, StrategyRule,
)
from app.models.cases import Case, CaseMatch, CaseMetric, CommercialArgument, IcpCriterion, SheetSyncRun  # noqa: F401
from app.models.intelligence import IntelligenceReport, IntelligenceReview  # noqa: F401
