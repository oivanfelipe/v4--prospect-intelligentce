"""Maturidade digital (níveis 0–4) por portões explícitos e pontuação auditável (0–100).

Os níveis são decididos por portões (condições necessárias) documentados abaixo; a pontuação resume a
intensidade dos sinais e é gravada junto, para explicação na UI. Nenhuma IA.

Portões:
- N0: site não acessível, ou texto visível < 300 caracteres.
- N1: site institucional acessível, sem analytics, sem pixel de mídia e sem estrutura de conversão.
- N2: (analytics) OU (pixel de mídia) OU (canal de conversão + pelo menos 2 elementos de estrutura comercial).
- N3: analytics (GA4/GTM/UA) + pelo menos 1 pixel de mídia + canal de conversão.
- N4: N3 + automação/CRM + (e-commerce OU blog OU 2+ pixels) + SEO técnico >= 70%.

Pontos (máx. 100): site 10, analytics 20, canal de conversão 15, pixels 15 (1) + 5 por adicional (máx. 25),
automação/CRM 15, e-commerce 10 ou blog 5, chat 5, SEO >= 70% 5, PageSpeed performance >= 50 5.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

MIN_TEXT_CHARS = 300
ANALYTICS = ("ga4", "gtm", "ua")
MEDIA = ("google_ads", "meta_pixel", "linkedin_insight", "tiktok_pixel", "pinterest_tag")
CONVERSION = ("forms", "whatsapp", "ecommerce", "jivochat", "zendesk", "tawk", "intercom", "blip", "octadesk")
AUTOMATION = ("rd_station", "rd_forms", "hubspot", "pipedrive", "pardot", "agendor")
CHAT = ("jivochat", "zendesk", "tawk", "intercom", "blip", "octadesk")
LEVEL_NAMES = {
    0: "sem site acessível ou site sem conteúdo",
    1: "site institucional básico, sem analytics",
    2: "presença com rastreamento ou captação inicial",
    3: "analytics e mídia paga com canal de conversão",
    4: "operação digital integrada (mídia, automação/CRM, SEO técnico)",
}


@dataclass(frozen=True)
class _Facts:
    accessible: bool
    text_chars: int
    analytics: list[str]
    media: list[str]
    conversion: list[str]
    automation: list[str]
    ecommerce: bool
    blog: bool
    chat: list[str]
    seo_score: float | None
    performance: float | None
    structure_items: int


def _facts(techs: Mapping[str, str], business: Mapping[str, Any], seo: Mapping[str, Any] | None,
           pagespeed: Mapping[str, Any] | None, site_accessible: bool, text_chars: int | None) -> _Facts:
    def det(keys: tuple[str, ...]) -> list[str]:
        return [k for k in keys if techs.get(k) == "detectada"]

    conv = det(CONVERSION) or [str(c) for c in (business.get("conversion_model") or [])]
    structure = sum(bool(business.get(k)) for k in ("products", "clients", "ctas", "certifications"))
    structure += bool(business.get("commercial_structure"))
    perf = (pagespeed or {}).get("performance")
    return _Facts(
        accessible=site_accessible,
        text_chars=int(text_chars if text_chars is not None else business.get("texto_chars", 0) or 0),
        analytics=det(ANALYTICS), media=det(MEDIA), conversion=conv, automation=det(AUTOMATION),
        ecommerce=techs.get("ecommerce") == "detectada", blog=bool(business.get("has_blog")), chat=det(CHAT),
        seo_score=(seo or {}).get("score"), performance=perf if isinstance(perf, (int, float)) else None,
        structure_items=structure,
    )


def maturity_points(techs: Mapping[str, str], business: Mapping[str, Any], seo: Mapping[str, Any] | None = None,
                    pagespeed: Mapping[str, Any] | None = None, *, site_accessible: bool = True,
                    text_chars: int | None = None) -> int:
    f = _facts(techs, business, seo, pagespeed, site_accessible, text_chars)
    if not f.accessible or f.text_chars < MIN_TEXT_CHARS:
        return 0
    pts = 10
    pts += 20 if f.analytics else 0
    pts += 15 if f.conversion else 0
    pts += min(25, 15 + 5 * (len(f.media) - 1)) if f.media else 0
    pts += 15 if f.automation else 0
    pts += 10 if f.ecommerce else (5 if f.blog else 0)
    pts += 5 if f.chat else 0
    pts += 5 if (f.seo_score or 0) >= 0.7 else 0
    pts += 5 if (f.performance or 0) >= 50 else 0
    return min(100, pts)


def classify_maturity(techs: Mapping[str, str], business: Mapping[str, Any], seo: Mapping[str, Any] | None = None,
                      pagespeed: Mapping[str, Any] | None = None, *, site_accessible: bool = True,
                      text_chars: int | None = None) -> tuple[int, list[str]]:
    """Retorna (nível 0..4, razões em português). `techs` = {tech_key: status}."""
    f = _facts(techs, business, seo, pagespeed, site_accessible, text_chars)
    if not f.accessible:
        return 0, ["site não acessível: sem base para avaliar maturidade"]
    if f.text_chars < MIN_TEXT_CHARS:
        return 0, [f"site quase sem conteúdo ({f.text_chars} caracteres de texto; mínimo {MIN_TEXT_CHARS})"]

    reasons: list[str] = []
    reasons.append(f"Analytics: {', '.join(f.analytics).upper()}" if f.analytics
                   else "Sem analytics detectado (GA4/GTM/UA)")
    reasons.append(f"Pixels de mídia: {', '.join(f.media)} ({len(f.media)})" if f.media
                   else "Nenhum pixel de mídia detectado")
    reasons.append(f"Canais de conversão: {', '.join(f.conversion)}" if f.conversion
                   else "Sem canal de conversão claro (formulário, WhatsApp ou e-commerce)")
    reasons.append(f"Automação/CRM: {', '.join(f.automation)}" if f.automation else "Sem automação/CRM detectado")
    if f.ecommerce:
        reasons.append("E-commerce detectado")
    elif f.blog:
        reasons.append("Blog/notícias publicados no site")
    if f.seo_score is not None:
        reasons.append(f"SEO técnico: {round(f.seo_score * 100)}% dos checks atendidos")
    if f.performance is not None:
        reasons.append(f"PageSpeed mobile (performance): {round(f.performance)}")

    level = 1
    if f.analytics or f.media or (f.conversion and f.structure_items >= 2):
        level = 2
    if f.analytics and f.media and f.conversion:
        level = 3
        if f.automation and (f.ecommerce or f.blog or len(f.media) >= 2) and (f.seo_score or 0) >= 0.7:
            level = 4
    reasons.insert(0, f"Nível {level}: {LEVEL_NAMES[level]}")
    return level, reasons
