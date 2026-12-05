"""HTTP seguro e compartilhado: proteção SSRF, limites de tamanho, cache em Postgres e registro de uso.

TODO código que acessa URLs vindas de dados (sites de empresas, links) DEVE usar safe_get().
"""
import hashlib
import ipaddress
import json
import socket
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import ApiUsage, HttpCache


class UnsafeUrlError(ValueError):
    pass


class QuotaExceeded(Exception):
    """Levantada quando um provedor sinaliza cota esgotada; retry_at indica quando tentar de novo."""

    def __init__(self, provider: str, retry_at: datetime, detail: str = ""):
        super().__init__(f"{provider}: cota esgotada até {retry_at.isoformat()} {detail}")
        self.provider, self.retry_at = provider, retry_at


def _is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return not (addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast
                or addr.is_reserved or addr.is_unspecified or (addr.version == 6 and addr.ipv4_mapped
                                                                and not _is_public_ip(str(addr.ipv4_mapped))))


def assert_public_url(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        raise UnsafeUrlError(f"esquema não permitido: {p.scheme}")
    if not p.hostname:
        raise UnsafeUrlError("URL sem host")
    if p.port not in (None, 80, 443):
        raise UnsafeUrlError(f"porta não permitida: {p.port}")
    host = p.hostname
    try:
        ipaddress.ip_address(host)
        ips = [host]
    except ValueError:
        if host.endswith((".local", ".internal", ".localhost")) or host == "localhost":
            raise UnsafeUrlError("host interno") from None
        try:
            ips = list({ai[4][0] for ai in socket.getaddrinfo(host, None)})
        except socket.gaierror as e:
            raise UnsafeUrlError(f"DNS falhou: {host}") from e
    for ip in ips:
        if not _is_public_ip(ip):
            raise UnsafeUrlError(f"IP não público: {ip}")


def safe_get(url: str, *, timeout: float | None = None, max_bytes: int | None = None,
             headers: dict[str, str] | None = None, max_redirects: int = 5) -> httpx.Response:
    """GET com validação SSRF em cada redirect e corte por tamanho. Levanta UnsafeUrlError/httpx.HTTPError."""
    s = get_settings()
    timeout = timeout or s.crawler_timeout_s
    max_bytes = max_bytes or s.crawler_max_bytes
    hdrs = {"User-Agent": s.crawler_user_agent, "Accept-Language": "pt-BR,pt;q=0.9"} | (headers or {})
    current = url
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=hdrs) as client:
        for _ in range(max_redirects + 1):
            assert_public_url(current)
            with client.stream("GET", current) as r:
                if r.is_redirect and r.headers.get("location"):
                    current = urljoin(current, r.headers["location"])
                    continue
                chunks, size = [], 0
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        break
                    chunks.append(chunk)
                # iter_bytes() já descomprime: remover content-encoding/length evita decodificar de novo
                hdrs_out = [(k, v) for k, v in r.headers.multi_items()
                            if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
                resp = httpx.Response(r.status_code, headers=hdrs_out, content=b"".join(chunks),
                                      request=r.request)
                return resp
    raise httpx.TooManyRedirects("redirects demais", request=None)


# ------------------------------------------------------------------ cache e uso
def cache_key(provider: str, request: str) -> str:
    return hashlib.sha256(f"{provider}|{request}".encode()).hexdigest()


def cache_get(db: Session, provider: str, request: str) -> Any | None:
    row = db.get(HttpCache, cache_key(provider, request))
    if row and (row.expires_at is None or row.expires_at > datetime.now(UTC)):
        return row.body
    return None


def cache_put(db: Session, provider: str, request: str, body: Any, *, days: float | None = 30,
              status_code: int | None = 200) -> None:
    key = cache_key(provider, request)
    expires = datetime.now(UTC) + timedelta(days=days) if days else None
    row = db.get(HttpCache, key)
    body = json.loads(json.dumps(body, default=str))
    if row:
        row.body, row.status_code, row.fetched_at, row.expires_at = body, status_code, datetime.now(UTC), expires
    else:
        db.add(HttpCache(key=key, provider=provider, request=request[:2000], body=body,
                         status_code=status_code, expires_at=expires))
    db.flush()


def record_usage(db: Session, provider: str, *, model: str | None = None, company_id=None, stage: str | None = None,
                 tokens_in: int = 0, tokens_out: int = 0, status_code: int | None = None, cached: bool = False,
                 started: float | None = None) -> None:
    db.add(ApiUsage(provider=provider, model=model, company_id=company_id, stage=stage, tokens_in=tokens_in,
                    tokens_out=tokens_out, status_code=status_code, cached=cached,
                    duration_ms=int((time.monotonic() - started) * 1000) if started else None))
    db.flush()  # sessão tem autoflush=False; o rate limiter consulta ApiUsage na mesma transação
