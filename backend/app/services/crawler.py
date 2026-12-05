"""Crawler do site da empresa (profundidade 1), com robots.txt, limites de páginas/tamanho e proteção SSRF.

Fluxo: robots.txt -> home (sempre refetchada: fornece links e HTML para detecção de tags) -> links internos
priorizados -> demais páginas (reaproveita WebsitePage com fetched_at dentro de cache.website_days).

Decisões:
- Sem robots.txt acessível por erro de rede/5xx, o crawl segue de forma conservadora (limite de 3 páginas).
- Bloqueio por robots.txt não é falha: o resultado indica `blocked_by_robots` e nenhuma página é coletada.
- Falhas transitórias em todas as páginas levantam `TransientSiteError` (o worker reagenda o estágio).
- Só o conteúdo textual vai para o banco; o HTML bruto fica apenas em memória (`CrawlResult.html_by_url`).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx
import trafilatura
from selectolax.lexbor import LexborHTMLParser as HTMLParser
from selectolax.lexbor import LexborNode as Node
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Company, Evidence, WebsitePage
from app.services.http import UnsafeUrlError, safe_get
from app.services.normalize import strip_accents
from app.services.settings_store import get_setting

log = logging.getLogger(__name__)

TEXT_LIMIT = 30_000
MAX_HEADINGS = 10
CONSERVATIVE_LIMIT = 3
TRANSIENT_ERRORS = (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)
SKIP_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp", ".zip", ".rar", ".mp4", ".mp3",
                   ".xml", ".css", ".js", ".ico", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx")

# Ordem = prioridade de coleta (sobre > produtos/serviços > clientes > contato > carreiras > blog > privacidade).
PAGE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("sobre", ("sobre", "sobre-nos", "quem-somos", "empresa", "institucional", "nossa-historia", "historia")),
    ("produtos", ("produto", "produtos", "solucao", "solucoes", "o-que-fazemos", "linha-de-produtos")),
    ("servicos", ("servico", "servicos")),
    ("clientes", ("clientes", "cases", "portfolio", "portifolio", "depoimentos", "nossos-clientes", "projetos")),
    ("contato", ("contato", "fale-conosco", "fale", "orcamento", "orcamentos", "atendimento")),
    ("carreiras", ("trabalhe-conosco", "carreiras", "carreira", "vagas", "vaga", "emprego", "empregos")),
    ("blog", ("blog", "noticias", "artigos", "novidades")),
    ("privacidade", ("privacidade", "termos", "termos-de-uso", "politica-de-privacidade", "lgpd", "cookies")),
]
PAGE_RANK: dict[str, int] = {"home": -1, "sobre": 0, "produtos": 1, "servicos": 1, "clientes": 2, "contato": 3,
                             "carreiras": 4, "blog": 5, "privacidade": 6, "outro": 9}
# Domínios de segundo nível usados no Brasil (ex.: exemplo.com.br), para calcular o domínio registrável.
_SECOND_LEVEL = {"com", "net", "org", "gov", "edu", "ind", "mil", "art", "blog", "adv", "eco", "tur", "coop", "med"}


class TransientSiteError(RuntimeError):
    """Falha de rede transitória em todas as páginas: o estágio deve ser reexecutado (retry)."""


@dataclass
class CrawlResult:
    pages: list[WebsitePage] = field(default_factory=list)
    html_by_url: dict[str, str] = field(default_factory=dict)  # somente páginas baixadas nesta execução
    final_home_url: str | None = None
    errors: list[dict[str, str]] = field(default_factory=list)  # {url, kind, detail}
    robots_present: bool | None = None
    robots_txt: str | None = None
    robots_blocks_all: bool = False
    robots_unknown: bool = False
    blocked_by_robots: bool = False
    sitemap_found: bool | None = None
    reused_urls: list[str] = field(default_factory=list)


@dataclass
class _Fetch:
    resp: httpx.Response | None
    kind: str | None  # None = ok; transient | unsafe | http | tipo | erro
    detail: str = ""


# ------------------------------------------------------------------ utilidades de URL e domínio
def registrable_domain(host: str) -> str:
    """Domínio registrável aproximado (sem Public Suffix List): 'loja.exemplo.com.br' -> 'exemplo.com.br'."""
    labels = [x for x in (host or "").lower().strip(".").split(".") if x]
    if len(labels) >= 3 and len(labels[-1]) == 2 and labels[-2] in _SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def normalize_page_url(url: str) -> str | None:
    """Chave canônica de página: https, host minúsculo, sem query/fragmento, sem barra final."""
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return None
    path = p.path or "/"
    if len(path) > 1:
        path = path.rstrip("/")
    return f"https://{p.hostname.lower()}{path}"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", strip_accents(text or "").lower()).strip("-")


def classify_page(url: str, anchor: str = "") -> str:
    """Tipo da página pelo caminho (prioritário) e depois pela âncora do link."""
    path = f"-{_slug(urlsplit(url).path)}-"
    for ptype, keys in PAGE_KEYWORDS:
        if any(f"-{k}-" in path for k in keys):
            return ptype
    anchor_s = f"-{_slug(anchor)}-"
    for ptype, keys in PAGE_KEYWORDS:
        if any(f"-{k}-" in anchor_s for k in keys):
            return ptype
    return "outro"


def discover_links(html: str, base_url: str, base_registrable: str) -> list[tuple[str, str]]:
    """Links internos (mesmo domínio registrável; subdomínios como 'loja.' são aceitos). Retorna (url, âncora)."""
    tree = HTMLParser(html)
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for a in tree.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "whatsapp:", "sms:")):
            continue
        key = normalize_page_url(urljoin(base_url, href))
        if not key or key in seen:
            continue
        if registrable_domain(urlsplit(key).hostname or "") != base_registrable:
            continue
        if key.lower().endswith(SKIP_EXTENSIONS):
            continue
        seen.add(key)
        out.append((key, a.text(strip=True)[:100]))
    return out


# ------------------------------------------------------------------ HTTP
def _decode(resp: httpx.Response) -> str:
    raw = resp.content
    candidates: list[str] = []
    m = re.search(r"charset=([\w-]+)", resp.headers.get("content-type", ""), re.IGNORECASE)
    if m:
        candidates.append(m.group(1))
    mm = re.search(rb'charset=["\']?([\w-]+)', raw[:4096], re.IGNORECASE)
    if mm:
        candidates.append(mm.group(1).decode("ascii", "ignore"))
    candidates += ["utf-8", "cp1252"]
    for enc in candidates:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _fetch_html(url: str) -> _Fetch:
    try:
        resp = safe_get(url)
    except UnsafeUrlError as e:
        return _Fetch(None, "unsafe", str(e))
    except TRANSIENT_ERRORS as e:
        return _Fetch(None, "transient", type(e).__name__)
    except httpx.HTTPError as e:
        return _Fetch(None, "erro", type(e).__name__)
    if not 200 <= resp.status_code < 300:
        return _Fetch(resp, "http", str(resp.status_code))
    ctype = resp.headers.get("content-type", "").lower()
    if ctype:
        if "html" not in ctype:
            return _Fetch(resp, "tipo", ctype[:60])
    elif not resp.content.lstrip().startswith(b"<"):
        return _Fetch(resp, "tipo", "sem content-type")
    return _Fetch(resp, None)


def _load_robots(base: str, result: CrawlResult) -> RobotFileParser | None:
    """Retorna o parser (ou None quando não foi possível obter robots.txt de forma confiável)."""
    try:
        resp = safe_get(urljoin(base, "/robots.txt"), max_bytes=500_000)
    except (UnsafeUrlError, httpx.HTTPError):
        result.robots_unknown = True
        return None
    rp = RobotFileParser()
    if resp.status_code == 200:
        text = _decode(resp)
        result.robots_present, result.robots_txt = True, text
    elif resp.status_code in (401, 403, 404, 410):
        # 4xx = sem regras publicadas: permitido (convenção do protocolo)
        result.robots_present, result.robots_txt = False, None
        text = ""
    else:
        result.robots_unknown = True
        return None
    rp.parse(text.splitlines())
    result.robots_blocks_all = not rp.can_fetch("*", base)
    return rp


def _check_sitemap(robots_txt: str | None, home_url: str) -> bool:
    candidates: list[str] = []
    for line in (robots_txt or "").splitlines():
        if line.lower().startswith("sitemap:"):
            candidates.append(line.split(":", 1)[1].strip())
    candidates.append(urljoin(home_url, "/sitemap.xml"))
    for url in candidates[:2]:
        try:
            resp = safe_get(url, max_bytes=2_000_000)
        except (UnsafeUrlError, httpx.HTTPError):
            continue
        head = resp.content[:5000].lower()
        if resp.status_code == 200 and (b"<urlset" in head or b"<sitemapindex" in head):
            return True
    return False


# ------------------------------------------------------------------ extração de conteúdo
def _text(node: Node | None) -> str:
    return node.text(strip=True) if node is not None else ""


def _meta(tree: HTMLParser, name: str) -> str | None:
    for m in tree.css("meta"):
        if (m.attributes.get("name") or "").lower() == name:
            return (m.attributes.get("content") or "").strip()
    return None


def _headings(tree: HTMLParser, tag: str) -> list[str]:
    out = []
    for n in tree.css(tag):
        t = _text(n)[:200]
        if t:
            out.append(t)
        if len(out) >= MAX_HEADINGS:
            break
    return out


def _extract_text(html: str, tree: HTMLParser) -> str | None:
    text: str | None = None
    try:
        text = trafilatura.extract(html, favor_recall=True, include_comments=False, include_tables=True)
    except Exception:  # noqa: BLE001 — trafilatura falha em HTML degenerado; cai no fallback
        text = None
    if not text:
        for bad in tree.css("script, style, noscript"):
            bad.decompose()
        body = tree.body
        text = (body.text(separator=" ") if body is not None else tree.text(separator=" ")) or ""
    text = re.sub(r"\s+", " ", text).strip()
    return text[:TEXT_LIMIT] or None


def build_page(url: str, html: str, status_code: int, page_type: str) -> WebsitePage:
    tree = HTMLParser(html)
    title = _text(tree.css_first("title"))[:500] or None
    desc = _meta(tree, "description")
    headings = {"h1": _headings(tree, "h1"), "h2": _headings(tree, "h2")}
    text = _extract_text(html, tree)
    return WebsitePage(url=url, page_type=page_type, status_code=status_code, title=title,
                       meta_description=desc[:1000] if desc else None, headings=headings, text_excerpt=text,
                       fetched_at=datetime.now(UTC), method="http")


def _copy_page(old: WebsitePage, company_id: Any, page_type: str) -> WebsitePage:
    return WebsitePage(company_id=company_id, url=old.url, page_type=page_type, status_code=old.status_code,
                       title=old.title, meta_description=old.meta_description, headings=old.headings or {},
                       text_excerpt=old.text_excerpt, fetched_at=old.fetched_at, method=old.method)


# ------------------------------------------------------------------ persistência auxiliar
def clear_evidence(db: Session, company_id: Any, stage: str, prefixes: tuple[str, ...]) -> None:
    """Remove evidências do próprio estágio (reexecução substitui resultados)."""
    db.execute(delete(Evidence).where(Evidence.company_id == company_id, Evidence.stage == stage,
                                      or_(*[Evidence.field.startswith(p) for p in prefixes])))


def add_evidence(db: Session, company_id: Any, *, stage: str, field: str, value: Any, source_type: str = "site",
                 source_url: str | None = None, method: str | None = None, excerpt: str | None = None,
                 confidence: float = 0.6) -> Evidence:
    ev = Evidence(company_id=company_id, stage=stage, field=field[:80], value=value, source_type=source_type,
                  source_url=source_url[:1000] if source_url else None, method=method,
                  excerpt=excerpt[:1000] if excerpt else None, confidence=confidence)
    db.add(ev)
    db.flush()  # torna a evidência visível às consultas seguintes da mesma transação
    return ev


def _fresh_pages(db: Session, company: Company) -> dict[str, WebsitePage]:
    days = float(get_setting(db, "cache.website_days"))
    cutoff = datetime.now(UTC) - timedelta(days=days)
    rows = db.scalars(select(WebsitePage).where(WebsitePage.company_id == company.id,
                                                WebsitePage.fetched_at >= cutoff)).all()
    out: dict[str, WebsitePage] = {}
    for r in rows:
        key = normalize_page_url(r.url)
        if key:
            out[key] = r
    return out


def _replace_pages(db: Session, company: Company, pages: list[WebsitePage]) -> None:
    db.execute(delete(WebsitePage).where(WebsitePage.company_id == company.id))
    db.add_all(pages)
    db.flush()


# ------------------------------------------------------------------ crawl
def crawl(db: Session, company: Company) -> CrawlResult:
    """Coleta a home e até `crawler_max_pages` páginas internas. Persiste as páginas (substitui as anteriores)."""
    s = get_settings()
    result = CrawlResult()
    host = (company.domain or "").strip().lower()
    base_reg = registrable_domain(host)

    # muitos sites só respondem em www. (ou só em http); tenta variantes até a home responder.
    # robots.txt de cada variante é consultado ANTES de buscar a home.
    bare = host[4:] if host.startswith("www.") else host
    bases = list(dict.fromkeys([f"https://{host}/", f"https://www.{bare}/", f"https://{bare}/", f"http://{host}/"]))
    home, base, rp, attempts = None, bases[0], None, []
    for candidate in bases:
        result.robots_txt, result.robots_unknown = None, False
        rp = _load_robots(candidate, result)
        if rp is not None and not rp.can_fetch(s.crawler_user_agent, candidate):
            result.blocked_by_robots = True
            result.errors = [{"url": candidate, "kind": "robots", "detail": "bloqueado por robots.txt"}]
            return result
        f = _fetch_html(candidate)
        if f.kind is None:
            home, base = f, candidate
            break
        attempts.append({"url": candidate, "kind": f.kind, "detail": f.detail})
    if home is None:
        result.errors = attempts
        _raise_if_transient(result)
        return result
    limit = s.crawler_max_pages if rp is not None else min(s.crawler_max_pages, CONSERVATIVE_LIMIT)

    final_url = normalize_page_url(str(home.resp.request.url)) or base
    result.final_home_url = final_url
    if registrable_domain(urlsplit(final_url).hostname or "") != base_reg:
        result.errors.append({"url": final_url, "kind": "dominio_externo", "detail": "redirecionou para outro site"})
        return result

    home_html = _decode(home.resp)
    home_page = build_page(final_url, home_html, home.resp.status_code, "home")
    result.pages.append(home_page)
    result.html_by_url[final_url] = home_html

    candidates = [(u, a, classify_page(u, a)) for u, a in discover_links(home_html, final_url, base_reg)
                  if u != final_url and (rp is None or rp.can_fetch(s.crawler_user_agent, u))]
    candidates.sort(key=lambda c: PAGE_RANK.get(c[2], 9))  # sort é estável: mantém a ordem do HTML em empates

    fresh = _fresh_pages(db, company)
    budget = limit * 2  # teto de requisições de páginas, inclusive as que falham
    for url, _anchor, ptype in candidates:
        if len(result.pages) >= limit:
            break
        old = fresh.get(url)
        if old is not None:
            result.pages.append(_copy_page(old, company.id, ptype))
            result.reused_urls.append(url)
            continue
        if budget <= 0:
            break
        budget -= 1
        f = _fetch_html(url)
        if f.kind is not None:
            result.errors.append({"url": url, "kind": f.kind, "detail": f.detail})
            continue
        html = _decode(f.resp)
        page = build_page(url, html, f.resp.status_code, ptype)
        result.pages.append(page)
        result.html_by_url[url] = html

    for p in result.pages:
        p.company_id = company.id
    result.sitemap_found = _check_sitemap(result.robots_txt, final_url)
    _raise_if_transient(result)
    _replace_pages(db, company, result.pages)
    return result


def _raise_if_transient(result: CrawlResult) -> None:
    if not result.pages and result.errors and all(e["kind"] == "transient" for e in result.errors):
        raise TransientSiteError("falhas de rede em todas as páginas do site; reexecutar")


def crawl_company_site(db: Session, company: Company) -> list[WebsitePage]:
    """Interface pública do módulo: páginas coletadas (ou reaproveitadas) e persistidas."""
    return crawl(db, company).pages


# ------------------------------------------------------------------ SEO básico
def audit_seo(home_html: str | None, home_url: str | None, crawl_result: CrawlResult) -> dict[str, Any]:
    """Checks determinísticos de SEO técnico básico na home, robots.txt e sitemap."""
    tree = HTMLParser(home_html) if home_html else None
    title = _text(tree.css_first("title")) if tree else ""
    desc = (_meta(tree, "description") or "") if tree else ""
    h1_count = len(tree.css("h1")) if tree else 0
    canonical = False
    if tree:
        canonical = any((n.attributes.get("rel") or "").lower() == "canonical" for n in tree.css("link"))
    robots_meta = ((_meta(tree, "robots") or "") if tree else "").lower()
    viewport = (_meta(tree, "viewport") is not None) if tree else False
    checks = {
        "https": bool(home_url and home_url.startswith("https://")),
        "title": 20 <= len(title) <= 70,
        "meta_description": 50 <= len(desc) <= 160,
        "h1_unico": h1_count == 1,
        "canonical": canonical,
        "indexavel": "noindex" not in robots_meta,
        "viewport": viewport,
        "sitemap": bool(crawl_result.sitemap_found),
        "robots": bool(crawl_result.robots_present) and not crawl_result.robots_blocks_all,
    }
    return {
        "checks": checks,
        "score": round(sum(checks.values()) / len(checks), 2),
        "detalhes": {"title_chars": len(title), "meta_description_chars": len(desc), "h1": h1_count},
    }


# ------------------------------------------------------------------ navegador opcional (somente home)
def render_with_browser(url: str, timeout_s: float = 20.0) -> tuple[str, list[str]]:
    """DOM renderizado da home e URLs de requisição (para detectar tags injetadas por JS).

    Requer `playwright` (extra opcional `browser`). Bloqueia imagens/fontes/mídia e requisições para
    endereços não públicos. Não testado com navegador real neste ambiente.
    """
    from playwright.sync_api import sync_playwright  # import opcional: só quando settings.use_browser=True

    from app.services.http import assert_public_url

    seen: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(user_agent=get_settings().crawler_user_agent, locale="pt-BR")
            page = context.new_page()

            def _route(route: Any) -> None:
                req = route.request
                if req.resource_type in ("image", "font", "media"):
                    route.abort()
                    return
                try:
                    assert_public_url(req.url)
                except UnsafeUrlError:
                    route.abort()
                    return
                seen.append(req.url)
                route.continue_()

            page.route("**/*", _route)
            page.goto(url, wait_until="load", timeout=timeout_s * 1000)
            page.wait_for_timeout(1500)
            html = page.content()
        finally:
            browser.close()
    return html, seen
