"""Sincronização somente leitura da planilha de cases (Google Sheets) para o banco.

- `apply_sheet_data(db, tabs)` é pura: recebe as linhas já lidas (chaves = cabeçalhos) e faz upsert.
  Não usa rede e é o ponto testado.
- `sync_from_sheets(db, triggered_by)` lê a planilha com gspread (service account) e chama `apply_sheet_data`.
- Nunca escreve na planilha. Variações da planilha são ignoradas e só usadas para detectar divergência.
- Não faz commit: quem chama (rota) comita.

Definição das colunas (fonte única, também usada por scripts/build_cases_template.py e docs/CASES_SHEET.md).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    Case, CaseMetric, CommercialArgument, IcpCriterion, SegmentReference, SheetSyncRun,
)
from app.services.case_metrics import compute_changes, parse_br_number
from app.services.knowledge import strip_accents

TAB_README = "LEIA-ME"
TAB_CASES = "CASES"
TAB_METRICS = "INDICADORES"
TAB_ARGUMENTS = "ARGUMENTOS"
TAB_ICP = "ICP"
TAB_REFS = "REFERÊNCIAS DE MERCADO"
TAB_LISTS = "LISTAS"
SYNC_TABS = (TAB_CASES, TAB_METRICS, TAB_ARGUMENTS, TAB_ICP, TAB_REFS)

FICTITIOUS_MARKER = "EXEMPLO FICTICIO"
REMOVED_MARKER = "removido da planilha"

# (cabeçalho, campo do modelo ou None, tipo, obrigatório)
CASE_COLUMNS: list[tuple[str, str | None, str, bool]] = [
    ("ID do case", "case_code", "texto", True),
    ("Nome do cliente (interno)", "client_name", "texto", True),
    ("Nome público", "public_name", "texto", False),
    ("Site", "website", "texto", False),
    ("Segmento", "segment", "texto", True),
    ("Subsegmento", "subsegment", "texto", False),
    ("Modelo de negócio", "business_model", "modelo", True),
    ("Produtos", "products", "texto", False),
    ("Público-alvo", "target_audience", "texto", False),
    ("Ticket médio", "avg_ticket", "texto", False),
    ("Ciclo comercial", "sales_cycle", "texto", False),
    ("Região", "region", "texto", False),
    ("Cenário inicial", "initial_scenario", "texto", False),
    ("Problema principal", "main_problem", "texto", True),
    ("Gargalo", "bottleneck", "texto", False),
    ("Objetivo", "objective", "texto", False),
    ("Estratégia", "strategy", "texto", False),
    ("Soluções V4", "v4_solutions", "lista", False),
    ("Canais", "channels", "lista", False),
    ("Período", "period", "texto", False),
    ("Resumo executivo", "executive_summary", "texto", False),
    ("Argumento comercial", "commercial_argument", "texto", False),
    ("Link de evidência", "evidence_url", "texto", False),
    ("Autorização de divulgação", "disclosure_authorized", "sim_nao", True),
    ("Responsável", "owner", "texto", False),
    ("Status", "status", "status_case", True),
    ("Última atualização", "sheet_updated_at", "data", False),
]

METRIC_COLUMNS: list[tuple[str, str | None, str, bool]] = [
    ("Código do indicador", "metric_code", "texto", True),
    ("ID do case", "case_code", "texto", True),
    ("Nome do indicador", "name", "texto", True),
    ("Categoria", "category", "categoria_indicador", True),
    ("Definição", "definition", "texto", False),
    ("Unidade", "unit", "unidade", True),
    ("Valor inicial", "initial_value", "numero", False),
    ("Valor final", "final_value", "numero", False),
    ("Numerador inicial", "initial_numerator", "numero", False),
    ("Denominador inicial", "initial_denominator", "numero", False),
    ("Numerador final", "final_numerator", "numero", False),
    ("Denominador final", "final_denominator", "numero", False),
    ("Período inicial", "initial_period", "texto", False),
    ("Período final", "final_period", "texto", False),
    ("Fonte", "source", "texto", False),
    ("Link de evidência", "evidence_url", "texto", False),
    ("Autorização de divulgação", "disclosure_authorized", "sim_nao", True),
    ("Status de validação", "validation_status", "validacao", True),
    ("Observações", "notes", "texto", False),
    # colunas de conferência: calculadas pelo sistema; a planilha pode trazê-las só para comparação
    ("Variação absoluta (calculada)", None, "calculado_abs", False),
    ("Variação % (calculada)", None, "calculado_pct", False),
    ("Variação p.p. (calculada)", None, "calculado_pp", False),
]

ARGUMENT_COLUMNS: list[tuple[str, str | None, str, bool]] = [
    ("Código", "code", "texto", True),
    ("Gatilho", "trigger", "texto", True),
    ("Categoria", "category", "texto", False),
    ("Problema de negócio", "business_problem", "texto", False),
    ("Hipótese", "hypothesis", "texto", False),
    ("Solução V4", "v4_solution", "texto", False),
    ("Pergunta de validação", "validation_question", "texto", False),
    ("Direção", "direction", "texto", False),
    ("Restrições", "restrictions", "texto", False),
    ("Status", "status", "status_simples", False),
]

ICP_COLUMNS: list[tuple[str, str | None, str, bool]] = [
    ("Critério", "criterion", "texto", True),
    ("Categoria", "category", "texto", False),
    ("Condição", "condition", "texto", True),
    ("Peso", "weight", "numero", False),
    ("Eliminatório", "eliminatory", "sim_nao", False),
    ("Prioridade", "priority", "texto", False),
    ("Confiança mínima", "required_confidence", "confianca", False),
    ("Observações", "notes", "texto", False),
    ("Status", "status", "status_simples", False),
]

REF_COLUMNS: list[tuple[str, str | None, str, bool]] = [
    ("Segmento", "segment", "texto", True),
    ("Subsegmento", "subsegment", "texto", False),
    ("Modelo de negócio", "business_model", "modelo", False),
    ("Palavras-chave", "keywords", "lista", False),
    ("Prefixos CNAE", "cnae_prefixes", "lista", False),
    ("Potencial de ticket", "ticket_potential", "potencial", True),
    ("Ticket mínimo", "ticket_min", "numero", False),
    ("Ticket máximo", "ticket_max", "numero", False),
    ("Características", "characteristics", "texto", False),
    ("Argumentos", "arguments", "texto", False),
    ("Soluções", "solutions", "texto", False),
    ("Status", "active", "status_bool", False),
]

TAB_COLUMNS = {TAB_CASES: CASE_COLUMNS, TAB_METRICS: METRIC_COLUMNS, TAB_ARGUMENTS: ARGUMENT_COLUMNS,
               TAB_ICP: ICP_COLUMNS, TAB_REFS: REF_COLUMNS}

# opções exibidas nas validações de dados (aba LISTAS do template)
OPTIONS: dict[str, list[str]] = {
    "Status (cases)": ["ativo", "inativo", "rascunho"],
    "Status (argumentos e ICP)": ["ativo", "inativo"],
    "Autorização de divulgação / Eliminatório": ["Sim", "Não"],
    "Modelo de negócio": ["B2B", "B2C", "B2B2C"],
    "Categoria de indicador": ["Aquisição", "Qualificação", "Comercial", "Financeiro", "E-commerce", "Retenção"],
    "Unidade": ["R$", "%", "un", "x", "dias"],
    "Status de validação": ["Validado", "Pendente", "Inválido"],
    "Potencial de ticket": ["Muito alto", "Alto", "Médio", "Baixo", "Indeterminado"],
    "Confiança mínima": ["Alta", "Média", "Baixa"],
}

_CATEGORY_MAP = {"aquisicao": "aquisicao", "qualificacao": "qualificacao", "comercial": "comercial",
                 "financeiro": "financeiro", "ecommerce": "ecommerce", "e_commerce": "ecommerce",
                 "retencao": "retencao"}
_POTENTIAL = {"muito_alto", "alto", "medio", "baixo", "indeterminado"}
_CONFIDENCE = {"alta", "media", "baixa"}
_UNITS = {"r$": "R$", "%": "%", "un": "un", "x": "x", "dias": "dias"}
_BUSINESS_MODELS = {"B2B", "B2C", "B2B2C"}
_VALIDATION = {"validado": "validado", "pendente": "pendente", "invalido": "invalido"}
_TRUE = {"sim", "s", "true", "1", "yes", "y"}


# ------------------------------------------------------------------ parsing
def _canon(value: str) -> str:
    return re.sub(r"[\s\-]+", "_", strip_accents(value).strip().lower())


def _text(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def _parse_date(text_: str) -> date | None:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text_, fmt).date()
        except ValueError:
            continue
    return None


def _default(kind: str) -> Any:
    return {"sim_nao": False, "lista": [], "status_case": "rascunho", "status_simples": "ativo",
            "status_bool": True, "validacao": "pendente"}.get(kind)


def _parse_kind(kind: str, raw: str) -> tuple[Any, bool]:
    """Retorna (valor, ok). Em caso de falha, ok=False e o valor é o padrão do tipo."""
    c = _canon(raw)
    if kind == "texto":
        return raw, True
    if kind == "lista":
        return [p.strip() for p in raw.split(";") if p.strip()], True
    if kind == "sim_nao":
        return c in _TRUE, c in _TRUE | {"nao", "n", "false", "0", "no"}
    if kind in ("numero", "calculado_abs", "calculado_pct", "calculado_pp"):
        value = parse_br_number(raw)
        return value, value is not None
    if kind == "data":
        value = _parse_date(raw)
        return value, value is not None
    if kind == "status_case":
        return (c, True) if c in {"ativo", "inativo", "rascunho"} else ("rascunho", False)
    if kind == "status_simples":
        return (c, True) if c in {"ativo", "inativo"} else ("ativo", False)
    if kind == "status_bool":
        if c in {"ativo", "sim", "true", "1"}:
            return True, True
        if c in {"inativo", "nao", "não", "false", "0"}:
            return False, True
        return True, False
    if kind == "modelo":
        up = raw.strip().upper()
        return (up, True) if up in _BUSINESS_MODELS else (None, False)
    if kind == "categoria_indicador":
        return (_CATEGORY_MAP[c], True) if c in _CATEGORY_MAP else (None, False)
    if kind == "unidade":
        return (_UNITS[raw.strip().lower()], True) if raw.strip().lower() in _UNITS else (None, False)
    if kind == "validacao":
        return (_VALIDATION[c], True) if c in _VALIDATION else ("pendente", False)
    if kind == "potencial":
        return (c, True) if c in _POTENTIAL else (None, False)
    if kind == "confianca":
        return (c, True) if c in _CONFIDENCE else (None, False)
    raise ValueError(f"tipo de coluna desconhecido: {kind}")


def parse_row(row: dict[str, Any], columns: list[tuple[str, str | None, str, bool]]) -> tuple[dict[str, Any], list[str]]:
    """Converte uma linha em {campo: valor} e lista de erros de validação (campo obrigatório, formato)."""
    values: dict[str, Any] = {}
    errors: list[str] = []
    for header, field, kind, required in columns:
        if field is None:
            continue
        raw = _text(row.get(header))
        if raw is None:
            if required:
                errors.append(f"campo obrigatório ausente: {header}")
            values[field] = _default(kind)
            continue
        value, ok = _parse_kind(kind, raw)
        if not ok:
            errors.append(f"{header}: valor inválido '{raw}'")
        values[field] = value
    return values, errors


def is_fictitious(*names: str | None) -> bool:
    return any(FICTITIOUS_MARKER in strip_accents(n or "").upper() for n in names)


def _apply(obj: Any, values: dict[str, Any]) -> bool:
    changed = False
    for key, value in values.items():
        if getattr(obj, key, None) != value:
            setattr(obj, key, value)
            changed = True
    return changed


def _blank(row: dict[str, Any]) -> bool:
    return all(_text(v) is None for v in row.values())


def _new_stats() -> dict[str, int]:
    return {"importados": 0, "alterados": 0, "sem_alteracao": 0, "inativados": 0, "invalidos": 0, "erros": 0}


# ------------------------------------------------------------------ aplicação pura
def apply_sheet_data(db: Session, tabs: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Upsert por ID a partir das linhas já lidas. Retorna {"tabs": {aba: stats}, "errors": [..], "warnings": [..]}.

    Stats por aba: importados (criados), alterados (existentes com mudança), sem_alteracao, inativados
    (sumiram da planilha), invalidos (linha importada com validation_errors), erros (linha não importada).
    """
    result: dict[str, Any] = {"tabs": {}, "errors": []}
    errors: list[str] = result["errors"]

    def tab_error(tab: str, msg: str, stats: dict[str, int]) -> None:
        stats["erros"] += 1
        errors.append(f"{tab}: {msg}")

    # 1. CASES ----------------------------------------------------------------
    st = result["tabs"][TAB_CASES] = _new_stats()
    seen_cases: set[str] = set()
    cases_by_code = {c.case_code: c for c in db.scalars(select(Case))}
    if TAB_CASES in tabs:
        rows = [{str(k).strip(): v for k, v in r.items()} for r in tabs[TAB_CASES] if not _blank(r)]
        if _missing_headers(tabs[TAB_CASES], CASE_COLUMNS, TAB_CASES, errors):
            rows = None
        for n, row in enumerate(rows or [], start=2):
            code = _text(row.get("ID do case"))
            name = _text(row.get("Nome do cliente (interno)"))
            if not code:
                tab_error(TAB_CASES, f"linha {n}: sem ID do case; não importado", st)
                continue
            if not name:
                tab_error(TAB_CASES, f"linha {n} ({code}): sem nome do cliente; não importado", st)
                continue
            values, errs = parse_row(row, CASE_COLUMNS)
            values["is_fictitious"] = is_fictitious(name, values.get("public_name"))
            values["validation_errors"] = errs
            case = cases_by_code.get(code)
            if case is None:
                case = Case(case_code=code)
                db.add(case)
                cases_by_code[code] = case
                _apply(case, values)
                st["importados"] += 1
            elif _apply(case, values):
                st["alterados"] += 1
            else:
                st["sem_alteracao"] += 1
            if errs:
                st["invalidos"] += 1
            seen_cases.add(code)
        db.flush()
        if seen_cases or not any(c.status != "inativo" for c in cases_by_code.values()):
            for code, case in cases_by_code.items():
                if code not in seen_cases and case.status != "inativo":
                    case.status = "inativo"
                    st["inativados"] += 1
        else:
            errors.append(f"aviso: {TAB_CASES}: aba sem linhas válidas; inativação ignorada por segurança")
    else:
        errors.append(f"aviso: {TAB_CASES}: aba ausente; nada foi alterado")
    db.flush()

    # 2. INDICADORES -------------------------------------------------------------
    st = result["tabs"][TAB_METRICS] = _new_stats()
    seen_metrics: set[str] = set()
    metrics_by_code = {m.metric_code: m for m in db.scalars(select(CaseMetric))}
    if TAB_METRICS in tabs and not _missing_headers(tabs[TAB_METRICS], METRIC_COLUMNS, TAB_METRICS, errors):
        rows = [{str(k).strip(): v for k, v in r.items()} for r in tabs[TAB_METRICS] if not _blank(r)]
        for n, row in enumerate(rows, start=2):
            mcode = _text(row.get("Código do indicador"))
            ccode = _text(row.get("ID do case"))
            if not mcode:
                tab_error(TAB_METRICS, f"linha {n}: sem código do indicador; não importado", st)
                continue
            case = cases_by_code.get(ccode or "")
            if case is None:
                tab_error(TAB_METRICS, f"linha {n} ({mcode}): case '{ccode}' inexistente; não importado", st)
                continue
            values, errs = parse_row(row, METRIC_COLUMNS)
            if not values.get("name"):
                tab_error(TAB_METRICS, f"linha {n} ({mcode}): sem nome do indicador; não importado", st)
                continue
            calc = compute_changes(values)
            notes = list(calc["calc_notes"])
            for header, key in (("Variação absoluta (calculada)", "abs_change"),
                                ("Variação % (calculada)", "pct_change"),
                                ("Variação p.p. (calculada)", "pp_change")):
                given = parse_br_number(row.get(header))
                if given is None:
                    continue
                computed = calc[key]
                if computed is None or abs(given - computed) > 0.5:
                    notes.append(f"planilha informa {header.lower()} {given}; recalculado: {computed}")
            if values.get("validation_status") == "validado" and not values.get("evidence_url"):
                errs.append("validado sem link de evidência")
            metric_values = {
                **{k: v for k, v in values.items() if k in _METRIC_FIELDS},
                "case_id": case.id,
                "abs_change": calc["abs_change"], "pct_change": calc["pct_change"],
                "pp_change": calc["pp_change"], "calc_notes": notes, "validation_errors": errs,
                "disclosure_authorized": bool(values.get("disclosure_authorized")),
            }
            metric = metrics_by_code.get(mcode)
            if metric is None:
                metric = CaseMetric(metric_code=mcode)
                db.add(metric)
                metrics_by_code[mcode] = metric
                _apply(metric, metric_values)
                st["importados"] += 1
            elif _apply(metric, metric_values):
                st["alterados"] += 1
            else:
                st["sem_alteracao"] += 1
            if errs:
                st["invalidos"] += 1
            seen_metrics.add(mcode)
        db.flush()
        if not seen_metrics and metrics_by_code:
            errors.append(f"aviso: {TAB_METRICS}: aba sem linhas válidas; inativação ignorada por segurança")
        else:
            for mcode, metric in metrics_by_code.items():
                if mcode not in seen_metrics and REMOVED_MARKER not in (metric.validation_errors or []):
                    metric.validation_status = "invalido"
                    metric.validation_errors = [*(metric.validation_errors or []), REMOVED_MARKER]
                    st["inativados"] += 1
    elif TAB_METRICS not in tabs:
        errors.append(f"aviso: {TAB_METRICS}: aba ausente; nada foi alterado")
    db.flush()

    # 3. ARGUMENTOS ---------------------------------------------------------------
    result["tabs"][TAB_ARGUMENTS] = _sync_simple(
        db, tabs, TAB_ARGUMENTS, ARGUMENT_COLUMNS, CommercialArgument, "code", "Código", "status", errors)
    # 4. ICP ----------------------------------------------------------------------
    result["tabs"][TAB_ICP] = _sync_simple(
        db, tabs, TAB_ICP, ICP_COLUMNS, IcpCriterion, "criterion", "Critério", "status", errors)
    # 5. REFERÊNCIAS ----------------------------------------------------------------
    result["tabs"][TAB_REFS] = _sync_refs(db, tabs, errors)
    db.flush()
    result["warnings"] = [e[len("aviso: "):] for e in errors if e.startswith("aviso: ")]
    result["errors"] = [e for e in errors if not e.startswith("aviso: ")]
    return result


_METRIC_FIELDS = {
    "metric_code", "name", "category", "definition", "unit", "initial_value", "final_value",
    "initial_numerator", "initial_denominator", "final_numerator", "final_denominator", "initial_period",
    "final_period", "source", "evidence_url", "notes", "validation_status",
}


def _missing_headers(rows: list[dict[str, Any]], columns: list[tuple[str, str | None, str, bool]], tab: str,
                     errors: list[str]) -> bool:
    """Colunas obrigatórias ausentes na planilha: a aba é ignorada (não inativa nada)."""
    if not rows:
        return False
    present = {str(k).strip() for k in rows[0].keys()}
    missing = [h for h, _f, _k, required in columns if required and h not in present]
    if missing:
        errors.append(f"{tab}: colunas obrigatórias ausentes ({', '.join(missing)}); aba ignorada")
        return True
    return False


def _sync_simple(db: Session, tabs: dict[str, list[dict[str, Any]]], tab: str,
                 columns: list[tuple[str, str | None, str, bool]], model: Any, key_attr: str,
                 key_header: str, status_attr: str, errors: list[str]) -> dict[str, int]:
    st = _new_stats()
    if tab not in tabs:
        errors.append(f"aviso: {tab}: aba ausente; nada foi alterado")
        return st
    if _missing_headers(tabs[tab], columns, tab, errors):
        return st
    rows = [{str(k).strip(): v for k, v in r.items()} for r in tabs[tab] if not _blank(r)]
    existing = {getattr(o, key_attr): o for o in db.scalars(select(model))}
    seen: set[str] = set()
    for n, row in enumerate(rows, start=2):
        key = _text(row.get(key_header))
        if not key:
            st["erros"] += 1
            errors.append(f"{tab}: linha {n} sem {key_header.lower()}; não importada")
            continue
        values, errs = parse_row(row, columns)
        if key_attr == "criterion" and not values.get("condition"):
            st["erros"] += 1
            errors.append(f"{tab}: linha {n} ({key}) sem condição; não importada")
            continue
        obj = existing.get(key)
        if obj is None:
            obj = model(**{key_attr: key})
            db.add(obj)
            existing[key] = obj
            _apply(obj, values)
            st["importados"] += 1
        elif _apply(obj, values):
            st["alterados"] += 1
        else:
            st["sem_alteracao"] += 1
        if errs:
            st["invalidos"] += 1
        seen.add(key)
    db.flush()
    if not seen and existing:
        errors.append(f"aviso: {tab}: aba sem linhas válidas; inativação ignorada por segurança")
        return st
    for key, obj in existing.items():
        if key not in seen and getattr(obj, status_attr) != "inativo":
            setattr(obj, status_attr, "inativo")
            st["inativados"] += 1
    return st


def _sync_refs(db: Session, tabs: dict[str, list[dict[str, Any]]], errors: list[str]) -> dict[str, int]:
    st = _new_stats()
    tab = TAB_REFS
    if tab not in tabs:
        errors.append(f"aviso: {tab}: aba ausente; nada foi alterado")
        return st
    if _missing_headers(tabs[tab], REF_COLUMNS, tab, errors):
        return st
    rows = [{str(k).strip(): v for k, v in r.items()} for r in tabs[tab] if not _blank(r)]
    existing = {(r.segment, r.subsegment or "", r.business_model or ""): r
                for r in db.scalars(select(SegmentReference))}
    seen: set[tuple[str, str, str]] = set()
    for n, row in enumerate(rows, start=2):
        values, errs = parse_row(row, REF_COLUMNS)
        if not values.get("segment"):
            st["erros"] += 1
            errors.append(f"{tab}: linha {n} sem segmento; não importada")
            continue
        ident = (values["segment"], values.get("subsegment") or "", values.get("business_model") or "")
        values["source"] = "planilha"
        ref = existing.get(ident)
        if ref is None:
            ref = SegmentReference(segment=values["segment"])
            db.add(ref)
            existing[ident] = ref
            _apply(ref, values)
            st["importados"] += 1
        elif _apply(ref, values):
            st["alterados"] += 1
        else:
            st["sem_alteracao"] += 1
        if errs:
            st["invalidos"] += 1
        seen.add(ident)
    db.flush()
    if not seen and existing:
        errors.append(f"aviso: {tab}: aba sem linhas válidas; inativação ignorada por segurança")
        return st
    for ident, ref in existing.items():
        if ident not in seen and ref.active:
            ref.active = False
            st["inativados"] += 1
    return st


# ------------------------------------------------------------------ leitura (rede/arquivo) e execução
_SHEET_ID_RE = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})")


def parse_sheet_link(url: str) -> str | None:
    """Extrai o ID de um link do Google Sheets (ou aceita o próprio ID)."""
    url = (url or "").strip()
    m = _SHEET_ID_RE.search(url)
    if m:
        return m.group(1)
    return url if re.fullmatch(r"[A-Za-z0-9_-]{20,}", url) else None


def _cell_text(cell: Any) -> str:
    """Converte a célula do XLSX no mesmo texto que o Google Sheets exibiria (padrão pt-BR)."""
    v = cell.value
    if v is None:
        return ""
    if isinstance(v, bool):
        return "sim" if v else "não"
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, date):
        return v.strftime("%d/%m/%Y")
    if isinstance(v, (int, float)):
        number = float(v)
        if "%" in (cell.number_format or ""):
            number *= 100
        if number.is_integer():
            return str(int(number))
        return repr(round(number, 10)).replace(".", ",")
    return str(v).strip()


def read_xlsx_tabs(content: bytes) -> dict[str, list[dict[str, Any]]]:
    """Lê as abas de sincronização de um XLSX (upload ou exportação do Google Sheets). Valores como texto."""
    from io import BytesIO

    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    by_canon = {_canon(name): name for name in wb.sheetnames}
    tabs: dict[str, list[dict[str, Any]]] = {}
    for tab in SYNC_TABS:
        name = by_canon.get(_canon(tab))
        if name is None:
            continue
        rows = wb[name].iter_rows()
        header_row = next(rows, None)
        if header_row is None:
            tabs[tab] = []
            continue
        headers = [_cell_text(c) for c in header_row]
        records: list[dict[str, Any]] = []
        for row in rows:
            values = [_cell_text(c) for c in row]
            if not any(values):
                continue
            records.append({h: (values[i] if i < len(values) else "") for i, h in enumerate(headers) if h})
        tabs[tab] = records
    wb.close()
    return tabs


def download_sheet_xlsx(spreadsheet_id: str) -> bytes:
    """Baixa a planilha compartilhada por link ('qualquer pessoa com o link: leitor') como XLSX."""
    from app.services.http import safe_get

    url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=xlsx"
    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    resp = safe_get(url, timeout=60, max_bytes=max_bytes)
    ctype = resp.headers.get("content-type", "")
    if resp.status_code in (401, 403, 404) or "text/html" in ctype:
        raise PermissionError("planilha não acessível pelo link: compartilhe como 'Qualquer pessoa com o link "
                              "(leitor)' ou use o upload do arquivo")
    if resp.status_code != 200:
        raise RuntimeError(f"Google Sheets respondeu HTTP {resp.status_code}")
    return resp.content


def read_sheet_tabs(service_account_file: str, spreadsheet_id: str) -> dict[str, list[dict[str, Any]]]:
    """Lê as abas de sincronização com gspread (somente leitura). Valores são mantidos como texto."""
    import gspread

    gc = gspread.service_account(filename=service_account_file)
    sheet = gc.open_by_key(spreadsheet_id)
    tabs: dict[str, list[dict[str, Any]]] = {}
    for tab in SYNC_TABS:
        try:
            ws = sheet.worksheet(tab)
        except gspread.WorksheetNotFound:
            continue
        tabs[tab] = ws.get_all_records(numericise_ignore=["all"])
    return tabs


def cases_source(db: Session) -> dict[str, Any]:
    """Fonte ativa da biblioteca de cases: link (configurado no app) > service account (env) > nenhuma."""
    from app.services.settings_store import get_setting

    link = str(get_setting(db, "cases.sheet_link") or "").strip()
    if link and parse_sheet_link(link):
        return {"type": "link", "link": link, "spreadsheet_id": parse_sheet_link(link)}
    s = get_settings()
    if s.google_service_account_file and s.cases_spreadsheet_id:
        return {"type": "service_account", "spreadsheet_id": s.cases_spreadsheet_id}
    return {"type": "nenhuma"}


def _finish(run: SheetSyncRun, tabs: dict[str, list[dict[str, Any]]], db: Session) -> SheetSyncRun:
    if not tabs:
        run.status = "falha"
        run.errors = [f"nenhuma aba reconhecida; esperado: {', '.join(SYNC_TABS)}"]
        run.finished_at = datetime.now(UTC)
        return run
    result = apply_sheet_data(db, tabs)
    run.stats = result["tabs"]
    run.errors = (result["errors"] + [f"aviso: {w}" for w in result["warnings"]])[:200]
    has_problems = any(t["erros"] or t["invalidos"] for t in result["tabs"].values()) or bool(result["errors"])
    run.status = "com_erros" if has_problems else "ok"
    run.finished_at = datetime.now(UTC)
    return run


def _fail(run: SheetSyncRun, msg: str) -> SheetSyncRun:
    run.status = "falha"
    run.errors = [msg]
    run.finished_at = datetime.now(UTC)
    return run


def sync_from_upload(db: Session, content: bytes, *, triggered_by: str) -> SheetSyncRun:
    """Sincroniza a partir de um XLSX enviado pelo admin. Não comita."""
    run = SheetSyncRun(status="running", triggered_by=triggered_by, stats={}, errors=[])
    db.add(run)
    db.flush()
    try:
        tabs = read_xlsx_tabs(content)
    except Exception as e:  # noqa: BLE001 — arquivo corrompido ou não-XLSX
        return _fail(run, f"arquivo inválido: envie um .xlsx no formato do modelo ({type(e).__name__})")
    return _finish(run, tabs, db)


def sync_from_sheets(db: Session, *, triggered_by: str) -> SheetSyncRun:
    """Executa a sincronização pela fonte configurada e grava SheetSyncRun. Não comita."""
    run = SheetSyncRun(status="running", triggered_by=triggered_by, stats={}, errors=[])
    db.add(run)
    db.flush()
    source = cases_source(db)
    if source["type"] == "nenhuma":
        run.status = "nao_configurado"
        run.errors = ["Biblioteca de cases sem fonte: envie a planilha (.xlsx) ou informe o link do Google Sheets "
                      "em Admin → Cases"]
        run.finished_at = datetime.now(UTC)
        return run
    try:
        if source["type"] == "link":
            tabs = read_xlsx_tabs(download_sheet_xlsx(source["spreadsheet_id"]))
        else:
            s = get_settings()
            tabs = read_sheet_tabs(s.google_service_account_file, s.cases_spreadsheet_id)
    except PermissionError as e:
        return _fail(run, str(e))
    except Exception as e:  # gspread/auth/rede: registra sem expor credenciais
        return _fail(run, f"leitura da planilha falhou: {type(e).__name__}")
    return _finish(run, tabs, db)
