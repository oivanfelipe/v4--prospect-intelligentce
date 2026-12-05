"""Cliente Groq e rate limiter: seleção de modelo, rotação, headers, 429, cota, reparo de JSON. Sem rede (respx)."""
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
import respx
from pydantic import BaseModel, SecretStr

from app.db import SessionLocal
from app.models import ApiUsage
from app.services import llm
from app.services.http import QuotaExceeded

M1, M2, M3 = "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"
URL = "https://api.groq.com/openai/v1/chat/completions"
MSG = [{"role": "system", "content": "Responda JSON."}, {"role": "user", "content": "Oi " * 20}]


class Pick(BaseModel):
    x: int


@pytest.fixture
def groq(monkeypatch):
    cfg = SimpleNamespace(groq_api_key=SecretStr("chave-de-teste"), groq_base_url="https://api.groq.com/openai/v1",
                          groq_models=[M1, M2, M3])
    monkeypatch.setattr(llm, "get_settings", lambda: cfg)
    sleeps: list[float] = []
    monkeypatch.setattr(llm, "_sleep", lambda s: sleeps.append(s))
    cfg.sleeps = sleeps
    return cfg


def groq_ok(content: str, tin: int = 100, tout: int = 50, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}],
                                     "usage": {"prompt_tokens": tin, "completion_tokens": tout}},
                          headers=headers or {})


def groq_429(message: str, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(429, json={"error": {"message": message, "type": "tokens"}}, headers=headers or {})


def _block(model: str, until: datetime) -> None:
    llm._update_state(model, blocked_until=until)


def test_parse_duration_formats():
    assert llm.parse_duration("1m26.4s") == pytest.approx(86.4)
    assert llm.parse_duration("577ms") == pytest.approx(0.577)
    assert llm.parse_duration("2.512s") == pytest.approx(2.512)
    assert llm.parse_duration("30") == 30.0
    assert llm.parse_duration("2m59.56s") == pytest.approx(179.56)
    assert llm.parse_duration(None) is None
    assert llm.parse_duration("abc") is None


def test_extract_json_tolerates_fences_and_text():
    assert llm.extract_json('```json\n{"x": 1}\n```') == {"x": 1}
    assert llm.extract_json('Aqui está: {"x": 2} obrigado') == {"x": 2}
    with pytest.raises(ValueError):
        llm.extract_json("sem json nenhum")


def test_success_uses_first_model_and_sends_json_mode(db, groq):
    with respx.mock:
        route = respx.post(URL).mock(return_value=groq_ok('{"x": 1}', tin=120, tout=30))
        out, meta = llm.chat_json(db, messages=MSG, schema=Pick, company_id=None, stage="intelligence")
    assert out.x == 1 and meta["model"] == M1 and meta["attempts"] == 1
    assert (meta["tokens_in"], meta["tokens_out"]) == (120, 30)
    sent = json.loads(route.calls.last.request.content)
    assert sent["response_format"] == {"type": "json_object"} and sent["model"] == M1
    assert sent["reasoning_effort"] == "low"  # gpt-oss: reduz raciocínio oculto
    assert route.calls.last.request.headers["authorization"] == "Bearer chave-de-teste"


def test_headers_are_saved_in_rate_limit_state(db, groq):
    headers = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "7665",
               "x-ratelimit-limit-requests": "1000", "x-ratelimit-remaining-requests": "999",
               "x-ratelimit-reset-requests": "1m26.4s", "x-ratelimit-reset-tokens": "577ms"}
    with respx.mock:
        respx.post(URL).mock(return_value=groq_ok('{"x": 1}', headers=headers))
        llm.chat_json(db, messages=MSG, schema=Pick)
    st = llm._read_state(M1)
    assert st["details"]["limit_tokens"] == 8000 and st["details"]["limit_requests"] == 1000
    assert st["details"]["reset_requests_s"] == pytest.approx(86.4)
    assert st["details"]["reset_tokens_s"] == pytest.approx(0.577)
    assert llm._read_state(M1)["details"]["headers_at"]


def test_blocked_model_is_skipped(db, groq):
    _block(M1, datetime.now(UTC) + timedelta(hours=1))
    with respx.mock:
        route = respx.post(URL).mock(return_value=groq_ok('{"x": 1}'))
        _, meta = llm.chat_json(db, messages=MSG, schema=Pick)
    assert meta["model"] == M2
    sent = json.loads(route.calls.last.request.content)
    assert sent["model"] == M2 and "reasoning_effort" not in sent  # qwen não recebe o parâmetro


def test_minute_token_window_rotates_to_next_model(db, groq):
    with SessionLocal() as s:  # 6.500 tokens no último minuto: 120b não cabe mais em 8.000 × 0.85
        s.add(ApiUsage(provider="groq", model=M1, tokens_in=6000, tokens_out=500, at=datetime.now(UTC)))
        s.commit()
    with respx.mock:
        respx.post(URL).mock(return_value=groq_ok('{"x": 1}'))
        _, meta = llm.chat_json(db, messages=MSG, schema=Pick, max_output_tokens=1400)
    assert meta["model"] == M2


def test_429_with_retry_after_blocks_and_rotates(db, groq):
    with respx.mock:
        route = respx.post(URL).mock(side_effect=[
            groq_429("Too many requests. Please try again in 30s.", {"retry-after": "30"}),
            groq_ok('{"x": 3}'),
        ])
        out, meta = llm.chat_json(db, messages=MSG, schema=Pick)
    assert out.x == 3 and meta["model"] == M2
    assert route.call_count == 2
    blocked = llm._read_state(M1)["blocked_until"]
    assert blocked > datetime.now(UTC) + timedelta(seconds=20)
    assert llm._read_state(M1)["learned_daily_tokens"] is None


def test_daily_token_limit_blocks_until_midnight_and_learns_limit(db, groq):
    msg = ("Rate limit reached for model `openai/gpt-oss-120b` on tokens per day (TPD): Limit 200000, "
           "Used 199500, Requested 1200. Please try again in 5h12m3s.")
    with respx.mock:
        respx.post(URL).mock(side_effect=[groq_429(msg), groq_ok('{"x": 4}')])
        _, meta = llm.chat_json(db, messages=MSG, schema=Pick)
    assert meta["model"] == M2
    st = llm._read_state(M1)
    midnight = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    assert st["blocked_until"] == midnight or abs((st["blocked_until"] - midnight).total_seconds()) < 2
    assert st["learned_daily_tokens"] == 200000


def test_all_models_blocked_raises_quota_exceeded_with_retry_at(db, groq):
    far = datetime.now(UTC) + timedelta(hours=2)
    for m in (M1, M2, M3):
        _block(m, far)
    with respx.mock:
        route = respx.post(URL).mock(return_value=groq_ok('{"x": 1}'))
        with pytest.raises(QuotaExceeded) as exc:
            llm.chat_json(db, messages=MSG, schema=Pick)
    assert route.call_count == 0  # não gasta tentativa HTTP quando sabe que está bloqueado
    assert exc.value.provider == "groq"
    assert abs((exc.value.retry_at - far).total_seconds()) < 2


def test_short_wait_is_slept_then_quota_exceeded(db, groq):
    soon = datetime.now(UTC) + timedelta(seconds=20)
    for m in (M1, M2, M3):
        _block(m, soon)
    with respx.mock:
        respx.post(URL).mock(return_value=groq_ok('{"x": 1}'))
        with pytest.raises(QuotaExceeded):
            llm.chat_json(db, messages=MSG, schema=Pick)
    assert len(groq.sleeps) >= 1  # espera curta é feita "em linha", sem devolver ao worker logo de cara


def test_invalid_json_gets_one_repair_attempt(db, groq):
    with respx.mock:
        route = respx.post(URL).mock(side_effect=[groq_ok('```json\n{"x": "dois"}\n```'), groq_ok('{"x": 2}')])
        out, meta = llm.chat_json(db, messages=MSG, schema=Pick)
    assert out.x == 2 and meta["repairs"] == 1 and meta["attempts"] == 2
    repair_msgs = json.loads(route.calls[1].request.content)["messages"]
    assert "não atende ao schema" in repair_msgs[-1]["content"]
    assert "x" in repair_msgs[-1]["content"] or "schema" in repair_msgs[-1]["content"]


def test_invalid_after_repair_raises(db, groq):
    with respx.mock:
        respx.post(URL).mock(side_effect=[groq_ok("nada"), groq_ok("{ruim")])
        with pytest.raises(llm.LLMOutputError):
            llm.chat_json(db, messages=MSG, schema=Pick)


def test_server_error_is_retried_with_backoff(db, groq):
    with respx.mock:
        route = respx.post(URL).mock(side_effect=[httpx.Response(503), groq_ok('{"x": 5}')])
        out, meta = llm.chat_json(db, messages=MSG, schema=Pick)
    assert out.x == 5 and meta["attempts"] == 2 and route.call_count == 2
    assert len(groq.sleeps) == 1


def test_client_error_is_not_retried(db, groq):
    with respx.mock:
        route = respx.post(URL).mock(return_value=httpx.Response(400, json={"error": {"message": "bad"}}))
        with pytest.raises(llm.LLMError):
            llm.chat_json(db, messages=MSG, schema=Pick)
    assert route.call_count == 1


def test_usage_rows_recorded_per_attempt(db, groq):
    with respx.mock:
        respx.post(URL).mock(side_effect=[httpx.Response(503), groq_ok('{"x": 1}', tin=77, tout=11)])
        llm.chat_json(db, messages=MSG, schema=Pick)
    with SessionLocal() as s:
        rows = s.query(ApiUsage).filter(ApiUsage.provider == "groq").order_by(ApiUsage.id).all()
    assert [r.status_code for r in rows] == [503, 200]
    assert (rows[-1].tokens_in, rows[-1].tokens_out) == (77, 11)


def test_without_key_is_unavailable(db, groq, monkeypatch):
    groq.groq_api_key = None
    with pytest.raises(llm.LLMUnavailable):
        llm.chat_json(db, messages=MSG, schema=Pick)
