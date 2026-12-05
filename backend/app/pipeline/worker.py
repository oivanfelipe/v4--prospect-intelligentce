"""Worker: consome a fila e executa handlers de estágio. Uso: python -m app.pipeline.worker"""
import logging
import os
import signal
import socket
import threading
import time
import traceback

from app.config import get_settings
from app.db import SessionLocal
from app.enums import ProcessingStatus, Stage, StageState
from app.models import Company
from app.pipeline import orchestrator, queue
from app.pipeline.registry import HANDLERS, load_all_stages
from app.services.http import QuotaExceeded
from app.services.settings_store import get_setting

log = logging.getLogger("worker")
_stop = threading.Event()


class PermanentStageError(Exception):
    """Erro não recuperável (ex.: dado inválido). A tarefa não será reexecutada."""


def run_one(worker_id: str) -> bool:
    """Processa uma tarefa. Retorna False se não havia tarefa."""
    db = SessionLocal()
    try:
        if get_setting(db, "processing.paused"):
            return False
        task = queue.claim(db, worker_id, stages=list(HANDLERS.keys()))
        if task is None:
            return False
        company = db.get(Company, task.company_id) if task.company_id else None
        handler = HANDLERS[task.stage]
        stage = Stage(task.stage) if task.stage in Stage._value2member_map_ else None
        if company is not None:
            orchestrator.set_status(db, company, "processing_status", ProcessingStatus.processando.value)
            db.commit()
        try:
            result = handler(db, company, task)
            queue.complete(db, task, {"state": result.state.value, "message": result.message, **result.data})
            if company is not None and stage is not None:
                orchestrator.advance(db, company, stage, result)
            db.commit()
        except QuotaExceeded as e:
            db.rollback()
            task = db.merge(task)
            queue.wait_quota(db, task, e.retry_at, str(e))
            if company is not None:
                company = db.merge(company)
                orchestrator.set_status(db, company, "processing_status", ProcessingStatus.aguardando_cota.value)
            db.commit()
        except Exception as e:  # noqa: BLE001
            db.rollback()
            task = db.merge(task)
            permanent = isinstance(e, PermanentStageError)
            queue.fail(db, task, f"{type(e).__name__}: {e}\n{traceback.format_exc(limit=5)}", retryable=not permanent)
            if company is not None:
                company = db.merge(company)
                failed = task.status == "failed"
                if stage is not None:
                    orchestrator.set_stage_state(company, stage, StageState.falha, str(e)[:300])
                orchestrator.set_status(db, company, "processing_status",
                                        (ProcessingStatus.falha_definitiva if failed
                                         else ProcessingStatus.falha_recuperavel).value)
                if failed and stage is not None:
                    # falha definitiva de um estágio não bloqueia os seguintes
                    nxt = orchestrator.next_stage_after(stage)
                    if nxt:
                        orchestrator.enqueue_stage(db, company, nxt)
            db.commit()
            log.warning("task %s falhou: %s", task.id, e)
        return True
    finally:
        db.close()


def _loop(worker_id: str) -> None:
    idle = 1.0
    while not _stop.is_set():
        try:
            did = run_one(worker_id)
        except Exception:  # noqa: BLE001
            log.exception("erro no loop do worker")
            did = False
        if did:
            idle = 1.0
        else:
            _stop.wait(idle)
            idle = min(idle * 1.5, 15.0)


def _scheduler() -> None:
    """Tarefas periódicas leves: sincronização dos cases (link do Sheets ou service account) a cada `cases.sync_interval_hours`."""
    last_sync = 0.0
    while not _stop.is_set():
        db = SessionLocal()
        try:
            from app.services.sheets_sync import cases_source
            if cases_source(db)["type"] != "nenhuma":
                hours = float(get_setting(db, "cases.sync_interval_hours"))
                if hours > 0 and time.time() - last_sync >= hours * 3600:
                    from app.services.sheets_sync import sync_from_sheets
                    run = sync_from_sheets(db, triggered_by="agendado")
                    db.commit()
                    last_sync = time.time()
                    log.info("sincronização de cases: %s", run.status)
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("falha na sincronização agendada de cases")
            last_sync = time.time()
        finally:
            db.close()
        _stop.wait(300)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    load_all_stages()
    db = SessionLocal()
    try:
        n = queue.recover_stale(db)
        log.info("tarefas recuperadas após reinício: %s", n)
    finally:
        db.close()
    signal.signal(signal.SIGTERM, lambda *_: _stop.set())
    signal.signal(signal.SIGINT, lambda *_: _stop.set())
    base = f"{socket.gethostname()}:{os.getpid()}"
    threads = [threading.Thread(target=_loop, args=(f"{base}:{i}",), daemon=True)
               for i in range(get_settings().worker_concurrency)]
    threads.append(threading.Thread(target=_scheduler, daemon=True))
    for t in threads:
        t.start()
    log.info("worker iniciado com %s threads; handlers: %s", len(threads), sorted(HANDLERS))
    while not _stop.is_set():
        time.sleep(1)
    for t in threads:
        t.join(timeout=30)


if __name__ == "__main__":
    main()
