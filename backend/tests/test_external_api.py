"""API externa v1: autenticação, escopos, rate limit, criação com dedup, jobs e contrato sem campos internos."""
import sys
import types

import pytest

from app.api import external
from app.models import ApiCredential, AuditLog, Company, Evidence, IntelligenceReport
from app.schemas.intelligence import ExternalContext
from app.security import generate_api_key
from app.services import normalize

VALID_CNPJ = "11222333000181"


@pytest.fixture(autouse=True)
def _reset_rl():
    external.reset_rate_limits()
    yield
    external.reset_rate_limits()


@pytest.fixture
def scoring_stub(monkeypatch):
    fake = types.ModuleType("app.services.scoring")
    fake.recompute_scores = lambda db, company, reason: None
    monkeypatch.setitem(sys.modules, "app.services.scoring", fake)


@pytest.fixture
def make_key(db):
    def _mk(scopes: list[str], rl: int = 60) -> str:
        full, prefix, hashed = generate_api_key()
        db.add(ApiCredential(name="agente de teste", key_prefix=prefix, key_hash=hashed, scopes=scopes,
                             rate_limit_per_minute=rl))
        db.commit()
        return full
    return _mk


@pytest.fixture
def api(client):
    return client


def H(key: str) -> dict:
    return {"X-API-Key": key}


def test_assert_valid_cnpj_fixture():
    assert normalize.is_valid_cnpj(VALID_CNPJ)


def test_missing_or_wrong_key_is_401(api, make_key):
    assert api.get("/api/v1/companies").status_code == 401
    assert api.get("/api/v1/companies", headers=H("v4si_00000000.naoexiste")).status_code == 401
    key = make_key(["companies:read"])
    revoked = key.rsplit(".", 1)[0] + ".errado"
    assert api.get("/api/v1/companies", headers=H(revoked)).status_code == 401


def test_wrong_scope_is_403(api, make_key):
    key = make_key(["companies:read"])
    assert api.get("/api/v1/companies", headers=H(key)).status_code == 200
    r = api.post("/api/v1/companies", headers=H(key), json={"name": "Nova Empresa"})
    assert r.status_code == 403
    assert api.get("/api/v1/enrichment-jobs/1", headers=H(key)).status_code == 403


def test_rate_limit_per_credential_returns_429_with_retry_after(api, make_key):
    key = make_key(["companies:read"], rl=2)
    assert api.get("/api/v1/companies", headers=H(key)).status_code == 200
    assert api.get("/api/v1/companies", headers=H(key)).status_code == 200
    r = api.get("/api/v1/companies", headers=H(key))
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
    other = make_key(["companies:read"], rl=2)  # outra credencial tem a sua própria janela
    assert api.get("/api/v1/companies", headers=H(other)).status_code == 200


def test_create_company_then_duplicate_is_409(api, make_key, db):
    key = make_key(["companies:write"])
    r = api.post("/api/v1/companies", headers=H(key), json={"name": "Clínica Nova", "cnpj": VALID_CNPJ,
                                                             "website": "https://www.clinica-nova.com.br/"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["cnpj"] == VALID_CNPJ
    dup = api.post("/api/v1/companies", headers=H(key), json={"name": "Outra", "cnpj": VALID_CNPJ})
    assert dup.status_code == 409 and dup.json()["duplicate_of"] == body["id"]
    dup_domain = api.post("/api/v1/companies", headers=H(key),
                          json={"name": "Outra", "website": "http://clinica-nova.com.br"})
    assert dup_domain.status_code == 409
    bad = api.post("/api/v1/companies", headers=H(key), json={"name": "Ruim", "cnpj": "11111111111111"})
    assert bad.status_code == 422
    company = db.get(Company, body["id"])
    assert company.origin == "api"
    assert db.query(AuditLog).filter(AuditLog.action == "api.company.create", AuditLog.actor_type == "api").count() == 1


def test_enrichment_job_creates_company_and_returns_first_task(api, make_key, db, scoring_stub):
    key = make_key(["enrichment:write", "jobs:read"])
    r = api.post("/api/v1/enrichment-jobs", headers=H(key), json={"name": "Empresa Job",
                                                                   "website": "https://job.exemplo.com.br"})
    assert r.status_code == 202, r.text
    job = r.json()
    assert isinstance(job["job_id"], int) and job["status"] == "queued"
    status = api.get(f"/api/v1/enrichment-jobs/{job['job_id']}", headers=H(key))
    assert status.status_code == 200
    body = status.json()
    assert body["stage"] == "identify" and body["status"] == "queued"
    assert body["processing_status"] == "em_fila" and body["company_id"] == job["company_id"]
    assert "last_error" not in body and "locked_by" not in body
    # mesma empresa por domínio: reaproveita, não duplica
    again = api.post("/api/v1/enrichment-jobs", headers=H(key),
                     json={"name": "Outro nome", "website": "http://www.job.exemplo.com.br"})
    assert again.status_code == 202 and again.json()["company_id"] == job["company_id"]


def test_enrichment_by_company_id_and_unknown_id(api, make_key, db, scoring_stub):
    key = make_key(["enrichment:write", "jobs:read"])
    c = Company(name="Já existente")
    db.add(c)
    db.commit()
    ok = api.post("/api/v1/enrichment-jobs", headers=H(key), json={"company_id": str(c.id)})
    assert ok.status_code == 202 and ok.json()["company_id"] == str(c.id)
    missing = api.post("/api/v1/enrichment-jobs", headers=H(key),
                       json={"company_id": "00000000-0000-0000-0000-000000000000"})
    assert missing.status_code == 404
    assert api.post("/api/v1/enrichment-jobs", headers=H(key), json={}).status_code == 422
    assert api.get("/api/v1/enrichment-jobs/999999", headers=H(key)).status_code == 404


def _company_with_report(db, make_company, review: str = "aprovada") -> Company:
    c = make_company(name="Clínica Leitura", segment="Saúde", website="https://leitura.exemplo.com.br",
                     priority="A", score=85.0, completeness=0.8, processing_status="pronta", notes="NOTA-INTERNA",
                     manual_priority=True, processing_priority=77.0, origin="lista")
    db.add(IntelligenceReport(company_id=c.id, version=1, is_current=True, review_status=review,
                              content={"suggested_opening": "Abertura pública.", "confidence": "alta",
                                       "restrictions": [], "primary_opportunity": {"title": "Captar"},
                                       "key_evidence": [], "hypotheses": [], "recommended_cases": [],
                                       "applicable_solutions": [], "commercial_arguments": [],
                                       "validation_questions": [], "unknown_information": [],
                                       "opening_direction": "d", "secondary_opportunities": []},
                              model="m", prompt_version="global_instructions:default"))
    db.commit()
    return c


def test_read_endpoints_hide_internal_fields(api, make_key, db, make_company):
    c = _company_with_report(db, make_company)
    db.add(Evidence(company_id=c.id, stage="website", field="tech:gtm", value={"id": "GTM-1"}, source_type="site",
                    source_url="https://leitura.exemplo.com.br/", is_public=True))
    db.add(Evidence(company_id=c.id, stage="qualify_financial", field="interno:reserva", value={"x": 1},
                    source_type="manual", is_public=False))
    db.commit()
    key = make_key(["companies:read", "intelligence:read"])
    lst = api.get("/api/v1/companies?ready=true", headers=H(key)).json()
    assert lst["total"] == 1
    item = lst["items"][0]
    for forbidden in ("notes", "manual_priority", "processing_priority", "origin", "stage_states", "merged_into_id"):
        assert forbidden not in item
    detail = api.get(f"/api/v1/companies/{c.id}", headers=H(key)).json()
    assert "NOTA-INTERNA" not in str(detail) and detail["priority"] == "A"

    ctx = api.get(f"/api/v1/companies/{c.id}/context", headers=H(key))
    assert ctx.status_code == 200
    ExternalContext.model_validate(ctx.json())
    assert ctx.json()["suggested_opening"] == "Abertura pública."

    ev = api.get(f"/api/v1/companies/{c.id}/evidence", headers=H(key)).json()["items"]
    assert [e["campo"] for e in ev] == ["tech:gtm"]

    intel = api.get(f"/api/v1/companies/{c.id}/intelligence", headers=H(key)).json()
    assert intel["version"] == 1 and intel["analysis"]["suggested_opening"] == "Abertura pública."


def test_rejected_report_hides_opening_in_api(api, make_key, db, make_company):
    c = _company_with_report(db, make_company, review="reprovada")
    key = make_key(["intelligence:read"])
    ctx = api.get(f"/api/v1/companies/{c.id}/context", headers=H(key)).json()
    assert ctx["suggested_opening"] == "" and "análise reprovada — aguardando nova versão" in ctx["restrictions"]


def test_unknown_company_is_404(api, make_key):
    key = make_key(["companies:read", "intelligence:read"])
    assert api.get("/api/v1/companies/00000000-0000-0000-0000-000000000000", headers=H(key)).status_code == 404
    assert api.get("/api/v1/companies/00000000-0000-0000-0000-000000000000/context", headers=H(key)).status_code == 404


def test_revoked_credential_is_rejected(api, make_key, db):
    key = make_key(["companies:read"])
    prefix = key.split(".", 1)[0]
    cred = db.query(ApiCredential).filter(ApiCredential.key_prefix == prefix).one()
    cred.is_active = False
    db.commit()
    assert api.get("/api/v1/companies", headers=H(key)).status_code == 401
