"""Aplicação FastAPI. Rotas internas (UI) em /api; API externa versionada em /api/v1."""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.api import (
    auth, cases, companies, dashboard, exports, external, imports, intelligence, knowledge, lab, processing,
    qualification, users,
)
from app.config import get_settings
from app.db import SessionLocal

log = logging.getLogger("app")


def bootstrap_admin() -> None:
    """Cria o primeiro administrador a partir de V4SI_BOOTSTRAP_ADMIN_* se não houver nenhum usuário."""
    from app.models import User
    from app.security import hash_password
    s = get_settings()
    if not (s.bootstrap_admin_email and s.bootstrap_admin_password):
        return
    db = SessionLocal()
    try:
        if db.scalar(select(User).limit(1)) is None:
            db.add(User(email=s.bootstrap_admin_email.lower(), name="Administrador", role="admin",
                        password_hash=hash_password(s.bootstrap_admin_password.get_secret_value())))
            db.commit()
            log.info("administrador inicial criado")
    finally:
        db.close()


def seed_defaults() -> None:
    """Seeds idempotentes (só inserem se vazio): referências de segmento e conhecimento institucional."""
    db = SessionLocal()
    try:
        from app.seeds.knowledge_seed import seed_knowledge
        from app.seeds.segment_references import seed_segment_references
        seed_segment_references(db)
        seed_knowledge(db)
        db.commit()
    except Exception:  # noqa: BLE001 — não impede a API de subir
        db.rollback()
        log.exception("falha no seed inicial")
    finally:
        db.close()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="V4 Sales Intelligence", version="0.1.0",
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=s.cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])

    app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
    app.include_router(users.router, prefix="/api/admin", tags=["admin: usuários"])
    app.include_router(companies.router, prefix="/api", tags=["empresas"])
    app.include_router(imports.router, prefix="/api", tags=["importação"])
    app.include_router(processing.router, prefix="/api", tags=["processamento"])
    app.include_router(qualification.router, prefix="/api", tags=["qualificação"])
    app.include_router(knowledge.router, prefix="/api", tags=["conhecimento"])
    app.include_router(cases.router, prefix="/api", tags=["cases"])
    app.include_router(intelligence.router, prefix="/api", tags=["inteligência"])
    app.include_router(lab.router, prefix="/api", tags=["laboratório"])
    app.include_router(exports.router, prefix="/api", tags=["exportação"])
    app.include_router(dashboard.router, prefix="/api", tags=["dashboard"])
    app.include_router(external.router, prefix="/api/v1", tags=["API externa v1"])

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.on_event("startup")
    def _startup():
        bootstrap_admin()
        seed_defaults()

    return app


app = create_app()
