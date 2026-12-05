"""Extração determinística do modelo de negócio a partir das páginas coletadas (sem IA).

Grava `company.profile.business` (dict) e `company.business_model` (se vazio), com Evidence por categoria
e `source_url`. Cada item é um indício textual; não é prova de porte, faturamento ou resultado.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from selectolax.lexbor import LexborHTMLParser as HTMLParser
from sqlalchemy.orm import Session

from app.models import Company, CompanyProfile, WebsitePage
from app.services.crawler import add_evidence, clear_evidence
from app.services.normalize import strip_accents

MAX_PRODUCTS = 15
MAX_CLIENTS = 20
MAX_CTAS = 10
METHOD = "deterministico_regras_v1"

B2B_TERMS = ("empresas", "industrias", "corporativo", "b2b", "cnpj", "para o seu negocio", "para sua empresa",
             "para empresas", "fornecedores")
B2C_TERMS = ("voce", "sua familia", "frete gratis", "carrinho", "compre", "compre agora")
GENERIC_ITEMS = {
    "saiba mais", "leia mais", "fale conosco", "contato", "home", "inicio", "sobre", "blog", "clientes",
    "ver todos", "ver mais", "orcamento", "solicite", "trabalhe conosco", "carreiras", "politica de privacidade",
    "termos de uso", "produtos", "servicos", "nossos produtos", "nossos servicos", "categorias", "busca", "entrar",
    "login", "carrinho", "minha conta", "menu", "mais", "conheca", "clique aqui",
}
GENERIC_CLIENT = re.compile(r"^(logo|logotipo|imagem|banner|icone|ícone|foto|image|img)\b", re.IGNORECASE)
CTA_VERBS = re.compile(
    r"^(solicite|solicitar|fale|falar|agende|agendar|compre|comprar|peca|pedir|orcamento|cadastre|cadastrar|"
    r"baixe|baixar|saiba|comece|teste|experimente|entre|quero|receba|assine|assinar|ligue|converse|whatsapp|"
    r"inscreva|participe|conheca|descubra)", re.IGNORECASE)
JOB_LINE = re.compile(r"\b(vaga|analista|coordenador|gerente|vendedor|consultor|representante|desenvolvedor|"
                      r"assistente|especialista|estagi\w*|sdr|bdr|executivo|engenheiro|supervisor)\b", re.IGNORECASE)
UF_CODES = ("AC|AL|AP|AM|BA|CE|DF|ES|GO|MA|MT|MS|MG|PA|PB|PR|PE|PI|RJ|RN|RS|RO|RR|SC|SP|SE|TO")
UF_NAMES = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE",
    "distrito federal": "DF", "espirito santo": "ES", "goias": "GO", "maranhao": "MA", "mato grosso": "MT",
    "mato grosso do sul": "MS", "minas gerais": "MG", "paraiba": "PB", "parana": "PR", "pernambuco": "PE",
    "piaui": "PI", "rio de janeiro": "RJ", "rio grande do norte": "RN", "rio grande do sul": "RS",
    "rondonia": "RO", "roraima": "RR", "santa catarina": "SC", "sao paulo": "SP", "sergipe": "SE",
    "tocantins": "TO",
}  # "Pará" fica de fora dos nomes (conflita com a preposição "para"); UF "PA" é aceita no formato com separador.
_UF_CONTEXT = re.compile(rf"(?:[-–/(,]\s*|\b(?:em|de|no|na)\s+)({UF_CODES})\b")
_CITY_UF = re.compile(rf"([A-ZÀ-Ú][a-zà-ú]+(?:\s(?:de|da|do|dos|das)?\s?[A-ZÀ-Ú][a-zà-ú]+)*)\s*[-–/]\s*({UF_CODES})\b")
_CERT = re.compile(r"\bISO\s?-?\s?(\d{4,5})\b|\b(ANVISA|INMETRO|ABNT)\b", re.IGNORECASE)
_PHONE = re.compile(r"\(?\b\d{2}\)?\s?\d{4,5}-?\d{4}\b")
_SIZE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("volume", re.compile(r"\+\s?de\s?([\d\.]+)\s+(clientes|empresas|projetos|unidades|lojas|pedidos|"
                          r"colaboradores|funcion[áa]rios|alunos|pacientes)", re.IGNORECASE)),
    ("fundacao", re.compile(r"(?:fundada|fundado|desde|em opera[çc][ãa]o desde)\s+(?:em\s+)?((?:19|20)\d{2})", re.IGNORECASE)),
    ("unidades", re.compile(r"(\d[\d\.]*)\s+unidades", re.IGNORECASE)),
    ("colaboradores", re.compile(r"(\d[\d\.]*)\s+(?:colaboradores|funcion[áa]rios)", re.IGNORECASE)),
)


def _plain(s: str) -> str:
    return re.sub(r"\s+", " ", strip_accents(s or "")).lower().strip()


def _has_term(norm: str, term: str) -> bool:
    return re.search(rf"\b{re.escape(term)}\b", norm) is not None


def _products(pages: list[WebsitePage], html_by_url: Mapping[str, str]) -> tuple[list[str], str | None]:
    items: list[str] = []
    src: str | None = None
    seen: set[str] = set()
    for p in pages:
        if p.page_type not in ("produtos", "servicos"):
            continue
        candidates = list((p.headings or {}).get("h2", []))
        html = html_by_url.get(p.url)
        if html:
            candidates += [a.text(strip=True) for a in HTMLParser(html).css("nav a, header a, .menu a, .submenu a")]
        for c in candidates:
            c = re.sub(r"\s+", " ", c or "").strip(" .,:;-|»")
            key = _plain(c)
            if not (3 <= len(c) <= 80) or len(c.split()) > 8 or key in GENERIC_ITEMS or key in seen:
                continue
            seen.add(key)
            items.append(c)
            src = src or p.url
            if len(items) >= MAX_PRODUCTS:
                return items, src
    return items, src


def _audience(norm: str) -> tuple[str, list[str], list[str]]:
    b2b = [t for t in B2B_TERMS if _has_term(norm, t)]
    b2c = [t for t in B2C_TERMS if _has_term(norm, t)]
    if len(b2c) >= 2 and b2b:
        value = "misto"
    elif b2b:
        value = "B2B"
    elif len(b2c) >= 2:
        value = "B2C"
    else:
        value = "indeterminado"
    return value, b2b, b2c


def _regions(raw: str, norm: str) -> list[str]:
    out: list[str] = []
    for name, uf in UF_NAMES.items():
        if _has_term(norm, name) and uf not in out:
            out.append(uf)
    for m in _UF_CONTEXT.finditer(raw):
        if m.group(1) not in out:
            out.append(m.group(1))
    for m in _CITY_UF.finditer(raw):
        label = f"{m.group(1).strip()} ({m.group(2)})"
        if label not in out:
            out.append(label)
    if re.search(r"todo o brasil|todo brasil|todo o territorio nacional|todo o pais|em todo o pais", norm):
        out.append("Brasil (nacional)")
    return out[:20]


def _clients(pages: list[WebsitePage], html_by_url: Mapping[str, str]) -> tuple[list[str], str | None]:
    items: list[str] = []
    src: str | None = None
    for p in pages:
        if p.page_type != "clientes":
            continue
        cand = list((p.headings or {}).get("h2", []))
        html = html_by_url.get(p.url)
        if html:
            for img in HTMLParser(html).css("img[alt]"):
                cand.append(img.attributes.get("alt") or "")
        for c in cand:
            c = re.sub(r"\blogo(tipo)?\b", "", c or "", flags=re.IGNORECASE).strip(" -–_:")
            if not (2 <= len(c) <= 60) or GENERIC_CLIENT.search(c) or c.lower() in items:
                continue
            items.append(c)
            src = src or p.url
            if len(items) >= MAX_CLIENTS:
                return items, src
    return items, src


def _certifications(raw: str) -> list[str]:
    out: list[str] = []
    for m in _CERT.finditer(raw):
        label = f"ISO {m.group(1)}" if m.group(1) else m.group(2).upper()
        if label not in out:
            out.append(label)
    return out


def _commercial_structure(norm: str, raw: str) -> list[str]:
    checks = [
        (r"fale com (?:um|nosso) consultor|consultor comercial", "consultor comercial"),
        (r"solicite (?:um )?orcamento|solicitar orcamento|pe[cç]a (?:um )?orcamento|orcamento gratuito",
         "orçamento sob consulta"),
        (r"representantes?\b|representantes comerciais", "rede de representantes"),
        (r"seja um (?:revendedor|parceiro|distribuidor)|revendedores|distribuidores", "rede de revenda/distribuição"),
        (r"equipe comercial|time comercial|nossos vendedores", "equipe comercial visível"),
    ]
    out = [label for pat, label in checks if re.search(pat, norm)]
    if _PHONE.search(raw):
        out.append("telefone comercial publicado")
    return out


def _conversion_model(norm: str, html_blob: str) -> list[str]:
    out: list[str] = []
    if "<form" in html_blob.lower() or "formulario" in norm:
        out.append("formulário")
    if "whatsapp" in norm or "wa.me" in html_blob.lower():
        out.append("whatsapp")
    if re.search(r"carrinho|finalizar compra|comprar agora|adicionar ao carrinho", norm):
        out.append("e-commerce")
    if re.search(r"\bligue\b|\btelefone\b", norm) or _PHONE.search(html_blob):
        out.append("telefone")
    if re.search(r"\bagende\b|\bagendar\b|agendamento|calendly", norm):
        out.append("agendamento")
    return out


def _ctas(html_blob_by_url: Mapping[str, str]) -> list[str]:
    out: list[str] = []
    for html in html_blob_by_url.values():
        for node in HTMLParser(html).css("a, button"):
            text = re.sub(r"\s+", " ", node.text(strip=True)).strip()
            if 3 <= len(text) <= 60 and CTA_VERBS.search(_plain(text)) and text not in out:
                out.append(text)
                if len(out) >= MAX_CTAS:
                    return out
    return out


def _size_indicators(raw: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for tipo, pat in _SIZE_PATTERNS:
        for m in pat.finditer(raw):
            start, end = max(0, m.start() - 20), min(len(raw), m.end() + 20)
            out.append({"tipo": tipo, "valor": m.group(1) if m.lastindex else None,
                        "trecho": re.sub(r"\s+", " ", raw[start:end]).strip()[:140]})
            if len(out) >= 8:
                return out
    return out


def extract_business(db: Session, company: Company, pages: list[WebsitePage],
                     html_by_url: Mapping[str, str] | None = None) -> dict[str, Any]:
    html_by_url = html_by_url or {}
    if company.profile is None:
        company.profile = CompanyProfile(company_id=company.id)
    raw = " \n ".join(p.text_excerpt or "" for p in pages)
    norm = _plain(raw)
    html_blob = "\n".join(html_by_url.values())
    home_url = next((p.url for p in pages if p.page_type == "home"), pages[0].url if pages else None)

    products, products_src = _products(pages, html_by_url)
    audience, b2b_terms, b2c_terms = _audience(norm)
    regions = _regions(raw, norm)
    clients, clients_src = _clients(pages, html_by_url)
    certs = _certifications(raw)
    structure = _commercial_structure(norm, raw)
    conversion = _conversion_model(norm, html_blob)
    ctas = _ctas(html_by_url)
    size = _size_indicators(raw)
    has_blog = any(p.page_type == "blog" for p in pages)

    business: dict[str, Any] = {
        "products": products,
        "audience": {"valor": audience, "termos_b2b": b2b_terms, "termos_b2c": b2c_terms},
        "regions": regions,
        "clients": clients,
        "certifications": certs,
        "commercial_structure": structure,
        "conversion_model": conversion,
        "ctas": ctas,
        "size_indicators": size,
        "has_blog": has_blog,
        "texto_chars": len(raw),
        "metodo": METHOD,
        "extraido_em": datetime.now(UTC).isoformat(),
    }
    company.profile.business = business
    mapping = {"B2B": "B2B", "B2C": "B2C", "misto": "B2B2C"}
    if not company.business_model and audience in mapping:
        company.business_model = mapping[audience]

    clear_evidence(db, company.id, "website", ("negocio:",))
    categories: list[tuple[str, Any, str | None, str]] = [
        ("negocio:produtos", products, products_src or home_url, "; ".join(products)),
        ("negocio:publico", business["audience"], home_url, ", ".join(b2b_terms + b2c_terms)),
        ("negocio:regioes", regions, home_url, ", ".join(regions)),
        ("negocio:clientes", clients, clients_src or home_url, ", ".join(clients)),
        ("negocio:certificacoes", certs, home_url, ", ".join(certs)),
        ("negocio:estrutura_comercial", structure, home_url, ", ".join(structure)),
        ("negocio:modelo_conversao", conversion, home_url, ", ".join(conversion)),
        ("negocio:ctas", ctas, home_url, " | ".join(ctas)),
        ("negocio:porte", size, home_url, " | ".join(s["trecho"] for s in size)),
    ]
    for field, value, src, excerpt in categories:
        if not value:
            continue
        add_evidence(db, company.id, stage="website", field=field, value=value, source_type="site",
                     source_url=src, method=METHOD, excerpt=excerpt, confidence=0.7)
    return business
