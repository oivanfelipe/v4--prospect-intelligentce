"""Fixtures: banco de teste isolado (V4SI_DATABASE_URL de teste), cliente HTTP, usuários."""
import os

os.environ.setdefault("V4SI_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5433/v4si_test")
os.environ.setdefault("V4SI_SECRET_KEY", "test-secret")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import Base, SessionLocal, engine  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _schema():
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def _clean():
    yield
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as c:
        c.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def db():
    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


def _user(db, role: str, email: str):
    from app.models import User
    from app.security import hash_password
    u = User(email=email, name=role.title(), role=role, password_hash=hash_password("senha-segura-123"))
    db.add(u)
    db.commit()
    return u


@pytest.fixture
def admin_user(db):
    return _user(db, "admin", "admin@teste.com")


@pytest.fixture
def operator_user(db):
    return _user(db, "operador", "operador@teste.com")


@pytest.fixture
def client():
    from app.main import app
    return TestClient(app)


@pytest.fixture
def admin_client(client, admin_user):
    r = client.post("/api/auth/login", json={"email": admin_user.email, "password": "senha-segura-123"})
    assert r.status_code == 200, r.text
    return client


@pytest.fixture
def operator_client(operator_user):
    from app.main import app
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"email": operator_user.email, "password": "senha-segura-123"})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def make_company(db):
    """Fábrica de empresas para testes."""
    from app.models import Company, CompanyProfile

    def _make(**kw):
        c = Company(name=kw.pop("name", "Empresa Teste"), **kw)
        c.profile = CompanyProfile()
        db.add(c)
        db.commit()
        return c
    return _make
