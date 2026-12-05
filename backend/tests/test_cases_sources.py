"""Fontes da biblioteca de cases: upload de XLSX, link do Google Sheets (sem service account) e funcionamento sem cases."""
from io import BytesIO
from pathlib import Path

import httpx
from openpyxl import Workbook

from app.models import Case, CaseMetric
from app.services import http as http_mod
from app.services.settings_store import get_setting
from app.services.sheets_sync import (
    TAB_CASES, TAB_METRICS, cases_source, parse_sheet_link, read_xlsx_tabs, sync_from_sheets,
)

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "cases_template.xlsx"
SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"


def _xlsx(case_status: str = "ativo") -> bytes:
    """Planilha mínima com 1 case autorizado e 1 indicador, com células numéricas/percentuais nativas."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Cases"  # nome com caixa diferente: deve ser reconhecido
    ws.append(["ID do case", "Nome do cliente (interno)", "Nome público", "Segmento", "Modelo de negócio",
               "Problema principal", "Autorização de divulgação", "Status"])
    ws.append(["CASE-UP-1", "Cliente Real Ltda", "Cliente do varejo", "Varejo", "B2C", "Leads sem qualificação",
               "Sim", case_status])
    wm = wb.create_sheet(TAB_METRICS)
    wm.append(["Código do indicador", "ID do case", "Nome do indicador", "Categoria", "Unidade", "Valor inicial", "Valor final",
               "Período inicial", "Período final", "Autorização de divulgação", "Status de validação"])
    wm.append(["MET-UP-1", "CASE-UP-1", "CPL", "Aquisição", "R$", 85, 42.5, "jan/2025", "jun/2025", "Sim", "Validado"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_sheet_link_accepts_url_and_id():
    assert parse_sheet_link(f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit#gid=0") == SHEET_ID
    assert parse_sheet_link(SHEET_ID) == SHEET_ID
    assert parse_sheet_link("https://exemplo.com/planilha") is None


def test_read_xlsx_tabs_converts_native_numbers_to_br_text():
    tabs = read_xlsx_tabs(_xlsx())
    assert tabs[TAB_CASES][0]["ID do case"] == "CASE-UP-1"
    row = tabs[TAB_METRICS][0]
    assert row["Valor inicial"] == "85" and row["Valor final"] == "42,5"


def test_read_template_has_all_tabs():
    tabs = read_xlsx_tabs(TEMPLATE.read_bytes())
    assert len(tabs[TAB_CASES]) == 2 and len(tabs[TAB_METRICS]) >= 1


def test_app_works_without_cases_source(db):
    assert cases_source(db)["type"] == "nenhuma"
    assert sync_from_sheets(db, triggered_by="teste").status == "nao_configurado"


def test_upload_xlsx_syncs_cases(db, admin_client):
    r = admin_client.post("/api/cases/upload", files={"file": ("cases.xlsx", _xlsx(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert r.json()["status"] in ("ok", "com_erros")
    case = db.query(Case).filter(Case.case_code == "CASE-UP-1").one()
    assert case.status == "ativo" and case.disclosure_authorized
    metric = db.query(CaseMetric).filter(CaseMetric.metric_code == "MET-UP-1").one()
    assert float(metric.final_value) == 42.5


def test_upload_rejects_non_xlsx_and_corrupted(db, admin_client):
    r = admin_client.post("/api/cases/upload", files={"file": ("cases.csv", b"a;b", "text/csv")})
    assert r.status_code == 422
    r = admin_client.post("/api/cases/upload", files={"file": ("cases.xlsx", b"nao e xlsx", "application/octet-stream")})
    assert r.status_code == 200 and r.json()["status"] == "falha" and "arquivo inválido" in r.json()["errors"][0]


def test_upload_requires_admin(operator_client):
    r = operator_client.post("/api/cases/upload", files={"file": ("cases.xlsx", _xlsx(), "application/octet-stream")})
    assert r.status_code == 403


def test_link_source_downloads_export_and_syncs(db, admin_client, monkeypatch):
    calls: list[str] = []

    def fake_get(url, **kw):
        calls.append(url)
        return httpx.Response(200, content=_xlsx(), headers={"content-type": "application/vnd.openxmlformats"},
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(http_mod, "safe_get", fake_get)
    r = admin_client.put("/api/cases/source",
                         json={"link": f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit"})
    assert r.status_code == 200, r.text
    assert calls == [f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx"]
    assert db.query(Case).filter(Case.case_code == "CASE-UP-1").count() == 1
    src = admin_client.get("/api/cases/source").json()
    assert src["type"] == "link" and src["spreadsheet_id"] == SHEET_ID and src["last_run"]["status"] in ("ok", "com_erros")
    # re-sincronização manual usa o link salvo
    assert admin_client.post("/api/cases/sync").json()["status"] in ("ok", "com_erros")
    assert len(calls) == 2
    assert admin_client.delete("/api/cases/source").status_code == 200
    db.expire_all()
    assert get_setting(db, "cases.sheet_link") == ""


def test_private_link_reports_how_to_share(db, admin_client, monkeypatch):
    monkeypatch.setattr(http_mod, "safe_get", lambda url, **kw: httpx.Response(
        200, content=b"<html>login</html>", headers={"content-type": "text/html"}, request=httpx.Request("GET", url)))
    r = admin_client.put("/api/cases/source", json={"link": SHEET_ID})
    assert r.json()["status"] == "falha" and "Qualquer pessoa com o link" in r.json()["errors"][0]


def test_invalid_link_is_rejected(admin_client):
    assert admin_client.put("/api/cases/source", json={"link": "https://exemplo.com/x"}).status_code == 422

