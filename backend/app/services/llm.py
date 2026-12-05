"""Cliente Groq (OpenAI-compatível) com rate limiter real por (provedor, modelo).

Cota é o gargalo (docs/ARCHITECTURE_REVIEW.md, 2.1): cada modelo tem limite próprio de req/dia e tokens/min.
- Antes de cada chamada, estima tokens (chars/3.5 + max_output) e escolhe o primeiro modelo disponível.
- Cada tentativa HTTP gera uma linha em api_usage ("reserva" antes, tokens reais depois) — isso torna a
  cota visível ao próprio limiter e a outras threads do worker (reservas feitas sob lock).
- 429 ⇒ bloqueia o modelo (retry-after / reset / dia seguinte) e rotaciona. Limite diário é aprendido da mensagem.
- Tudo que o limiter escreve (estado, uso, reservas) usa sessão própria com commit imediato, para sobreviver
  ao rollback do worker quando a cota esgota.
- Nunca loga prompt nem chave.
"""
from __future__ import annotations

import json
import logging
import math
import random
import re
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import ApiUsage, RateLimitState
from app.services.http import QuotaExceeded
from app.services.settings_store import get_setting

log = logging.getLogger("llm")
PROVIDER = "groq"
MAX_WAIT_INLINE_S = 60          # espera máxima "em linha" antes de devolver QuotaExceeded ao worker
MAX_HTTP_ATTEMPTS = 3           # tentativas por modelo para erro de rede/5xx
MAX_ROTATIONS = 6               # trocas de modelo por chamada (429 em sequência)
REQUEST_TIMEOUT_S = 60.0
TEMPERATURE = 0.2
_LOCK = threading.Lock()        # serializa escolha de modelo + reserva dentro do processo
_UNSET = object()


class LLMError(Exception):
    """Falha da IA que não é cota (rede, HTTP inesperado, resposta sem conteúdo)."""


class LLMUnavailable(LLMError):
    """Provedor não configurado (chave ausente)."""


class LLMOutputError(LLMError):
    """Saída inválida mesmo após a tentativa de reparo."""


def utcnow() -> datetime:
    return datetime.now(UTC)


def _sleep(seconds: float) -> None:  # ponto único de espera (testes substituem)
    time.sleep(seconds)


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / 3.5)


def estimate_messages(messages: list[dict[str, str]]) -> int:
    return sum(estimate_tokens(m["content"]) + 4 for m in messages)


_DUR = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)")
_UNIT_S = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}


def parse_duration(value: str | None) -> float | None:
    """Converte durações da Groq ("1m26.4s", "577ms", "2.512s", "30") em segundos."""
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None
    try:
        return float(v)
    except ValueError:
        pass
    found = _DUR.findall(v)
    if not found:
        return None
    return sum(float(num) * _UNIT_S[unit] for num, unit in found)


def extract_json(text: str) -> dict[str, Any]:
    """Extrai o objeto JSON de uma resposta (tolera ```json fences e texto antes/depois)."""
    t = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if fence:
        t = fence.group(1).strip()
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("resposta sem objeto JSON")
    data = json.loads(t[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("JSON não é um objeto")
    return data


def _summarize(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors(include_input=False,
                                                                                         include_url=False)]
        return "; ".join(parts)[:500]
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def _next_midnight_utc(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


# ----------------------------------------------------------------- estado (sessões próprias, commit imediato)
def _state_key(model: str) -> str:
    return f"{PROVIDER}:{model}"


def _read_state(model: str) -> dict[str, Any]:
    with SessionLocal() as s:
        row = s.get(RateLimitState, _state_key(model))
        if row is None:
            return {"blocked_until": None, "details": {}, "learned_daily_tokens": None}
        return {"blocked_until": row.blocked_until, "details": dict(row.details or {}),
                "learned_daily_tokens": row.learned_daily_tokens}


def _update_state(model: str, *, details_update: dict[str, Any] | None = None, **fields: Any) -> None:
    with SessionLocal() as s:
        row = s.get(RateLimitState, _state_key(model))
        if row is None:
            row = RateLimitState(key=_state_key(model), details={})
            s.add(row)
        for k, v in fields.items():
            if v is not _UNSET:
                setattr(row, k, v)
        if details_update:
            row.details = {**(row.details or {}), **details_update}
        s.commit()


def _usage_window(model: str, since: datetime) -> tuple[int, int]:
    """(tokens, requisições) de groq/modelo desde `since` (inclui reservas em voo)."""
    with SessionLocal() as s:
        tokens, reqs = s.execute(
            select(func.coalesce(func.sum(ApiUsage.tokens_in + ApiUsage.tokens_out), 0), func.count(ApiUsage.id))
            .where(ApiUsage.provider == PROVIDER, ApiUsage.model == model, ApiUsage.at >= since)
        ).one()
        return int(tokens), int(reqs)


def _reserve(model: str, est: int, company_id: Any, stage: str | None) -> int:
    with SessionLocal() as s:
        row = ApiUsage(provider=PROVIDER, model=model, company_id=company_id, stage=stage,
                       tokens_in=est, tokens_out=0, status_code=None)
        s.add(row)
        s.commit()
        return row.id


def _finish(row_id: int, status: int | None, tokens_in: int, tokens_out: int, started: float) -> None:
    with SessionLocal() as s:
        row = s.get(ApiUsage, row_id)
        if row is not None:
            row.status_code = status
            row.tokens_in = tokens_in
            row.tokens_out = tokens_out
            row.duration_ms = int((time.monotonic() - started) * 1000)
            s.commit()


def _apply_headers(model: str, headers: httpx.Headers) -> None:
    def as_int(name: str) -> int | None:
        try:
            return int(headers.get(name)) if headers.get(name) is not None else None
        except (TypeError, ValueError):
            return None

    details: dict[str, Any] = {"headers_at": utcnow().isoformat()}
    for key, name in (("limit_requests", "x-ratelimit-limit-requests"), ("limit_tokens", "x-ratelimit-limit-tokens")):
        v = as_int(name)
        if v is not None:
            details[key] = v
    for key, name in (("reset_requests_s", "x-ratelimit-reset-requests"),
                      ("reset_tokens_s", "x-ratelimit-reset-tokens")):
        v = parse_duration(headers.get(name))
        if v is not None:
            details[key] = v
    fields: dict[str, Any] = {}
    rr, rt = as_int("x-ratelimit-remaining-requests"), as_int("x-ratelimit-remaining-tokens")
    if rr is not None:
        fields["remaining_requests"] = rr
    if rt is not None:
        fields["remaining_tokens"] = rt
    _update_state(model, details_update=details, **fields)


def _block_on_429(model: str, headers: httpx.Headers, message: str) -> None:
    now = utcnow()
    if re.search(r"per day|\bTPD\b|\bRPD\b", message, re.I):
        learned = None
        m = re.search(r"Limit\s+(\d+)", message)
        if m and "token" in message.lower():
            learned = int(m.group(1))
        fields: dict[str, Any] = {"blocked_until": _next_midnight_utc(now)}
        if learned:
            fields["learned_daily_tokens"] = learned
        _update_state(model, **fields)
        log.warning("groq/%s: limite diário atingido; bloqueado até meia-noite UTC", model)
        return
    wait = parse_duration(headers.get("retry-after"))
    if wait is None:
        wait = parse_duration(headers.get("x-ratelimit-reset-tokens")) or \
            parse_duration(headers.get("x-ratelimit-reset-requests")) or 60.0
    wait = min(max(wait, 1.0), 24 * 3600)
    _update_state(model, blocked_until=now + timedelta(seconds=wait + 1))
    log.warning("groq/%s: 429; bloqueado por %.0fs", model, wait)


# ----------------------------------------------------------------- escolha de modelo
def _availability(model: str, est: int, now: datetime, margin: float, default_tpm: int, default_rpd: int,
                  daily_budget: int) -> tuple[bool, datetime | None]:
    snap = _read_state(model)
    det = snap["details"]
    if snap["blocked_until"] and snap["blocked_until"] > now:
        return False, snap["blocked_until"]
    tpm = int(det.get("limit_tokens") or default_tpm)
    if est > tpm * (1 - margin):
        return False, None  # nunca cabe neste modelo
    minute_tokens, _ = _usage_window(model, now - timedelta(seconds=60))
    if minute_tokens + est > tpm * (1 - margin):
        reset = float(det.get("reset_tokens_s") or 60.0)
        return False, now + timedelta(seconds=min(max(reset, 1.0), 60.0))
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day_tokens, day_reqs = _usage_window(model, day_start)
    if day_reqs >= int(det.get("limit_requests") or default_rpd):
        return False, _next_midnight_utc(now)
    budget = daily_budget
    if snap["learned_daily_tokens"]:
        budget = min(budget, int(snap["learned_daily_tokens"]))
    if day_tokens + est > budget:
        return False, _next_midnight_utc(now)
    return True, None


def _acquire(db: Session, est: int, company_id: Any, stage: str | None) -> tuple[str, int]:
    """Escolhe o primeiro modelo disponível e reserva a cota, de forma atômica. Espera ou levanta QuotaExceeded."""
    s = get_settings()
    margin = float(get_setting(db, "llm.safety_margin"))
    default_tpm = int(get_setting(db, "llm.default_tpm"))
    default_rpd = int(get_setting(db, "llm.default_rpd"))
    daily_budget = int(get_setting(db, "llm.daily_token_budget_per_model"))
    waits = 0
    while True:
        with _LOCK:
            now = utcnow()
            earliest: datetime | None = None
            for model in s.groq_models:
                ok, unlock = _availability(model, est, now, margin, default_tpm, default_rpd, daily_budget)
                if ok:
                    return model, _reserve(model, est, company_id, stage)
                if unlock is not None and (earliest is None or unlock < earliest):
                    earliest = unlock
        if earliest is None:
            raise LLMError("pedido maior que o limite por minuto de todos os modelos configurados")
        wait = (earliest - utcnow()).total_seconds()
        if wait <= MAX_WAIT_INLINE_S and waits < 3:
            waits += 1
            _sleep(max(wait, 0.5))
            continue
        raise QuotaExceeded(PROVIDER, earliest, "limite de requisições/tokens do plano gratuito")


def _backoff(attempt: int) -> float:
    return min(2 ** attempt, 20) * random.uniform(0.8, 1.2)


def _as_int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


# ----------------------------------------------------------------- chamada
def _complete(db: Session, messages: list[dict[str, str]], max_out: int, company_id: Any, stage: str | None,
              meta: dict[str, Any]) -> str:
    cfg = get_settings()
    api_key = cfg.groq_api_key.get_secret_value()  # nunca logada
    url = f"{cfg.groq_base_url.rstrip('/')}/chat/completions"
    for _ in range(MAX_ROTATIONS):
        est = estimate_messages(messages) + max_out
        model, row_id = _acquire(db, est, company_id, stage)
        meta["model"] = model
        rotated = False
        for http_try in range(1, MAX_HTTP_ATTEMPTS + 1):
            payload: dict[str, Any] = {
                "model": model, "messages": messages, "response_format": {"type": "json_object"},
                "max_tokens": max_out, "temperature": TEMPERATURE,
            }
            if model.startswith("openai/gpt-oss"):
                payload["reasoning_effort"] = get_setting(db, "llm.reasoning_effort")
            started = time.monotonic()
            meta["attempts"] += 1
            try:
                resp = httpx.post(url, json=payload, timeout=REQUEST_TIMEOUT_S,
                                  headers={"Authorization": f"Bearer {api_key}"})
            except httpx.HTTPError:
                _finish(row_id, None, 0, 0, started)
                if http_try == MAX_HTTP_ATTEMPTS:
                    raise LLMError("Groq indisponível (rede ou tempo esgotado)") from None
                _sleep(_backoff(http_try))
                row_id = _reserve(model, est, company_id, stage)
                continue
            try:
                body = resp.json()
            except ValueError:
                body = {}
            if resp.status_code < 500:  # headers de cota também vêm em 429 (reset/limit)
                _apply_headers(model, resp.headers)
            if resp.status_code == 200:
                usage = body.get("usage") or {}
                t_in, t_out = _as_int(usage.get("prompt_tokens")), _as_int(usage.get("completion_tokens"))
                _finish(row_id, 200, t_in, t_out, started)
                meta["tokens_in"] += t_in
                meta["tokens_out"] += t_out
                try:
                    meta["finish_reason"] = body["choices"][0].get("finish_reason")
                    return str(body["choices"][0]["message"]["content"] or "")
                except (KeyError, IndexError, TypeError):
                    raise LLMError("Groq devolveu resposta sem conteúdo") from None
            _finish(row_id, resp.status_code, 0, 0, started)
            if resp.status_code == 429:
                msg = str((body.get("error") or {}).get("message", "")) if isinstance(body, dict) else ""
                _block_on_429(model, resp.headers, msg)
                rotated = True
                break
            if resp.status_code >= 500 and http_try < MAX_HTTP_ATTEMPTS:
                _sleep(_backoff(http_try))
                row_id = _reserve(model, est, company_id, stage)
                continue
            raise LLMError(f"Groq respondeu HTTP {resp.status_code}")
        if not rotated:
            raise LLMError("Groq indisponível após retentativas")
    raise QuotaExceeded(PROVIDER, utcnow() + timedelta(minutes=1), "todos os modelos bloqueados")


def chat_json(db: Session, *, messages: list[dict[str, str]], schema: type[BaseModel], company_id: Any = None,
              stage: str | None = None, max_output_tokens: int | None = None) -> tuple[BaseModel, dict[str, Any]]:
    """Chamada com saída JSON validada por `schema`. Uma tentativa de reparo com o erro de validação.

    Retorna (objeto_validado, meta) com meta = {model, tokens_in, tokens_out, attempts, repairs}.
    Levanta QuotaExceeded (worker reagenda), LLMUnavailable, LLMError ou LLMOutputError.
    """
    if get_settings().groq_api_key is None:
        raise LLMUnavailable("chave da Groq não configurada")
    max_out = int(max_output_tokens or get_setting(db, "llm.max_output_tokens"))
    meta: dict[str, Any] = {"model": None, "tokens_in": 0, "tokens_out": 0, "attempts": 0, "repairs": 0}
    msgs = [dict(m) for m in messages]
    expanded = False
    while True:
        content = _complete(db, msgs, max_out, company_id, stage, meta)
        if meta.get("finish_reason") == "length" and not expanded:
            # resposta cortada pelo limite (o raciocínio oculto do gpt-oss também consome max_tokens)
            expanded = True
            max_out = max(max_out, int(get_setting(db, "llm.max_output_tokens_retry")))
            meta["expansions"] = meta.get("expansions", 0) + 1
            log.info("saída da IA truncada; repetindo com max_tokens=%s", max_out)
            continue
        try:
            return schema.model_validate(extract_json(content)), meta
        except (ValueError, ValidationError) as exc:
            if meta["repairs"] >= 1:
                raise LLMOutputError(f"saída inválida após reparo ({_summarize(exc)})") from None
            meta["repairs"] += 1
            log.info("saída da IA inválida; tentando reparo (%s)", type(exc).__name__)
            msgs = msgs + [
                {"role": "assistant", "content": content[:1500]},
                {"role": "user", "content": "A resposta anterior não atende ao schema pedido "
                                            f"({_summarize(exc)}). Responda novamente somente com o objeto JSON "
                                            "completo, no schema pedido, sem texto fora do JSON."},
            ]
