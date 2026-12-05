"""Qualificação financeira: MEI, ME, EPP, DEMAIS, inativa, manual verificado, conflito, sinais fracos."""
from datetime import date

import pytest
from sqlalchemy import select

from app.models import Company, Evidence, ManualInformation
from app.services.financial import classify_financial
from app.services.settings_store import set_setting


def cad(**over) -> dict:
    base = {"cnpj": "11222333000181", "razao_social": "X LTDA", "situacao_cadastral": "ATIVA", "porte": "DEMAIS",
            "opcao_mei": False, "opcao_simples": False, "capital_social": 50_000.0,
            "data_inicio_atividade": "2015-01-01", "qsa_count": 2}
    return base | over


@pytest.fixture
def empresa(make_company, db):
    def _make(cadastral: dict | None, **kw) -> Company:
        c = make_company(name="Empresa Teste", cnpj=(cadastral or {}).get("cnpj"), **kw)
        if cadastral is not None:
            c.profile.cadastral = cadastral
        db.commit()
        return c
    return _make


def manual(db, company: Company, *, revenue: float | None = None, verified: bool = False, kind: str = "relato",
           category: str = "faturamento", **structured) -> None:
    data = structured | ({"monthly_revenue": revenue} if revenue is not None else {})
    db.add(ManualInformation(company_id=company.id, category=category, content="informação de teste", kind=kind,
                             structured=data, is_verified=verified, active=True, classification="interno"))
    db.commit()


def run(db, company: Company) -> dict:
    res = classify_financial(db, company)
    db.commit()
    return res


def test_mei_is_confirmed_ineligible(db, empresa):
    c = empresa(cad(opcao_mei=True, porte="MEI"))
    res = run(db, c)
    assert res["status"] == "inelegivel_confirmado" and c.financial_status == "inelegivel_confirmado"
    assert any("MEI" in r for r in res["reasons"])
    assert c.revenue_confirmed is False  # regulatório não é faturamento confirmado


def test_mei_policy_is_configurable(db, empresa):
    set_setting(db, "qualification.mei_policy", "provavelmente_inelegivel")
    db.commit()
    assert run(db, empresa(cad(opcao_mei=True, porte="MEI")))["status"] == "provavelmente_inelegivel"


def test_me_is_probably_ineligible(db, empresa):
    assert run(db, empresa(cad(porte="ME", capital_social=10_000.0)))["status"] == "provavelmente_inelegivel"


def test_epp_is_indeterminate(db, empresa):
    assert run(db, empresa(cad(porte="EPP")))["status"] == "indeterminado"


def test_demais_is_probably_eligible(db, empresa):
    c = empresa(cad(porte="DEMAIS"))
    assert run(db, c)["status"] == "provavelmente_elegivel"
    assert c.financial_status == "provavelmente_elegivel" and c.revenue_confirmed is False


@pytest.mark.parametrize("sit", ["BAIXADA", "INAPTA", "SUSPENSA"])
def test_inactive_company_is_confirmed_ineligible(db, empresa, sit):
    assert run(db, empresa(cad(porte="DEMAIS", situacao_cadastral=sit)))["status"] == "inelegivel_confirmado"


def test_no_data_is_indeterminate(db, make_company):
    c = make_company(name="Sem dados")
    res = run(db, c)
    assert res["status"] == "indeterminado" and "sem CNPJ identificado" in " ".join(res["reasons"])


def test_manual_verified_revenue_wins_over_automatic(db, empresa):
    c = empresa(cad(porte="ME"))
    manual(db, c, revenue=300_000, verified=True, kind="confirmada")
    res = run(db, c)
    assert res["status"] == "elegivel_confirmado" and c.revenue_confirmed is True
    assert res["manual_revenue"] == 300_000


def test_manual_verified_below_minimum_is_confirmed_ineligible(db, empresa):
    c = empresa(cad(porte="DEMAIS"))
    manual(db, c, revenue=50_000, verified=True, kind="confirmada")
    assert run(db, c)["status"] == "inelegivel_confirmado"


def test_manual_verified_overrides_mei_and_conflict_is_recorded(db, empresa):
    c = empresa(cad(opcao_mei=True, porte="MEI"))
    manual(db, c, revenue=400_000, verified=True, kind="confirmada")
    res = run(db, c)
    assert res["status"] == "elegivel_confirmado"
    conflitos = db.scalars(select(Evidence).where(Evidence.company_id == c.id,
                                                  Evidence.field == "conflito:faturamento")).all()
    assert len(conflitos) == 1 and conflitos[0].value["manual_confirmado"] is True


def test_unverified_relato_does_not_override_regulatory(db, empresa):
    c = empresa(cad(opcao_mei=True, porte="MEI"))
    manual(db, c, revenue=300_000, verified=False, kind="relato")
    res = run(db, c)
    assert res["status"] == "inelegivel_confirmado"  # relato não confirmado não vence o teto legal do MEI
    assert db.scalar(select(Evidence.id).where(Evidence.company_id == c.id,
                                               Evidence.field == "conflito:faturamento")) is not None


def test_unverified_relato_sets_probable_status_without_regulatory_conflict(db, empresa):
    c = empresa(cad(porte="DEMAIS"))
    manual(db, c, revenue=20_000, verified=False, kind="estimativa")
    assert run(db, c)["status"] == "provavelmente_inelegivel"


def test_me_with_capital_and_age_is_raised_to_indeterminate(db, empresa):
    c = empresa(cad(porte="ME", capital_social=2_000_000.0, data_inicio_atividade="2010-01-01"))
    res = run(db, c)
    assert res["status"] == "indeterminado"
    assert res["signals"]["capital_social"] == 2_000_000.0 and res["signals"]["idade_anos"] >= 5


def test_capital_alone_never_decides(db, empresa):
    c = empresa(cad(porte="ME", capital_social=5_000_000.0, data_inicio_atividade=date.today().isoformat()))
    assert run(db, c)["status"] == "provavelmente_inelegivel"  # idade insuficiente: capital sozinho não basta


def test_group_with_other_branches_raises_me(db, make_company, empresa):
    base = "11222333"
    make_company(name="Filial outra", cnpj=base + "0002" + "00")
    c = empresa(cad(porte="ME", cnpj=base + "0001" + "81"))
    res = run(db, c)
    assert res["status"] == "indeterminado" and res["signals"]["filiais_conhecidas"] >= 1


def test_evidence_is_rewritten_idempotently(db, empresa):
    c = empresa(cad(porte="DEMAIS"))
    run(db, c)
    run(db, c)
    n = db.scalar(select(Evidence.id).where(Evidence.company_id == c.id, Evidence.field == "faturamento"))
    rows = db.scalars(select(Evidence).where(Evidence.company_id == c.id, Evidence.field == "faturamento")).all()
    assert n is not None and len(rows) == 1


def test_status_history_is_written(db, empresa):
    from app.models import CompanyStatusHistory
    c = empresa(cad(porte="ME"))
    run(db, c)
    h = db.scalars(select(CompanyStatusHistory).where(CompanyStatusHistory.company_id == c.id,
                                                      CompanyStatusHistory.field == "financial_status")).all()
    assert h and h[-1].new_value == "provavelmente_inelegivel"


@pytest.mark.parametrize("code,nature", [("3999", "Associação Privada"), ("3069", "Fundação Privada"),
                                         ("1031", "Órgão Público do Poder Executivo Municipal"),
                                         ("5002", "Organização Internacional")])
def test_excluded_legal_nature_is_confirmed_ineligible(db, empresa, code, nature):
    res = run(db, empresa(cad(porte="DEMAIS", codigo_natureza_juridica=code, natureza_juridica=nature)))
    assert res["status"] == "inelegivel_confirmado"
    assert any("natureza jurídica fora do ICP" in r for r in res["reasons"])


def test_legal_nature_detected_from_text_when_code_missing(db, empresa):
    res = run(db, empresa(cad(porte="DEMAIS", natureza_juridica="Associação Privada")))
    assert res["status"] == "inelegivel_confirmado"
    res = run(db, empresa(cad(porte="DEMAIS", natureza_juridica="399-9 - Associação Privada")))
    assert res["status"] == "inelegivel_confirmado"


def test_business_legal_nature_is_not_excluded(db, empresa):
    res = run(db, empresa(cad(porte="DEMAIS", codigo_natureza_juridica="2062",
                              natureza_juridica="Sociedade Empresária Limitada")))
    assert res["status"] == "provavelmente_elegivel"


def test_excluded_legal_nature_wins_over_manual_verified_revenue(db, empresa):
    c = empresa(cad(porte="DEMAIS", codigo_natureza_juridica="3999", natureza_juridica="Associação Privada"))
    manual(db, c, revenue=900_000, verified=True, kind="confirmada")
    assert run(db, c)["status"] == "inelegivel_confirmado"


def test_legal_nature_exclusion_is_configurable(db, empresa):
    set_setting(db, "qualification.excluded_legal_nature_groups", ["1"])
    set_setting(db, "qualification.excluded_legal_nature_codes", ["2011"])
    db.commit()
    assert run(db, empresa(cad(codigo_natureza_juridica="3999")))["status"] == "provavelmente_elegivel"
    assert run(db, empresa(cad(codigo_natureza_juridica="2011", natureza_juridica="Empresa Pública")))["status"] \
        == "inelegivel_confirmado"
