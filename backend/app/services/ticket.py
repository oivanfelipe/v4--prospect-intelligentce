"""Potencial de ticket (muito_alto|alto|medio|baixo|indeterminado) por regras. Ver docs/SCORING.md.

Ordem:
  a) ticket médio informado manualmente (structured.avg_ticket) — vence as demais fontes;
  b) referência de segmento ativa (SegmentReference): segmento exato > prefixo CNAE principal > palavras-chave
     (RapidFuzz partial_ratio >= 90) em segmento, nome, CNAE e texto do site;
  c) heurística de modelo: termos de venda consultiva elevam um nível, termos de varejo de baixo valor reduzem.
Preços públicos (R$) encontrados no site são registrados como evidência; nunca viram ticket numérico.
"""
import re
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.enums import Stage, TicketPotential
from app.models import CompanyProfile, Evidence, ManualInformation, SegmentReference, WebsitePage
from app.models.companies import Company
from app.pipeline.orchestrator import set_status
from app.services.normalize import name_key, strip_accents
from app.services.settings_store import get_setting

RULE_VERSION = "ticket-1.0"
LEVELS = [TicketPotential.baixo.value, TicketPotential.medio.value, TicketPotential.alto.value,
          TicketPotential.muito_alto.value]
CONSULTIVO = ("orcamento", "solicite uma proposta", "fale com um consultor", "projetos", "contratos",
              "sob medida", "consultoria", "licitacao")
VAREJO = ("delivery", "cardapio", "promocao", "compre agora", "frete gratis", "carrinho")
PRICE_RE = re.compile(r"R\$\s?\d{1,3}(?:\.\d{3})*(?:,\d{2})?|R\$\s?\d+(?:,\d{2})?")
KEYWORD_MIN_LEN = 4
KEYWORD_THRESHOLD = 90


def _norm(text: str | None) -> str:
    return strip_accents(text or "").lower()


def _cnae_code(company: Company) -> str | None:
    cad = (company.profile.cadastral if company.profile else None) or {}
    code = re.sub(r"\D", "", str((cad.get("cnae_principal") or {}).get("codigo") or ""))
    return code or None


def _cnae_desc(company: Company) -> str:
    cad = (company.profile.cadastral if company.profile else None) or {}
    return str((cad.get("cnae_principal") or {}).get("descricao") or "")


def _site_text(db: Session, company: Company) -> str:
    pages = db.scalars(select(WebsitePage).where(WebsitePage.company_id == company.id)).all()
    parts = []
    for p in pages:
        parts.append(f"{p.title or ''} {p.meta_description or ''} {(p.text_excerpt or '')[:5000]}")
    return " ".join(parts)


def _active_refs(db: Session) -> list[SegmentReference]:
    return list(db.scalars(select(SegmentReference).where(SegmentReference.active.is_(True))
                           .order_by(SegmentReference.id)).all())


def find_reference(db: Session, company: Company, site_text: str | None = None) -> tuple[SegmentReference | None, str | None]:
    """Referência de segmento ativa para a empresa e o critério que casou (segmento|cnae|palavra_chave)."""
    refs = _active_refs(db)
    if not refs:
        return None, None
    seg_key = name_key(company.segment)
    if seg_key:
        for r in refs:
            if name_key(r.segment) == seg_key:
                return r, "segmento"
    code = _cnae_code(company)
    if code:
        matches = [r for r in refs if any(code.startswith(p) for p in (r.cnae_prefixes or []) if p)]
        if matches:
            best = max(matches, key=lambda r: max(len(p) for p in (r.cnae_prefixes or []) if code.startswith(p)))
            return best, "cnae"
    texts = " ".join([
        company.segment or "", company.subsegment or "", company.legal_name or company.name or "", _cnae_desc(company),
        site_text if site_text is not None else _site_text(db, company),
    ])
    text_norm = _norm(texts)[:40_000]
    best_ref, best_hits = None, 0
    for r in refs:
        hits = 0
        for kw in r.keywords or []:
            k = _norm(kw).strip()
            if len(k) >= KEYWORD_MIN_LEN and fuzz.partial_ratio(k, text_norm) >= KEYWORD_THRESHOLD:
                hits += 1
        if hits > best_hits:
            best_ref, best_hits = r, hits
    if best_ref is not None:
        return best_ref, "palavra_chave"
    return None, None


def _level_from_avg(value: float, thresholds: dict[str, float]) -> str:
    if value >= thresholds["muito_alto"]:
        return TicketPotential.muito_alto.value
    if value >= thresholds["alto"]:
        return TicketPotential.alto.value
    if value >= thresholds["medio"]:
        return TicketPotential.medio.value
    return TicketPotential.baixo.value


def _shift(level: str, steps: int) -> str:
    i = LEVELS.index(level) + steps
    return LEVELS[max(0, min(len(LEVELS) - 1, i))]


def _manual_avg_ticket(db: Session, company: Company) -> tuple[float, bool] | None:
    rows = db.scalars(select(ManualInformation).where(
        ManualInformation.company_id == company.id, ManualInformation.active.is_(True),
        ManualInformation.category == "ticket").order_by(ManualInformation.id.desc())).all()
    for r in rows:
        value = (r.structured or {}).get("avg_ticket")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value), bool(r.is_verified) or r.kind == "confirmada"
    return None


def _prices(db: Session, company: Company) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    pages = db.scalars(select(WebsitePage).where(WebsitePage.company_id == company.id)).all()
    for p in pages:
        for m in PRICE_RE.finditer(p.text_excerpt or ""):
            raw = m.group()
            num = raw.replace("R$", "").strip().replace(".", "").replace(",", ".")
            try:
                valor = float(num)
            except ValueError:
                continue
            ctx = (p.text_excerpt or "")[max(0, m.start() - 60): m.end() + 40]
            out.append({"texto": raw, "valor": valor, "pagina": p.url, "trecho": ctx})
            if len(out) >= 10:
                return out
    return out


def classify_ticket(db: Session, company: Company) -> dict[str, Any]:
    """Classifica e grava ticket_potential, profile.ticket e Evidence. Não faz commit."""
    db.flush()
    thresholds = get_setting(db, "ticket.avg_ticket_thresholds")
    site_text = _site_text(db, company)
    reasons: list[str] = []
    matched_by: str | None = None
    reference_id: int | None = None
    consult_hits = [t for t in CONSULTIVO if t in _norm(site_text)]
    retail_hits = [t for t in VAREJO if t in _norm(site_text)]
    prices = _prices(db, company)

    manual = _manual_avg_ticket(db, company)
    if manual:
        value, confirmed = manual
        potential = _level_from_avg(value, thresholds)
        matched_by = "manual"
        reasons.append(f"ticket médio informado manualmente: R$ {value:,.2f}"
                       + (" (confirmado)" if confirmed else " (sem confirmação)"))
    else:
        ref, matched_by = find_reference(db, company, site_text)
        if ref is not None:
            potential = ref.ticket_potential
            reference_id = ref.id
            # preenche segmento a partir da referência quando não há valor (nunca sobrescreve o informado)
            if not company.segment:
                company.segment = ref.segment
                if ref.subsegment and not company.subsegment:
                    company.subsegment = ref.subsegment
            if ref.business_model and not company.business_model:
                company.business_model = ref.business_model
            reasons.append(f"referência de segmento '{ref.segment}' ({matched_by})")
        else:
            potential = TicketPotential.indeterminado.value
            reasons.append("nenhuma referência de segmento compatível")
        if len(consult_hits) >= 2:
            if potential == TicketPotential.indeterminado.value:
                potential = TicketPotential.medio.value
            else:
                potential = _shift(potential, +1)
            reasons.append(f"termos de venda consultiva no site: {', '.join(consult_hits[:4])}")
        elif consult_hits:
            reasons.append(f"um termo de venda consultiva no site ({consult_hits[0]}): sem ajuste")
        if len(retail_hits) >= 2:
            if potential == TicketPotential.indeterminado.value:
                potential = TicketPotential.baixo.value
            else:
                potential = _shift(potential, -1)
            reasons.append(f"termos de varejo de baixo valor: {', '.join(retail_hits[:4])}")
        elif retail_hits:
            reasons.append(f"um termo de varejo ({retail_hits[0]}): sem ajuste")

    if prices:
        reasons.append(f"{len(prices)} preço(s) público(s) encontrado(s) no site (apenas evidência)")

    db.execute(delete(Evidence).where(Evidence.company_id == company.id, Evidence.stage == Stage.ticket.value))
    for pr in prices[:3]:
        db.add(Evidence(company_id=company.id, stage=Stage.ticket.value, field="preco_publico",
                        value={"texto": pr["texto"], "valor": pr["valor"]}, source_type="site", source_url=pr["pagina"],
                        method="regex R$", excerpt=pr["trecho"][:300], confidence=0.6, is_public=True))
    db.add(Evidence(company_id=company.id, stage=Stage.ticket.value, field="ticket",
                    value={"potential": potential, "matched_by": matched_by}, source_type="regra",
                    method=f"regra {RULE_VERSION}", confidence=0.7 if potential != "indeterminado" else 0.3,
                    excerpt="; ".join(reasons)[:1000]))

    set_status(db, company, "ticket_potential", potential, reason=f"ticket: {matched_by or 'sem regra'}")
    if company.profile is None:
        company.profile = CompanyProfile()
    result: dict[str, Any] = {
        "potential": potential, "reasons": reasons, "reference_id": reference_id, "matched_by": matched_by,
        "prices": prices, "rule_version": RULE_VERSION,
        "heuristica": {"consultivo": consult_hits, "varejo": retail_hits},
    }
    company.profile.ticket = result
    return result
