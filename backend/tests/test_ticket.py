"""Potencial de ticket: manual, referência por segmento/CNAE/palavra-chave, heurísticas e preços como evidência."""
import pytest
from sqlalchemy import select

from app.models import Evidence, ManualInformation, SegmentReference, WebsitePage
from app.seeds.segment_references import seed_segment_references
from app.services.ticket import classify_ticket


@pytest.fixture
def seeded(db):
    seed_segment_references(db)
    db.commit()


def ref_id(db, segment: str, subsegment: str | None = None) -> int:
    q = select(SegmentReference.id).where(SegmentReference.segment == segment)
    if subsegment:
        q = q.where(SegmentReference.subsegment == subsegment)
    return db.scalar(q)


def set_cnae(company, codigo: str, descricao: str = "") -> None:
    company.profile.cadastral = {"cnae_principal": {"codigo": codigo, "descricao": descricao}}


def page(db, company, text: str, title: str = "Home", url: str = "https://x.com.br/") -> None:
    db.add(WebsitePage(company_id=company.id, url=url, page_type="home", title=title, text_excerpt=text))


def run(db, company) -> dict:
    res = classify_ticket(db, company)
    db.commit()
    return res


def test_manual_avg_ticket_thresholds(db, make_company, seeded):
    for valor, esperado in [(60_000, "muito_alto"), (12_000, "alto"), (1_500, "medio"), (300, "baixo")]:
        c = make_company(name=f"T{valor}")
        db.add(ManualInformation(company_id=c.id, category="ticket", content="ticket", kind="relato",
                                 structured={"avg_ticket": valor}, active=True))
        db.commit()
        res = run(db, c)
        assert res["potential"] == esperado and res["matched_by"] == "manual"
        assert c.ticket_potential == esperado


def test_manual_beats_reference(db, make_company, seeded):
    c = make_company(name="Concessionária X", segment="Concessionárias de veículos")
    db.add(ManualInformation(company_id=c.id, category="ticket", content="t", kind="confirmada", is_verified=True,
                             structured={"avg_ticket": 500}, active=True))
    db.commit()
    assert run(db, c)["potential"] == "baixo"


def test_segment_name_reference(db, make_company, seeded):
    c = make_company(name="Auto Center", segment="Concessionárias de veículos")
    res = run(db, c)
    assert res["potential"] == "muito_alto" and res["matched_by"] == "segmento"
    assert res["reference_id"] == ref_id(db, "Concessionárias de veículos")


def test_cnae_prefix_uses_longest_match(db, make_company, seeded):
    c = make_company(name="Clínica do Sorriso")
    set_cnae(c, "8630504", "Atividade odontológica")
    res = run(db, c)
    assert res["matched_by"] == "cnae" and res["reference_id"] == ref_id(db, "Odontologia")
    assert res["potential"] == "medio"


def test_cnae_prefix_generic_clinic(db, make_company, seeded):
    c = make_company(name="Clínica Vida")
    set_cnae(c, "8630101")
    res = run(db, c)
    assert res["reference_id"] == ref_id(db, "Clínicas médicas")


def test_keyword_match_from_site_text_uses_fuzzy_match(db, make_company, seeded):
    c = make_company(name="Silva & Associados")
    page(db, c, "Somos um escritório de advocacia especializado em contratos empresariais.")
    db.commit()
    res = run(db, c)
    assert res["matched_by"] == "palavra_chave" and res["potential"] == "alto"
    assert res["reference_id"] == ref_id(db, "Advocacia")


def test_no_reference_is_indeterminate(db, make_company, seeded):
    c = make_company(name="Empresa Genérica")
    res = run(db, c)
    assert res["potential"] == "indeterminado" and res["reference_id"] is None
    assert c.ticket_potential == "indeterminado"


def test_consultive_terms_raise_one_level(db, make_company, seeded):
    c = make_company(name="Fábrica Sul")
    set_cnae(c, "2599399")  # indústria: alto
    page(db, c, "Fabricação sob medida. Solicite uma proposta e fale com um consultor para projetos.")
    db.commit()
    res = run(db, c)
    assert res["potential"] == "muito_alto"
    assert res["heuristica"]["consultivo"]


def test_retail_terms_lower_one_level(db, make_company, seeded):
    c = make_company(name="Cantina")
    set_cnae(c, "5611201")  # restaurantes: baixo
    page(db, c, "Cardápio completo com delivery e promoção de fim de semana.")
    db.commit()
    res = run(db, c)
    assert res["potential"] == "baixo" and res["heuristica"]["varejo"]


def test_heuristics_alone_without_reference(db, make_company, seeded):
    c = make_company(name="Grupo Alfa")
    page(db, c, "Orçamento sob medida e projetos corporativos. Fale com um consultor.")
    db.commit()
    res = run(db, c)
    assert res["potential"] == "medio" and res["matched_by"] is None


def test_single_heuristic_hit_does_not_adjust(db, make_company, seeded):
    c = make_company(name="Fábrica Norte")
    set_cnae(c, "2599399")
    page(db, c, "Peça um orçamento.")
    db.commit()
    assert run(db, c)["potential"] == "alto"


def test_public_prices_are_evidence_only(db, make_company, seeded):
    c = make_company(name="Academia Forte")
    set_cnae(c, "9313100")
    page(db, c, "Planos a partir de R$ 129,90 por mês. Plano anual R$ 1.290,00.")
    db.commit()
    res = run(db, c)
    assert res["potential"] == "baixo"  # preço não altera a classificação
    assert len(res["prices"]) == 2 and res["prices"][0]["valor"] == 129.90
    ev = db.scalars(select(Evidence).where(Evidence.company_id == c.id, Evidence.field == "preco_publico")).all()
    assert ev and ev[0].source_url == "https://x.com.br/"


def test_rewrite_is_idempotent(db, make_company, seeded):
    c = make_company(name="Consultoria Beta")
    set_cnae(c, "7020400")
    run(db, c)
    run(db, c)
    rows = db.scalars(select(Evidence).where(Evidence.company_id == c.id, Evidence.field == "ticket")).all()
    assert len(rows) == 1
    assert c.profile.ticket["potential"] == "alto"


def test_inactive_reference_is_ignored(db, make_company, seeded):
    db.execute(SegmentReference.__table__.update().values(active=False))
    db.commit()
    c = make_company(name="Imobiliária")
    set_cnae(c, "6821801")
    assert run(db, c)["potential"] == "indeterminado"


def test_segment_filled_from_reference_when_empty(db, make_company):
    from app.models import SegmentReference
    from app.services.ticket import classify_ticket
    db.add(SegmentReference(segment="Construção e incorporação", cnae_prefixes=["41"], keywords=[],
                            ticket_potential="muito_alto", active=True))
    c = make_company(name="Construtora X")
    c.profile.cadastral = {"cnae_principal": {"codigo": "4110700", "descricao": "Incorporação de empreendimentos"}}
    db.commit()
    classify_ticket(db, c)
    assert c.segment == "Construção e incorporação"
    c2 = make_company(name="Y", segment="Imobiliário")
    c2.profile.cadastral = {"cnae_principal": {"codigo": "4110700"}}
    db.commit()
    classify_ticket(db, c2)
    assert c2.segment == "Imobiliário"
