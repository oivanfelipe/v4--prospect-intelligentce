"""Base de conhecimento administrativa: documentos versionados, chunks, busca FTS e instruções globais.

Regras:
- Funções não fazem commit (quem chama comita).
- Só documentos ativos entram na busca. Classificação decide o que sai para IA ou para fora (ver docs/KNOWLEDGE_BASE.md).
- Arquivo original fica em settings.upload_dir/knowledge/<doc_id>/v<n>_<nome>; o texto extraído fica no banco.
"""
from __future__ import annotations

import hashlib
import re
import shutil
import unicodedata
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.enums import ContentClassification
from app.models import (
    KnowledgeChunk, KnowledgeDocument, KnowledgeDocumentVersion, PromptVersion, User,
)

KNOWLEDGE_CATEGORIES = (
    "institucional", "produtos", "servicos", "metodologias", "cases", "icp", "argumentos", "restricoes",
)
CLASSIFICATIONS = tuple(c.value for c in ContentClassification)
GLOBAL_INSTRUCTIONS = "global_instructions"


# ------------------------------------------------------------------ utilidades
def strip_accents(value: str) -> str:
    return "".join(ch for ch in unicodedata.normalize("NFKD", value) if not unicodedata.combining(ch))


def slugify(value: str) -> str:
    base = strip_accents(value).lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    return base[:150] or "documento"


def _unique_slug(db: Session, title: str) -> str:
    base = slugify(title)
    slug, n = base, 2
    while db.scalar(select(KnowledgeDocument.id).where(KnowledgeDocument.slug == slug)):
        slug = f"{base}-{n}"
        n += 1
    return slug


def _validate_meta(category: str, classification: str) -> None:
    if category not in KNOWLEDGE_CATEGORIES:
        raise ValueError(f"categoria inválida: {category} (aceitas: {', '.join(KNOWLEDGE_CATEGORIES)})")
    if classification not in CLASSIFICATIONS:
        raise ValueError(f"classificação inválida: {classification} (aceitas: {', '.join(CLASSIFICATIONS)})")


# ------------------------------------------------------------------ chunking
_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


def _split_sections(text_: str) -> list[tuple[str | None, str]]:
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    for line in text_.splitlines():
        m = _HEADING.match(line)
        if m:
            sections.append((m.group(2).strip(), []))
        else:
            sections[-1][1].append(line)
    return [(h, "\n".join(lines).strip()) for h, lines in sections if "\n".join(lines).strip() or h]


def _hard_split(paragraph: str, max_chars: int) -> list[str]:
    """Quebra um parágrafo longo em sentenças, e sentenças longas em fatias."""
    sentences = re.split(r"(?<=[.!?])\s+", paragraph)
    pieces: list[str] = []
    buf = ""
    for sent in sentences:
        while len(sent) > max_chars:
            if buf:
                pieces.append(buf)
                buf = ""
            pieces.append(sent[:max_chars])
            sent = sent[max_chars:]
        if buf and len(buf) + 1 + len(sent) > max_chars:
            pieces.append(buf)
            buf = sent
        else:
            buf = f"{buf} {sent}".strip()
    if buf:
        pieces.append(buf)
    return pieces


def _overlap_tail(chunk: str, overlap: int) -> str:
    if overlap <= 0 or len(chunk) <= overlap:
        return ""
    tail = chunk[-overlap:]
    space = tail.find(" ")
    return tail[space + 1:] if space != -1 else tail


def chunk_markdown(text_: str, max_chars: int = 1800, overlap: int = 200) -> list[tuple[str | None, str]]:
    """Divide markdown em trechos (cabeçalho, texto). Respeita cabeçalhos e parágrafos; overlap só dentro da seção."""
    out: list[tuple[str | None, str]] = []
    for heading, body in _split_sections(text_):
        if not body:
            continue
        # trechos longos são quebrados em limite menor que max_chars para que o overlap sempre caiba
        limit = max(max_chars - overlap - 2, max_chars // 2) if overlap > 0 else max_chars
        paragraphs: list[str] = []
        for para in re.split(r"\n\s*\n", body):
            para = para.strip()
            if not para:
                continue
            paragraphs.extend([para] if len(para) <= limit else _hard_split(para, limit))
        buf = ""
        for para in paragraphs:
            if not buf:
                buf = para
                continue
            if len(buf) + 2 + len(para) <= max_chars:
                buf = f"{buf}\n\n{para}"
                continue
            out.append((heading, buf))
            tail = _overlap_tail(buf, overlap)
            candidate = f"{tail}\n\n{para}" if tail else para
            buf = candidate if len(candidate) <= max_chars else para
        if buf:
            out.append((heading, buf))
    return out


# ------------------------------------------------------------------ documentos
def _store_original(doc_id: uuid.UUID, version: int, filename: str, data: bytes) -> str:
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", filename)[:200] or "arquivo"
    folder = Path(get_settings().upload_dir) / "knowledge" / str(doc_id)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"v{version}_{safe_name}"
    path.write_bytes(data)
    return str(path)


def _index_version(db: Session, doc: KnowledgeDocument, version: int, content: str) -> int:
    """Recria os chunks da versão informada. Retorna o número de chunks gerados."""
    db.execute(text("DELETE FROM knowledge_chunks WHERE document_id = :d AND version = :v"),
               {"d": doc.id, "v": version})
    chunks = chunk_markdown(content)
    for ordinal, (heading, body) in enumerate(chunks):
        # heading vazio (e não NULL): a coluna tsv gerada da migração 0001 é NULL quando heading é NULL
        db.add(KnowledgeChunk(document_id=doc.id, version=version, ordinal=ordinal, heading=heading or "",
                              text=body, token_estimate=len(body) // 4))
    db.flush()
    return len(chunks)


def create_document(db: Session, *, title: str, category: str, classification: str, content: str,
                    file_type: str = "md", source_url: str | None = None, original_filename: str | None = None,
                    file_bytes: bytes | None = None, user: User | None = None,
                    collected_at=None, tags: list[str] | None = None,
                    slug: str | None = None) -> KnowledgeDocument:
    """Cria documento na versão 1 com chunks. Não comita. `slug` fixo (ex.: seed) ou derivado do título."""
    _validate_meta(category, classification)
    if not content or not content.strip():
        raise ValueError("conteúdo vazio")
    if slug is not None and db.scalar(select(KnowledgeDocument.id).where(KnowledgeDocument.slug == slug)):
        raise ValueError(f"slug já existe: {slug}")
    doc = KnowledgeDocument(
        id=uuid.uuid4(), title=title.strip()[:255], slug=slug or _unique_slug(db, title), category=category,
        classification=classification, source_url=source_url, collected_at=collected_at,
        file_type=file_type, current_version=1, active=True, tags=tags or [],
        created_by=user.id if user else None,
    )
    db.add(doc)
    db.flush()
    storage = _store_original(doc.id, 1, original_filename or f"{doc.slug}.{file_type}", file_bytes) \
        if file_bytes else None
    db.add(KnowledgeDocumentVersion(
        document_id=doc.id, version=1, content=content, original_filename=original_filename,
        storage_path=storage, sha256=hashlib.sha256(file_bytes or content.encode()).hexdigest(),
        created_by=user.id if user else None,
    ))
    _index_version(db, doc, 1, content)
    return doc


def add_version(db: Session, doc: KnowledgeDocument, *, content: str, original_filename: str | None = None,
                file_bytes: bytes | None = None, user: User | None = None) -> KnowledgeDocumentVersion:
    """Cria nova versão (substitui o conteúdo vigente) e reindexa. Não comita."""
    if not content or not content.strip():
        raise ValueError("conteúdo vazio")
    new_version = doc.current_version + 1
    storage = _store_original(doc.id, new_version, original_filename or f"{doc.slug}.{doc.file_type}", file_bytes) \
        if file_bytes else None
    row = KnowledgeDocumentVersion(
        document_id=doc.id, version=new_version, content=content, original_filename=original_filename,
        storage_path=storage, sha256=hashlib.sha256(file_bytes or content.encode()).hexdigest(),
        created_by=user.id if user else None,
    )
    db.add(row)
    doc.current_version = new_version
    db.flush()
    _index_version(db, doc, new_version, content)
    return row


def reindex(db: Session, doc: KnowledgeDocument) -> int:
    """Apaga todos os chunks do documento e recria a partir da versão vigente. Retorna nº de chunks."""
    current = db.scalar(select(KnowledgeDocumentVersion).where(
        KnowledgeDocumentVersion.document_id == doc.id, KnowledgeDocumentVersion.version == doc.current_version))
    if current is None:
        raise ValueError("versão vigente não encontrada")
    db.execute(text("DELETE FROM knowledge_chunks WHERE document_id = :d"), {"d": doc.id})
    return _index_version(db, doc, doc.current_version, current.content)


def set_active(db: Session, doc: KnowledgeDocument, active: bool) -> None:
    doc.active = active


def delete_document(db: Session, doc: KnowledgeDocument) -> None:
    """Remove documento, versões e chunks (cascata no banco) e os arquivos originais."""
    folder = Path(get_settings().upload_dir) / "knowledge" / str(doc.id)
    shutil.rmtree(folder, ignore_errors=True)
    db.delete(doc)
    db.flush()


# ------------------------------------------------------------------ busca
_SEARCH_WEBSEARCH = """
SELECT c.id AS chunk_id, c.document_id, d.title, c.heading, c.text,
       ts_rank_cd(c.tsv, websearch_to_tsquery('portuguese', immutable_unaccent(:q))) AS rank,
       d.classification
FROM knowledge_chunks c
JOIN knowledge_documents d ON d.id = c.document_id AND d.current_version = c.version
WHERE d.active AND d.classification = ANY(:classes) {cat_filter}
  AND c.tsv @@ websearch_to_tsquery('portuguese', immutable_unaccent(:q))
ORDER BY rank DESC, c.id
LIMIT :limit
"""

_SEARCH_OR = """
SELECT c.id AS chunk_id, c.document_id, d.title, c.heading, c.text,
       ts_rank_cd(c.tsv, to_tsquery('portuguese', :tsq)) AS rank,
       d.classification
FROM knowledge_chunks c
JOIN knowledge_documents d ON d.id = c.document_id AND d.current_version = c.version
WHERE d.active AND d.classification = ANY(:classes) {cat_filter}
  AND c.tsv @@ to_tsquery('portuguese', :tsq)
ORDER BY rank DESC, c.id
LIMIT :limit
"""


def _or_tsquery(query: str) -> str | None:
    """Termos sem acento, só palavras, unidos por OR (uso em to_tsquery)."""
    terms = []
    for token in re.findall(r"\w+", strip_accents(query).lower()):
        if len(token) >= 2 and token not in terms:
            terms.append(token)
    return " | ".join(terms) if terms else None


def search(db: Session, query: str, *, categories: list[str] | None = None, allowed_classifications: list[str],
           limit: int = 6, max_chars: int = 4000) -> list[dict[str, Any]]:
    """Busca FTS em português (acentos ignorados). Fallback com OR entre termos quando AND/websearch não acha nada."""
    query = (query or "").strip()
    classes = [c for c in allowed_classifications if c in CLASSIFICATIONS]
    if not query or not classes:
        return []
    params: dict[str, Any] = {"q": query, "classes": classes, "limit": limit}
    cat_filter = ""
    if categories:
        cat_filter = "AND d.category = ANY(:cats)"
        params["cats"] = list(categories)
    rows = db.execute(text(_SEARCH_WEBSEARCH.format(cat_filter=cat_filter)), params).mappings().all()
    if not rows:
        tsq = _or_tsquery(query)
        if tsq:
            params["tsq"] = tsq
            rows = db.execute(text(_SEARCH_OR.format(cat_filter=cat_filter)), params).mappings().all()
    results: list[dict[str, Any]] = []
    total = 0
    for row in rows:
        body = row["text"]
        if total + len(body) > max_chars:
            if results:
                break
            body = body[:max_chars]
        total += len(body)
        results.append({
            "chunk_id": row["chunk_id"], "document_id": str(row["document_id"]), "title": row["title"],
            "heading": row["heading"] or None, "text": body, "rank": float(row["rank"]),
            "classification": row["classification"],
        })
        if total >= max_chars:
            break
    return results


# ------------------------------------------------------------------ instruções globais
def get_active_instructions(db: Session, name: str = GLOBAL_INSTRUCTIONS) -> PromptVersion | None:
    return db.scalar(select(PromptVersion).where(PromptVersion.name == name, PromptVersion.active.is_(True))
                     .order_by(PromptVersion.version.desc()).limit(1))


def list_instruction_versions(db: Session, name: str = GLOBAL_INSTRUCTIONS) -> list[PromptVersion]:
    return list(db.scalars(select(PromptVersion).where(PromptVersion.name == name)
                           .order_by(PromptVersion.version.desc())))


def save_instructions(db: Session, content: str, user: User | None, notes: str | None = None,
                      name: str = GLOBAL_INSTRUCTIONS) -> PromptVersion:
    """Cria nova versão ativa e desativa as anteriores do mesmo nome. Não comita."""
    if not content or not content.strip():
        raise ValueError("instruções vazias")
    last = db.scalar(select(PromptVersion.version).where(PromptVersion.name == name)
                     .order_by(PromptVersion.version.desc()).limit(1)) or 0
    for old in db.scalars(select(PromptVersion).where(PromptVersion.name == name, PromptVersion.active.is_(True))):
        old.active = False
    row = PromptVersion(name=name, version=last + 1, content=content.strip(), active=True, notes=notes,
                        created_by=user.id if user else None)
    db.add(row)
    db.flush()
    return row
