"""Extração de texto de uploads para a base de conhecimento (md, txt, pdf, docx, csv, xlsx).

Saída sempre em markdown puro. Tabelas (csv, xlsx, tabelas do docx) viram tabela markdown, limitadas a
MAX_TABLE_ROWS linhas. Nenhum conteúdo do arquivo é executado: é tratado como dado.
"""
from __future__ import annotations

import csv
import io
from pathlib import PurePosixPath

from app.config import get_settings

SUPPORTED_EXTENSIONS = (".md", ".txt", ".pdf", ".docx", ".csv", ".xlsx")
MAX_TABLE_ROWS = 2000


class DocExtractError(ValueError):
    """Arquivo não pode ser convertido em texto (formato, tamanho ou conteúdo inválido)."""


class UnsupportedFileType(DocExtractError):
    pass


class FileTooLarge(DocExtractError):
    pass


def file_extension(filename: str) -> str:
    return PurePosixPath(filename or "").suffix.lower()


def validate_upload(filename: str, size_bytes: int) -> str:
    """Valida extensão e tamanho. Retorna a extensão normalizada (ex.: '.pdf')."""
    ext = file_extension(filename)
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileType(f"tipo não suportado: {ext or 'sem extensão'} (aceitos: {', '.join(SUPPORTED_EXTENSIONS)})")
    limit = get_settings().max_upload_mb * 1024 * 1024
    if size_bytes > limit:
        raise FileTooLarge(f"arquivo excede o limite de {get_settings().max_upload_mb} MB")
    return ext


def extract_text(filename: str, data: bytes) -> str:
    """Converte o conteúdo do arquivo em markdown. Levanta DocExtractError em caso de falha."""
    ext = validate_upload(filename, len(data))
    if ext in (".md", ".txt"):
        return _decode(data).strip()
    if ext == ".pdf":
        return _extract_pdf(data)
    if ext == ".docx":
        return _extract_docx(data)
    if ext == ".csv":
        return _extract_csv(data)
    return _extract_xlsx(data)


# ------------------------------------------------------------------ helpers
def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value).replace("\r", " ").replace("\n", " ").strip()
    return text.replace("|", "\\|")


def markdown_table(rows: list[list[object]]) -> str:
    """Tabela markdown com a primeira linha como cabeçalho. Limita a MAX_TABLE_ROWS linhas de dados."""
    rows = [r for r in rows if any(_cell(c) for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    norm = [[_cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
    header, body = norm[0], norm[1:]
    truncated = len(body) > MAX_TABLE_ROWS
    body = body[:MAX_TABLE_ROWS]
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in body]
    if truncated:
        lines.append(f"\n_(tabela truncada em {MAX_TABLE_ROWS} linhas)_")
    return "\n".join(lines)


# ------------------------------------------------------------------ formatos
def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except (PdfReadError, ValueError, KeyError, IndexError, TypeError) as e:
        raise DocExtractError(f"PDF inválido ou corrompido: {type(e).__name__}") from e
    text = "\n\n".join(p for p in pages if p)
    if not text.strip():
        raise DocExtractError("PDF sem texto extraível (provavelmente digitalizado; envie a versão em texto)")
    return text


def _extract_docx(data: bytes) -> str:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        doc = Document(io.BytesIO(data))
    except Exception as e:  # python-docx levanta exceções variadas para arquivos inválidos
        raise DocExtractError(f"DOCX inválido: {type(e).__name__}") from e

    parts: list[str] = []
    body = doc.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = Paragraph(child, doc)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            if style.lower().startswith("heading") or style.lower().startswith("título"):
                level = "".join(ch for ch in style if ch.isdigit())
                prefix = "#" * min(int(level or 2), 6)
                parts.append(f"{prefix} {text}")
            else:
                parts.append(text)
        elif tag == "tbl":
            table = Table(child, doc)
            rows = [[cell.text for cell in row.cells] for row in table.rows]
            md = markdown_table(rows)
            if md:
                parts.append(md)
    text = "\n\n".join(parts).strip()
    if not text:
        raise DocExtractError("DOCX sem texto")
    return text


def _extract_csv(data: bytes) -> str:
    text = _decode(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    md = markdown_table(rows)
    if not md:
        raise DocExtractError("CSV sem linhas")
    return md


def _extract_xlsx(data: bytes) -> str:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:
        raise DocExtractError(f"XLSX inválido: {type(e).__name__}") from e
    blocks: list[str] = []
    try:
        for ws in wb.worksheets:
            # cabeçalho + MAX_TABLE_ROWS + 1 para detectar truncamento
            rows = [list(r) for r in ws.iter_rows(values_only=True, max_row=MAX_TABLE_ROWS + 2)]
            md = markdown_table(rows)
            if md:
                blocks.append(f"## {ws.title}\n\n{md}")
    finally:
        wb.close()
    if not blocks:
        raise DocExtractError("XLSX sem dados")
    return "\n\n".join(blocks)
