"""Maturidade digital 0–4 por portões explícitos (funções puras, sem rede)."""
from app.services.maturity import classify_maturity, maturity_points

LONG = 1200  # caracteres de texto: acima do mínimo de 300
GOOD_SEO = {"score": 0.89}
STRUCTURE = {"products": ["usinagem"], "clients": ["Alfa"], "ctas": ["Solicite"], "certifications": []}


def level(techs, business=None, seo=None, pagespeed=None, **kw):
    return classify_maturity(techs, {"texto_chars": LONG, **(business or {})}, seo, pagespeed, **kw)[0]


def test_level_0_when_site_not_accessible():
    lvl, reasons = classify_maturity({"gtm": "detectada"}, {"texto_chars": LONG}, None, None,
                                     site_accessible=False)
    assert lvl == 0 and "não acessível" in reasons[0]


def test_level_0_when_site_almost_empty():
    lvl, reasons = classify_maturity({"gtm": "detectada", "ga4": "detectada"}, {"texto_chars": 120}, None, None)
    assert lvl == 0 and "quase sem conteúdo" in reasons[0]


def test_level_1_institutional_without_analytics_or_conversion():
    assert level({"gtm": "nao_detectada", "forms": "nao_detectada"}, {"texto_chars": LONG}) == 1


def test_level_1_whatsapp_alone_without_structure_is_not_enough():
    assert level({"whatsapp": "detectada"}, {"texto_chars": LONG}) == 1


def test_level_2_analytics_only():
    assert level({"ga4": "detectada"}) == 2


def test_level_2_conversion_with_structure_without_analytics():
    assert level({"whatsapp": "detectada"}, STRUCTURE) == 2


def test_level_2_when_media_pixel_without_analytics_or_conversion():
    assert level({"meta_pixel": "detectada"}) == 2


def test_level_3_analytics_media_and_conversion():
    techs = {"gtm": "detectada", "ga4": "detectada", "meta_pixel": "detectada", "whatsapp": "detectada"}
    assert level(techs) == 3


def test_level_3_not_4_without_crm_even_with_ecommerce():
    techs = {"ga4": "detectada", "google_ads": "detectada", "ecommerce": "detectada", "forms": "detectada"}
    assert level(techs, seo=GOOD_SEO) == 3


def test_level_4_requires_automation_ecommerce_or_blog_and_seo():
    techs = {"gtm": "detectada", "ga4": "detectada", "meta_pixel": "detectada", "forms": "detectada",
             "hubspot": "detectada", "ecommerce": "detectada"}
    assert level(techs, seo=GOOD_SEO) == 4


def test_level_4_blocked_by_weak_technical_seo():
    techs = {"gtm": "detectada", "ga4": "detectada", "meta_pixel": "detectada", "forms": "detectada",
             "rd_station": "detectada", "ecommerce": "detectada"}
    assert level(techs, seo={"score": 0.5}) == 3


def test_level_4_with_blog_and_two_pixels():
    techs = {"gtm": "detectada", "ga4": "detectada", "meta_pixel": "detectada", "google_ads": "detectada",
             "forms": "detectada", "pipedrive": "detectada"}
    assert level(techs, {"texto_chars": LONG, "has_blog": True}, seo=GOOD_SEO) == 4


def test_reasons_are_explained_and_points_bounded():
    techs = {"gtm": "detectada", "ga4": "detectada", "meta_pixel": "detectada", "forms": "detectada"}
    lvl, reasons = classify_maturity(techs, {"texto_chars": LONG}, GOOD_SEO, {"performance": 80})
    assert lvl == 3
    assert reasons[0].startswith("Nível 3")
    assert any("Pixels de mídia" in r for r in reasons)
    pts = maturity_points(techs, {"texto_chars": LONG}, GOOD_SEO, {"performance": 80})
    assert 0 < pts <= 100
    assert maturity_points({"gtm": "detectada"}, {"texto_chars": 10}) == 0
