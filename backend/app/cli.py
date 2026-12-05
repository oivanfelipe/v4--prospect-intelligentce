"""Comandos administrativos: python -m app.cli <comando>

  seed               referências de segmento + conhecimento institucional V4 + instruções iniciais
  create-admin EMAIL NOME   cria administrador (senha lida do terminal)
  sync-sheets        sincroniza cases do Google Sheets
  enqueue-pending    inicia o pipeline das empresas importadas que ainda não entraram na fila
"""
import getpass
import sys

from sqlalchemy import select

from app.db import SessionLocal


def seed() -> None:
    from app.seeds.knowledge_seed import seed_knowledge
    from app.seeds.segment_references import seed_segment_references
    db = SessionLocal()
    try:
        print("referências:", seed_segment_references(db))
        print("conhecimento:", seed_knowledge(db))
        db.commit()
    finally:
        db.close()


def create_admin(email: str, name: str) -> None:
    from app.models import User
    from app.security import hash_password
    pwd = getpass.getpass("Senha (mín. 10 caracteres): ")
    if len(pwd) < 10:
        sys.exit("senha curta demais")
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.email == email.lower())):
            sys.exit("e-mail já cadastrado")
        db.add(User(email=email.lower(), name=name, role="admin", password_hash=hash_password(pwd)))
        db.commit()
        print("administrador criado")
    finally:
        db.close()


def sync_sheets() -> None:
    from app.services.sheets_sync import sync_from_sheets
    db = SessionLocal()
    try:
        run = sync_from_sheets(db, triggered_by="cli")
        db.commit()
        print(run.status, run.stats, run.errors)
    finally:
        db.close()


def enqueue_pending() -> None:
    from app.models import Company
    from app.pipeline.orchestrator import start_pipeline
    db = SessionLocal()
    try:
        n = 0
        for c in db.scalars(select(Company).where(Company.processing_status.in_(["importada", "normalizada"]),
                                                  Company.merged_into_id.is_(None))):
            start_pipeline(db, c, requested_by="cli")
            n += 1
        db.commit()
        print(f"{n} empresas enfileiradas")
    finally:
        db.close()


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or ["help"]
    {"seed": seed, "create-admin": create_admin, "sync-sheets": sync_sheets,
     "enqueue-pending": enqueue_pending}.get(cmd, lambda *a: print(__doc__))(*args)
