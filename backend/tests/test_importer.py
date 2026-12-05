"""Importação: leitura de CSV/XLSX/XLS, mapeamento de cabeçalhos, normalização de linhas e confirmação em lote."""
import io
from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import select

from app.models import (
    Company,
    CompanyIdentifier,
    DuplicateCandidate,
    Evidence,
    ImportRawRecord,
    ManualInformation,
)
from app.pipeline import orchestrator
from app.services import importer
from app.services import normalize as nz
from app.services.importer import (
    create_batch,
    has_identity,
    normalize_row,
    read_file,
    read_table,
    suggest_mapping,
)

FIXTURES = Path(__file__).parent / "fixtures"
CSV_PATH = FIXTURES / "lista_exemplo.csv"
XLSX_PATH = FIXTURES / "lista_exemplo.xlsx"


@pytest.fixture(autouse=True)
def _scoring_stub(monkeypatch):
    """`services.scoring` ainda pode não existir: stub local para o orquestrador não falhar."""
    import importlib.util
    import sys
    import types

    if importlib.util.find_spec("app.services.scoring") is None:
        mod = types.ModuleType("app.services.scoring")
        mod.recompute_scores = lambda *a, **k: None
        monkeypatch.setitem(sys.modules, "app.services.scoring", mod)
        import app.services as pkg
        monkeypatch.setattr(pkg, "scoring", mod, raising=False)
    else:
        monkeypatch.setattr("app.services.scoring.recompute_scores", lambda *a, **k: None, raising=False)


def _xlsx_bytes(rows: list[list], sheet: str = "Plan1") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- mapeamento de cabeçalhos
def test_suggest_mapping_pt_br_headers():
    headers = ["Nome Fantasia", "Razão Social", "CNPJ/CPF", "Whats", "Município/UF", "Faixa de Faturamento",
               "Site", "Segmento", "Funcionários", "E-mail", "Responsável", "Observações", "Data de contato"]
    m = suggest_mapping(headers)
    assert m["Nome Fantasia"] == "name"
    assert m["Razão Social"] == "legal_name"
    assert m["CNPJ/CPF"] == "cnpj"
    assert m["Whats"] == "phone"
    assert m["Município/UF"] == "city"
    assert m["Faixa de Faturamento"] == "revenue"
    assert m["Site"] == "website"
    assert m["Segmento"] == "segment"
    assert m["Funcionários"] == "employees"
    assert m["E-mail"] == "email"
    assert m["Responsável"] == "contact_name"
    assert m["Observações"] == "notes"
    assert m["Data de contato"] is None


def test_suggest_mapping_one_header_per_field_best_score_wins():
    m = suggest_mapping(["Nome", "Nome Fantasia"])
    assert m["Nome Fantasia"] == "name"
    assert m["Nome"] is None


def test_suggest_mapping_infers_by_content_for_generic_headers():
    rows = [{"Coluna A": "19.131.243/0001-97", "Coluna B": "www.exemplo.com.br", "Coluna C": "(11) 98765-4321"},
            {"Coluna A": "11.222.333/0001-81", "Coluna B": "loja.com.br", "Coluna C": "11 3333-4444"},
            {"Coluna A": "19131243000197", "Coluna B": "site.com", "Coluna C": "21 99999-0000"}]
    m = suggest_mapping(["Coluna A", "Coluna B", "Coluna C"], rows)
    assert m == {"Coluna A": "cnpj", "Coluna B": "website", "Coluna C": "phone"}


# ---------------------------------------------------------------- leitura de arquivos
def test_read_csv_latin1_semicolon_fixture():
    sheets, headers, rows = read_file(CSV_PATH, "lista_exemplo.csv")
    assert sheets == []
    assert "Razão Social" in headers and "Município/UF" in headers
    assert len(rows) == 5  # linha em branco final ignorada
    assert rows[0]["Razão Social"] == "Padaria São João Ltda"  # acento preservado (latin-1 decodificado)
    assert rows[0]["CNPJ/CPF"] == "19.131.243/0001-97"  # valor original preservado


def test_read_csv_utf8_comma_delimiter():
    data = b"nome,cidade\nPadaria A,Campinas\nPadaria B,Santos\n"
    _, headers, rows = read_file(data, "x.csv")
    assert headers == ["nome", "cidade"]
    assert rows[1] == {"nome": "Padaria B", "cidade": "Santos"}


def test_read_xlsx_first_sheet_skips_blank_and_keeps_numeric_cnpj_text():
    sheets, headers, rows = read_file(XLSX_PATH, "lista_exemplo.xlsx")
    assert sheets == ["Clientes", "Outra"]
    assert headers[:2] == ["Empresa", "CNPJ"]
    assert len(rows) == 3
    assert rows[0]["CNPJ"] == "19131243000197"


def test_read_xlsx_generated_in_memory_and_selected_sheet():
    content = _xlsx_bytes([["Empresa", "UF"], ["Acme", "SP"]], sheet="Dados")
    table = read_table(content, "acme.xlsx")
    assert table.sheet_name == "Dados"
    assert table.rows == [{"Empresa": "Acme", "UF": "SP"}]
    assert table.row_numbers == [2]


def test_read_xlsx_missing_sheet_and_empty_sheet_raise():
    content = _xlsx_bytes([["Empresa"], ["Acme"]], sheet="Dados")
    with pytest.raises(ValueError, match="Aba não encontrada"):
        read_table(content, "acme.xlsx", sheet="Inexistente")
    with pytest.raises(ValueError, match="Arquivo vazio"):
        read_table(_xlsx_bytes([[None]]), "vazio.xlsx")


def test_read_xls_corrupted_and_unsupported_formats():
    with pytest.raises(ValueError, match="Não foi possível ler"):
        read_table(b"isto nao e um xls", "lista.xls")
    with pytest.raises(ValueError, match="Formato não suportado"):
        read_table(b"{}", "lista.json")


# ---------------------------------------------------------------- normalização de linhas
def test_normalize_row_full_line_from_fixture():
    raw = {"Nome Fantasia": "Padaria São João", "Razão Social": "Padaria São João Ltda",
           "CNPJ/CPF": "19.131.243/0001-97", "Whats": "(11) 98765-4321 / 11 3333-2222",
           "Município/UF": "São Paulo/SP", "Faixa de Faturamento": "100k-500k",
           "Site": "www.padariasaojoao.com.br", "Funcionários": "25", "E-mail": "Contato@Padaria.com.br",
           "Responsável": "maria souza"}
    m = suggest_mapping(list(raw))
    n, errors = normalize_row(raw, m)
    assert errors == []
    assert n["cnpj"] == "19131243000197"
    assert n["phones"] == ["5511987654321", "551133332222"] and n["phone"] == "5511987654321"
    assert n["city"] == "São Paulo" and n["state"] == "SP"
    assert n["domain"] == "padariasaojoao.com.br"
    assert n["revenue"] == 300000.0 and n["revenue_range"] == [100000.0, 500000.0]
    assert n["revenue_period"] == "mensal" and n["revenue_period_source"] == "padrao"
    assert n["employees"] == 25
    assert n["emails"] == ["contato@padaria.com.br"]
    assert n["contact_name"] == "Maria Souza"


def test_revenue_period_from_header_value_and_heuristic():
    m = {"Faturamento anual": "revenue"}
    n, _ = normalize_row({"Faturamento anual": "R$ 2,4 mi"}, m)
    assert (n["revenue"], n["revenue_period"], n["revenue_period_source"]) == (2_400_000.0, "anual", "cabecalho")
    n, _ = normalize_row({"Receita": "R$ 300 mil por mês"}, {"Receita": "revenue"})
    assert (n["revenue_period"], n["revenue_period_source"]) == ("mensal", "valor")
    n, _ = normalize_row({"Faturamento": "6000000"}, {"Faturamento": "revenue"})
    assert (n["revenue_period"], n["revenue_period_source"]) == ("anual", "heuristica")
    n, _ = normalize_row({"Faturamento": "300000"}, {"Faturamento": "revenue"})
    assert (n["revenue_period"], n["revenue_period_source"]) == ("mensal", "padrao")


def test_invalid_values_are_errors_but_identity_decides_validity():
    n, errors = normalize_row({"Empresa": "Acme", "CNPJ": "123", "UF": "XX"},
                              {"Empresa": "name", "CNPJ": "cnpj", "UF": "state"})
    assert has_identity(n)
    assert any("CNPJ inválido" in e for e in errors) and any("UF inválida" in e for e in errors)
    n, _ = normalize_row({"Telefone": "(11) 98765-4321"}, {"Telefone": "phone"})
    assert not has_identity(n)  # só telefone não identifica empresa


# ---------------------------------------------------------------- lote: preservação e confirmação
def test_create_batch_preserves_raw_rows(db, operator_user):
    batch = create_batch(db, "lista_exemplo.csv", CSV_PATH.read_bytes(), operator_user, "Feira 2026")
    db.commit()
    assert batch.status == "uploaded" and batch.total_rows == 5 and batch.origin_label == "Feira 2026"
    assert batch.mapping["Razão Social"] == "legal_name"
    records = db.scalars(select(ImportRawRecord).where(ImportRawRecord.batch_id == batch.id)
                         .order_by(ImportRawRecord.row_number)).all()
    assert len(records) == 5 and all(r.status == "pending" for r in records)
    assert records[0].raw["Razão Social"] == "Padaria São João Ltda"
    assert records[0].row_number == 2  # número da linha na planilha (cabeçalho = 1)


def test_confirm_fixture_creates_matches_and_registers_evidence(db, operator_user):
    batch = create_batch(db, "lista_exemplo.csv", CSV_PATH.read_bytes(), operator_user, "Feira 2026")
    db.commit()
    stats = importer.confirm_batch(db, batch, dict(batch.mapping), operator_user, start_enrichment=False)
    db.commit()
    assert stats == {"imported": 4, "matched_existing": 1, "duplicates_flagged": 0, "invalid": 0}
    assert batch.status == "imported" and batch.imported_rows == 4

    companies = db.scalars(select(Company).order_by(Company.name)).all()
    assert len(companies) == 4
    padaria = db.scalar(select(Company).where(Company.cnpj == "19131243000197"))
    assert padaria.name == "Padaria São João"  # não sobrescreve nome de existente
    assert padaria.origin == "lista" and padaria.origin_detail == "Feira 2026"
    faturamento = db.scalars(select(ManualInformation).where(ManualInformation.company_id == padaria.id)).all()
    assert len(faturamento) == 1
    assert faturamento[0].category == "faturamento" and faturamento[0].kind == "relato"
    assert faturamento[0].structured["monthly_revenue"] == 300000.0
    assert faturamento[0].source == "lista importada: lista_exemplo.csv"
    ids = {(i.kind, i.value) for i in db.scalars(select(CompanyIdentifier).where(
        CompanyIdentifier.company_id == padaria.id))}
    assert ("cnpj", "19131243000197") in ids and ("domain", "padariasaojoao.com.br") in ids
    assert ("name_key", "padaria sao joao") in ids
    assert db.scalar(select(Evidence.id).where(Evidence.company_id == padaria.id, Evidence.stage == "import")) is not None

    clinica = db.scalar(select(Company).where(Company.name == "Clínica Vida"))
    info = db.scalar(select(ManualInformation).where(ManualInformation.company_id == clinica.id))
    assert info.structured["monthly_revenue"] == 300000.0

    fornecedora = db.scalar(select(Company).where(Company.name == "Fornecedora Alfa"))
    assert fornecedora.domain == "alfabebidas.com.br"
    assert db.scalar(select(ManualInformation.structured).where(
        ManualInformation.company_id == fornecedora.id)) == {"monthly_revenue": 1_200_000.0, "original_value": 1_200_000.0,
                                                             "original_period": "mensal", "period_source": "valor"}


def test_confirm_annual_revenue_converted_to_monthly(db, operator_user):
    content = _xlsx_bytes([["Empresa", "CNPJ", "Faturamento Anual"], ["Transportes Beta", 19131243000197, "R$ 2,4 mi"]])
    batch = create_batch(db, "anual.xlsx", content, operator_user, None)
    stats = importer.confirm_batch(db, batch, dict(batch.mapping), operator_user)
    assert stats["imported"] == 1
    info = db.scalar(select(ManualInformation))
    assert info.structured["monthly_revenue"] == 200_000.0
    assert info.structured["original_value"] == 2_400_000.0
    assert info.structured["original_period"] == "anual"


def test_duplicate_inside_same_file_is_linked_not_duplicated(db, operator_user):
    content = _xlsx_bytes([["Empresa", "CNPJ", "Site"], ["Acme Ltda", 19131243000197, "acme.com.br"],
                           ["Acme", "", "https://www.acme.com.br/contato"]])
    batch = create_batch(db, "dup.xlsx", content, operator_user, None)
    stats = importer.confirm_batch(db, batch, dict(batch.mapping), operator_user)
    assert stats == {"imported": 1, "matched_existing": 1, "duplicates_flagged": 0, "invalid": 0}
    assert db.scalar(select(Company).where(Company.cnpj == "19131243000197")).website == "https://acme.com.br"


def test_domain_with_incompatible_names_is_flagged_not_merged(db, operator_user):
    content = _xlsx_bytes([["Empresa", "Site"], ["Acme Engenharia", "acme.com.br"],
                           ["Zeta Logistica", "www.acme.com.br"]])
    batch = create_batch(db, "dominio.xlsx", content, operator_user, None)
    stats = importer.confirm_batch(db, batch, dict(batch.mapping), operator_user)
    assert stats == {"imported": 2, "matched_existing": 0, "duplicates_flagged": 1, "invalid": 0}
    cand = db.scalar(select(DuplicateCandidate))
    assert "nomes diferentes" in cand.reasons
    rows = db.scalars(select(ImportRawRecord).where(ImportRawRecord.batch_id == batch.id)
                      .order_by(ImportRawRecord.row_number)).all()
    assert [r.status for r in rows] == ["created", "duplicate"]


def test_invalid_rows_are_counted_and_not_imported(db, operator_user):
    content = _xlsx_bytes([["Empresa", "Telefone"], ["", "(11) 98765-4321"], ["Acme", ""]])
    batch = create_batch(db, "invalidas.xlsx", content, operator_user, None)
    stats = importer.confirm_batch(db, batch, dict(batch.mapping), operator_user)
    assert stats == {"imported": 1, "matched_existing": 0, "duplicates_flagged": 0, "invalid": 1}
    invalid = db.scalar(select(ImportRawRecord).where(ImportRawRecord.status == "invalid"))
    assert invalid.errors and "sem identificação" in invalid.errors[-1]


def test_confirm_validates_mapping_and_cannot_repeat(db, operator_user):
    batch = create_batch(db, "lista.csv", CSV_PATH.read_bytes(), operator_user, None)
    with pytest.raises(ValueError, match="Campo inválido"):
        importer.confirm_batch(db, batch, {"Nome Fantasia": "inventado"}, operator_user)
    with pytest.raises(ValueError, match="mais de um cabeçalho"):
        importer.confirm_batch(db, batch, {"Nome Fantasia": "name", "Razão Social": "name"}, operator_user)
    with pytest.raises(ValueError, match="Cabeçalho inexistente"):
        importer.confirm_batch(db, batch, {"Coluna Fantasma": "name"}, operator_user)
    importer.confirm_batch(db, batch, dict(batch.mapping), operator_user)
    with pytest.raises(ValueError, match="já confirmado"):
        importer.confirm_batch(db, batch, dict(batch.mapping), operator_user)


def test_start_enrichment_starts_pipeline_once_per_company(db, operator_user, monkeypatch):
    calls: list[str] = []
    monkeypatch.setattr(orchestrator, "start_pipeline", lambda db_, company, requested_by=None: calls.append(company.name))
    batch = create_batch(db, "lista_exemplo.csv", CSV_PATH.read_bytes(), operator_user, None)
    importer.confirm_batch(db, batch, dict(batch.mapping), operator_user, start_enrichment=True)
    assert sorted(calls) == sorted(["Padaria São João", "Clínica Vida", "Loja Sem Dados", "Fornecedora Alfa"])


# ---------------------------------------------------------------- normalização de dinheiro, UF, cidade e números
@pytest.mark.parametrize(("value", "expected"), [
    ("R$ 1.234,56", 1234.56), ("1,2 mi", 1_200_000.0), ("300 mil", 300_000.0), ("1.5M", 1_500_000.0),
    ("R$ 300 mil por mês", 300_000.0), ("100k-500k", 300_000.0), ("100 mil a 500 mil", 300_000.0),
    ("faturamento mensal de R$ 1,2 mi", 1_200_000.0), (250000, 250_000.0), ("abc", None), ("", None), (None, None),
])
def test_parse_money(value, expected):
    assert nz.parse_money(value) == expected


def test_parse_money_range_and_period():
    assert nz.parse_money_range("100-500 mil") == (100_000.0, 500_000.0)
    assert nz.parse_money_range("R$ 300 mil") is None
    assert nz.detect_money_period("R$ 3 mi/mês") == "mensal"
    assert nz.detect_money_period("faturamento anual") == "anual"
    assert nz.detect_money_period("R$ 3 mi") is None


@pytest.mark.parametrize(("value", "expected"), [
    ("sp", "SP"), ("São Paulo", "SP"), ("MATO GROSSO DO SUL", "MS"), ("Rio Grande do Norte", "RN"),
    ("Distrito Federal", "DF"), ("xx", None), ("", None),
])
def test_normalize_state(value, expected):
    assert nz.normalize_state(value) == expected


def test_all_27_ufs_are_recognized():
    assert len(nz.UFS) == 27
    assert all(nz.normalize_state(uf) == uf for uf in nz.UFS)


@pytest.mark.parametrize(("value", "city", "uf"), [
    ("SAO PAULO/SP", "Sao Paulo", "SP"), ("Belo Horizonte - MG", "Belo Horizonte", "MG"),
    ("campo grande, ms", "Campo Grande", "MS"), ("Moji-Guaçu", "Moji-Guaçu", None),
    ("Ribeirão Preto (SP)", "Ribeirão Preto", "SP"), ("sao jose dos campos", "Sao Jose dos Campos", None),
])
def test_split_city_state_and_normalize_city(value, city, uf):
    assert nz.split_city_state(value) == (city, uf)
    assert nz.normalize_city(value) == city


def test_parse_int_for_quantities():
    assert nz.parse_int("1.200 funcionários") == 1200
    assert nz.parse_int("5 vendedores") == 5
    assert nz.parse_int("10-50") is None  # faixa é ambígua: não vira número
    assert nz.parse_int(None) is None
