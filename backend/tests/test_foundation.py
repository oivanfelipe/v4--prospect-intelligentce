"""Testes da fundação: auth, permissões, fila, SSRF."""
from datetime import UTC, datetime, timedelta

import pytest

from app.pipeline import queue
from app.services.http import UnsafeUrlError, assert_public_url


def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}


def test_login_and_me(admin_client):
    r = admin_client.get("/api/auth/me")
    assert r.status_code == 200 and r.json()["role"] == "admin"


def test_bad_login(client, admin_user):
    assert client.post("/api/auth/login", json={"email": admin_user.email, "password": "x"}).status_code == 401


def test_operator_cannot_manage_users(operator_client):
    assert operator_client.get("/api/admin/users").status_code == 403


def test_api_credential_lifecycle(admin_client):
    r = admin_client.post("/api/admin/api-credentials", json={"name": "agente", "scopes": ["companies:read"]})
    assert r.status_code == 200
    assert r.json()["api_key"].startswith("v4si_")
    assert admin_client.post("/api/admin/api-credentials", json={"name": "x", "scopes": ["root"]}).status_code == 422


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://localhost/", "http://10.0.0.5/x", "http://169.254.169.254/",
                                 "file:///etc/passwd", "http://[::1]/", "http://example.com:8080/", "http://192.168.1.1"])
def test_ssrf_blocked(url):
    with pytest.raises(UnsafeUrlError):
        assert_public_url(url)


def test_queue_idempotent_claim_retry_quota(db, make_company):
    c = make_company()
    t1 = queue.enqueue(db, c.id, "identify", priority=10)
    t2 = queue.enqueue(db, c.id, "identify", priority=20)
    db.commit()
    assert t1.id == t2.id and t2.priority == 60  # 20 + bônus 40
    t = queue.claim(db, "w1")
    assert t and t.status == "running" and t.attempts == 1
    assert queue.claim(db, "w2") is None
    queue.fail(db, t, "erro", retryable=True)
    db.commit()
    assert t.status == "queued" and t.run_after > datetime.now(UTC)
    t.run_after = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    t = queue.claim(db, "w1")
    queue.wait_quota(db, t, datetime.now(UTC) + timedelta(hours=1), "groq")
    db.commit()
    assert t.status == "waiting_quota" and t.attempts == 1


def test_queue_recovers_expired_lease(db, make_company):
    c = make_company()
    queue.enqueue(db, c.id, "identify")
    db.commit()
    t = queue.claim(db, "w1")
    t.lease_until = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()
    assert queue.recover_stale(db) == 1


def test_safe_get_gzip_body_is_readable(monkeypatch):
    """Regressão: resposta gzip não pode gerar DecodingError ao ler .text."""
    import gzip

    import httpx
    import respx

    from app.services import http as h
    monkeypatch.setattr(h, "assert_public_url", lambda url: None)
    body = gzip.compress("<html>olá</html>".encode())
    with respx.mock:
        respx.get("https://exemplo.com.br/").mock(return_value=httpx.Response(
            200, headers={"content-encoding": "gzip", "content-type": "text/html"}, content=body))
        r = h.safe_get("https://exemplo.com.br/")
    assert "olá" in r.text
