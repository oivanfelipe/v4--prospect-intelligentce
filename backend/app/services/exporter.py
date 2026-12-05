"""Exportação de empresas (CSV ';' em utf-8-sig, XLSX, JSON). Só dados autorizados para saída.

Abertura sugerida sai somente de relatório não reprovado. Campos de texto são neutralizados contra injeção de
fórmula em planilhas (prefixo "'" em valores que começam com = + - @).
"""
from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime
from typing import Any, Literal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Company, IntelligenceReport
from app.services import intelligence
from app.services.settings_store import get_setting

COLUMNS: list[tuple[str, str]] = [
    ("nome", "Nome"), ("razao_social", "Razão social"), ("cnpj", "CNPJ"), ("site", "Site"),
    ("segmento", "Segmento"), ("cidade", "Cidade"), ("uf", "UF"), ("elegibilidade", "Elegibilidade"),
    ("ticket", "Ticket"), ("maturidade", "Maturidade"), ("score", "Score"), ("prioridade", "Prioridade"),
    ("completude", "Completude"), ("confianca", "Confiança"), ("oportunidade_principal", "Oportunidade principal"),
    ("abertura_sugerida", "Abertura sugerida"), ("status", "Status"), ("atualizado_em", "Atualizado em"),
]
ExportFormat = Literal["csv", "xlsx", "json"]
MEDIA = {"csv": "text/csv; charset=utf-8", "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         "json": "application/json; charset=utf-8"}


class ExportError(ValueError):
    """Pedido de exportação inválido (ex.: acima do limite de linhas)."""


def _select_companies(db: Session, *, ids: list[uuid.UUID] | None, ready_only: bool, segment: str | None,
                      state: str | None, priority: str | None) -> list[Company]:
    stmt = select(Company).where(Company.merged_into_id.is_(None))
    if ids:
        stmt = stmt.where(Company.id.in_(ids))
    if ready_only:
        stmt = stmt.where(Company.processing_status == "pronta")
    if segment:
        stmt = stmt.where(Company.segment == segment)
    if state:
        stmt = stmt.where(Company.state == state.upper())
    if priority:
        stmt = stmt.where(Company.priority == priority)
    limit = int(get_setting(db, "export.max_rows"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    if total > limit:
        raise ExportError(f"exportação limitada a {limit} linhas ({total} encontradas): refine os filtros")
    return list(db.scalars(stmt.order_by(Company.name, Company.id)).all())


def _rows(db: Session, companies: list[Company]) -> list[dict[str, Any]]:
    ids = [c.id for c in companies]
    reports = {}
    if ids:
        reports = {r.company_id: r for r in db.scalars(select(IntelligenceReport).where(
            IntelligenceReport.company_id.in_(ids), IntelligenceReport.is_current.is_(True)))}
    out: list[dict[str, Any]] = []
    for c in companies:
        rep = reports.get(c.id)
        content = rep.content if rep else {}
        reprovada = bool(rep and rep.review_status == "reprovada")
        opening = "" if (rep is None or reprovada) else (content.get("suggested_opening") or "")
        primary = content.get("primary_opportunity") or {}
        out.append({
            "nome": c.name, "razao_social": c.legal_name, "cnpj": c.cnpj, "site": c.website, "segmento": c.segment,
            "cidade": c.city, "uf": c.state, "elegibilidade": c.financial_status, "ticket": c.ticket_potential,
            "maturidade": c.marketing_maturity, "score": round(c.score, 1) if c.score is not None else None,
            "prioridade": c.priority, "completude": round(c.completeness or 0, 2), "confianca": c.confidence,
            "oportunidade_principal": primary.get("title") or c.primary_opportunity,
            "abertura_sugerida": opening, "status": c.processing_status,
            "atualizado_em": c.updated_at.isoformat() if c.updated_at else None,
        })
    return out


def _safe(value: Any) -> Any:
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def to_csv(rows: list[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow([h for _, h in COLUMNS])
    for r in rows:
        writer.writerow(["" if r[k] is None else _safe(r[k]) for k, _ in COLUMNS])
    return buf.getvalue().encode("utf-8-sig")


def to_xlsx(rows: list[dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Empresas"
    ws.append([h for _, h in COLUMNS])
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F2A44")
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append([None if r[k] is None else _safe(r[k]) for k, _ in COLUMNS])
    for idx, (_, header) in enumerate(COLUMNS, start=1):
        width = max([len(header)] + [len(str(r[COLUMNS[idx - 1][0]] or "")) for r in rows[:200]])
        ws.column_dimensions[get_column_letter(idx)].width = min(max(width + 2, 12), 50)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_companies(db: Session, fmt: ExportFormat, *, ids: list[uuid.UUID] | None = None,
                     ready_only: bool = False, segment: str | None = None, state: str | None = None,
                     priority: str | None = None) -> tuple[bytes, str, str, int]:
    """Retorna (conteúdo, media_type, nome_do_arquivo, nº_de_linhas)."""
    if fmt not in MEDIA:
        raise ExportError("formato inválido (csv, xlsx ou json)")
    companies = _select_companies(db, ids=ids, ready_only=ready_only, segment=segment, state=state,
                                  priority=priority)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    filename = f"v4-empresas-{stamp}.{fmt}"
    if fmt == "json":
        if ready_only:
            payload: list[Any] = [intelligence.build_external_context(db, c) for c in companies]
        else:
            payload = _rows(db, companies)
        data = json.dumps(payload, ensure_ascii=False, default=str, indent=2).encode("utf-8")
    else:
        rows = _rows(db, companies)
        data = to_csv(rows) if fmt == "csv" else to_xlsx(rows)
    return data, MEDIA[fmt], filename, len(companies)
