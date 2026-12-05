"""API de processamento e qualificação: permissões, pausa, tarefas, configurações validadas e referências de segmento."""
from sqlalchemy import select

from app.models import AppSetting, AuditLog, SegmentReference, Task
from app.pipeline import queue
from app.seeds.segment_references import seed_segment_references


def test_operator_cannot_access_processing_admin_routes(operator_client):
    for method, path in [("get", "/api/processing/overview"), ("get", "/api/processing/tasks"),
                         ("post", "/api/processing/pause"), ("get", "/api/processing/usage"),
                         ("get", "/api/settings"), ("put", "/api/settings")]:
        r = getattr(operator_client, method)(path, **({"json": {"key": "processing.paused", "value": True}}
                                                      if method == "put" else {}))
        assert r.status_code == 403, (method, path, r.status_code)


def test_overview_admin(admin_client, make_company, db):
    c = make_company(name="Fila")
    queue.enqueue(db, c.id, "identify")
    db.commit()
    r = admin_client.get("/api/processing/overview")
    assert r.status_code == 200
    body = r.json()
    assert body["tasks_by_status"]["queued"] == 1
    assert body["daily_ready_target"] == 150 and body["ready_today"] == 0 and body["paused"] is False
    assert "identify" in body["tasks_by_stage"]


def test_pause_and_resume_are_audited(admin_client, db):
    assert admin_client.post("/api/processing/pause").json() == {"paused": True}
    assert admin_client.get("/api/settings").json()["processing.paused"] is True
    assert admin_client.post("/api/processing/resume").json() == {"paused": False}
    actions = [a.action for a in db.scalars(select(AuditLog)).all()]
    assert "processing.pause" in actions and "processing.resume" in actions


def test_tasks_list_filters_and_pagination(admin_client, make_company, db):
    c = make_company(name="Listada")
    queue.enqueue(db, c.id, "identify")
    queue.enqueue(db, c.id, "ticket")
    db.commit()
    r = admin_client.get("/api/processing/tasks", params={"stage": "ticket", "page_size": 1})
    body = r.json()
    assert body["total"] == 1 and body["items"][0]["stage"] == "ticket"
    assert body["items"][0]["company_name"] == "Listada"
    assert admin_client.get("/api/processing/tasks", params={"status": "done"}).json()["total"] == 0


def test_retry_failed_task_and_conflicts(admin_client, make_company, db):
    c = make_company(name="Falha")
    t = queue.enqueue(db, c.id, "identify")
    t.status = "failed"
    db.commit()
    tid = t.id
    r = admin_client.post(f"/api/processing/tasks/{tid}/retry")
    assert r.status_code == 200 and r.json()["status"] == "queued"
    assert admin_client.post(f"/api/processing/tasks/{tid}/retry").status_code == 409  # já está na fila


def test_retry_blocked_by_other_active_task(admin_client, make_company, db):
    c = make_company(name="Duas")
    t1 = queue.enqueue(db, c.id, "ticket")
    t1.status = "failed"
    db.commit()
    tid = t1.id
    db.add(Task(company_id=c.id, stage="ticket", status="queued", priority=1, payload={}))
    db.commit()
    assert admin_client.post(f"/api/processing/tasks/{tid}/retry").status_code == 409


def test_cancel_queued_task(admin_client, make_company, db):
    c = make_company(name="Cancelar")
    t = queue.enqueue(db, c.id, "signals")
    db.commit()
    tid = t.id
    r = admin_client.post(f"/api/processing/tasks/{tid}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert admin_client.post(f"/api/processing/tasks/{tid}/cancel").status_code == 409


def test_missing_task_is_404(admin_client):
    assert admin_client.post("/api/processing/tasks/999999/retry").status_code == 404


def test_usage_endpoint_shape(admin_client):
    body = admin_client.get("/api/processing/usage").json()
    assert body["periodo_dias"] == 14 and body["consumo"] == [] and body["limiters"] == []


def test_settings_put_is_validated_and_audited(admin_client, db):
    assert admin_client.put("/api/settings", json={"key": "chave.inexistente", "value": 1}).status_code == 422
    assert admin_client.put("/api/settings", json={"key": "processing.daily_ready_target", "value": "muitas"}).status_code == 422
    assert admin_client.put("/api/settings", json={"key": "processing.paused", "value": 1}).status_code == 422
    assert admin_client.put("/api/settings", json={"key": "qualification.mei_policy", "value": "talvez"}).status_code == 422
    assert admin_client.put("/api/settings", json={"key": "score.weights",
                                                   "value": {"financeiro": 50}}).status_code == 422
    assert admin_client.put("/api/settings", json={"key": "score.priority_bands",
                                                   "value": {"A": 50, "B": 60, "C": 40}}).status_code == 422
    assert admin_client.put("/api/settings", json={"key": "identify.min_confidence", "value": 1.5}).status_code == 422
    ok = admin_client.put("/api/settings", json={"key": "processing.daily_ready_target", "value": 200})
    assert ok.status_code == 200 and ok.json()["value"] == 200
    assert admin_client.get("/api/settings").json()["processing.daily_ready_target"] == 200
    audit = db.scalar(select(AuditLog).where(AuditLog.action == "settings.update", AuditLog.entity_id == "processing.daily_ready_target"))
    assert audit is not None and audit.details["depois"] == 200


def test_settings_weights_accepted_when_valid(admin_client):
    w = {"financeiro": 30, "ticket": 25, "maturidade": 20, "icp": 10, "case": 10, "momento": 5}
    assert admin_client.put("/api/settings", json={"key": "score.weights", "value": w}).status_code == 200


# ---------------------------------------------------------------- referências de segmento
def test_segment_references_read_for_operator_write_for_admin(operator_client, admin_client):
    payload = {"segment": "Padaria", "ticket_potential": "baixo", "cnae_prefixes": ["1091"], "keywords": ["pão"],
               "business_model": "B2C"}
    assert operator_client.post("/api/segment-references", json=payload).status_code == 403
    r = admin_client.post("/api/segment-references", json=payload)
    assert r.status_code == 200
    ref_id = r.json()["id"]
    listing = operator_client.get("/api/segment-references", params={"q": "padar"})
    assert listing.status_code == 200 and listing.json()["total"] == 1
    assert admin_client.patch(f"/api/segment-references/{ref_id}", json={"ticket_potential": "medio"}).json()[
        "ticket_potential"] == "medio"
    assert operator_client.delete(f"/api/segment-references/{ref_id}").status_code == 403
    assert admin_client.delete(f"/api/segment-references/{ref_id}").json()["deleted"] is True


def test_segment_reference_validation(admin_client):
    bad_cnae = {"segment": "X1", "ticket_potential": "alto", "cnae_prefixes": ["abc"]}
    assert admin_client.post("/api/segment-references", json=bad_cnae).status_code == 422
    bad_level = {"segment": "X1", "ticket_potential": "indeterminado"}
    assert admin_client.post("/api/segment-references", json=bad_level).status_code == 422


def test_seeded_references_are_listed(admin_client, db):
    seed_segment_references(db)
    db.commit()
    body = admin_client.get("/api/segment-references", params={"page_size": 200}).json()
    assert body["total"] == db.query(SegmentReference).count() >= 40
    assert admin_client.get("/api/segment-references", params={"active": "true", "page_size": 5}).json()["page_size"] == 5


def test_settings_reflect_db_overrides(admin_client, db):
    db.add(AppSetting(key="processing.paused", value=True))
    db.commit()
    assert admin_client.get("/api/settings").json()["processing.paused"] is True
