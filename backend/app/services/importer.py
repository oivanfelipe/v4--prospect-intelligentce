"""Importação de listas (CSV, XLSX, XLS): leitura, mapeamento de cabeçalhos, normalização e confirmação em lote.

- Leitura: bytes em memória (nada é gravado em disco). Linhas vazias são ignoradas; a linha original é preservada.
- Mapeamento: sinônimos pt-BR (match exato normalizado, depois RapidFuzz) + inferência pelo conteúdo.
- Confirmação: cada linha é normalizada, deduplicada (services.dedup) e vira empresa nova ou vínculo.

Funções não fazem commit (quem chama — rota — comita).
"""
import csv
import datetime as dt
import io
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enums import ManualInfoKind
from app.models import Evidence, ImportBatch, ImportRawRecord, ManualInformation
from app.pipeline import orchestrator
from app.services import companies as companies_svc
from app.services import dedup
from app.services import normalize as nz
from app.services.audit import audit

IMPORT_FIELDS: list[str] = [
    "name", "legal_name", "cnpj", "phone", "website", "city", "state", "segment", "revenue", "employees",
    "email", "address", "contact_name", "notes", "ignore",
]
ALLOWED_EXTENSIONS = ("csv", "xlsx", "xls")
NORM_KEYS = ("name", "legal_name", "cnpj", "domain", "website", "phone", "phones", "email", "emails", "city",
             "state", "segment", "revenue", "revenue_period", "revenue_period_source", "revenue_range",
             "employees", "address", "contact_name", "notes")
_FUZZY_MIN = 85
_GENERIC_HEADER = re.compile(r"^(coluna_\d+|unnamed.*|column\d*|campo\d*)$", re.IGNORECASE)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.IGNORECASE)
_URL_RE = re.compile(r"^(?:https?://)?(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?:/\S*)?$", re.IGNORECASE)

# sinônimos pt-BR (já sem acento, minúsculos, pontuação → espaço)
_SYNONYMS: dict[str, list[str]] = {
    "name": ["empresa", "nome", "nome fantasia", "fantasia", "estabelecimento", "cliente", "nome da empresa"],
    "legal_name": ["razao social", "nome empresarial", "razao", "razao social da empresa"],
    "cnpj": ["cnpj", "documento", "registro", "cpf cnpj", "cnpj cpf"],
    "phone": ["telefone", "celular", "whatsapp", "whats", "contato", "fone", "tel", "telefones",
              "whatsapp comercial", "telefone comercial"],
    "website": ["site", "website", "dominio", "url", "pagina", "pagina web", "homepage", "site da empresa"],
    "city": ["municipio", "cidade", "localidade", "municipio uf", "cidade uf"],
    "state": ["estado", "uf"],
    "segment": ["segmento", "atividade", "categoria", "ramo", "setor", "nicho", "atividade principal"],
    "revenue": ["faturamento", "receita", "faixa de receita", "faturamento anual", "faturamento mensal",
                "faixa de faturamento", "receita anual", "receita mensal", "faturamento medio", "receita bruta"],
    "employees": ["funcionarios", "numero de funcionarios", "colaboradores", "numero de colaboradores",
                  "qtd funcionarios", "quantidade de funcionarios", "funcionarios ativos", "total de funcionarios"],
    "email": ["email", "e mail", "correio eletronico"],
    "address": ["endereco", "logradouro", "endereco completo"],
    "contact_name": ["responsavel", "nome do contato", "decisor", "responsavel comercial", "nome responsavel",
                     "pessoa de contato", "contato principal"],
    "notes": ["observacoes", "observacao", "obs", "notas", "anotacoes", "comentarios"],
}


# ---------------------------------------------------------------- leitura
@dataclass
class ParsedTable:
    file_type: str
    sheets: list[str]
    sheet_name: str | None
    headers: list[str]
    rows: list[dict[str, str]]
    row_numbers: list[int]  # número da linha na planilha (1 = cabeçalho), para rastreio


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "sim" if value else "não"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, dt.date | dt.datetime):
        return value.isoformat()
    return str(value).strip()


def _clean_headers(raw: list[Any]) -> list[str]:
    names: list[str] = []
    seen: dict[str, int] = {}
    for i, cell in enumerate(raw):
        name = re.sub(r"\s+", " ", _cell_text(cell)).strip() or f"coluna_{i + 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        names.append(name)
    return names


def _table_from_grid(grid: list[list[Any]], file_type: str, sheets: list[str], sheet_name: str | None,
                     ) -> ParsedTable:
    header_idx = next((i for i, row in enumerate(grid) if any(_cell_text(c) for c in row)), None)
    if header_idx is None:
        raise ValueError("Arquivo vazio: nenhuma linha com conteúdo")
    headers = _clean_headers(grid[header_idx])
    rows: list[dict[str, str]] = []
    numbers: list[int] = []
    for i in range(header_idx + 1, len(grid)):
        cells = [_cell_text(c) for c in grid[i]]
        if not any(cells):
            continue
        cells += [""] * (len(headers) - len(cells))
        rows.append({h: cells[j] for j, h in enumerate(headers)})
        numbers.append(i + 1)
    return ParsedTable(file_type=file_type, sheets=sheets, sheet_name=sheet_name, headers=headers, rows=rows,
                       row_numbers=numbers)


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def _sniff_delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines() if ln.strip()]
    try:
        return csv.Sniffer().sniff("\n".join(lines[:20]), delimiters=";,\t").delimiter
    except csv.Error:
        first = lines[0] if lines else ""
        return max((";", ",", "\t"), key=first.count)


def _read_csv(data: bytes) -> list[list[str]]:
    text = _decode(data)
    delimiter = _sniff_delimiter(text)
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


def _read_xlsx(data: bytes, sheet: str | None) -> tuple[list[str], str, list[list[Any]]]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        names = list(wb.sheetnames)
        target = sheet or names[0]
        if target not in names:
            raise ValueError(f"Aba não encontrada: {target}")
        grid = [list(row) for row in wb[target].iter_rows(values_only=True)]
    finally:
        wb.close()
    return names, target, grid


def _read_xls(data: bytes, sheet: str | None) -> tuple[list[str], str, list[list[Any]]]:
    import xlrd

    book = xlrd.open_workbook(file_contents=data)
    names = list(book.sheet_names())
    target = sheet or names[0]
    if target not in names:
        raise ValueError(f"Aba não encontrada: {target}")
    sh = book.sheet_by_name(target)
    grid: list[list[Any]] = []
    for r in range(sh.nrows):
        row: list[Any] = []
        for c in range(sh.ncols):
            cell = sh.cell(r, c)
            if cell.ctype == xlrd.XL_CELL_DATE:
                try:
                    row.append(xlrd.xldate.xldate_as_datetime(cell.value, book.datemode))
                except (ValueError, xlrd.XLDateError):
                    row.append(cell.value)
            else:
                row.append(cell.value)
        grid.append(row)
    return names, target, grid


def read_table(content: bytes, filename: str, sheet: str | None = None) -> ParsedTable:
    """Lê CSV/XLSX/XLS a partir de bytes. Erros de formato viram ValueError (mensagem em pt-BR)."""
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Formato não suportado: use csv, xlsx ou xls")
    try:
        if ext == "csv":
            return _table_from_grid(_read_csv(content), "csv", [], None)
        if ext == "xlsx":
            names, target, grid = _read_xlsx(content, sheet)
        else:
            names, target, grid = _read_xls(content, sheet)
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - bibliotecas de planilha lançam tipos variados para arquivos corrompidos
        raise ValueError(f"Não foi possível ler o arquivo {ext.upper()}: {exc.__class__.__name__}") from None
    return _table_from_grid(grid, ext, names, target)


def read_file(path_or_bytes: bytes | str | Path, filename: str, sheet: str | None = None,
              ) -> tuple[list[str], list[str], list[dict[str, str]]]:
    """Retorna (abas, cabeçalhos, linhas). CSV não tem abas (lista vazia)."""
    content = path_or_bytes if isinstance(path_or_bytes, bytes) else Path(path_or_bytes).read_bytes()
    table = read_table(content, filename or str(path_or_bytes), sheet)
    return table.sheets, table.headers, table.rows


# ---------------------------------------------------------------- mapeamento
def _norm_header(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", nz.strip_accents(text).lower()).strip()


def _looks_url(value: str) -> bool:
    return "@" not in value and bool(_URL_RE.match(value.strip()))


def _infer_by_content(headers: list[str], rows: list[dict[str, str]], mapping: dict[str, str | None]) -> None:
    """Cabeçalho sem correspondência: decide pelo conteúdo (maioria dos valores ≥ 60%)."""
    if not rows:
        return
    for h in headers:
        if mapping.get(h) is not None:
            continue
        values = [v for v in (str(r.get(h, "")).strip() for r in rows[:50]) if v]
        if len(values) < 2:
            continue
        used = {f for f in mapping.values() if f}

        def share(pred, vals=values) -> float:
            return sum(1 for v in vals if pred(v)) / len(vals)

        tests = [
            ("cnpj", lambda v: nz.is_valid_cnpj(v)),
            ("website", _looks_url),
            ("email", lambda v: bool(_EMAIL_RE.fullmatch(v))),
            ("phone", lambda v: bool(nz.split_phones(v))),
        ]
        for field, pred in tests:
            if field not in used and share(pred) >= 0.6:
                mapping[h] = field
                break


def suggest_mapping(headers: list[str], rows: list[dict[str, str]] | None = None) -> dict[str, str | None]:
    """Sugere campo padrão para cada cabeçalho. Cada campo recebe no máximo um cabeçalho (maior score)."""
    candidates: list[tuple[tuple[int, float, int], str, str]] = []
    for h in headers:
        nh = _norm_header(h)
        if not nh:
            continue
        exact = [(field, syn) for field, syns in _SYNONYMS.items() for syn in syns if nh == syn]
        if exact:  # cabeçalho com correspondência exata não recebe sugestão aproximada (ex.: "Nome" != razão social)
            candidates.extend(((2, 100.0, len(syn)), h, field) for field, syn in exact)
            continue
        for field, syns in _SYNONYMS.items():
            for syn in syns:
                score = fuzz.token_set_ratio(nh, syn)
                if score >= _FUZZY_MIN:
                    candidates.append(((1, score, len(syn)), h, field))
    candidates.sort(key=lambda c: c[0], reverse=True)
    mapping: dict[str, str | None] = {h: None for h in headers}
    used_fields: set[str] = set()
    for _, header, field in candidates:
        if mapping[header] is None and field not in used_fields:
            mapping[header] = field
            used_fields.add(field)
    _infer_by_content(headers, rows or [], mapping)
    return mapping


def _validate_mapping(mapping: dict[str, str | None], headers: list[str]) -> dict[str, str | None]:
    clean: dict[str, str | None] = {h: None for h in headers}
    seen: dict[str, str] = {}
    for header, field in mapping.items():
        if header not in clean:
            raise ValueError(f"Cabeçalho inexistente no arquivo: {header}")
        if field in (None, "", "ignore"):
            continue
        if field not in IMPORT_FIELDS:
            raise ValueError(f"Campo inválido: {field}")
        if field in seen:
            raise ValueError(f"O campo {field} foi mapeado para mais de um cabeçalho")
        seen[field] = header
        clean[header] = field
    return clean


# ---------------------------------------------------------------- normalização de linhas
def _person_name(value: str | None) -> str | None:
    name = nz.normalize_name(value)
    if name and (name.islower() or name.isupper()):
        name = name.title()  # "maria souza" / "MARIA SOUZA" → "Maria Souza"
    return name


def _clean_text(value: str | None) -> str | None:
    if not value:
        return None
    return re.sub(r"\s+", " ", value).strip() or None


def _extract_emails(value: str | None) -> list[str]:
    out: list[str] = []
    for m in _EMAIL_RE.findall(value or ""):
        e = m.lower()
        if e not in out:
            out.append(e)
    return out


def _revenue_period(header: str | None, raw: str, value: float) -> tuple[str, str]:
    period = nz.detect_money_period(header or "")
    if period:
        return period, "cabecalho"
    period = nz.detect_money_period(raw)
    if period:
        return period, "valor"
    if value > 5_000_000:
        return "anual", "heuristica"  # valor muito alto para faturamento mensal de PME: provável anual
    return "mensal", "padrao"


def has_identity(normalized: dict[str, Any]) -> bool:
    return bool(normalized.get("name") or normalized.get("legal_name") or normalized.get("cnpj")
                or normalized.get("website") or normalized.get("domain"))


def normalize_row(raw: dict[str, Any], mapping: dict[str, str | None]) -> tuple[dict[str, Any], list[str]]:
    """Normaliza uma linha bruta segundo o mapeamento. Campos ausentes são None; erros são informativos."""
    cols: dict[str, str] = {}
    headers_of: dict[str, str] = {}
    for header, field in mapping.items():
        if not field or field == "ignore" or field in cols:
            continue
        value = _cell_text(raw.get(header))
        if value:
            cols[field] = value
            headers_of[field] = header
    errors: list[str] = []
    out: dict[str, Any] = {k: None for k in NORM_KEYS}

    out["name"] = nz.normalize_name(cols.get("name"))
    out["legal_name"] = nz.normalize_name(cols.get("legal_name"))
    out["segment"] = nz.normalize_name(cols.get("segment"))
    out["contact_name"] = _person_name(cols.get("contact_name"))
    out["address"] = _clean_text(cols.get("address"))
    out["notes"] = _clean_text(cols.get("notes"))

    if "cnpj" in cols:
        cnpj = nz.clean_cnpj(cols["cnpj"])
        if cnpj and nz.is_valid_cnpj(cnpj):
            out["cnpj"] = cnpj
        else:
            errors.append(f"CNPJ inválido: {cols['cnpj']}")

    if "phone" in cols:
        phones = nz.split_phones(cols["phone"])
        if phones:
            out["phones"] = phones
            out["phone"] = phones[0]
        else:
            errors.append(f"telefone não reconhecido: {cols['phone']}")

    if "email" in cols:
        emails = _extract_emails(cols["email"])
        if emails:
            out["emails"] = emails
            out["email"] = emails[0]
        else:
            errors.append(f"e-mail inválido: {cols['email']}")

    if "website" in cols:
        url = nz.normalize_url(cols["website"])
        if url:
            out["website"] = url
            out["domain"] = nz.extract_domain(cols["website"])
        else:
            errors.append(f"site inválido: {cols['website']}")

    city, uf_from_city = nz.split_city_state(cols.get("city")) if "city" in cols else (None, None)
    out["city"] = city
    state = nz.normalize_state(cols["state"]) if "state" in cols else None
    if "state" in cols and not state:
        errors.append(f"UF inválida: {cols['state']}")
    out["state"] = state or uf_from_city

    if "revenue" in cols:
        raw_rev = cols["revenue"]
        value = nz.parse_money(raw_rev)
        if value is None:
            errors.append(f"faturamento não reconhecido: {raw_rev}")
        else:
            period, source = _revenue_period(headers_of.get("revenue"), raw_rev, value)
            out["revenue"] = value
            out["revenue_period"] = period
            out["revenue_period_source"] = source
            out["revenue_range"] = list(nz.parse_money_range(raw_rev) or []) or None

    if "employees" in cols:
        employees = nz.parse_int(cols["employees"])
        if employees is None:
            errors.append(f"quantidade de funcionários não reconhecida: {cols['employees']}")
        out["employees"] = employees

    return out, errors


# ---------------------------------------------------------------- lote
def create_batch(db: Session, filename: str, content: bytes, user, origin_label: str | None,
                 sheet: str | None = None) -> ImportBatch:
    """Lê o arquivo e grava o lote com todas as linhas brutas (status pending) e o mapeamento sugerido.

    O atributo transitório `batch.sheets` (não persistido) traz as abas, para a resposta do upload.
    """
    table = read_table(content, filename, sheet)
    mapping = suggest_mapping(table.headers, table.rows)
    batch = ImportBatch(
        filename=(filename or "arquivo")[:255], file_type=table.file_type, sheet_name=table.sheet_name,
        origin_label=origin_label[:120] if origin_label else None, headers=table.headers, mapping=mapping,
        status="uploaded", total_rows=len(table.rows), created_by=getattr(user, "id", None),
    )
    db.add(batch)
    db.flush()
    for number, row in zip(table.row_numbers, table.rows, strict=True):
        db.add(ImportRawRecord(batch_id=batch.id, row_number=number, raw=row, status="pending", errors=[]))
    db.flush()
    audit(db, "import.upload", actor_id=getattr(user, "id", None), entity="import_batch", entity_id=batch.id,
          filename=batch.filename, rows=len(table.rows))
    batch.sheets = table.sheets  # type: ignore[attr-defined]
    return batch


def _brl(value: float) -> str:
    return companies_svc._brl(value)


def _revenue_info(db: Session, company, n: dict[str, Any], batch: ImportBatch, user) -> None:
    value = n.get("revenue")
    if value is None:
        return
    period = n.get("revenue_period") or "mensal"
    monthly = companies_svc.monthly_from(value, period)
    structured: dict[str, Any] = {
        "monthly_revenue": monthly, "original_value": value, "original_period": period,
        "period_source": n.get("revenue_period_source"),
    }
    if n.get("revenue_range"):
        structured["revenue_range"] = n["revenue_range"]
    label = "anual" if period == "anual" else "mensal"
    content = f"Faturamento informado na lista ({label}): {_brl(value)}"
    db.add(ManualInformation(
        company_id=company.id, category="faturamento", content=content, kind=ManualInfoKind.relato.value,
        source=f"lista importada: {batch.filename}", info_date=dt.datetime.now(dt.UTC).date(),
        confidence="media", classification="interno", external_use_allowed=False, ai_use_allowed=True,
        structured=structured, is_verified=False, created_by=getattr(user, "id", None),
    ))
    db.add(Evidence(company_id=company.id, stage="import", field="faturamento", value=structured,
                    source_type="lista", method="importacao_planilha", excerpt=f"{batch.filename}",
                    confidence=0.5))
    db.flush()


def confirm_batch(db: Session, batch: ImportBatch, mapping: dict[str, str | None], user,
                  start_enrichment: bool = False) -> dict[str, int]:
    """Normaliza, deduplica e cria/vincula empresas de todas as linhas do lote. Não faz commit."""
    if batch.status != "uploaded":
        raise ValueError("Lote já confirmado")
    clean_mapping = _validate_mapping(mapping, list(batch.headers or []))
    batch.mapping = clean_mapping
    label = batch.origin_label or batch.filename
    stats = {"imported": 0, "matched_existing": 0, "duplicates_flagged": 0, "invalid": 0}
    touched: dict[Any, Any] = {}
    source = "lista"

    records = db.scalars(select(ImportRawRecord).where(ImportRawRecord.batch_id == batch.id)
                         .order_by(ImportRawRecord.row_number)).all()
    for rec in records:
        n, errors = normalize_row(rec.raw, clean_mapping)
        rec.normalized = n
        rec.errors = errors
        if not has_identity(n):
            rec.status = "invalid"
            rec.errors = errors + ["sem identificação: informe nome, razão social, CNPJ válido ou site"]
            stats["invalid"] += 1
            continue

        company, candidates = dedup.find_existing(db, n)
        if company is not None:
            companies_svc.fill_empty_fields(db, company, n, source)
            companies_svc.record_evidence(db, company, n, source_type=source, stage="import",
                                          method="importacao_planilha", confidence=0.5)
            if not db.scalar(select(ManualInformation.id).where(
                    ManualInformation.company_id == company.id, ManualInformation.category == "faturamento",
                    ManualInformation.source == f"lista importada: {batch.filename}")) and n.get("revenue"):
                _revenue_info(db, company, n, batch, user)
            dedup.register_candidates(db, company, candidates)
            rec.company_id = company.id
            rec.status = "matched"
            stats["matched_existing"] += 1
            touched[company.id] = company
            continue

        company = companies_svc.build_company(
            db, n, user=user, origin="lista", origin_detail=label, source_type=source, stage="import",
            method="importacao_planilha", confidence=0.5)
        _revenue_info(db, company, n, batch, user)
        rec.company_id = company.id
        stats["imported"] += 1
        if candidates:
            dedup.register_candidates(db, company, candidates)
            rec.status = "duplicate"
            stats["duplicates_flagged"] += 1
        else:
            rec.status = "created"
        touched[company.id] = company
        db.flush()

    if start_enrichment:
        for company in touched.values():
            orchestrator.start_pipeline(db, company, requested_by=str(getattr(user, "id", "")) or None)

    batch.status = "imported"
    batch.imported_rows = stats["imported"]
    batch.duplicate_rows = stats["duplicates_flagged"]
    batch.invalid_rows = stats["invalid"]
    audit(db, "import.confirm", actor_id=getattr(user, "id", None), entity="import_batch", entity_id=batch.id,
          start_enrichment=start_enrichment, **stats)
    db.flush()
    return stats
