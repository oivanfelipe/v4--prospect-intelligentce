"""Limiter genérico e persistido para provedores gratuitos (BrasilAPI, Minha Receita, DDGS...).

Estado em ``RateLimitState`` (intervalo mínimo entre chamadas e bloqueio após 429) e contagem em ``ApiUsage``
(janelas por minuto/dia). Regras:

- espera curta (<= 60 s): dorme (com jitter) e segue;
- espera longa, ou cota diária esgotada: levanta ``QuotaExceeded(provider, retry_at)``, e o worker reagenda.

Quem chama é responsável por registrar o uso com ``http.record_usage`` após cada chamada real (``cached=False``).
Funções não fazem commit; a sessão é descarregada com ``flush`` para que as contagens vejam as linhas pendentes.
"""
import random
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ApiUsage, RateLimitState
from app.services.http import QuotaExceeded

MAX_WAIT_S = 60.0  # acima disso não dormimos: devolvemos QuotaExceeded
JITTER_MAX_S = 1.5  # espalha chamadas de workers concorrentes

# substituível em testes (evita dormir de verdade)
_sleep = time.sleep


def _now() -> datetime:
    return datetime.now(UTC)


def _state(db: Session, key: str) -> RateLimitState:
    st = db.get(RateLimitState, key)
    if st is None:
        st = RateLimitState(key=key, details={})
        db.add(st)
        db.flush()  # torna a linha visível para db.get nas chamadas seguintes da mesma sessão
    return st


def is_blocked(db: Session, key: str) -> datetime | None:
    """Instante até o qual o provedor está bloqueado, ou None."""
    st = db.get(RateLimitState, key)
    if st and st.blocked_until and st.blocked_until > _now():
        return st.blocked_until
    return None


def block(db: Session, key: str, until: datetime, details: dict | None = None) -> None:
    """Marca bloqueio (ex.: após 429). Mantém o maior instante já registrado."""
    st = _state(db, key)
    if st.blocked_until is None or until > st.blocked_until:
        st.blocked_until = until
    st.details = {**(st.details or {}), **(details or {}), "blocked_at": _now().isoformat()}
    db.flush()


def retry_at_from_response(headers: dict | None, default_s: float) -> datetime:
    """Usa Retry-After (segundos) quando o provedor informa; senão, o padrão."""
    raw = (headers or {}).get("retry-after") or (headers or {}).get("Retry-After")
    seconds = default_s
    try:
        if raw is not None:
            seconds = max(1.0, float(raw))
    except (TypeError, ValueError):
        pass
    return _now() + timedelta(seconds=seconds)


def _jitter() -> float:
    return random.uniform(0.0, JITTER_MAX_S)


def acquire(db: Session, key: str, *, min_interval_s: float, per_minute: int | None = None,
            per_day: int | None = None) -> float:
    """Aguarda (ou recusa) a permissão de chamar ``key``. Retorna os segundos dormidos.

    ``key`` também é o valor de ``ApiUsage.provider`` usado nas contagens.
    Levanta ``QuotaExceeded`` se a espera necessária for maior que ``MAX_WAIT_S``.
    """
    db.flush()
    st = _state(db, key)
    now = _now()
    wait = 0.0
    retry_at: datetime | None = None
    detail = ""

    if st.blocked_until and st.blocked_until > now:
        wait = (st.blocked_until - now).total_seconds()
        retry_at, detail = st.blocked_until, "bloqueado após erro do provedor"

    last_iso = (st.details or {}).get("last_at")
    if last_iso and min_interval_s > 0:
        elapsed = (now - datetime.fromisoformat(last_iso)).total_seconds()
        if elapsed < min_interval_s and min_interval_s - elapsed > wait:
            wait = min_interval_s - elapsed
            retry_at = None

    base_filter = (ApiUsage.provider == key, ApiUsage.cached.is_(False))
    for limit, window_s, label in ((per_minute, 60, "por minuto"), (per_day, 86400, "por dia")):
        if not limit:
            continue
        cutoff = now - timedelta(seconds=window_s)
        count = db.scalar(select(func.count(ApiUsage.id)).where(*base_filter, ApiUsage.at >= cutoff)) or 0
        if count >= limit:
            oldest = db.scalar(select(func.min(ApiUsage.at)).where(*base_filter, ApiUsage.at >= cutoff))
            free_at = (oldest or now) + timedelta(seconds=window_s)
            needed = (free_at - now).total_seconds()
            if needed > wait:
                wait = needed
                retry_at = free_at
                detail = f"limite {label} ({limit}) atingido"

    if wait > MAX_WAIT_S:
        at = retry_at or (now + timedelta(seconds=wait))
        block(db, key, at, {"motivo": detail or "espera longa"})
        raise QuotaExceeded(key, at, detail)

    slept = 0.0
    if wait > 0:
        slept = wait + _jitter()
        _sleep(slept)
    st.details = {**(st.details or {}), "last_at": _now().isoformat()}
    return slept


def snapshot(db: Session) -> list[dict]:
    """Estado dos limiters para o painel administrativo."""
    rows = db.scalars(select(RateLimitState).order_by(RateLimitState.key)).all()
    return [{
        "key": r.key,
        "blocked_until": r.blocked_until.isoformat() if r.blocked_until else None,
        "remaining_requests": r.remaining_requests,
        "remaining_tokens": r.remaining_tokens,
        "learned_daily_tokens": r.learned_daily_tokens,
        "details": r.details or {},
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    } for r in rows]
