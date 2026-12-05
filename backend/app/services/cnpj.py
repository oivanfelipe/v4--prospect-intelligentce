"""Identificação de CNPJ: consulta cadastral (BrasilAPI com fallback Minha Receita), descoberta e resolução.

Ordem de descoberta (a primeira etapa que achar candidatos encerra a busca):
  a) CNPJ já informado e válido;
  b) empresas existentes com o mesmo domínio que já tenham CNPJ;
  c) site da empresa (home + páginas de contato/sobre/políticas), via ``safe_get``;
  d) busca web (DDGS), 1–2 consultas, com limiter próprio.

Confiança (0..1): +0.5 achado no próprio site; +0.25 nome parecido (token_set_ratio >= 80);
+0.15 mesma cidade/UF; +0.1 telefone ou domínio de e-mail batendo; -0.3 situação != ATIVA.
Aceite automático só com confiança >= 0.75 e (único candidato ou vantagem >= 0.25 sobre o 2º).
Caso contrário os candidatos são gravados para revisão humana e NENHUM é atribuído.
"""
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from rapidfuzz import fuzz
from selectolax.lexbor import LexborHTMLParser as HTMLParser
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.enums import Stage
from app.models import (
    CnpjCandidate,
    Company,
    CompanyAddress,
    CompanyIdentifier,
    CompanyProfile,
    Evidence,
    WebsitePage,
)
from app.services import rate_limit
from app.services.http import QuotaExceeded, UnsafeUrlError, cache_get, cache_put, record_usage, safe_get
from app.services.normalize import (
    clean_cnpj,
    find_cnpjs,
    is_valid_cnpj,
    name_key,
    normalize_phone,
    strip_accents,
)
from app.services.settings_store import get_setting

BRASILAPI_URL = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"
MINHARECEITA_URL = "https://minhareceita.org/{cnpj}"
PROVIDER_BRASILAPI = "brasilapi"
PROVIDER_MINHARECEITA = "minhareceita"
CNPJ_RETRY_S = 600  # 10 min: espera padrão após 429/5xx de ambos os provedores
HTTP_TIMEOUT_S = 10.0
SITE_MAX_PAGES = 5
SITE_TEXT_MAX = 30_000
WEB_QUERIES_MAX = 2
DDGS_MIN_INTERVAL_S = 4.0
DDGS_PER_DAY = 400
LINK_KEYWORDS = re.compile(r"contato|fale|sobre|quem-?somos|privacidade|politica|termos")
PAGE_TYPE_BY_KEYWORD = (("contato", "contato"), ("fale", "contato"), ("sobre", "sobre"), ("quem", "sobre"),
                        ("privacidade", "privacidade"), ("politica", "termos"), ("termos", "termos"))
SITUACAO_CODES = {1: "NULA", 2: "ATIVA", 3: "SUSPENSA", 4: "INAPTA", 8: "BAIXADA"}
SITUACOES = ("ATIVA", "BAIXADA", "INAPTA", "SUSPENSA", "NULA")


# ---------------------------------------------------------------- consulta cadastral
def _to_float(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        s = str(v).strip()
        if "," in s:
            s = s.replace(".", "").replace(",", ".")
        return float(s)
    except ValueError:
        return None


def _to_bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    if v is None:
        return None
    s = strip_accents(str(v)).strip().upper()
    if s in ("S", "SIM", "TRUE", "1"):
        return True
    if s in ("N", "NAO", "FALSE", "0"):
        return False
    return None


def map_situacao(raw: Any) -> str | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, int) or (isinstance(raw, str) and raw.strip().isdigit()):
        return SITUACAO_CODES.get(int(raw))
    s = strip_accents(str(raw)).upper()
    for name in SITUACOES:
        if name in s:
            return name
    return None


def map_porte(raw: Any, mei: bool | None) -> str | None:
    if mei:
        return "MEI"
    s = strip_accents(str(raw or "")).upper()
    if "MICRO" in s or s == "ME":
        return "ME"
    if "PEQUENO" in s or s == "EPP":
        return "EPP"
    if "DEMAIS" in s:
        return "DEMAIS"
    if s == "MEI":
        return "MEI"
    return None


def _first(d: dict, *keys: str) -> Any:
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return v
    return None


def _phones(raw: dict) -> list[str]:
    out: list[str] = []
    candidates: list[Any] = [_first(raw, "ddd_telefone_1"), _first(raw, "ddd_telefone_2")]
    tel = raw.get("telefones")
    if isinstance(tel, list):
        candidates.extend(tel)
    elif tel:
        candidates.append(tel)
    for c in candidates:
        if isinstance(c, dict):
            c = c.get("numero") or c.get("telefone")
        n = normalize_phone(str(c)) if c else None
        if n and n not in out:
            out.append(n)
    return out


def normalize_cadastro(raw: dict[str, Any], cnpj: str) -> dict[str, Any]:
    """Converte a resposta da BrasilAPI/Minha Receita para o formato comum. Tolerante a campos ausentes."""
    cnae = raw.get("cnae_fiscal")
    if isinstance(cnae, dict):
        cnae_principal = {"codigo": str(cnae.get("codigo") or ""), "descricao": cnae.get("descricao")}
    else:
        cnae_principal = {"codigo": str(cnae or ""), "descricao": _first(raw, "cnae_fiscal_descricao")}
    secundarios = [{"codigo": str(c.get("codigo") or ""), "descricao": c.get("descricao")}
                   for c in (raw.get("cnaes_secundarios") or []) if isinstance(c, dict)]
    mei = _to_bool(_first(raw, "opcao_pelo_mei", "opcao_mei"))
    matriz_raw = str(_first(raw, "identificador_matriz_filial", "matriz_filial") or "").strip().upper()
    matriz = "matriz" if matriz_raw in ("1", "MATRIZ") else "filial" if matriz_raw in ("2", "FILIAL") else None
    qsa = raw.get("qsa") if isinstance(raw.get("qsa"), list) else []
    email = _first(raw, "email")
    situacao = map_situacao(_first(raw, "descricao_situacao_cadastral", "situacao_cadastral"))
    return {
        "cnpj": cnpj,
        "razao_social": _first(raw, "razao_social", "nome"),
        "nome_fantasia": _first(raw, "nome_fantasia", "fantasia"),
        "situacao_cadastral": situacao,
        "data_situacao": _first(raw, "data_situacao_cadastral"),
        "data_inicio_atividade": _first(raw, "data_inicio_atividade"),
        "porte": map_porte(_first(raw, "porte", "descricao_porte"), mei),
        "opcao_mei": mei,
        "opcao_simples": _to_bool(_first(raw, "opcao_pelo_simples", "opcao_simples")),
        "capital_social": _to_float(_first(raw, "capital_social")),
        "natureza_juridica": _first(raw, "natureza_juridica"),
        "codigo_natureza_juridica": re.sub(r"\D", "", str(_first(raw, "codigo_natureza_juridica") or "")) or None,
        "cnae_principal": cnae_principal,
        "cnaes_secundarios": secundarios,
        "municipio": _first(raw, "municipio", "descricao_municipio"),
        "uf": _first(raw, "uf"),
        "cep": re.sub(r"\D", "", str(_first(raw, "cep") or "")) or None,
        "logradouro": _first(raw, "logradouro"),
        "numero": _first(raw, "numero"),
        "bairro": _first(raw, "bairro"),
        "telefones": _phones(raw),
        "email": str(email).lower() if email else None,
        "qsa_count": len(qsa),
        "matriz_filial": matriz,
    }


def _get_json(url: str) -> tuple[int, Any, dict[str, str]]:
    s = get_settings()
    with httpx.Client(timeout=HTTP_TIMEOUT_S, headers={"User-Agent": s.crawler_user_agent,
                                                        "Accept": "application/json"}) as client:
        r = client.get(url)
        try:
            body = r.json() if r.status_code == 200 else None
        except ValueError:
            body = None
        return r.status_code, body, dict(r.headers)


def _query_provider(db: Session, provider: str, url: str, company_id) -> tuple[int | None, Any, dict[str, str]]:
    """Uma chamada real, com limiter e registro de uso. Erro de rede vira status None (não levanta)."""
    rate_limit.acquire(db, provider, min_interval_s=0.35, per_minute=120)
    t0 = time.monotonic()
    try:
        status, body, headers = _get_json(url)
    except httpx.HTTPError:
        record_usage(db, provider, company_id=company_id, stage=Stage.identify.value, status_code=None, started=t0)
        return None, None, {}
    record_usage(db, provider, company_id=company_id, stage=Stage.identify.value, status_code=status, started=t0)
    if status == 429:
        rate_limit.block(db, provider, rate_limit.retry_at_from_response(headers, CNPJ_RETRY_S), {"status": 429})
    return status, body, headers


_NOT_FOUND = {"_inexistente": True}


def lookup_cnpj(db: Session, cnpj: str, company_id=None) -> dict[str, Any] | None:
    """Dados cadastrais normalizados, ou None se o CNPJ não existe. Levanta QuotaExceeded se ambos os provedores falharem."""
    v = clean_cnpj(cnpj)
    if not v or not is_valid_cnpj(v):
        return None
    days = float(get_setting(db, "cache.cnpj_days"))
    req = f"cnpj:{v}"
    cached = cache_get(db, "cnpj", req)
    if cached is not None:
        record_usage(db, PROVIDER_BRASILAPI, company_id=company_id, stage=Stage.identify.value, cached=True)
        return None if cached.get("_inexistente") else cached

    providers = (
        (PROVIDER_BRASILAPI, BRASILAPI_URL.format(cnpj=v)),
        (PROVIDER_MINHARECEITA, MINHARECEITA_URL.format(cnpj=v)),
    )
    pendentes: list[datetime] = []
    for provider, url in providers:
        blocked = rate_limit.is_blocked(db, provider)
        if blocked:
            pendentes.append(blocked)
            continue
        try:
            status, body, _ = _query_provider(db, provider, url, company_id)
        except QuotaExceeded as e:
            pendentes.append(e.retry_at)
            continue
        if status == 200 and isinstance(body, dict) and body:
            data = normalize_cadastro(body, v) | {"fonte": provider}
            cache_put(db, "cnpj", req, data, days=days)
            return data
        if status == 404:
            cache_put(db, "cnpj", req, _NOT_FOUND, days=days, status_code=404)
            return None
        # 429, 5xx, erro de rede ou resposta inesperada: tenta o outro provedor
        pendentes.append(datetime.now(UTC) + timedelta(seconds=CNPJ_RETRY_S))
    retry_at = min(pendentes) if pendentes else datetime.now(UTC) + timedelta(seconds=CNPJ_RETRY_S)
    raise QuotaExceeded("cnpj", retry_at, f"consulta {v} indisponível nos provedores")


# ---------------------------------------------------------------- confiança
def _same_place(company: Company, cad: dict[str, Any]) -> bool:
    city_c, city_r = name_key(company.city), name_key(cad.get("municipio"))
    uf_c, uf_r = (company.state or "").upper() or None, (cad.get("uf") or "").upper() or None
    if city_c and city_r:
        return city_c == city_r and (not uf_c or not uf_r or uf_c == uf_r)
    return bool(uf_c and uf_r and uf_c == uf_r)


def _phone_or_email_match(company: Company, cad: dict[str, Any]) -> bool:
    if company.phone and company.phone in (cad.get("telefones") or []):
        return True
    email = cad.get("email") or ""
    if "@" in email and company.domain:
        dom = email.split("@", 1)[1].lower()
        dom = dom.removeprefix("www.")
        return dom == company.domain
    return False


def score_candidate(company: Company, cad: dict[str, Any], found_in: list[str]) -> float:
    c = 0.0
    if any(f.startswith("site:") for f in found_in):
        c += 0.5
    refs = [k for k in (name_key(company.name), name_key(company.legal_name)) if k]
    best = 0.0
    for raw in (cad.get("razao_social"), cad.get("nome_fantasia")):
        nk = name_key(raw)
        if nk:
            for ref in refs:
                best = max(best, float(fuzz.token_set_ratio(ref, nk)))
    if best >= 80:
        c += 0.25
    if _same_place(company, cad):
        c += 0.15
    if _phone_or_email_match(company, cad):
        c += 0.1
    if cad.get("situacao_cadastral") and cad["situacao_cadastral"] != "ATIVA":
        c -= 0.3
    return round(min(1.0, max(0.0, c)), 3)


def _build_candidate(db: Session, company: Company, cnpj: str, found_in: list[str]) -> dict[str, Any] | None:
    cad = lookup_cnpj(db, cnpj, company_id=company.id)
    if cad is None:
        return None
    return {"cnpj": cnpj, "legal_name": cad.get("razao_social"), "nome_fantasia": cad.get("nome_fantasia"),
            "confidence": score_candidate(company, cad, found_in), "found_in": found_in, "cadastral": cad}


def _merge_found(acc: dict[str, list[str]], cnpjs: list[str], origem: str) -> None:
    for c in cnpjs:
        lst = acc.setdefault(c, [])
        if origem not in lst:
            lst.append(origem)


# ---------------------------------------------------------------- descoberta: site
def _page_info(html: str) -> dict[str, Any]:
    tree = HTMLParser(html)
    links = []
    for a in tree.css("a[href]"):
        links.append((a.attributes.get("href") or "", a.text(strip=True)))
    for sel in ("script", "style", "noscript", "svg"):
        for node in tree.css(sel):
            node.decompose()
    title = tree.css_first("title")
    meta = tree.css_first('meta[name="description"]')
    body = tree.body or tree.root
    text = re.sub(r"\s+", " ", body.text(separator=" ", strip=True)) if body else ""
    return {
        "title": title.text(strip=True)[:500] if title else None,
        "meta_description": (meta.attributes.get("content") or "")[:2000] if meta else None,
        "headings": {"h1": [h.text(strip=True)[:200] for h in tree.css("h1")][:5],
                     "h2": [h.text(strip=True)[:200] for h in tree.css("h2")][:10]},
        "text": text[:SITE_TEXT_MAX],
        "links": links,
    }


def _fetch_page(db: Session, url: str) -> dict[str, Any] | None:
    """Busca e cacheia a página (reuso pelo módulo de website). None se não for HTML válido."""
    days = float(get_setting(db, "cache.website_days"))
    cached = cache_get(db, "site", url)
    if cached is not None:
        return cached or None
    try:
        resp = safe_get(url)
    except (UnsafeUrlError, httpx.HTTPError, ValueError):
        return None
    ctype = resp.headers.get("content-type", "")
    if resp.status_code != 200 or "html" not in ctype.lower():
        cache_put(db, "site", url, {}, days=days, status_code=resp.status_code)
        return None
    final = str(resp.request.url) if resp.request is not None else url
    info = _page_info(resp.text) | {"url": final, "status_code": resp.status_code}
    cache_put(db, "site", url, info, days=days)
    return info


def _save_page(db: Session, company: Company, info: dict[str, Any], page_type: str) -> None:
    db.execute(delete(WebsitePage).where(WebsitePage.company_id == company.id, WebsitePage.url == info["url"]))
    db.add(WebsitePage(company_id=company.id, url=info["url"][:1000], page_type=page_type,
                       status_code=info.get("status_code"), title=info.get("title"),
                       meta_description=info.get("meta_description"), headings=info.get("headings") or {},
                       text_excerpt=info.get("text", "")[:SITE_TEXT_MAX], method="http"))


def _same_site(url: str, domain: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    host = host.removeprefix("www.")
    return host == domain or host.endswith("." + domain)


def _discover_site(db: Session, company: Company, diag: dict[str, Any]) -> dict[str, list[str]]:
    domain = company.domain
    home = None
    bare = domain[4:] if domain.startswith("www.") else domain
    for url in dict.fromkeys([f"https://{domain}/", f"https://www.{bare}/", f"http://{domain}/"]):
        home = _fetch_page(db, url)
        if home:
            break
    if home is None:
        diag["site"] = "página inicial indisponível"
        return {}
    found: dict[str, list[str]] = {}
    _save_page(db, company, home, "home")
    _merge_found(found, find_cnpjs(home["text"]), "site:home")
    visited = {home["url"].rstrip("/")}
    queue: list[tuple[str, str]] = []
    for href, text in home["links"]:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        url = urljoin(home["url"], href).split("#")[0]
        if not _same_site(url, domain):
            continue
        blob = strip_accents(f"{href} {text}").lower()
        if not LINK_KEYWORDS.search(blob):
            continue
        ptype = next((t for k, t in PAGE_TYPE_BY_KEYWORD if k in blob), "outro")
        queue.append((url, ptype))
    # páginas legais concentram o CNPJ: visitar primeiro (ordem estável para empates)
    rank = {"privacidade": 0, "termos": 1, "contato": 2, "sobre": 3}
    seen_q: set[str] = set()
    queue = [q for q in sorted(queue, key=lambda q: rank.get(q[1], 9))
             if not (q[0].rstrip("/") in seen_q or seen_q.add(q[0].rstrip("/")))]
    pages_done = 1
    for url, ptype in queue:
        if pages_done >= SITE_MAX_PAGES:
            break
        key = url.rstrip("/")
        if key in visited or urlparse(url).scheme not in ("http", "https"):
            continue
        visited.add(key)
        info = _fetch_page(db, url)
        if not info:
            continue
        pages_done += 1
        _save_page(db, company, info, ptype)
        _merge_found(found, find_cnpjs(info["text"]), f"site:{ptype}")
    diag["site_paginas"] = pages_done
    return found


# ---------------------------------------------------------------- descoberta: busca web
def _ddgs_text(query: str) -> list[dict[str, Any]]:
    from ddgs import DDGS  # import tardio: módulo opcional em testes

    return list(DDGS().text(query, region="br-pt", max_results=8) or [])


def _discover_web(db: Session, company: Company, diag: dict[str, Any]) -> dict[str, list[str]]:
    name = company.legal_name or company.name
    city = f" {company.city}" if company.city else ""
    queries = [f'"{name}" CNPJ{city}']
    if company.legal_name and company.legal_name != company.name:
        queries.append(f'"{company.name}" CNPJ{city}')
    found: dict[str, list[str]] = {}
    consultas = falhas = resultados = 0
    for q in queries[:WEB_QUERIES_MAX]:
        # cota esgotada levanta QuotaExceeded (o worker reagenda); falha do provedor não é "zero resultados"
        rate_limit.acquire(db, "ddgs", min_interval_s=DDGS_MIN_INTERVAL_S, per_day=DDGS_PER_DAY)
        consultas += 1
        t0 = time.monotonic()
        try:
            results = _ddgs_text(q)
        except Exception as e:  # noqa: BLE001 - qualquer falha do DDGS é registrada, não propagada
            falhas += 1
            record_usage(db, "ddgs", company_id=company.id, stage=Stage.identify.value, status_code=None, started=t0)
            diag.setdefault("erros_busca", []).append(f"{type(e).__name__}: {str(e)[:120]}")
            continue
        record_usage(db, "ddgs", company_id=company.id, stage=Stage.identify.value, status_code=200, started=t0)
        resultados += len(results)
        for r in results:
            text = f"{r.get('title', '')} {r.get('body', '')}"
            _merge_found(found, find_cnpjs(text), "busca:ddgs")
    diag["busca"] = {"consultas": consultas, "falhas": falhas, "resultados": resultados}
    return found


# ---------------------------------------------------------------- descoberta (orquestração)
def discover_cnpj(db: Session, company: Company, diag: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Lista de candidatos ordenada por confiança. ``diag`` recebe notas de diagnóstico (fontes e falhas)."""
    diag = diag if diag is not None else {}

    # a) CNPJ informado
    if company.cnpj and is_valid_cnpj(company.cnpj):
        cand = _build_candidate(db, company, clean_cnpj(company.cnpj), ["informado"])
        if cand:
            cand["confidence"] = 1.0
            return [cand]
        diag["informado"] = "CNPJ informado não encontrado na base cadastral"

    # b) empresas existentes com o mesmo domínio
    if company.domain:
        others = db.scalars(select(Company).where(
            Company.domain == company.domain, Company.id != company.id, Company.cnpj.is_not(None),
            Company.merged_into_id.is_(None))).all()
        cands = []
        for o in others:
            if o.cnpj and is_valid_cnpj(o.cnpj):
                cand = _build_candidate(db, company, clean_cnpj(o.cnpj), ["empresa_existente"])
                if cand:
                    cands.append(cand)
        if cands:
            return sorted(cands, key=lambda c: -c["confidence"])

    # c) site (home + páginas de contato/sobre/políticas)
    found: dict[str, list[str]] = {}
    if company.domain:
        found = _discover_site(db, company, diag)
    # d) busca web: só se o site não rendeu candidatos
    if not found:
        found = _discover_web(db, company, diag)

    cands = []
    for cnpj, origens in found.items():
        cand = _build_candidate(db, company, cnpj, origens)
        if cand:
            cands.append(cand)
    return sorted(cands, key=lambda c: -c["confidence"])


# ---------------------------------------------------------------- resolução
def _upsert_identifier(db: Session, company: Company, value: str, source: str) -> None:
    row = db.scalar(select(CompanyIdentifier).where(CompanyIdentifier.company_id == company.id,
                                                    CompanyIdentifier.kind == "cnpj",
                                                    CompanyIdentifier.value == value))
    if row is None:
        db.add(CompanyIdentifier(company_id=company.id, kind="cnpj", value=value, is_primary=True, source=source))
    else:
        row.is_primary = True


def _apply_cadastral(db: Session, company: Company, cad: dict[str, Any]) -> None:
    if company.profile is None:
        company.profile = CompanyProfile()
    company.profile.cadastral = cad
    db.execute(delete(CompanyAddress).where(CompanyAddress.company_id == company.id,
                                            CompanyAddress.source == "receita"))
    if any(cad.get(k) for k in ("logradouro", "municipio", "uf", "cep")):
        db.add(CompanyAddress(company_id=company.id, street=cad.get("logradouro"), number=cad.get("numero"),
                              district=cad.get("bairro"), city=cad.get("municipio"), state=cad.get("uf"),
                              zip=cad.get("cep"), source="receita"))
    if not company.city and cad.get("municipio"):
        company.city = str(cad["municipio"]).title()
    if not company.state and cad.get("uf"):
        company.state = str(cad["uf"]).upper()[:2]
    if not company.phone and cad.get("telefones"):
        company.phone = cad["telefones"][0]


def _source_type(found_in: list[str]) -> str:
    if any(f.startswith("site:") for f in found_in):
        return "site"
    if any(f.startswith("busca:") for f in found_in):
        return "busca"
    return "manual"


def _accept(db: Session, company: Company, cand: dict[str, Any]) -> None:
    company.cnpj = cand["cnpj"]
    if not company.legal_name and cand.get("legal_name"):
        company.legal_name = cand["legal_name"]
    _upsert_identifier(db, company, cand["cnpj"], _source_type(cand["found_in"]))
    row = db.scalar(select(CnpjCandidate).where(CnpjCandidate.company_id == company.id,
                                                CnpjCandidate.cnpj == cand["cnpj"]))
    if row is None:
        row = CnpjCandidate(company_id=company.id, cnpj=cand["cnpj"])
        db.add(row)
    row.status, row.confidence, row.found_in = "aceito", cand["confidence"], cand["found_in"]
    row.legal_name = cand.get("legal_name")
    _apply_cadastral(db, company, cand["cadastral"])


def _save_candidates(db: Session, company: Company, cands: list[dict[str, Any]]) -> None:
    for cand in cands:
        row = db.scalar(select(CnpjCandidate).where(CnpjCandidate.company_id == company.id,
                                                    CnpjCandidate.cnpj == cand["cnpj"]))
        if row is None:
            row = CnpjCandidate(company_id=company.id, cnpj=cand["cnpj"], status="candidato")
            db.add(row)
        if row.status == "candidato":  # aceitos/rejeitados por revisão humana não são sobrescritos
            row.legal_name, row.confidence, row.found_in = cand.get("legal_name"), cand["confidence"], cand["found_in"]
    db.flush()


def _evidence(db: Session, company: Company, field: str, value: Any, source_type: str, *, source_url: str | None,
              method: str, confidence: float, excerpt: str | None = None) -> None:
    db.add(Evidence(company_id=company.id, stage=Stage.identify.value, field=field, value=value,
                    source_type=source_type, source_url=source_url, method=method, confidence=confidence,
                    excerpt=excerpt))


def resolve_identity(db: Session, company: Company, candidates: list[dict[str, Any]]) -> dict[str, Any]:
    """Aceita automaticamente o melhor candidato quando a regra permite; senão grava candidatos para revisão.

    Retorna ``{"status": aceito|ja_informado|revisao|nao_identificado, "cnpj": str|None, "pendentes": int}``.
    """
    db.flush()
    db.execute(delete(Evidence).where(Evidence.company_id == company.id, Evidence.stage == Stage.identify.value))
    if not candidates:
        return {"status": "nao_identificado", "cnpj": None, "pendentes": 0}

    ordered = sorted(candidates, key=lambda c: -c["confidence"])
    best = ordered[0]
    second = ordered[1]["confidence"] if len(ordered) > 1 else 0.0
    min_conf = float(get_setting(db, "identify.min_confidence"))
    min_margin = float(get_setting(db, "identify.min_margin"))

    if company.cnpj and is_valid_cnpj(company.cnpj):
        match = next((c for c in ordered if c["cnpj"] == clean_cnpj(company.cnpj)), None)
        if match:
            _apply_cadastral(db, company, match["cadastral"])
            _evidence(db, company, "cnpj", match["cnpj"], "manual", source_url=None, method="informado",
                      confidence=1.0)
        return {"status": "ja_informado", "cnpj": company.cnpj, "pendentes": 0}

    accept = best["confidence"] >= min_conf and (len(ordered) == 1 or best["confidence"] - second >= min_margin)
    if accept:
        _accept(db, company, best)
        origem = _source_type(best["found_in"])
        _evidence(db, company, "cnpj", best["cnpj"], origem, source_url=BRASILAPI_URL.format(cnpj=best["cnpj"]),
                  method="+".join(best["found_in"]), confidence=best["confidence"],
                  excerpt=f"origem: {', '.join(best['found_in'])}")
        cad = best["cadastral"]
        if cad.get("porte"):
            _evidence(db, company, "porte", cad["porte"], "brasilapi", source_url=None, method="cadastro",
                      confidence=0.9)
        if cad.get("situacao_cadastral"):
            _evidence(db, company, "situacao_cadastral", cad["situacao_cadastral"], "brasilapi", source_url=None,
                      method="cadastro", confidence=0.9)
        return {"status": "aceito", "cnpj": best["cnpj"], "pendentes": 0}

    _save_candidates(db, company, ordered)
    pendentes = db.scalar(select(CnpjCandidate.id).where(CnpjCandidate.company_id == company.id,
                                                         CnpjCandidate.status == "candidato").limit(1))
    n = len(ordered)
    return {"status": "revisao", "cnpj": None, "pendentes": n if pendentes else 0}


def identify_company(db: Session, company: Company) -> dict[str, Any]:
    """Descoberta + resolução (usado pelo estágio identify)."""
    diag: dict[str, Any] = {}
    cands = discover_cnpj(db, company, diag=diag)
    res = resolve_identity(db, company, cands)
    res["candidatos"] = len(cands)
    res["descoberta"] = diag
    return res



def accept_candidate(db: Session, company: Company, candidate: CnpjCandidate, actor_id: Any = None) -> None:
    """Aceite humano de um candidato (revisão). Reutiliza a mesma atribuição do aceite automático.

    Não faz commit. Levanta ValueError se o CNPJ não existe na base cadastral.
    """
    cad = lookup_cnpj(db, candidate.cnpj, company_id=company.id)
    if cad is None:
        raise ValueError("CNPJ não encontrado na base cadastral")
    cand = {"cnpj": candidate.cnpj, "legal_name": candidate.legal_name or cad.get("razao_social"),
            "confidence": candidate.confidence or 0.0, "found_in": list(candidate.found_in or ["revisao_humana"]),
            "cadastral": cad}
    _accept(db, company, cand)
    candidate.reviewed_by = actor_id
    _evidence(db, company, "cnpj", candidate.cnpj, "manual", source_url=None, method="revisao_humana",
              confidence=1.0, excerpt=f"aceito por revisão humana; origem original: {', '.join(cand['found_in'])}")
