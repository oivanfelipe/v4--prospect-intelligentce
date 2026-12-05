"""Schemas da inteligência: saída estruturada da IA (IntelligenceOutput) e contrato de contexto externo v1.

Regras: campos com default seguro; listas e strings são CORTADAS (não rejeitadas) para caber nos limites;
confidence desconhecida vira "baixa". Nunca confiar em números/nomes que não estejam no contexto — isso é
verificado depois, em services/intelligence.py (pós-validação determinística).
"""
from __future__ import annotations

import json
import unicodedata
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field


def _none_str(v: Any) -> str:
    if v is None:
        return ""
    return v if isinstance(v, str) else str(v)


def _none_list(v: Any) -> Any:
    return [] if v is None else v


def _norm_confidence(v: Any) -> str:
    if isinstance(v, str):
        t = unicodedata.normalize("NFKD", v.strip().lower())
        t = "".join(c for c in t if not unicodedata.combining(c))
        if t in ("alta", "media", "baixa"):
            return t
    return "baixa"


def _none_obj(v: Any) -> Any:
    return {} if v is None else v


def Txt(max_len: int):  # noqa: N802 - alias de tipo
    """String cortada em max_len (None vira "")."""
    return Annotated[str, BeforeValidator(_none_str), AfterValidator(lambda s: s.strip()[:max_len])]


def Lst(item: Any, max_items: int):  # noqa: N802 - alias de tipo
    """Lista cortada em max_items (None vira [])."""
    return Annotated[list[item], BeforeValidator(_none_list), AfterValidator(lambda v: v[:max_items])]


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ----------------------------------------------------------------- saída da IA (estrutura 18.1)
class KeyEvidence(_Model):
    fact: Txt(400) = ""
    source: Txt(200) = ""


class Opportunity(_Model):
    title: Txt(200) = ""
    rationale: Txt(800) = ""
    evidence_refs: Lst(Txt(60), 8) = Field(default_factory=list)


class Hypothesis(_Model):
    hypothesis: Txt(400) = ""
    based_on: Txt(400) = ""
    how_to_validate: Txt(400) = ""


class QuantitativeItem(_Model):
    label: Txt(200) = ""
    value: Txt(120) = ""
    source: Txt(200) = ""


class RecommendedCase(_Model):
    case_code: Txt(40) = ""
    why: Txt(500) = ""
    how_to_use: Txt(500) = ""
    limitations: Txt(400) = ""


class ApplicableSolution(_Model):
    solution: Txt(200) = ""
    why: Txt(400) = ""


class IntelligenceOutput(_Model):
    company_summary: Txt(900) = ""
    business_model: Txt(400) = ""
    commercial_profile: Txt(600) = ""
    prioritization_reason: Txt(600) = ""
    key_evidence: Lst(KeyEvidence, 12) = Field(default_factory=list)
    primary_opportunity: Annotated[Opportunity, BeforeValidator(_none_obj)] = Field(default_factory=Opportunity)
    secondary_opportunities: Lst(Opportunity, 3) = Field(default_factory=list)
    hypotheses: Lst(Hypothesis, 5) = Field(default_factory=list)
    quantitative_data: Lst(QuantitativeItem, 10) = Field(default_factory=list)
    recommended_cases: Lst(RecommendedCase, 3) = Field(default_factory=list)
    applicable_solutions: Lst(ApplicableSolution, 6) = Field(default_factory=list)
    commercial_arguments: Lst(Txt(400), 6) = Field(default_factory=list)
    validation_questions: Lst(Txt(300), 6) = Field(default_factory=list)
    opening_direction: Txt(400) = ""
    suggested_opening: Txt(600) = ""
    unknown_information: Lst(Txt(300), 12) = Field(default_factory=list)
    restrictions: Lst(Txt(300), 10) = Field(default_factory=list)
    confidence: Annotated[Literal["alta", "media", "baixa"], BeforeValidator(_norm_confidence)] = "baixa"
    sources: Lst(Txt(200), 20) = Field(default_factory=list)


# ----------------------------------------------------------------- contrato externo v1 (seção 24.1)
class ExternalCompany(_Model):
    name: str
    legal_name: str | None = None
    cnpj: str | None = None
    website: str | None = None
    segment: str | None = None
    subsegment: str | None = None
    business_model: str | None = None
    products: list[str] = Field(default_factory=list)
    target_audience: str | None = None


class ExternalQualification(_Model):
    financial_status: str | None = None
    revenue_confirmed: bool = False
    ticket_potential: str | None = None
    marketing_maturity: int | None = None
    score: float | None = None
    priority: str | None = None
    completeness: float = 0.0
    confidence: str | None = None


class ExternalContext(_Model):
    schema_version: Literal["1.0"] = "1.0"
    company_id: str
    company: ExternalCompany
    qualification: ExternalQualification
    facts: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    marketing_technologies: list[dict[str, Any]] = Field(default_factory=list)
    search_demand: list[dict[str, Any]] = Field(default_factory=list)
    business_signals: list[dict[str, Any]] = Field(default_factory=list)
    authorized_manual_context: list[dict[str, Any]] = Field(default_factory=list)
    strategic_hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    primary_opportunity: dict[str, Any] | None = None
    secondary_opportunities: list[dict[str, Any]] = Field(default_factory=list)
    recommended_cases: list[dict[str, Any]] = Field(default_factory=list)
    applicable_solutions: list[dict[str, Any]] = Field(default_factory=list)
    commercial_arguments: list[str] = Field(default_factory=list)
    validation_questions: list[str] = Field(default_factory=list)
    opening_direction: str = ""
    suggested_opening: str = ""
    unknown_information: list[str] = Field(default_factory=list)
    restrictions: list[str] = Field(default_factory=list)
    review_status: str = "nao_revisada"
    generated_at: str
    knowledge_version: str | None = None
    prompt_version: str | None = None


def compact_schema(model: type[BaseModel]) -> str:
    """JSON Schema reduzido a um esqueleto de tipos (menos tokens que o schema completo)."""
    js = model.model_json_schema()
    defs = js.get("$defs", {})

    def conv(node: dict[str, Any], depth: int = 0) -> Any:
        if depth > 8:
            return "..."
        if "$ref" in node:
            return conv(defs[node["$ref"].split("/")[-1]], depth + 1)
        if "anyOf" in node:
            opts = [conv(x, depth + 1) for x in node["anyOf"] if x.get("type") != "null"]
            return opts[0] if len(opts) == 1 else "|".join(str(o) for o in opts)
        if "enum" in node:
            return "|".join(str(v) for v in node["enum"])
        t = node.get("type")
        if t == "object":
            return {k: conv(v, depth + 1) for k, v in node.get("properties", {}).items()}
        if t == "array":
            return [conv(node.get("items", {}), depth + 1)]
        return t or "any"

    return json.dumps(conv(js), ensure_ascii=False, separators=(",", ":"))
