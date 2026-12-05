"""API de empresas e importação: cadastro, listagem/filtros/ordenação, informação manual, importação ponta a ponta,
duplicidades, CNPJ candidatos e permissões."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import (
    AuditLog,
    CnpjCandidate,
    Company,
    CompanyTechnology,
    DuplicateCandidate,
    ManualInformation,
    User,
)
from app.pipeline import orchestrator
from app.security import hash_password
from app.services import dedup

FIXTURES = Path(__file__).parent / "fixtures"
PASSWORD = "senha-segura-123"


@pytest.fixture(autouse=True)
def _scoring_stub(monkeypatch):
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


@pytest.fixture
def reprocess_calls(monkeypatch):
    calls: list[tuple[str, list[str]]] = []

    def fake(db, company, stages, requested_by=None):
        calls.append((str(company.id), [s.value for s in stages]))
    monkeypatch.setattr(orchestrator, "request_reprocess", fake)
    return calls


def _login(email: str, password: str = PASSWORD) -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def no_import_client(db):
    db.add(User(email="semimport@teste.com", name="Sem Import", role="operador",
                password_hash=hash_password(PASSWORD), can_import=False))
    db.commit()
    return _login("semimport@teste.com")


# ---------------------------------------------------------------- permissões
def test_operator_without_can_import_is_forbidden_to_upload_and_confirm(no_import_client):
    r = no_import_client.post("/api/imports/upload",
                              files={"file": ("l.csv", b"Empresa\nAcme\n", "text/csv")})
    assert r.status_code == 403
    r = no_import_client.post("/api/imports/00000000-0000-0000-0000-000000000000/confirm",
                              json={"mapping": {}})
    assert r.status_code == 403
    assert no_import_client.get("/api/companies").status_code == 200  # leitura continua permitida


def test_operator_cannot_access_admin_routes(operator_client):
    assert operator_client.get("/api/admin/users").status_code == 403
    assert operator_client.get("/api/admin/audit").status_code == 403


# ---------------------------------------------------------------- cadastro individual
def test_create_company_then_duplicate_cnpj_returns_409(operator_client):
    body = {"name": "Padaria São João", "cnpj": "19.131.243/0001-97", "website": "https://padariasaojoao.com.br",
            "phone": "(11) 98765-4321", "city": "são paulo", "state": "sp", "segment": "Alimentação"}
    r = operator_client.post("/api/companies", json=body)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["cnpj"] == "19131243000197" and data["domain"] == "padariasaojoao.com.br"
    assert data["city"] == "São Paulo" and data["state"] == "SP"
    assert any(i["kind"] == "cnpj" for i in data["identifiers"])

    dup = operator_client.post("/api/companies", json={"name": "Outra Padaria", "cnpj": "19131243000197"})
    assert dup.status_code == 409
    assert dup.json()["duplicate_of"] == [data["id"]]

    forced = operator_client.post("/api/companies", json={"name": "Outra Padaria", "cnpj": "19131243000197",
                                                          "force": True})
    assert forced.status_code == 200


def test_create_company_rejects_invalid_cnpj_and_missing_name(operator_client):
    r = operator_client.post("/api/companies", json={"name": "Acme", "cnpj": "11111111111111"})
    assert r.status_code == 422 and "CNPJ inválido" in r.json()["detail"]
    assert operator_client.post("/api/companies", json={"name": "A"}).status_code == 422


def test_get_and_patch_company(operator_client, make_company):
    c = make_company(name="Acme", city="Campinas")
    r = operator_client.get(f"/api/companies/{c.id}")
    assert r.status_code == 200 and r.json()["name"] == "Acme"
    assert operator_client.get("/api/companies/00000000-0000-0000-0000-000000000000").status_code == 404

    r = operator_client.patch(f"/api/companies/{c.id}", json={"name": "Acme Ltda", "business_model": "B2B",
                                                              "website": "acme.com.br"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Acme Ltda" and r.json()["domain"] == "acme.com.br"
    assert operator_client.patch(f"/api/companies/{c.id}", json={"cnpj": "00000000000000"}).status_code == 422
    assert operator_client.patch(f"/api/companies/{c.id}", json={"name": ""}).status_code == 422


# ---------------------------------------------------------------- listagem, filtros e ordenação
def test_list_sort_priority_ticket_and_default(operator_client, make_company):
    make_company(name="Alfa", priority="D", ticket_potential="baixo", processing_priority=30)
    make_company(name="Beta", priority="A", ticket_potential="muito_alto", processing_priority=80)
    make_company(name="Gama", priority=None, ticket_potential="indeterminado", processing_priority=50)
    make_company(name="Delta", priority="C", ticket_potential="alto", processing_priority=10)

    def names(**params):
        return [i["name"] for i in operator_client.get("/api/companies", params=params).json()["items"]]

    assert names(sort="priority") == ["Beta", "Delta", "Alfa", "Gama"]
    assert names(sort="ticket") == ["Beta", "Delta", "Alfa", "Gama"]
    assert names() == ["Beta", "Gama", "Alfa", "Delta"]  # padrão: -processing_priority


def test_list_filters_pagination_and_search(operator_client, make_company, db):
    a = make_company(name="Padaria Sol", priority="A", state="SP", phone="5511987654321", cases_available=2)
    make_company(name="Clínica Lua", priority="B", state="RJ")
    c = make_company(name="Oficina Norte", priority="A", state="SP", merged_into_id=None)
    db.add(ManualInformation(company_id=a.id, category="dor", content="Dor", structured={}, active=True))
    db.add(CompanyTechnology(company_id=c.id, tech_key="gtm", name="GTM", category="analytics", status="detectada"))
    db.commit()

    def get(**params):
        return operator_client.get("/api/companies", params=params).json()

    assert get(priority="A")["total"] == 2
    assert get(state="RJ")["items"][0]["name"] == "Clínica Lua"
    assert get(q="padaria")["total"] == 1
    assert get(q="(11) 98765-4321")["total"] == 1  # busca por telefone normalizado
    assert get(has_manual="true")["items"][0]["name"] == "Padaria Sol"
    assert get(has_cases="true")["total"] == 1
    tech = get(tech="gtm")
    assert tech["total"] == 1 and tech["items"][0]["techs_detected"] == ["gtm"]
    page = get(page_size=2, page=2, sort="name")
    assert page["total"] == 3 and len(page["items"]) == 1 and page["page"] == 2
    assert operator_client.get("/api/companies", params={"sort": "inventado"}).status_code == 422


def test_search_local_by_cnpj_and_merged_companies_are_hidden(operator_client, make_company, db, admin_user):
    keep = make_company(name="Acme", cnpj="19131243000197")
    drop = make_company(name="Acme Filial")
    dedup.merge_companies(db, keep, drop, admin_user)
    db.commit()
    found = operator_client.get("/api/companies/search-local", params={"q": "19131243"}).json()
    assert [f["id"] for f in found] == [str(keep.id)]
    assert operator_client.get("/api/companies", params={"q": "Acme"}).json()["total"] == 1


# ---------------------------------------------------------------- informação manual
def test_manual_info_extracts_structured_values_and_reprocesses(operator_client, make_company, db, reprocess_calls):
    company = make_company(name="Clínica Vida", stage_states={"identify": {"state": "concluida"}})

    def add(category, content):
        return operator_client.post(f"/api/companies/{company.id}/manual-info",
                                    json={"category": category, "content": content})

    r = add("faturamento", "faturando aproximadamente R$ 300 mil por mês")
    assert r.status_code == 200, r.text
    assert r.json()["structured"]["monthly_revenue"] == 300000.0
    anual = add("faturamento", "faturamento anual de R$ 3,6 milhões")
    assert anual.json()["structured"]["monthly_revenue"] == 300000.0
    assert anual.json()["structured"]["original_value"] == 3_600_000.0
    assert add("equipe", "Temos 5 vendedores no time comercial").json()["structured"] == {"sales_team": 5}
    assert add("ticket", "ticket médio de R$ 15 mil").json()["structured"] == {"avg_ticket": 15000.0}

    assert reprocess_calls and reprocess_calls[0][0] == str(company.id)
    assert reprocess_calls[0][1] == [s.value for s in orchestrator.REPROCESS_MAP["faturamento"]]
    assert operator_client.get(f"/api/companies/{company.id}/manual-info").json()[0]["category"] == "ticket"


def test_manual_info_without_identify_does_not_reprocess(operator_client, make_company, reprocess_calls):
    company = make_company(name="Clínica Nova")
    r = operator_client.post(f"/api/companies/{company.id}/manual-info",
                             json={"category": "dor", "content": "Quer aumentar vendas no WhatsApp"})
    assert r.status_code == 200
    assert reprocess_calls == []


def test_manual_info_rules_verified_only_by_admin(operator_client, admin_client, make_company, db):
    company = make_company(name="Acme", stage_states={})
    info = operator_client.post(f"/api/companies/{company.id}/manual-info",
                                json={"category": "contexto", "content": "Empresa em expansão"}).json()
    assert operator_client.patch(f"/api/companies/{company.id}/manual-info/{info['id']}",
                                 json={"content": "Texto editado"}).status_code == 200
    assert operator_client.patch(f"/api/companies/{company.id}/manual-info/{info['id']}",
                                 json={"is_verified": True}).status_code == 403
    assert admin_client.patch(f"/api/companies/{company.id}/manual-info/{info['id']}",
                              json={"is_verified": True}).status_code == 200
    assert operator_client.patch(f"/api/companies/{company.id}/manual-info/{info['id']}",
                                 json={"content": "Outra coisa"}).status_code == 403
    assert operator_client.patch(f"/api/companies/{company.id}/manual-info/999999",
                                 json={"content": "xyz"}).status_code == 404


def test_manual_info_rejects_unknown_category(operator_client, make_company):
    company = make_company(name="Acme")
    r = operator_client.post(f"/api/companies/{company.id}/manual-info",
                             json={"category": "fofoca", "content": "algo qualquer"})
    assert r.status_code == 422


# ---------------------------------------------------------------- processamento e auditoria
def test_enrich_priority_reprocess_and_audit(operator_client, make_company, db, reprocess_calls):
    company = make_company(name="Acme")
    assert operator_client.post(f"/api/companies/{company.id}/enrich").status_code == 200
    assert operator_client.post(f"/api/companies/{company.id}/priority").json()["manual_priority"] is True
    assert operator_client.post(f"/api/companies/{company.id}/reprocess", json={"stages": ["ticket"]}).status_code == 200
    assert reprocess_calls[-1] == (str(company.id), ["ticket"])
    assert operator_client.post(f"/api/companies/{company.id}/reprocess",
                                json={"stages": ["nao_existe"]}).status_code == 422
    operator_client.post(f"/api/companies/{company.id}/reprocess")
    assert reprocess_calls[-1][1] == ["qualify_financial", "ticket", "match_cases", "intelligence"]
    actions = {a.action for a in db.scalars(select(AuditLog)).all()}
    assert {"company.enrich", "company.priority", "company.reprocess"} <= actions


def test_bulk_enrich_reports_not_found(operator_client, make_company):
    a = make_company(name="A1")
    r = operator_client.post("/api/companies/bulk/enrich",
                             json={"ids": [str(a.id), "00000000-0000-0000-0000-000000000000"]})
    assert r.status_code == 200
    assert r.json() == {"enqueued": 1, "not_found": ["00000000-0000-0000-0000-000000000000"]}


def test_history_endpoint(operator_client, make_company):
    company = make_company(name="Acme")
    r = operator_client.get(f"/api/companies/{company.id}/history")
    assert r.status_code == 200 and set(r.json()) == {"status", "score"}


# ---------------------------------------------------------------- importação ponta a ponta
def test_upload_then_confirm_flow(operator_client, db):
    content = (FIXTURES / "lista_exemplo.csv").read_bytes()
    r = operator_client.post("/api/imports/upload", files={"file": ("lista_exemplo.csv", content, "text/csv")},
                             data={"origin_label": "Feira 2026"})
    assert r.status_code == 200, r.text
    up = r.json()
    assert up["suggested_mapping"]["Razão Social"] == "legal_name"
    assert len(up["preview_rows"]) == 5 and up["preview_rows"][0]["CNPJ/CPF"] == "19.131.243/0001-97"
    assert "cnpj" in up["fields"] and up["sheets"] is None

    r = operator_client.post(f"/api/imports/{up['batch_id']}/confirm",
                             json={"mapping": up["suggested_mapping"], "start_enrichment": False})
    assert r.status_code == 200, r.text
    assert r.json() == {"imported": 4, "matched_existing": 1, "duplicates_flagged": 0, "invalid": 0}
    assert operator_client.post(f"/api/imports/{up['batch_id']}/confirm",
                                json={"mapping": up["suggested_mapping"]}).status_code == 409

    detail = operator_client.get(f"/api/imports/{up['batch_id']}").json()
    assert detail["status"] == "imported" and detail["origin_label"] == "Feira 2026"
    assert [row["status"] for row in detail["rows"]] == ["created", "created", "matched", "created", "created"]
    assert operator_client.get("/api/imports").json()[0]["id"] == up["batch_id"]
    assert db.scalar(select(Company).where(Company.cnpj == "19131243000197")) is not None


def test_upload_xlsx_with_sheet_and_formats_and_size(operator_client, monkeypatch):
    import io

    from openpyxl import Workbook

    wb = Workbook()
    wb.active.title = "Clientes"
    wb.active.append(["Empresa", "UF"])
    wb.active.append(["Acme", "SP"])
    wb.create_sheet("Outra").append(["Empresa", "UF"])
    buf = io.BytesIO()
    wb.save(buf)
    r = operator_client.post("/api/imports/upload", files={"file": ("x.xlsx", buf.getvalue(), "application/vnd.ms-excel")})
    assert r.status_code == 200 and r.json()["sheets"] == ["Clientes", "Outra"]

    assert operator_client.post("/api/imports/upload",
                                files={"file": ("dados.json", b"{}", "application/json")}).status_code == 422
    assert operator_client.post("/api/imports/upload",
                                files={"file": ("vazio.csv", b"\n\n", "text/csv")}).status_code == 422

    class _Settings:
        max_upload_mb = 0

    monkeypatch.setattr("app.api.imports.get_settings", lambda: _Settings())
    assert operator_client.post("/api/imports/upload",
                                files={"file": ("l.csv", b"Empresa\nAcme\n", "text/csv")}).status_code == 413


def test_confirm_rejects_invalid_mapping(operator_client):
    content = b"Empresa;CNPJ\nAcme;19131243000197\n"
    up = operator_client.post("/api/imports/upload", files={"file": ("l.csv", content, "text/csv")}).json()
    r = operator_client.post(f"/api/imports/{up['batch_id']}/confirm", json={"mapping": {"Empresa": "inventado"}})
    assert r.status_code == 422


# ---------------------------------------------------------------- duplicidades e CNPJ candidatos
def test_duplicates_listing_and_merge_resolution(operator_client, make_company, db):
    a = make_company(name="Padaria Estrela", city="Campinas", cnpj="19131243000197")
    b = make_company(name="Padaria Estrela Ltda", city="Campinas")
    dedup.register_candidates(db, a, [(b, 0.95, ["nome muito semelhante", "mesma cidade"])])
    db.commit()

    items = operator_client.get("/api/duplicates").json()
    assert len(items) == 1 and items[0]["reasons"] == ["nome muito semelhante", "mesma cidade"]
    dup_id = items[0]["id"]
    r = operator_client.post(f"/api/duplicates/{dup_id}/resolve", json={"action": "merge", "keep_id": str(a.id)})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "mesclada"
    assert operator_client.get(f"/api/companies/{b.id}").status_code == 404
    assert operator_client.post(f"/api/duplicates/{dup_id}/resolve", json={"action": "distinct"}).status_code == 409
    assert db.scalar(select(DuplicateCandidate.status)) == "mesclada"


def test_duplicate_resolution_distinct_and_invalid_keep(operator_client, make_company, db):
    a = make_company(name="Acme A")
    b = make_company(name="Acme B")
    dedup.register_candidates(db, a, [(b, 0.5, ["telefone compartilhado"])])
    db.commit()
    dup = operator_client.get("/api/duplicates").json()[0]
    assert operator_client.post(f"/api/duplicates/{dup['id']}/resolve",
                                json={"action": "merge", "keep_id": "00000000-0000-0000-0000-000000000000"}
                                ).status_code == 422
    r = operator_client.post(f"/api/duplicates/{dup['id']}/resolve", json={"action": "distinct"})
    assert r.status_code == 200 and r.json()["status"] == "distinta"
    assert operator_client.get(f"/api/companies/{a.id}").status_code == 200


def test_cnpj_candidate_accept_sets_cnpj_and_reprocesses(operator_client, make_company, db, reprocess_calls):
    company = make_company(name="Acme Serviços")
    db.add(CnpjCandidate(company_id=company.id, cnpj="19131243000197", legal_name="Acme LTDA", confidence=0.8,
                         found_in=["site:rodape"], status="candidato"))
    db.add(CnpjCandidate(company_id=company.id, cnpj="11222333000181", confidence=0.3, status="candidato"))
    db.commit()
    pending = operator_client.get("/api/cnpj-candidates", params={"company_id": str(company.id)}).json()
    assert len(pending) == 2
    best = pending[0]
    r = operator_client.post(f"/api/cnpj-candidates/{best['id']}/resolve", json={"action": "accept"})
    assert r.status_code == 200 and r.json()["status"] == "aceito"
    db.expire_all()
    assert db.get(Company, company.id).cnpj == "19131243000197"
    assert db.scalar(select(CnpjCandidate.status).where(CnpjCandidate.cnpj == "11222333000181")) == "rejeitado"
    assert reprocess_calls[-1][1] == ["qualify_financial"]
    assert operator_client.post(f"/api/cnpj-candidates/{best['id']}/resolve",
                                json={"action": "reject"}).status_code == 409
