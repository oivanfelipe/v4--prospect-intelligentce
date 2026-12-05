"""Detecção de tecnologias por regras (sem rede): fixtures HTML reais, status e persistência."""
from pathlib import Path

from sqlalchemy import select

from app.models import CompanyTechnology, Evidence
from app.services.techdetect import MAIN_KEYS, detect_technologies, save_technologies

FIX = Path(__file__).parent / "fixtures" / "html"
HOME = "https://exemplo.com.br/"


def load(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def by_key(hits):
    return {h.tech_key: h for h in hits}


def test_site_with_gtm_ga4_meta_whatsapp_and_form():
    hits = by_key(detect_technologies({HOME: load("home_gtm_ga4_meta_whatsapp.html")}))
    assert hits["gtm"].status == "detectada" and hits["gtm"].evidence == "GTM-ABC123"
    assert hits["ga4"].status == "detectada" and hits["ga4"].evidence == "G-XYZ12345"
    assert hits["meta_pixel"].status == "detectada" and hits["meta_pixel"].evidence == "123456789012345"
    assert hits["whatsapp"].status == "detectada"
    assert hits["forms"].status == "detectada"
    assert hits["ecommerce"].status == "nao_detectada"
    # GTM presente sem AW visível: a tag pode estar dentro do container
    assert hits["google_ads"].status == "inconclusiva"
    assert "GTM-ABC123" in hits["google_ads"].evidence
    # ausência não comprova ausência
    assert hits["hubspot"].status == "inconclusiva"
    assert all(h.tech_key in hits for h in hits.values())
    assert set(MAIN_KEYS) <= set(hits)


def test_rd_station_and_hubspot_detected_and_rd_forms_by_form_action():
    hits = by_key(detect_technologies({HOME: load("home_rdstation_hubspot.html")}))
    assert hits["rd_station"].status == "detectada"
    assert hits["hubspot"].status == "detectada" and "js.hs-scripts.com" in hits["hubspot"].evidence
    assert hits["forms"].status == "detectada"
    assert hits["rd_forms"].status == "detectada"
    assert hits["whatsapp"].status == "nao_detectada"
    assert hits["gtm"].status == "nao_detectada"


def test_simple_site_without_tags_is_nao_detectada_with_disclaimer():
    hits = by_key(detect_technologies({HOME: load("home_simples_sem_tags.html")}))
    for key in ("gtm", "ga4", "google_ads", "meta_pixel", "whatsapp", "forms", "ecommerce"):
        assert hits[key].status == "nao_detectada", key
    assert "não comprova ausência" in hits["ga4"].evidence.lower()
    assert "ga4" not in {k for k, h in hits.items() if h.status == "detectada"}


def test_consent_banner_makes_tags_inconclusive():
    hits = by_key(detect_technologies({HOME: load("home_cookiebot_sem_gtm.html")}))
    assert hits["cookiebot"].status == "detectada"
    assert hits["ga4"].status == "inconclusiva"
    assert "consentimento" in hits["ga4"].evidence.lower()
    assert hits["forms"].status == "nao_detectada"


def test_shopify_ecommerce_and_google_ads_direct_tag():
    hits = by_key(detect_technologies({HOME: load("home_ecommerce_shopify.html")}))
    assert hits["shopify"].status == "detectada"
    assert hits["ecommerce"].status == "detectada" and "Shopify" in hits["ecommerce"].evidence
    assert hits["google_ads"].status == "detectada" and hits["google_ads"].evidence == "AW-123456789"
    assert hits["gtm"].status == "nao_detectada"


def test_no_html_marks_main_technologies_as_not_analysed():
    hits = detect_technologies({})
    assert {h.tech_key for h in hits} == set(MAIN_KEYS)
    assert all(h.status == "nao_analisada" for h in hits)


def test_network_requests_detect_tags_loaded_by_script():
    html = load("home_simples_sem_tags.html")
    hits = by_key(detect_technologies({HOME: html}, ["https://connect.facebook.net/en_US/fbevents.js"]))
    assert hits["meta_pixel"].status == "detectada"
    assert hits["meta_pixel"].method == "network"
    assert hits["meta_pixel"].page_url == HOME


def test_evidence_is_short():
    hits = detect_technologies({HOME: load("home_gtm_ga4_meta_whatsapp.html")})
    assert all(len(h.evidence or "") <= 200 for h in hits)


def test_save_technologies_is_idempotent_and_writes_evidence(db, make_company):
    company = make_company(name="Metalúrgica Exemplo Ltda", domain="exemplo.com.br")
    hits = detect_technologies({HOME: load("home_gtm_ga4_meta_whatsapp.html")})
    save_technologies(db, company, hits)
    save_technologies(db, company, hits)
    db.commit()

    rows = db.scalars(select(CompanyTechnology).where(CompanyTechnology.company_id == company.id)).all()
    assert len(rows) == len({h.tech_key for h in hits})
    ev = db.scalars(select(Evidence).where(Evidence.company_id == company.id,
                                           Evidence.field == "tech:gtm")).all()
    assert len(ev) == 1 and ev[0].stage == "website" and ev[0].source_url == HOME
    # tecnologias obsoletas saem na reexecução
    save_technologies(db, company, [h for h in hits if h.tech_key != "gtm"])
    db.commit()
    keys = set(db.scalars(select(CompanyTechnology.tech_key).where(
        CompanyTechnology.company_id == company.id)).all())
    assert "gtm" not in keys
