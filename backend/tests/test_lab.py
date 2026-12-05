"""Laboratório de inteligência: revisão, exemplos, regras, comparação, métricas, sorteio e permissões."""
from types import SimpleNamespace

import pytest

from app.db import SessionLocal
from app.models import Company, IntelligenceReport, LearningExample, StrategyRule, Task
from app.services import learning, llm
from app.services.learning import LabError


def _company(db, make_company, **kw) -> Company:
    defaults = dict(name="Clínica Alfa", segment="Saúde", business_model="B2C", marketing_maturity=2,
                    ticket_potential="alto", priority="B", score=70.0, completeness=0.7, confidence="media")
    defaults.update(kw)
    return make_company(**defaults)


def _report(db, company, *, version: int = 1, confidence: str = "media", prompt: str = "global_instructions:v1",
            review: str = "nao_revisada", current: bool = True) -> IntelligenceReport:
    content = {"company_summary": f"Resumo {version}", "primary_opportunity": {"title": "Captar pacientes"},
               "suggested_opening": "Abertura curta.", "validation_questions": ["Pergunta?"],
               "confidence": confidence, "commercial_arguments": ["arg"], "recommended_cases": []}
    rep = IntelligenceReport(company_id=company.id, version=version, is_current=current, content=content,
                             review_status=review, prompt_version=prompt, model="m", tokens_in=1, tokens_out=1)
    db.add(rep)
    db.commit()
    return rep


def _user(db, email="admin@teste.com"):
    from app.models import User
    return db.query(User).filter(User.email == email).one()


# ----------------------------------------------------------------- revisão e exemplos
def test_approved_review_creates_positive_example_and_status(db, make_company, admin_user):
    c = _company(db, make_company)
    rep = _report(db, c)
    res = learning.review(db, rep, overall="aprovada", dimensions={"abertura": "aprovada", "casos": "aprovada"},
                          feedback={"motivo": "bom gancho"}, derived_rule=None, application_context=None,
                          create_example=True, reviewer=admin_user)
    db.commit()
    assert rep.review_status == "aprovada" and res["example_id"]
    ex = db.get(LearningExample, res["example_id"])
    assert ex.kind == "positivo" and ex.segment == "Saúde" and ex.dimension
    assert "Abertura curta." in ex.good_output and "Saúde" in ex.situation
    assert "Clínica Alfa" not in ex.situation  # nome da empresa não vai para o exemplo


def test_rejected_without_correction_never_becomes_example_or_rule(db, make_company, admin_user):
    c = _company(db, make_company)
    rep = _report(db, c)
    res = learning.review(db, rep, overall="reprovada", dimensions={"abertura": "reprovada"},
                          feedback={"motivo": "genérica"}, derived_rule="Nunca abrir com elogio",
                          application_context=None, create_example=True, reviewer=admin_user)
    db.commit()
    assert rep.review_status == "reprovada"
    assert res["example_id"] is None and res["rule_id"] is None
    assert db.query(LearningExample).count() == 0 and db.query(StrategyRule).count() == 0
    assert any("sem correção" in w for w in res["warnings"])


def test_rejected_with_correction_creates_negative_corrected_example(db, make_company, admin_user):
    c = _company(db, make_company)
    rep = _report(db, c)
    res = learning.review(db, rep, overall="reprovada", dimensions={"abertura": "reprovada"},
                          feedback={"motivo": "promessa", "resposta_ideal": "Pergunte sobre a agenda."},
                          derived_rule=None, application_context=None, create_example=True, reviewer=admin_user)
    db.commit()
    ex = db.get(LearningExample, res["example_id"])
    assert ex.kind == "negativo_corrigido" and ex.good_output == "Pergunte sobre a agenda."
    assert ex.bad_output and "Abertura curta." in ex.bad_output


def test_derived_rule_is_always_suggested_until_admin_approves(db, make_company, admin_user):
    c = _company(db, make_company)
    rep = _report(db, c)
    res = learning.review(db, rep, overall="parcialmente_aprovada", dimensions={"oportunidade": "aprovada"},
                          feedback={}, derived_rule="Em saúde, priorize captação", application_context="B2C",
                          create_example=False, reviewer=admin_user)
    db.commit()
    rule = db.get(StrategyRule, res["rule_id"])
    assert rule.status == "sugerida" and rule.origin == "feedback" and rule.origin_review_id
    assert rule.segments == ["Saúde"] and rule.approved_by is None
    assert rep.review_status == "parcial"


def test_partial_review_creates_example_only_for_approved_dimensions(db, make_company, admin_user):
    c = _company(db, make_company)
    rep = _report(db, c)
    res = learning.review(db, rep, overall="parcialmente_aprovada",
                          dimensions={"abertura": "reprovada", "perguntas": "aprovada"}, feedback={},
                          derived_rule=None, application_context=None, create_example=True, reviewer=admin_user)
    db.commit()
    ex = db.get(LearningExample, res["example_id"])
    assert ex.kind == "positivo" and ex.dimension == "perguntas"
    assert "Abertura curta." not in ex.good_output and "Pergunta?" in ex.good_output


def test_find_examples_prefers_matching_segment(db, make_company):
    saude = _company(db, make_company, name="Clínica B", segment="Saúde")
    varejo = _company(db, make_company, name="Loja C", segment="Varejo")
    db.add(LearningExample(kind="positivo", segment="Saúde", situation="segmento=Saúde; modelo=B2C",
                           good_output="abertura sobre agenda de pacientes", active=True))
    db.add(LearningExample(kind="positivo", segment="Varejo", situation="segmento=Varejo",
                           good_output="abertura sobre estoque", active=True))
    db.commit()
    found = learning.find_examples(db, saude, limit=2)
    assert found and found[0].segment == "Saúde"
    assert all(e.active for e in found)
    assert learning.find_examples(db, varejo, limit=1)[0].segment == "Varejo"


# ----------------------------------------------------------------- comparação e métricas
def test_compare_reports_field_diffs(db, make_company):
    c = _company(db, make_company)
    a = _report(db, c, version=1)
    b = _report(db, c, version=2, current=False)
    b.content = {**b.content, "suggested_opening": "Abertura nova.", "validation_questions": ["Pergunta?", "Outra?"],
                 "primary_opportunity": {"title": "Captar pacientes"}}
    res = learning.compare(a, b)
    assert res["fields"]["suggested_opening"]["status"] == "alterado"
    assert res["fields"]["suggested_opening"]["a"] == "Abertura curta." and res["fields"]["suggested_opening"]["b"] == "Abertura nova."
    assert res["fields"]["validation_questions"]["adicionados"] == ["Outra?"]
    assert res["fields"]["validation_questions"]["removidos"] == []
    assert res["fields"]["company_summary"]["status"] == "alterado"
    assert res["fields"]["primary_opportunity"]["status"] == "igual"


def test_metrics_rates_motives_and_small_sample_warning(db, make_company, admin_user):
    c1 = _company(db, make_company, name="A", segment="Saúde")
    c2 = _company(db, make_company, name="B", segment="Varejo")
    r1, r2 = _report(db, c1), _report(db, c2, prompt="global_instructions:v2")
    learning.review(db, r1, overall="aprovada", dimensions={"abertura": "aprovada"}, feedback={},
                    derived_rule=None, application_context=None, create_example=False, reviewer=admin_user)
    learning.review(db, r2, overall="reprovada", dimensions={"abertura": "reprovada", "casos": "nao_avaliada"},
                    feedback={"motivo": "Genérica "}, derived_rule=None, application_context=None,
                    create_example=False, reviewer=admin_user)
    db.commit()
    m = learning.metrics(db)
    assert m["total_revisoes"] == 2 and m["taxa_aprovacao"] == 0.5
    assert m["por_dimensao"]["abertura"]["taxa_aprovada"] == 0.5
    assert "casos" not in m["por_dimensao"]  # nao_avaliada não conta
    assert m["por_segmento"]["Saúde"]["taxa_aprovacao"] == 1.0
    assert m["por_versao_prompt"]["global_instructions:v2"]["taxa_aprovacao"] == 0.0
    assert m["motivos_recorrentes"] == [{"motivo": "genérica", "ocorrencias": 1}]
    assert "não conclusivo" in m["aviso"]


# ----------------------------------------------------------------- sorteio
def test_draw_modes(db, make_company):
    c1 = _company(db, make_company, name="A", segment="Saúde", score=90)
    c2 = _company(db, make_company, name="B", segment="Varejo", score=10)
    _report(db, c1, confidence="baixa")
    _report(db, c2, confidence="alta")
    rows = learning.draw_sample(db, "low_confidence", 5)
    assert len(rows) == 1 and rows[0].in_sample and rows[0].sample_reason == "sorteio:low_confidence"
    assert rows[0].review_status == "em_revisao"
    assert [r.company_id for r in learning.draw_sample(db, "segment", 5, segment="Varejo")] == [c2.id]
    assert [r.company_id for r in learning.draw_sample(db, "high_score", 5)] == [c1.id]
    assert len(learning.draw_sample(db, "random", 10)) == 2
    with pytest.raises(LabError):
        learning.draw_sample(db, "segment", 5)
    with pytest.raises(LabError):
        learning.draw_sample(db, "inventado", 5)


# ----------------------------------------------------------------- regras e sugestão
def test_suggest_rules_saves_ai_rules_as_suggested(db, make_company, admin_user, monkeypatch):
    from app.models import IntelligenceReview

    c = _company(db, make_company)
    rep = _report(db, c)
    db.add(IntelligenceReview(report_id=rep.id, overall="reprovada", dimensions={"abertura": "reprovada"},
                              feedback={"motivo": "abertura genérica"}))
    db.commit()
    captured = {}

    def fake_chat(db_, *, messages, schema, **kw):
        captured["user"] = messages[1]["content"]
        parsed = schema.model_validate({"regras": [
            {"titulo": "Evitar abertura genérica", "regra": "Abra com um fato verificável.", "segmentos": ["Saúde"]},
            {"titulo": "", "regra": "", "segmentos": []}]})
        return parsed, {"model": "m"}

    monkeypatch.setattr(llm, "chat_json", fake_chat)
    created = learning.suggest_rules(db, admin_user)
    db.commit()
    assert len(created) == 1
    assert created[0].status == "sugerida" and created[0].origin == "ia"
    assert "abertura genérica" in captured["user"] and c.name not in captured["user"]


# ----------------------------------------------------------------- rotas (administrador)
def test_lab_routes_are_admin_only(operator_client):
    assert operator_client.get("/api/lab/metrics").status_code == 403
    assert operator_client.get("/api/lab/samples").status_code == 403
    assert operator_client.get("/api/dashboard").status_code == 403


def test_review_route_and_regenerate_enqueues_with_corrections(admin_client, db, make_company):
    c = _company(db, make_company)
    rep = _report(db, c)
    r = admin_client.post(f"/api/lab/reports/{rep.id}/review", json={
        "dimensions": {"abertura": "reprovada"}, "overall": "reprovada",
        "feedback": {"motivo": "promessa", "argumento_melhor": "Fale da agenda"}, "create_example": True,
        "derived_rule": "Não prometer resultado"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["review_status"] == "reprovada" and body["example_id"] and body["rule_id"]
    bad = admin_client.post(f"/api/lab/reports/{rep.id}/review", json={"overall": "nao_avaliada"})
    assert bad.status_code == 422
    bad_dim = admin_client.post(f"/api/lab/reports/{rep.id}/review",
                                json={"overall": "aprovada", "dimensions": {"x": "talvez"}})
    assert bad_dim.status_code == 422

    rg = admin_client.post(f"/api/lab/reports/{rep.id}/regenerate", json={"feedback": {"motivo": "faltou caso"}})
    assert rg.status_code == 202, rg.text
    with SessionLocal() as s:
        task = s.get(Task, rg.json()["task_id"])
        assert task.stage == "intelligence" and task.company_id == c.id
        assert task.payload == {"corrections": {"motivo": "faltou caso"}, "parent_report_id": rep.id}


def test_rules_crud_and_activation(admin_client):
    r = admin_client.post("/api/lab/rules", json={"title": "Regra teste", "rule": "Use dados verificados.",
                                                  "segments": ["Saúde"], "status": "sugerida"})
    assert r.status_code == 200 and r.json()["status"] == "sugerida"
    rid = r.json()["id"]
    p = admin_client.patch(f"/api/lab/rules/{rid}", json={"status": "ativa"})
    assert p.status_code == 200 and p.json()["status"] == "ativa" and p.json()["approved_by"]
    assert admin_client.get("/api/lab/rules?status=ativa").json()[0]["id"] == rid
    assert admin_client.patch("/api/lab/rules/9999", json={"status": "inativa"}).status_code == 404


def test_samples_draw_and_list_routes(admin_client, db, make_company):
    c = _company(db, make_company)
    _report(db, c)
    r = admin_client.post("/api/lab/samples/draw", json={"mode": "random", "n": 5})
    assert r.status_code == 200 and r.json()["drawn"] == 1
    listed = admin_client.get("/api/lab/samples?status=em_revisao").json()
    assert listed and listed[0]["company_name"] == "Clínica Alfa"
    assert admin_client.post("/api/lab/samples/draw", json={"mode": "segment", "n": 5}).status_code == 422


def test_report_detail_route_returns_any_version(admin_client, db, make_company):
    c = _company(db, make_company)
    rep = _report(db, c, version=1)
    body = admin_client.get(f"/api/lab/reports/{rep.id}").json()
    assert body["report_id"] == rep.id
    assert body["company_id"] == str(c.id)
    assert body["company_name"] == c.name
    assert body["content"]["company_summary"] == "Resumo 1"
    assert admin_client.get("/api/lab/reports/999999").status_code == 404


def test_examples_patch_and_compare_routes(admin_client, db, make_company):
    c = _company(db, make_company)
    a, b = _report(db, c, version=1), _report(db, c, version=2)
    ex = LearningExample(kind="positivo", situation="s", good_output="g", active=True)
    db.add(ex)
    db.commit()
    assert admin_client.patch(f"/api/lab/examples/{ex.id}", json={"active": False}).json()["active"] is False
    assert admin_client.get("/api/lab/examples?active=true").json() == []
    cmp = admin_client.get(f"/api/lab/reports/{a.id}/compare/{b.id}")
    assert cmp.status_code == 200 and "fields" in cmp.json()


def test_suggest_route_without_key_returns_503(admin_client, db, make_company, monkeypatch):
    from app.models import IntelligenceReview

    c = _company(db, make_company)
    rep = _report(db, c)
    db.add(IntelligenceReview(report_id=rep.id, overall="reprovada", dimensions={}, feedback={"motivo": "x"}))
    db.commit()
    monkeypatch.setattr(llm, "get_settings", lambda: SimpleNamespace(groq_api_key=None))
    assert admin_client.post("/api/lab/rules/suggest").status_code == 503
