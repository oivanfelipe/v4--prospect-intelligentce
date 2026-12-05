"""Base de conhecimento: chunking, extração, documentos/versões, busca FTS, instruções, seed e permissões."""
import io
from pathlib import Path

import pytest

from app.config import get_settings
from app.models import KnowledgeChunk, KnowledgeDocument, PromptVersion
from app.seeds.knowledge_seed import parse_front_matter, seed_knowledge
from app.services import knowledge as kb
from app.services.doc_extract import DocExtractError, UnsupportedFileType, extract_text

REPO_KNOWLEDGE = Path(__file__).resolve().parents[2] / "docs" / "knowledge"


@pytest.fixture
def upload_dir(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "upload_dir", str(tmp_path / "uploads"))
    return tmp_path / "uploads"


# ------------------------------------------------------------------ chunking
def test_chunk_respects_headings_and_paragraphs():
    text = "# Titulo\n\nIntro curta.\n\n## Secao A\n\nPrimeiro paragrafo.\n\nSegundo paragrafo.\n\n## Secao B\n\nOutro."
    chunks = kb.chunk_markdown(text, max_chars=1800, overlap=200)
    assert [h for h, _ in chunks] == ["Titulo", "Secao A", "Secao B"]
    assert "Primeiro paragrafo." in chunks[1][1] and "Segundo paragrafo." in chunks[1][1]


def test_chunk_splits_long_text_with_overlap_inside_section():
    para = " ".join(f"frase{i} do paragrafo longo." for i in range(200))
    chunks = kb.chunk_markdown(f"## Longo\n\n{para}", max_chars=500, overlap=60)
    assert len(chunks) > 3
    assert all(len(body) <= 500 for _, body in chunks)
    assert all(h == "Longo" for h, _ in chunks)
    # overlap: o início de cada trecho repete o fim do anterior
    assert chunks[1][1].split()[0] in chunks[0][1]


def test_chunk_empty_text_returns_nothing():
    assert kb.chunk_markdown("   \n\n  ") == []


# ------------------------------------------------------------------ extração
def test_extract_md_and_txt_and_unsupported():
    assert extract_text("a.md", "# Oi\n\ntexto".encode()) == "# Oi\n\ntexto"
    assert extract_text("a.txt", "linha".encode("utf-8")) == "linha"
    with pytest.raises(UnsupportedFileType):
        extract_text("a.exe", b"x")


def test_extract_rejects_too_large(monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    with pytest.raises(DocExtractError, match="limite"):
        extract_text("a.md", b"x")


def test_extract_csv_as_markdown_table():
    md = extract_text("t.csv", "nome;valor\nAna;10\nBeto;20".encode())
    assert "| nome | valor |" in md and "| Beto | 20 |" in md


def test_extract_xlsx_generated_in_test():
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Metas"
    ws.append(["indicador", "meta"])
    ws.append(["CPL", "R$ 40"])
    buf = io.BytesIO()
    wb.save(buf)
    md = extract_text("m.xlsx", buf.getvalue())
    assert "## Metas" in md and "| CPL | R$ 40 |" in md


def test_extract_docx_with_table_generated_in_test():
    from docx import Document

    doc = Document()
    doc.add_heading("Processo comercial", level=2)
    doc.add_paragraph("Texto do processo.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "etapa"
    table.cell(0, 1).text = "prazo"
    table.cell(1, 0).text = "diagnóstico"
    table.cell(1, 1).text = "semana 1"
    buf = io.BytesIO()
    doc.save(buf)
    md = extract_text("p.docx", buf.getvalue())
    assert "## Processo comercial" in md and "Texto do processo." in md
    assert "| diagnóstico | semana 1 |" in md


def test_extract_pdf_without_text_and_invalid_pdf():
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    with pytest.raises(DocExtractError, match="PDF sem texto extraível"):
        extract_text("vazio.pdf", buf.getvalue())
    with pytest.raises(DocExtractError, match="PDF inválido"):
        extract_text("ruim.pdf", b"isto nao e um pdf")


# ------------------------------------------------------------------ documentos, versões, busca
def test_create_version_reindex_and_search_with_accents(db, admin_user, upload_dir):
    doc = kb.create_document(db, title="Orçamento de mídia", category="metodologias", classification="publico",
                             content="# Verba\n\nO orçamento de mídia deve seguir a meta de receita.",
                             file_type="md", user=admin_user, original_filename="verba.md",
                             file_bytes=b"# Verba")
    db.commit()
    assert doc.slug == "orcamento-de-midia" and doc.current_version == 1
    assert (upload_dir / "knowledge" / str(doc.id) / "v1_verba.md").is_file()

    hits = kb.search(db, "orcamento", allowed_classifications=["publico"])
    assert hits and hits[0]["title"] == "Orçamento de mídia" and hits[0]["classification"] == "publico"
    assert kb.search(db, "ORÇAMENTO", allowed_classifications=["publico"])  # acentos e caixa ignorados

    kb.add_version(db, doc, content="Nova versão fala de CPA e não de verba.", user=admin_user)
    db.commit()
    assert doc.current_version == 2
    assert kb.search(db, "cpa", allowed_classifications=["publico"])
    assert not kb.search(db, "orcamento", allowed_classifications=["publico"])  # versão antiga não indexada

    kb.reindex(db, doc)
    db.commit()
    n_chunks = db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc.id).count()
    assert n_chunks == len(kb.chunk_markdown("Nova versão fala de CPA e não de verba."))


def test_search_or_fallback_when_one_term_is_missing(db, admin_user):
    kb.create_document(db, title="Ticket", category="institucional", classification="publico",
                       content="Métrica de ticket médio e ciclo de vendas.", user=admin_user)
    db.commit()
    # 'ticket' existe, 'zzqx' não: AND falha, o OR encontra
    hits = kb.search(db, "ticket zzqx", allowed_classifications=["publico"])
    assert hits and "ticket" in hits[0]["text"].lower()


def test_search_filters_classification_category_and_active(db, admin_user):
    kb.create_document(db, title="Interno", category="institucional", classification="interno",
                       content="segredo comercial da operação", user=admin_user)
    kb.create_document(db, title="Publico", category="cases", classification="publico",
                       content="segredo público de cases", user=admin_user)
    off = kb.create_document(db, title="Desativado", category="cases", classification="publico",
                             content="segredo desativado", user=admin_user)
    off.active = False
    db.commit()
    by_class = kb.search(db, "segredo", allowed_classifications=["publico", "autorizado_comercial"])
    assert [h["title"] for h in by_class] == ["Publico"]
    by_cat = kb.search(db, "segredo", categories=["institucional"], allowed_classifications=["interno"])
    assert [h["title"] for h in by_cat] == ["Interno"]
    assert kb.search(db, "segredo", allowed_classifications=[]) == []


def test_search_respects_max_chars(db, admin_user):
    kb.create_document(db, title="Longo", category="institucional", classification="publico",
                       content=" ".join(["palavra"] * 800), user=admin_user)
    db.commit()
    hits = kb.search(db, "palavra", allowed_classifications=["publico"], max_chars=300)
    assert sum(len(h["text"]) for h in hits) <= 300


def test_invalid_metadata_is_rejected(db, admin_user):
    with pytest.raises(ValueError, match="categoria"):
        kb.create_document(db, title="X", category="inventada", classification="publico", content="abc",
                           user=admin_user)
    with pytest.raises(ValueError, match="classificação"):
        kb.create_document(db, title="X", category="cases", classification="secreto", content="abc",
                           user=admin_user)


def test_delete_document_removes_chunks(db, admin_user, upload_dir):
    doc = kb.create_document(db, title="Apagar", category="cases", classification="publico", content="texto a apagar",
                             user=admin_user, file_bytes=b"x", original_filename="a.md")
    db.commit()
    doc_id = doc.id
    kb.delete_document(db, doc)
    db.commit()
    assert db.get(KnowledgeDocument, doc_id) is None
    assert db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc_id).count() == 0


# ------------------------------------------------------------------ instruções globais
def test_instructions_are_versioned_with_single_active(db, admin_user):
    v1 = kb.save_instructions(db, "Instrução versão um com conteúdo suficiente.", admin_user, "primeira")
    v2 = kb.save_instructions(db, "Instrução versão dois com conteúdo suficiente.", admin_user, "segunda")
    db.commit()
    assert (v1.version, v2.version) == (1, 2)
    active = db.query(PromptVersion).filter(PromptVersion.name == "global_instructions",
                                            PromptVersion.active.is_(True)).all()
    assert [p.version for p in active] == [2]
    assert kb.get_active_instructions(db).version == 2
    assert [p.version for p in kb.list_instruction_versions(db)] == [2, 1]


# ------------------------------------------------------------------ seed
def test_front_matter_parser_supports_json_flow_sources():
    raw = '---\ntitle: "Exemplo: com dois pontos"\ncategory: cases\nsources: [{"url": "https://x.test", "version": "abc"}]\n---\n\n# Corpo\n'
    meta, body = parse_front_matter(raw)
    assert meta["title"] == "Exemplo: com dois pontos" and meta["category"] == "cases"
    assert meta["sources"][0]["url"] == "https://x.test"
    assert body.startswith("# Corpo")


def test_seed_is_idempotent_and_creates_initial_instructions(db, tmp_path, upload_dir):
    (tmp_path / "v4-teste.md").write_text(
        '---\ntitle: "V4 teste"\ncategory: institucional\nclassification: publico\n'
        'sources: [{"url": "https://www.v4company.com/", "collected_at": "2026-12-05", "version": "abc123"}]\n---\n\n'
        "# Teste\n\nConteúdo de teste sobre assessoria.\n", encoding="utf-8")
    first = seed_knowledge(db, seed_dir=tmp_path)
    db.commit()
    assert first["criados"] == ["v4-teste"] and first["instrucoes"] == "criada v1"
    second = seed_knowledge(db, seed_dir=tmp_path)
    db.commit()
    assert second["criados"] == [] and second["existentes"] == ["v4-teste"]
    assert second["instrucoes"] == "existente (mantida)"
    assert db.query(PromptVersion).count() == 1


def test_seed_imports_repository_knowledge_docs(db, upload_dir):
    report = seed_knowledge(db, seed_dir=REPO_KNOWLEDGE)
    db.commit()
    assert not report["erros"], report["erros"]
    slugs = {d.slug for d in db.query(KnowledgeDocument).all()}
    assert {"v4-contexto-institucional", "v4-restricoes-comerciais", "v4-cases-publicos"} <= slugs
    assert kb.search(db, "Destrava Receita", allowed_classifications=["publico"])
    instr = kb.get_active_instructions(db)
    assert instr is not None and "consultor estratégico de crescimento" in instr.content


# ------------------------------------------------------------------ rotas: permissões
def test_operator_cannot_access_knowledge_routes(operator_client):
    assert operator_client.get("/api/knowledge/documents").status_code == 403
    assert operator_client.get("/api/knowledge/search?q=teste").status_code == 403
    assert operator_client.get("/api/knowledge/instructions").status_code == 403


def test_admin_creates_json_document_and_searches(admin_client, upload_dir):
    r = admin_client.post("/api/knowledge/documents", json={
        "title": "Política de desconto", "category": "restricoes", "classification": "autorizado_comercial",
        "content": "Não prometer desconto sem aprovação da diretoria comercial.",
    })
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    assert r.json()["chunks"] >= 1
    s = admin_client.get("/api/knowledge/search", params={"q": "desconto"}).json()
    assert s and s[0]["document_id"] == doc_id
    assert admin_client.get(f"/api/knowledge/documents/{doc_id}").json()["content"].startswith("Não prometer")


def test_admin_uploads_multipart_and_rejects_bad_type(admin_client, upload_dir):
    r = admin_client.post(
        "/api/knowledge/documents",
        data={"title": "Tabela", "category": "produtos", "classification": "publico"},
        files={"file": ("tabela.csv", "produto;preço\nCRM;sob consulta".encode(), "text/csv")},
    )
    assert r.status_code == 201, r.text
    assert r.json()["file_type"] == "csv"
    bad = admin_client.post(
        "/api/knowledge/documents",
        data={"title": "Virus", "category": "produtos", "classification": "publico"},
        files={"file": ("x.exe", b"MZ", "application/octet-stream")},
    )
    assert bad.status_code == 422


def test_instructions_put_creates_new_active_version(admin_client):
    r = admin_client.put("/api/knowledge/instructions", json={"content": "Instruções administrativas de teste v2.",
                                                               "notes": "teste"})
    assert r.status_code == 200 and r.json()["version"] == 1
    r2 = admin_client.put("/api/knowledge/instructions", json={"content": "Instruções administrativas de teste v3.",
                                                                "notes": "teste"})
    assert r2.json()["version"] == 2
    assert admin_client.get("/api/knowledge/instructions").json()["version"] == 2
    assert len(admin_client.get("/api/knowledge/instructions/versions").json()) == 2
