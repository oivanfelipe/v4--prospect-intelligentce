"""Detecção determinística de tecnologias (tags de mídia, automação, chat, e-commerce, CMS) por regex.

Cada tecnologia recebe um status: detectada | nao_detectada | inconclusiva | nao_analisada.
- nao_detectada: analisada e ausente. Ausência no HTML NÃO comprova ausência (scripts podem vir do GTM,
  de consentimento ou de interação); a evidência registra isso.
- inconclusiva: há GTM (a tag pode estar dentro do container) ou banner de consentimento (scripts podem
  estar bloqueados até o aceite).
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from selectolax.lexbor import LexborHTMLParser as HTMLParser
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enums import TechStatus
from app.models import Company, CompanyTechnology
from app.services.crawler import add_evidence, clear_evidence

MAIN_KEYS: tuple[str, ...] = ("gtm", "ga4", "google_ads", "meta_pixel", "clarity", "hotjar", "rd_station",
                              "hubspot", "whatsapp", "forms", "ecommerce")
# Tags que o GTM também pode carregar: sem sinal direto, viram "inconclusiva" quando o GTM existe.
TAG_KEYS: frozenset[str] = frozenset({"gtm", "ga4", "ua", "google_ads", "meta_pixel", "clarity", "hotjar",
                                      "rd_station", "hubspot", "linkedin_insight", "tiktok_pixel", "pinterest_tag"})
CONSENT_KEYS: frozenset[str] = frozenset({"cookiebot", "onetrust", "adopt"})
ECOMMERCE_PLATFORMS: tuple[str, ...] = ("vtex", "shopify", "nuvemshop", "tray", "woocommerce", "magento")
NOT_ANALYSED_NOTE = "Página não analisada (site inacessível ou não coletado)."


@dataclass(frozen=True)
class TechHit:
    tech_key: str
    name: str
    category: str
    status: str
    evidence: str | None
    page_url: str | None
    method: str | None
    confidence: float


@dataclass(frozen=True)
class _Pattern:
    regex: re.Pattern[str]
    method: str  # html | network
    confidence: float


@dataclass(frozen=True)
class _Rule:
    key: str
    name: str
    category: str
    patterns: tuple[_Pattern, ...]


def _p(expr: str, method: str = "html", conf: float = 0.9) -> _Pattern:
    # (?-i:...) mantém IDs case-sensitive dentro de um padrão compilado com re.I
    return _Pattern(re.compile(expr, re.IGNORECASE), method, conf)


RULES: tuple[_Rule, ...] = (
    _Rule("gtm", "Google Tag Manager", "analytics", (
        _p(r"(?P<id>(?-i:GTM-[A-Z0-9]{4,10}))", conf=0.95),
        _p(r"googletagmanager\.com/(?:gtm\.js|ns\.html)", conf=0.9),
    )),
    _Rule("ga4", "Google Analytics 4", "analytics", (
        _p(r"gtag/js\?id=(?P<id>(?-i:G-[A-Z0-9]{6,12}))", conf=0.95),
        _p(r"gtag\(\s*['\"]config['\"]\s*,\s*['\"](?P<id>(?-i:G-[A-Z0-9]{6,12}))", conf=0.95),
        _p(r"\b(?P<id>(?-i:G-[A-Z0-9]{8,12}))\b", conf=0.6),
    )),
    _Rule("ua", "Universal Analytics (UA)", "analytics", (
        _p(r"(?P<id>(?-i:UA-\d{4,10}-\d{1,2}))", conf=0.85),
        _p(r"google-analytics\.com/(?:analytics|ga)\.js", conf=0.9),
    )),
    _Rule("google_ads", "Google Ads (tag de conversão)", "ads", (
        _p(r"gtag/js\?id=(?P<id>(?-i:AW-\d{6,}))", conf=0.95),
        _p(r"gtag\(\s*['\"]config['\"]\s*,\s*['\"](?P<id>(?-i:AW-\d{6,}))", conf=0.95),
        _p(r"googleadservices\.com/pagead/conversion", conf=0.9),
        _p(r"googleads\.g\.doubleclick\.net", conf=0.85),
    )),
    _Rule("meta_pixel", "Meta Pixel", "ads", (
        _p(r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](?P<id>\d{8,20})", conf=0.95),
        _p(r"connect\.facebook\.net/[^\"'\s]*/fbevents\.js", conf=0.95),
        _p(r"facebook\.com/tr\?id=(?P<id>\d{8,20})", conf=0.9),
    )),
    _Rule("clarity", "Microsoft Clarity", "analytics", (
        _p(r"clarity\.ms/tag/(?P<id>[a-z0-9]{6,20})", conf=0.95),
        _p(r"clarity\.ms", conf=0.85),
    )),
    _Rule("hotjar", "Hotjar", "analytics", (
        _p(r"static\.hotjar\.com", conf=0.9),
        _p(r"hjid\s*[:=]\s*(?P<id>\d{4,9})", conf=0.85),
    )),
    _Rule("rd_station", "RD Station", "automacao", (
        _p(r"d335luupugsy2\.cloudfront\.net", conf=0.95),
        _p(r"rdstation\.com|rd-?station(?!-?forms)", conf=0.85),
    )),
    _Rule("rd_forms", "RD Station Formulários", "formularios", (
        _p(r"rdstation-?forms|forms\.rdstation|rd-forms", conf=0.9),
    )),
    _Rule("hubspot", "HubSpot", "automacao", (
        _p(r"js\.hs-scripts\.com", conf=0.95),
        _p(r"js\.hsforms\.net|js\.hs-analytics\.net|hs-analytics", conf=0.9),
    )),
    _Rule("linkedin_insight", "LinkedIn Insight Tag", "ads", (
        _p(r"snap\.licdn\.com|px\.ads\.linkedin\.com", conf=0.95),
        _p(r"_linkedin_partner_id", conf=0.9),
    )),
    _Rule("tiktok_pixel", "TikTok Pixel", "ads", (
        _p(r"analytics\.tiktok\.com", conf=0.95),
        _p(r"ttq\.load\(", conf=0.9),
    )),
    _Rule("pinterest_tag", "Pinterest Tag", "ads", (
        _p(r"s\.pinimg\.com/ct/core\.js|ct\.pinterest\.com", conf=0.95),
        _p(r"pintrk\(", conf=0.9),
    )),
    _Rule("google_optimize", "Google Optimize (descontinuado)", "ab_test", (
        _p(r"optimize\.google\.com|googleoptimize", conf=0.9),
    )),
    _Rule("whatsapp", "WhatsApp (link/widget)", "chat", (
        _p(r"wa\.me/(?P<id>\d{10,15})", conf=0.9),
        _p(r"api\.whatsapp\.com/send\?phone=(?P<id>\d{10,15})", conf=0.9),
        _p(r"web\.whatsapp\.com|whatsapp\.com/send", conf=0.85),
    )),
    _Rule("vtex", "VTEX", "ecommerce", (_p(r"vteximg\.com\.br|vtexassets\.com|vtexcommercestable", conf=0.9),)),
    _Rule("shopify", "Shopify", "ecommerce", (_p(r"cdn\.shopify\.com|myshopify\.com|Shopify\.theme", conf=0.95),)),
    _Rule("nuvemshop", "Nuvemshop/Tiendanube", "ecommerce", (_p(r"nuvemshop|tiendanube", conf=0.9),)),
    _Rule("tray", "Tray", "ecommerce", (_p(r"traycdn\.com\.br|tray\.com\.br", conf=0.85),)),
    _Rule("woocommerce", "WooCommerce", "ecommerce", (
        _p(r"woocommerce|wc-add-to-cart|wp-content/plugins/woocommerce", conf=0.85),)),
    _Rule("magento", "Magento", "ecommerce", (_p(r"mage/cookies|/static/frontend/|Magento_|mage-init", conf=0.85),)),
    _Rule("wix", "Wix", "cms", (_p(r"static\.wixstatic\.com|wixsite\.com|_wixCIDX|X-Wix", conf=0.9),)),
    _Rule("wordpress", "WordPress", "cms", (
        _p(r"wp-content/|wp-includes/", conf=0.85),
        _p(r"name=[\"']generator[\"'][^>]*WordPress", conf=0.9),
    )),
    _Rule("elementor", "Elementor", "cms", (_p(r"\belementor[-/]", conf=0.85),)),
    _Rule("typeform", "Typeform", "formularios", (_p(r"typeform\.com|embed\.typeform", conf=0.9),)),
    _Rule("jotform", "JotForm", "formularios", (_p(r"jotform\.com|jotformeu\.com|jotform-", conf=0.9),)),
    _Rule("jivochat", "JivoChat", "chat", (_p(r"jivosite\.com|jivo\.chat", conf=0.9),)),
    _Rule("zendesk", "Zendesk Chat", "chat", (_p(r"zdassets\.com|zopim", conf=0.9),)),
    _Rule("tawk", "Tawk.to", "chat", (_p(r"tawk\.to|embed\.tawk", conf=0.9),)),
    _Rule("intercom", "Intercom", "chat", (_p(r"widget\.intercom\.io|intercomcdn\.com", conf=0.9),)),
    _Rule("blip", "Blip / Take Blip", "chat", (_p(r"blip\.ai|take\.blip|takeblip", conf=0.9),)),
    _Rule("octadesk", "Octadesk", "chat", (_p(r"octadesk", conf=0.9),)),
    _Rule("pipedrive", "Pipedrive", "crm", (_p(r"webforms\.pipedrive\.com|pipedrive\.com", conf=0.9),)),
    _Rule("pardot", "Salesforce Pardot", "crm", (_p(r"pardot\.com|pi\.pardot|pardot\.js", conf=0.9),)),
    _Rule("agendor", "Agendor", "crm", (_p(r"agendor", conf=0.8),)),
    _Rule("recaptcha", "reCAPTCHA", "seguranca", (_p(r"google\.com/recaptcha|recaptcha\.net|grecaptcha", conf=0.9),)),
    _Rule("cookiebot", "Cookiebot", "consentimento", (_p(r"cookiebot\.com|CookieConsent", conf=0.9),)),
    _Rule("onetrust", "OneTrust", "consentimento", (_p(r"onetrust|cookielaw\.org", conf=0.9),)),
    _Rule("adopt", "Adopt (consentimento)", "consentimento", (_p(r"adopt\.(?:io|ai)|adopt-consent", conf=0.85),)),
)
RULES_BY_KEY: dict[str, _Rule] = {r.key: r for r in RULES}
MAIN_NAMES = {
    "gtm": ("Google Tag Manager", "analytics"), "ga4": ("Google Analytics 4", "analytics"),
    "google_ads": ("Google Ads (tag de conversão)", "ads"), "meta_pixel": ("Meta Pixel", "ads"),
    "clarity": ("Microsoft Clarity", "analytics"), "hotjar": ("Hotjar", "analytics"),
    "rd_station": ("RD Station", "automacao"), "hubspot": ("HubSpot", "automacao"),
    "whatsapp": ("WhatsApp (link/widget)", "chat"), "forms": ("Formulários de captação", "conversao"),
    "ecommerce": ("Comércio eletrônico", "ecommerce"),
}
_LEAD_FIELD = re.compile(r"e-?mail|telefone|phone|celular|whats|\btel\b|fone", re.IGNORECASE)
_CART_CUES = re.compile(r"adicionar ao carrinho|finalizar compra|add to cart|/carrinho|/checkout", re.IGNORECASE)


def _cut(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()[:200]


def _match_rule(rule: _Rule, pages: list[tuple[str, str]], net: str, net_page: str | None) -> TechHit | None:
    for url, html in pages:
        for pat in rule.patterns:
            m = pat.regex.search(html)
            if m:
                return _hit(rule, m.groupdict().get("id") or m.group(0), url, pat.method, pat.confidence)
    if net:
        for pat in rule.patterns:
            m = pat.regex.search(net)
            if m:
                return _hit(rule, m.groupdict().get("id") or m.group(0), net_page, "network", pat.confidence)
    return None


def _hit(rule: _Rule, evidence: str, page_url: str | None, method: str, conf: float) -> TechHit:
    return TechHit(rule.key, rule.name, rule.category, TechStatus.detectada.value, _cut(evidence), page_url,
                   method, conf)


def _forms_hit(pages: list[tuple[str, str]]) -> TechHit | None:
    """Formulário de captação: <form> com campo de e-mail, telefone ou nome de contato."""
    for url, html in pages:
        for form in HTMLParser(html).css("form"):
            fields = form.css("input, textarea, select")
            kinds = [(f.attributes.get("type") or "").lower() for f in fields]
            names = [f"{f.attributes.get('name') or ''} {f.attributes.get('placeholder') or ''}" for f in fields]
            if "email" in kinds or "tel" in kinds or any(_LEAD_FIELD.search(n) for n in names):
                action = form.attributes.get("action") or "(sem action)"
                return TechHit("forms", "Formulários de captação", "conversao", TechStatus.detectada.value,
                               _cut(f'<form action="{action}"> com campos de contato ({len(fields)} campos)'),
                               url, "html", 0.8)
    return None


def _ecommerce_hit(pages: list[tuple[str, str]], platform_hits: dict[str, TechHit]) -> TechHit | None:
    for key in ECOMMERCE_PLATFORMS:
        if key in platform_hits:
            h = platform_hits[key]
            return TechHit("ecommerce", "Comércio eletrônico", "ecommerce", TechStatus.detectada.value,
                           _cut(f"plataforma: {h.name} ({h.evidence})"), h.page_url, h.method, 0.9)
    for url, html in pages:
        m = _CART_CUES.search(html)
        if m:
            return TechHit("ecommerce", "Comércio eletrônico", "ecommerce", TechStatus.detectada.value,
                           _cut(f"fluxo de compra: '{m.group(0)}'"), url, "html", 0.7)
    return None


def _absent(key: str, name: str, category: str, n_pages: int, page_url: str | None, note: str,
            status: TechStatus, conf: float) -> TechHit:
    return TechHit(key, name, category, status.value, _cut(note), page_url, None, conf)


def detect_technologies(html_by_url: Mapping[str, str], request_urls: list[str] | None = None) -> list[TechHit]:
    """Retorna um TechHit para cada tecnologia de MAIN_KEYS e as demais tecnologias detectadas.

    html_by_url: páginas analisadas (a primeira é a home). request_urls: URLs de rede (modo browser).
    Requisições de rede são atribuídas à home (primeira página).
    """
    pages = list(html_by_url.items())
    if not pages:
        return [TechHit(k, MAIN_NAMES[k][0], MAIN_NAMES[k][1], TechStatus.nao_analisada.value, NOT_ANALYSED_NOTE,
                        None, None, 0.0) for k in MAIN_KEYS]
    net = "\n".join(request_urls or [])
    net_page = pages[0][0]
    hits: dict[str, TechHit] = {}
    for rule in RULES:
        h = _match_rule(rule, pages, net, net_page)
        if h:
            hits[rule.key] = h
    forms = _forms_hit(pages)
    if forms:
        hits["forms"] = forms
    eco = _ecommerce_hit(pages, {k: v for k, v in hits.items() if k in ECOMMERCE_PLATFORMS})
    if eco:
        hits["ecommerce"] = eco

    gtm = hits.get("gtm")
    consent = next((hits[k] for k in CONSENT_KEYS if k in hits), None)
    n = len(pages)
    scope = f"Não encontrado em {n} página(s) analisada(s). Ausência no HTML não comprova ausência"
    out: list[TechHit] = []
    for key in MAIN_KEYS:
        if key in hits:
            out.append(hits[key])
            continue
        name, category = MAIN_NAMES[key]
        if key in TAG_KEYS and gtm is not None:
            note = (f"GTM detectado ({gtm.evidence}); {name} pode estar configurado dentro do container e não "
                    "aparecer no HTML analisado. Inconclusivo.")
            out.append(_absent(key, name, category, n, gtm.page_url, note, TechStatus.inconclusiva, 0.4))
        elif key in TAG_KEYS and consent is not None:
            note = (f"Banner de consentimento detectado ({consent.name}); scripts podem só disparar após o "
                    "aceite. Inconclusivo.")
            out.append(_absent(key, name, category, n, consent.page_url, note, TechStatus.inconclusiva, 0.4))
        else:
            out.append(_absent(key, name, category, n, pages[0][0], f"{scope}.", TechStatus.nao_detectada, 0.3))
    main = set(MAIN_KEYS)
    out += [h for k, h in hits.items() if k not in main and not k.startswith("__")]
    return out


def save_technologies(db: Session, company: Company, hits: list[TechHit]) -> None:
    """Upsert em CompanyTechnology + Evidence(stage='website', field='tech:<key>'). Remove tecnologias obsoletas."""
    existing = {t.tech_key: t for t in db.scalars(select(CompanyTechnology).where(
        CompanyTechnology.company_id == company.id)).all()}
    keys: set[str] = set()
    now = datetime.now(UTC)
    for h in hits:
        keys.add(h.tech_key)
        row = existing.get(h.tech_key)
        if row is None:
            row = CompanyTechnology(company_id=company.id, tech_key=h.tech_key)
            db.add(row)
        row.name, row.category, row.status = h.name[:80], h.category[:40], h.status
        row.evidence, row.page_url, row.method = h.evidence, h.page_url, h.method
        row.confidence, row.detected_at = h.confidence, now
    for key, row in existing.items():
        if key not in keys:
            db.delete(row)
    db.flush()
    clear_evidence(db, company.id, "website", ("tech:",))
    for h in hits:
        if h.status == TechStatus.nao_analisada.value:
            continue
        add_evidence(db, company.id, stage="website", field=f"tech:{h.tech_key}",
                     value={"status": h.status, "name": h.name}, source_type="site", source_url=h.page_url,
                     method=h.method, excerpt=h.evidence, confidence=h.confidence)
