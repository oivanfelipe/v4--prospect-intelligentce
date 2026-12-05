"""Cadastro, edição, informação manual e listagem de empresas.

Funções não fazem commit (quem chama — rota ou worker — comita).
"""
import re
import uuid
from typing import Any

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.orm import Session

from app.enums import ManualInfoKind, Stage, StageState
from app.models import (
    CnpjCandidate,
    Company,
    CompanyAddress,
    CompanyContact,
    CompanyIdentifier,
    CompanyProfile,
    CompanyTechnology,
    Evidence,
    ManualInformation,
)
from app.pipeline import orchestrator
from app.services import normalize as nz
from app.services.audit import audit

MANUAL_CATEGORIES = ("faturamento", "ticket", "equipe", "midia", "contexto", "dor", "expansao", "crm", "outro")
BUSINESS_MODELS = ("B2B", "B2C", "B2B2C")
_EDITABLE_TEXT = ("name", "legal_name", "segment", "subsegment", "notes")
_ALLOWED_SORTS = ("score", "-score", "priority", "-priority", "ticket", "-ticket", "updated_at", "name",
                  "processing_priority", "-processing_priority")

_MONEY_TAIL = r"(?:milhoes|milhao|mil|mi|bilhoes|bilhao|bi|k|m)"
_MONEY_PATTERN = (r"(r\$\s*\d[\d.,]*(?:\s*" + _MONEY_TAIL + r"\b)?"
                  r"|\d[\d.,]*\s*" + _MONEY_TAIL + r"\b)")
_REVENUE_RE = re.compile(r"(?:faturament\w*|faturando|fatura|receita)[^.;\n]{0,60}?" + _MONEY_PATTERN)
_TICKET_RE = re.compile(r"ticket(?:\s+medio)?[^.;\n]{0,25}?" + _MONEY_PATTERN)
_SALES_TEAM_RES = (
    re.compile(r"(\d+)\s*(?:vendedor\w*|consultor\w*|representante\w*|sdrs?|closers?)\b"),
    re.compile(r"equipe\s+(?:comercial\s+)?(?:de|com)\s+(\d+)\b"),
)


# ---------------------------------------------------------------- helpers
def _uid(user) -> str | None:
    uid = getattr(user, "id", None)
    return str(uid) if uid is not None else None


def identify_done(company: Company) -> bool:
    return (company.stage_states or {}).get(Stage.identify.value, {}).get("state") == StageState.concluida.value


def _brl(value: float) -> str:
    return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def monthly_from(value: float, period: str | None) -> float:
    """Converte faturamento anual em mensal (/12). Mensal ou período desconhecido ⇒ valor como informado."""
    return round(value / 12, 2) if period == "anual" else float(value)


def extract_structured(category: str, text: str) -> dict[str, Any]:
    """Extração determinística de números citados em informações manuais. Só registra o que o texto diz."""
    t = nz.strip_accents(text).lower()
    out: dict[str, Any] = {}
    m = _REVENUE_RE.search(t)
    if m:
        value = nz.parse_money(m.group(1))
        if value is not None:
            period = nz.detect_money_period(t)
            out["monthly_revenue"] = monthly_from(value, period)
            out["revenue_period"] = period or "padrao"
            out["original_value"] = value
    m = _TICKET_RE.search(t)
    if m:
        value = nz.parse_money(m.group(1))
        if value is not None:
            out["avg_ticket"] = value
    for rx in _SALES_TEAM_RES:
        m = rx.search(t)
        if m:
            out["sales_team"] = int(m.group(1))
            break
    return out


def _add_identifier(db: Session, company: Company, kind: str, value: str | None, source: str,
                    primary: bool = False) -> bool:
    if not value:
        return False
    exists_already = db.scalar(select(CompanyIdentifier.id).where(
        CompanyIdentifier.company_id == company.id, CompanyIdentifier.kind == kind,
        CompanyIdentifier.value == value))
    if exists_already is not None:
        return False
    db.add(CompanyIdentifier(company_id=company.id, kind=kind, value=value[:255], is_primary=primary,
                             source=source[:60]))
    db.flush()
    return True


def sync_identifiers(db: Session, company: Company, n: dict[str, Any], source: str) -> None:
    _add_identifier(db, company, "cnpj", n.get("cnpj"), source, primary=True)
    _add_identifier(db, company, "domain", n.get("domain"), source, primary=True)
    for i, phone in enumerate(_phones(n)):
        _add_identifier(db, company, "phone", phone, source, primary=(i == 0))
    for email in n.get("emails") or ([n["email"]] if n.get("email") else []):
        _add_identifier(db, company, "email", email, source)
    for key in {nz.name_key(n.get("name")), nz.name_key(n.get("legal_name"))} - {None}:
        _add_identifier(db, company, "name_key", key, source)


def _phones(n: dict[str, Any]) -> list[str]:
    phones = list(n.get("phones") or [])
    if n.get("phone") and n["phone"] not in phones:
        phones.insert(0, n["phone"])
    return phones


def record_evidence(db: Session, company: Company, n: dict[str, Any], *, source_type: str, stage: str,
                    method: str, confidence: float) -> None:
    fields = [
        ("nome", n.get("name")), ("razao_social", n.get("legal_name")), ("cnpj", n.get("cnpj")),
        ("dominio", n.get("domain")), ("site", n.get("website")), ("telefone", _phones(n) or None),
        ("email", n.get("emails") or None), ("cidade", n.get("city")), ("uf", n.get("state")),
        ("segmento", n.get("segment")), ("funcionarios", n.get("employees")), ("endereco", n.get("address")),
        ("responsavel", n.get("contact_name")),
    ]
    for field, value in fields:
        if value not in (None, "", []):
            db.add(Evidence(company_id=company.id, stage=stage, field=field, value=value, source_type=source_type,
                            method=method, confidence=confidence))
    db.flush()


def _ensure_address(db: Session, company: Company, n: dict[str, Any], source: str) -> None:
    if not (n.get("address") or n.get("city") or n.get("state")):
        return
    has = db.scalar(select(CompanyAddress.id).where(CompanyAddress.company_id == company.id))
    if has is None:
        db.add(CompanyAddress(company_id=company.id, street=n["address"][:255] if n.get("address") else None,
                              city=n.get("city"), state=n.get("state"), source=source))
        db.flush()


def _ensure_contact(db: Session, company: Company, n: dict[str, Any], source: str) -> None:
    name = n.get("contact_name")
    if not name:
        return
    has = db.scalar(select(CompanyContact.id).where(CompanyContact.company_id == company.id,
                                                    CompanyContact.name == name))
    if has is None:
        emails = n.get("emails") or []
        phones = _phones(n)
        db.add(CompanyContact(company_id=company.id, name=name[:255], email=emails[0] if emails else None,
                              phone=phones[0] if phones else None, source=source))
        db.flush()


def build_company(db: Session, n: dict[str, Any], *, user, origin: str, origin_detail: str | None,
                  source_type: str, stage: str, method: str, confidence: float) -> Company:
    """Cria Company + perfil + identificadores + endereço + contato + evidências a partir de uma linha normalizada."""
    name = n.get("name") or n.get("legal_name") or n.get("domain") or (
        nz.format_cnpj(n["cnpj"]) if n.get("cnpj") else None)
    if not name:
        raise ValueError("Informe nome, razão social, CNPJ ou site")
    company = Company(
        name=name[:255], legal_name=n.get("legal_name"), cnpj=n.get("cnpj"), domain=n.get("domain"),
        website=n.get("website"), phone=(_phones(n) or [None])[0], city=n.get("city"), state=n.get("state"),
        segment=n.get("segment"), origin=origin, origin_detail=origin_detail, notes=n.get("notes"),
        processing_status="normalizada", created_by=getattr(user, "id", None),
    )
    company.profile = CompanyProfile()
    db.add(company)
    db.flush()
    source = source_type
    sync_identifiers(db, company, n, source)
    _ensure_address(db, company, n, source)
    _ensure_contact(db, company, n, source)
    record_evidence(db, company, n, source_type=source_type, stage=stage, method=method, confidence=confidence)
    return company


def fill_empty_fields(db: Session, company: Company, n: dict[str, Any], source: str) -> None:
    """Preenche SOMENTE campos vazios da empresa existente. Nunca sobrescreve."""
    if not company.cnpj and n.get("cnpj"):
        company.cnpj = n["cnpj"]
    if not company.legal_name and n.get("legal_name"):
        company.legal_name = n["legal_name"]
    if not company.domain and n.get("domain"):
        company.domain = n["domain"]
    if not company.website and n.get("website"):
        company.website = n["website"]
    if not company.phone and _phones(n):
        company.phone = _phones(n)[0]
    if not company.city and n.get("city"):
        company.city = n["city"]
    if not company.state and n.get("state"):
        company.state = n["state"]
    if not company.segment and n.get("segment"):
        company.segment = n["segment"]
    if not company.notes and n.get("notes"):
        company.notes = n["notes"]
    sync_identifiers(db, company, n, source)
    _ensure_address(db, company, n, source)
    _ensure_contact(db, company, n, source)
    db.flush()


def _validate_business_model(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    if value not in BUSINESS_MODELS:
        raise ValueError(f"Modelo de negócio inválido: {value}")
    return value


# ---------------------------------------------------------------- cadastro individual
def create_company(db: Session, data: dict[str, Any], user, *, origin: str = "manual") -> Company:
    """Cadastro individual. Valida como uma linha de importação; erro de validação ⇒ ValueError."""
    from app.services.importer import has_identity, normalize_row

    raw = {k: v for k, v in data.items() if v is not None and k not in ("subsegment", "business_model")}
    n, errors = normalize_row(raw, {k: k for k in raw})
    if errors:
        raise ValueError("; ".join(errors))
    if not has_identity(n):
        raise ValueError("Informe nome, razão social, CNPJ válido ou site")
    company = build_company(db, n, user=user, origin=origin, origin_detail=None, source_type="manual",
                            stage="cadastro", method="cadastro_manual", confidence=0.8)
    company.subsegment = data.get("subsegment")
    company.business_model = _validate_business_model(data.get("business_model"))
    audit(db, "company.create", actor_id=getattr(user, "id", None), entity="company", entity_id=company.id,
          origin=origin)
    db.flush()
    return company


def update_company(db: Session, company: Company, patch: dict[str, Any], user) -> Company:
    """Edição de campos básicos. Campos enviados (exclude_unset) são validados e gravam Evidence manual."""
    from app.services.importer import normalize_row

    changed: list[str] = []
    if "business_model" in patch:
        company.business_model = _validate_business_model(patch["business_model"])
        changed.append("business_model")
    for key in _EDITABLE_TEXT:
        if key in patch:
            if key == "notes":
                value = (patch[key] or "").strip() or None
            else:
                value = nz.normalize_name(patch[key])
            setattr(company, key, value)
            changed.append(key)
    if any(k in patch for k in ("website", "phone", "city", "state", "cnpj")):
        keys = {k: patch[k] for k in ("website", "phone", "cnpj", "city", "state") if k in patch}
        n, errors = normalize_row(keys, {k: k for k in keys})
        if errors:
            raise ValueError("; ".join(errors))
        if keys.get("cnpj"):
            if n.get("cnpj") is None:
                raise ValueError("CNPJ inválido")
            other = db.scalar(select(Company.id).where(Company.cnpj == n["cnpj"], Company.id != company.id,
                                                       Company.merged_into_id.is_(None)))
            if other is not None:
                raise ValueError(f"CNPJ já cadastrado na empresa {other}")
            company.cnpj = n["cnpj"]
            _add_identifier(db, company, "cnpj", n["cnpj"], "manual", primary=True)
            changed.append("cnpj")
        if "website" in keys:
            company.website = n.get("website")
            company.domain = n.get("domain")
            _add_identifier(db, company, "domain", n.get("domain"), "manual", primary=True)
            changed.append("website")
        if "phone" in keys:
            company.phone = (n.get("phones") or [None])[0]
            for phone in n.get("phones") or []:
                _add_identifier(db, company, "phone", phone, "manual")
            changed.append("phone")
        if "city" in keys:
            company.city = n.get("city")
            changed.append("city")
        if "state" in keys:
            company.state = n.get("state")
            changed.append("state")
    for field in changed:
        db.add(Evidence(company_id=company.id, stage="cadastro", field=f"manual:{field}",
                        value=_jsonable(getattr(company, field, None)), source_type="manual",
                        method="edicao_manual", confidence=1.0))
    audit(db, "company.update", actor_id=getattr(user, "id", None), entity="company", entity_id=company.id,
          fields=sorted(changed))
    db.flush()
    return company


def _jsonable(value: Any) -> Any:
    return value if isinstance(value, str | int | float | bool) or value is None else str(value)


# ---------------------------------------------------------------- informação manual
def add_manual_info(db: Session, company: Company, data: dict[str, Any], user) -> ManualInformation:
    category = data.get("category")
    if category not in MANUAL_CATEGORIES:
        raise ValueError(f"Categoria inválida: {category}")
    content = (data.get("content") or "").strip()
    if not content:
        raise ValueError("Conteúdo obrigatório")
    structured = extract_structured(category, content)
    structured.update(data.get("structured") or {})
    kind = data.get("kind") or ManualInfoKind.relato.value
    info = ManualInformation(
        company_id=company.id, category=category, content=content, kind=ManualInfoKind(kind).value,
        source=data.get("source"), info_date=data.get("info_date"), confidence=data.get("confidence") or "media",
        evidence_url=data.get("evidence_url"), classification=data.get("classification") or "interno",
        external_use_allowed=bool(data.get("external_use_allowed", False)),
        ai_use_allowed=bool(data.get("ai_use_allowed", True)), structured=structured, is_verified=False,
        created_by=getattr(user, "id", None),
    )
    db.add(info)
    db.flush()
    db.add(Evidence(company_id=company.id, stage="manual", field=f"manual:{category}",
                    value=structured or {"texto": content[:500]}, source_type="manual",
                    source_url=data.get("evidence_url"), method="relato_manual", excerpt=content[:500],
                    confidence=0.6))
    audit(db, "company.manual_info.create", actor_id=getattr(user, "id", None), entity="company",
          entity_id=company.id, category=category, info_id=info.id)
    db.flush()
    if identify_done(company):
        orchestrator.request_reprocess(
            db, company, orchestrator.REPROCESS_MAP.get(category, orchestrator.REPROCESS_MAP["default"]),
            requested_by=_uid(user))
    return info


def update_manual_info(db: Session, company: Company, info: ManualInformation, data: dict[str, Any], user,
                       ) -> ManualInformation:
    """Edita uma informação manual. Informação verificada só pode ser alterada por administrador."""
    is_admin = getattr(user, "role", None) == "admin"
    touches_content = any(k in data for k in ("content", "category", "structured"))
    if info.is_verified and touches_content and not is_admin:
        raise PermissionError("Informação verificada: somente administrador pode alterá-la")
    if "is_verified" in data and not is_admin:
        raise PermissionError("Somente administrador pode marcar informação como verificada")
    for key in ("source", "info_date", "confidence", "evidence_url", "classification", "external_use_allowed",
                "ai_use_allowed", "is_verified", "active"):
        if key in data:
            setattr(info, key, data[key])
    if "content" in data:
        info.content = data["content"].strip()
    if "category" in data:
        if data["category"] not in MANUAL_CATEGORIES:
            raise ValueError(f"Categoria inválida: {data['category']}")
        info.category = data["category"]
    if touches_content:
        structured = extract_structured(info.category, info.content)
        structured.update(data.get("structured") or {})
        info.structured = structured
    if data.get("kind"):
        info.kind = ManualInfoKind(data["kind"]).value
    audit(db, "company.manual_info.update", actor_id=getattr(user, "id", None), entity="company",
          entity_id=company.id, info_id=info.id, fields=sorted(data.keys()))
    db.flush()
    if touches_content and identify_done(company):
        orchestrator.request_reprocess(
            db, company, orchestrator.REPROCESS_MAP.get(info.category, orchestrator.REPROCESS_MAP["default"]),
            requested_by=_uid(user))
    return info


# ---------------------------------------------------------------- CNPJ candidatos
def resolve_cnpj_candidate(db: Session, cand: CnpjCandidate, action: str, user) -> Company:
    company = db.get(Company, cand.company_id)
    if company is None:
        raise LookupError("Empresa não encontrada")
    if cand.status != "candidato":
        raise ValueError("Candidato já resolvido")
    if action == "reject":
        cand.status = "rejeitado"
        cand.reviewed_by = getattr(user, "id", None)
        audit(db, "cnpj_candidate.reject", actor_id=getattr(user, "id", None), entity="company",
              entity_id=company.id, cnpj=cand.cnpj)
        db.flush()
        return company
    if action != "accept":
        raise ValueError("Ação inválida")
    if company.cnpj and company.cnpj != cand.cnpj:
        raise ValueError("A empresa já possui outro CNPJ; altere pelo cadastro")
    other = db.scalar(select(Company.id).where(Company.cnpj == cand.cnpj, Company.id != company.id,
                                               Company.merged_into_id.is_(None)))
    if other is not None:
        raise ValueError(f"CNPJ já cadastrado na empresa {other}")
    company.cnpj = cand.cnpj
    cand.status = "aceito"
    cand.reviewed_by = getattr(user, "id", None)
    for rival in db.scalars(select(CnpjCandidate).where(CnpjCandidate.company_id == company.id,
                                                         CnpjCandidate.id != cand.id,
                                                         CnpjCandidate.status == "candidato")).all():
        rival.status = "rejeitado"
        rival.reviewed_by = getattr(user, "id", None)
    _add_identifier(db, company, "cnpj", cand.cnpj, "revisao_manual", primary=True)
    db.add(Evidence(company_id=company.id, stage="identify", field="cnpj", value=cand.cnpj, source_type="manual",
                    method="revisao_humana", confidence=1.0))
    audit(db, "cnpj_candidate.accept", actor_id=getattr(user, "id", None), entity="company", entity_id=company.id,
          cnpj=cand.cnpj)
    db.flush()
    orchestrator.request_reprocess(db, company, [Stage.qualify_financial], requested_by=_uid(user))
    return company


# ---------------------------------------------------------------- listagem
def _filters(q: Any, f: dict[str, Any]):
    text = (f.get("q") or "").strip()
    if text:
        digits = re.sub(r"\D", "", text)
        clauses = [Company.name.icontains(text, autoescape=True),
                   Company.legal_name.icontains(text, autoescape=True),
                   Company.domain.icontains(text, autoescape=True),
                   Company.city.icontains(text, autoescape=True),
                   Company.cnpj.icontains(text, autoescape=True)]
        if digits:
            normalized_phone = nz.normalize_phone(digits) if len(digits) >= 10 else None
            if normalized_phone:
                clauses.append(Company.phone == normalized_phone)
                clauses.append(exists().where(and_(CompanyIdentifier.company_id == Company.id,
                                                   CompanyIdentifier.kind == "phone",
                                                   CompanyIdentifier.value == normalized_phone)))
        q = q.where(or_(*clauses))
    simple = ("segment", "subsegment", "business_model", "financial_status", "ticket_potential", "origin",
              "processing_status", "qualification_status", "priority")
    for key in simple:
        if f.get(key):
            q = q.where(getattr(Company, key) == f[key])
    if f.get("state"):
        q = q.where(Company.state == f["state"].upper())
    if f.get("city"):
        q = q.where(Company.city.icontains(f["city"], autoescape=True))
    if f.get("maturity_min") is not None:
        q = q.where(Company.marketing_maturity >= f["maturity_min"])
    if f.get("maturity_max") is not None:
        q = q.where(Company.marketing_maturity <= f["maturity_max"])
    if f.get("score_min") is not None:
        q = q.where(Company.score >= f["score_min"])
    if f.get("score_max") is not None:
        q = q.where(Company.score <= f["score_max"])
    if f.get("completeness_min") is not None:
        q = q.where(Company.completeness >= f["completeness_min"])
    if f.get("tech"):
        q = q.where(exists().where(and_(CompanyTechnology.company_id == Company.id,
                                        CompanyTechnology.tech_key == f["tech"],
                                        CompanyTechnology.status == "detectada")))
    if f.get("has_cases") is not None:
        q = q.where(Company.cases_available > 0 if f["has_cases"] else Company.cases_available == 0)
    if f.get("has_manual") is not None:
        has = exists().where(and_(ManualInformation.company_id == Company.id, ManualInformation.active.is_(True)))
        q = q.where(has if f["has_manual"] else ~has)
    return q


def _order(sort: str | None):
    prio_rank = case({"A": 1, "B": 2, "C": 3, "D": 4}, value=Company.priority, else_=5)
    ticket_rank = case({"muito_alto": 1, "alto": 2, "medio": 3, "baixo": 4}, value=Company.ticket_potential,
                       else_=5)
    key = sort or "-processing_priority"
    if key not in _ALLOWED_SORTS:
        raise ValueError(f"Ordenação inválida: {sort}")
    desc = key.startswith("-")
    base = key.lstrip("-")
    if base == "score":
        return Company.score.desc().nulls_last() if desc else Company.score.asc().nulls_last()
    if base == "priority":
        return prio_rank.desc() if desc else prio_rank.asc()
    if base == "ticket":
        return ticket_rank.desc() if desc else ticket_rank.asc()
    if base == "updated_at":
        return Company.updated_at.desc() if not desc else Company.updated_at.asc()
    if base == "name":
        return Company.name.desc() if desc else Company.name.asc()
    return Company.processing_priority.asc() if not desc else Company.processing_priority.desc()


def list_companies(db: Session, filters: dict[str, Any], sort: str | None, page: int, page_size: int,
                   ) -> tuple[list[Company], int]:
    base = _filters(select(Company).where(Company.merged_into_id.is_(None)), filters)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(base.order_by(_order(sort), Company.id).offset((page - 1) * page_size)
                      .limit(page_size)).all()
    return list(rows), int(total)


def company_row_dicts(db: Session, companies: list[Company]) -> list[dict[str, Any]]:
    """Campos de CompanyRow para uma página, com consultas em lote (tecnologias e informações manuais)."""
    ids = [c.id for c in companies]
    techs: dict[uuid.UUID, list[str]] = {i: [] for i in ids}
    manual: set[uuid.UUID] = set()
    if ids:
        for cid, key in db.execute(select(CompanyTechnology.company_id, CompanyTechnology.tech_key).where(
                CompanyTechnology.company_id.in_(ids), CompanyTechnology.status == "detectada")).all():
            techs[cid].append(key)
        manual = set(db.scalars(select(ManualInformation.company_id).where(
            ManualInformation.company_id.in_(ids), ManualInformation.active.is_(True))).all())
    out = []
    for c in companies:
        out.append({
            "id": c.id, "name": c.name, "legal_name": c.legal_name, "cnpj": c.cnpj, "domain": c.domain,
            "website": c.website, "segment": c.segment, "subsegment": c.subsegment, "city": c.city,
            "state": c.state, "business_model": c.business_model, "financial_status": c.financial_status,
            "revenue_confirmed": c.revenue_confirmed, "ticket_potential": c.ticket_potential,
            "marketing_maturity": c.marketing_maturity, "primary_opportunity": c.primary_opportunity,
            "cases_available": c.cases_available, "score": c.score, "completeness": c.completeness,
            "confidence": c.confidence, "priority": c.priority, "priority_is_final": c.priority_is_final,
            "processing_priority": c.processing_priority, "manual_priority": c.manual_priority,
            "processing_status": c.processing_status, "qualification_status": c.qualification_status,
            "stage_states": c.stage_states or {}, "has_manual_info": c.id in manual,
            "techs_detected": sorted(techs.get(c.id, [])), "updated_at": c.updated_at,
        })
    return out


def company_detail_dict(db: Session, company: Company) -> dict[str, Any]:
    """Dossiê (CompanyDetail) exceto inteligência. Cases e relatórios são consultados diretamente."""
    from app.models import (
        Case,
        CaseMatch,
        CompanySearchDemand,
        CompanySignal,
        IntelligenceReport,
        KeywordMetric,
        WebsitePage,
    )
    row = company_row_dicts(db, [company])[0]
    cid = company.id
    profile = company.profile
    row.update({
        "origin": company.origin, "origin_detail": company.origin_detail, "notes": company.notes,
        "phone": company.phone,
        "profile": {k: (getattr(profile, k) or {}) for k in ("cadastral", "financial", "ticket", "marketing",
                                                            "business")} if profile else {},
        "score_breakdown": company.score_breakdown or {},
        "identifiers": [
            {"kind": i.kind, "value": i.value, "is_primary": i.is_primary, "source": i.source}
            for i in db.scalars(select(CompanyIdentifier).where(CompanyIdentifier.company_id == cid))],
        "contacts": [
            {"name": c.name, "role": c.role, "email": c.email, "phone": c.phone, "source": c.source}
            for c in db.scalars(select(CompanyContact).where(CompanyContact.company_id == cid))],
        "addresses": [
            {"street": a.street, "number": a.number, "district": a.district, "city": a.city, "state": a.state,
             "zip": a.zip, "source": a.source}
            for a in db.scalars(select(CompanyAddress).where(CompanyAddress.company_id == cid))],
        "technologies": [
            {"tech_key": t.tech_key, "name": t.name, "category": t.category, "status": t.status,
             "evidence": t.evidence, "page_url": t.page_url, "method": t.method, "confidence": t.confidence}
            for t in db.scalars(select(CompanyTechnology).where(CompanyTechnology.company_id == cid))],
        "signals": [
            {"kind": s.kind, "category": s.category, "title": s.title, "summary": s.summary, "url": s.url,
             "source": s.source, "location": s.location, "published_at": s.published_at, "relevance": s.relevance}
            for s in db.scalars(select(CompanySignal).where(CompanySignal.company_id == cid)
                                .order_by(CompanySignal.relevance.desc()).limit(50))],
        "search_demand": [
            {"keyword": k.keyword, "avg_monthly_searches": k.avg_monthly_searches, "range_low": k.range_low,
             "range_high": k.range_high, "competition": k.competition,
             "low_bid": (k.low_bid_micros / 1_000_000) if k.low_bid_micros is not None else None,
             "high_bid": (k.high_bid_micros / 1_000_000) if k.high_bid_micros is not None else None,
             "intent": d.intent}
            for d, k in db.execute(select(CompanySearchDemand, KeywordMetric).join(
                KeywordMetric, KeywordMetric.id == CompanySearchDemand.keyword_metric_id)
                .where(CompanySearchDemand.company_id == cid)).all()],
        "pages": [{"url": p.url, "page_type": p.page_type, "title": p.title}
                  for p in db.scalars(select(WebsitePage).where(WebsitePage.company_id == cid))],
        "evidence": [
            {"id": e.id, "stage": e.stage, "field": e.field, "value": e.value, "source_type": e.source_type,
             "source_url": e.source_url, "method": e.method, "confidence": e.confidence,
             "collected_at": e.collected_at, "superseded": e.superseded}
            for e in db.scalars(select(Evidence).where(Evidence.company_id == cid, Evidence.superseded.is_(False))
                                .order_by(Evidence.id.desc()).limit(200))],
        "manual_info": list(db.scalars(select(ManualInformation).where(
            ManualInformation.company_id == cid).order_by(ManualInformation.id.desc())).all()),
        "case_matches": [
            {"case_id": m.case_id, "public_name": c.public_name, "score": m.score, "reason": m.reason,
             "limitations": m.limitations, "metrics": []}
            for m, c in db.execute(select(CaseMatch, Case).join(Case, Case.id == CaseMatch.case_id)
                                   .where(CaseMatch.company_id == cid).order_by(CaseMatch.rank)).all()],
        "cnpj_candidates": [
            {"id": c.id, "cnpj": c.cnpj, "legal_name": c.legal_name, "confidence": c.confidence,
             "found_in": c.found_in, "status": c.status}
            for c in db.scalars(select(CnpjCandidate).where(CnpjCandidate.company_id == cid))],
        "current_report_id": db.scalar(select(IntelligenceReport.id).where(
            IntelligenceReport.company_id == cid, IntelligenceReport.is_current.is_(True))),
    })
    return row

