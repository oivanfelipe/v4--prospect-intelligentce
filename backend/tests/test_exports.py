"""Exportações (CSV/XLSX/JSON) com dados autorizados, e dashboard administrativo (somente administrador)."""
import csv
import io
import json

from openpyxl import load_workbook

from app.models import ApiUsage, IntelligenceReport, Task
from app.schemas.intelligence import ExternalContext
from app.services.settings_store import set_setting


def _company(db, make_company, name: str, **kw):
    data = dict(legal_name=f"{name} LTDA", segment="Saúde", state="SP", city="Campinas",
                financial_status="provavelmente_elegivel", ticket_potential="alto", marketing_maturity=2,
                score=80.0, completeness=0.75, confidence="media", priority="A", processing_status="pronta")
    data.update(kw)
    return make_company(name=name, **data)


def _report(db, company, review: str, opening: str = "Abertura exportável.") -> None:
    db.add(IntelligenceReport(company_id=company.id, version=1, is_current=True, review_status=review,
                              content={"suggested_opening": opening, "primary_opportunity": {"title": "Captar"},
                                       "confidence": "media", "restrictions": [], "recommended_cases": [],
                                       "hypotheses": [], "key_evidence": [], "secondary_opportunities": [],
                                       "applicable_solutions": [], "commercial_arguments": [],
                                       "validation_questions": [], "unknown_information": [],
                                       "opening_direction": "", "company_summary": "Resumo"},
                              model="m", prompt_version="global_instructions:default"))
    db.commit()


def test_csv_semicolon_bom_and_rejected_opening_blank(admin_client, db, make_company):
    ok = _company(db, make_company, "Clínica Aprovada", cnpj="11222333000181")
    rej = _company(db, make_company, "Clínica Reprovada")
    _report(db, ok, "aprovada")
    _report(db, rej, "reprovada", opening="NÃO DEVE SAIR")
    r = admin_client.get("/api/exports/companies?format=csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    raw = r.content
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM para o Excel abrir com acentos corretos
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"))
    assert rows[0][0] == "Nome" and "Abertura sugerida" in rows[0]
    by_name = {row[0]: row for row in rows[1:]}
    idx = rows[0].index("Abertura sugerida")
    assert by_name["Clínica Aprovada"][idx] == "Abertura exportável."
    assert by_name["Clínica Reprovada"][idx] == ""
    assert "NÃO DEVE SAIR" not in raw.decode("utf-8-sig")
    assert by_name["Clínica Aprovada"][rows[0].index("CNPJ")] == "11222333000181"


def test_csv_neutralizes_formula_injection(admin_client, db, make_company):
    _company(db, make_company, '=HYPERLINK("http://x","y")')
    raw = admin_client.get("/api/exports/companies").content.decode("utf-8-sig")
    assert "'=HYPERLINK" in raw


def test_xlsx_has_formatted_header_and_rows(admin_client, db, make_company):
    c = _company(db, make_company, "Clínica XLSX")
    _report(db, c, "aprovada")
    r = admin_client.get("/api/exports/companies?format=xlsx")
    assert r.status_code == 200
    assert "spreadsheetml" in r.headers["content-type"]
    wb = load_workbook(io.BytesIO(r.content))
    ws = wb.active
    assert ws.title == "Empresas" and ws.freeze_panes == "A2" and ws.auto_filter.ref
    assert ws["A1"].value == "Nome" and ws["A1"].font.bold
    assert ws["A2"].value == "Clínica XLSX"


def test_json_ready_only_returns_external_contexts(admin_client, db, make_company):
    ready = _company(db, make_company, "Pronta")
    _company(db, make_company, "Não pronta", processing_status="em_fila")
    _report(db, ready, "aprovada")
    data = json.loads(admin_client.get("/api/exports/companies?format=json&ready_only=true").content)
    assert len(data) == 1
    ExternalContext.model_validate(data[0])
    assert data[0]["schema_version"] == "1.0" and data[0]["company"]["name"] == "Pronta"
    everything = json.loads(admin_client.get("/api/exports/companies?format=json").content)
    assert len(everything) == 2 and "abertura_sugerida" in everything[0]


def test_ids_filter_and_limit(admin_client, db, make_company):
    a = _company(db, make_company, "A")
    b = _company(db, make_company, "B")
    _company(db, make_company, "C")
    only = admin_client.get(f"/api/exports/companies?format=json&ids={a.id},{b.id}").json()
    assert sorted(x["nome"] for x in only) == ["A", "B"]
    assert admin_client.get("/api/exports/companies?ids=nao-e-uuid").status_code == 422
    assert admin_client.get("/api/exports/companies?format=pdf").status_code == 422
    set_setting(db, "export.max_rows", 2)
    db.commit()
    r = admin_client.get("/api/exports/companies?format=csv")
    assert r.status_code == 422 and "limitada a 2" in r.json()["detail"]


def test_export_requires_login_and_allows_operator(client, operator_client, db, make_company):
    _company(db, make_company, "Qualquer")
    assert client.get("/api/exports/companies").status_code == 401
    assert operator_client.get("/api/exports/companies?format=json").status_code == 200


def test_dashboard_is_admin_only(client, operator_client):
    assert client.get("/api/dashboard").status_code == 401
    assert operator_client.get("/api/dashboard").status_code == 403


def test_dashboard_kpis(admin_client, db, make_company):
    from datetime import UTC, datetime

    a = _company(db, make_company, "Pronta A")
    _company(db, make_company, "Em fila", processing_status="em_fila", priority="C", segment="Varejo")
    _company(db, make_company, "Desq", processing_status="importada", qualification_status="desqualificada",
             priority=None, financial_status="inelegivel_confirmado")
    db.add(ApiUsage(provider="groq", model="openai/gpt-oss-120b", tokens_in=100, tokens_out=40, status_code=200))
    db.add(Task(stage="ticket", status="failed", last_error="boom", finished_at=datetime.now(UTC)))
    db.commit()
    a.ready_at = datetime.now(UTC)
    db.commit()
    d = admin_client.get("/api/dashboard").json()
    assert d["empresas"]["importadas"] == 3
    assert d["empresas"]["elegiveis"] == 2
    assert d["empresas"]["desqualificadas"] == 1
    assert d["prontas"]["total"] == 1 and d["prontas"]["hoje"] == 1
    assert d["prontas"]["meta_diaria"] == 150
    assert d["em_processamento"] == 1
    assert d["prioridade"]["A"] == 1
    assert d["consumo_hoje"][0]["tokens_in"] == 100 and d["consumo_hoje"][0]["requisicoes"] == 1
    assert d["falhas_24h"]["total"] == 1
    assert d["tempo_medio_processamento_s"] is not None
    assert d["laboratorio"]["aviso"] is not None
    assert {s["segmento"] for s in d["segmentos_top10"]} == {"Saúde", "Varejo"}
