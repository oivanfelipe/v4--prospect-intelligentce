"""Deduplicação: regras de match, candidatos, registro idempotente e fusão de empresas."""
import pytest
from sqlalchemy import select

from app.models import (
    CnpjCandidate,
    CompanyAddress,
    CompanyContact,
    CompanyIdentifier,
    DuplicateCandidate,
    Evidence,
    ManualInformation,
)
from app.services import dedup


@pytest.fixture(autouse=True)
def _scoring_stub(monkeypatch):
    import importlib.util
    import sys
    import types

    if importlib.util.find_spec("app.services.scoring") is None:
        mod = types.ModuleType("app.services.scoring")
        mod.recompute_scores = lambda *a, **k: None
        monkeypatch.setitem(sys.modules, "app.services.scoring", mod)
        import app.services as pkg
        monkeypatch.setattr(pkg, "scoring", mod, raising=False)
    else:
        monkeypatch.setattr("app.services.scoring.recompute_scores", lambda *a, **k: None, raising=False)


def _norm(**kw):
    """Linha normalizada mínima (formato de importer.normalize_row)."""
    base = {"name": None, "legal_name": None, "cnpj": None, "domain": None, "phone": None, "phones": [],
            "city": None, "state": None}
    base.update(kw)
    if base["phone"] and not base["phones"]:
        base["phones"] = [base["phone"]]
    return base


def test_cnpj_equal_is_certain_match(db, make_company):
    existing = make_company(name="Padaria Antiga", cnpj="19131243000197")
    found, candidates = dedup.find_existing(db, _norm(name="Outro Nome", cnpj="19131243000197"))
    assert found.id == existing.id
    assert candidates == []


def test_same_domain_compatible_names_merge(db, make_company):
    existing = make_company(name="Padaria São João", domain="padariasaojoao.com.br")
    found, _ = dedup.find_existing(db, _norm(name="Padaria São João Centro", domain="padariasaojoao.com.br"))
    assert found.id == existing.id


def test_same_domain_without_name_on_one_side_merges(db, make_company):
    existing = make_company(name="Clínica Vida", domain="clinicavida.com.br")
    found, _ = dedup.find_existing(db, _norm(domain="clinicavida.com.br"))
    assert found.id == existing.id


def test_same_domain_incompatible_names_is_candidate_not_merge(db, make_company):
    existing = make_company(name="Acme Engenharia", domain="acme.com.br")
    found, candidates = dedup.find_existing(db, _norm(name="Zeta Logistica", domain="acme.com.br"))
    assert found is None
    assert [c.id for c, _, _ in candidates] == [existing.id]
    assert "nomes diferentes" in candidates[0][2]


def test_same_domain_different_valid_cnpjs_never_merge(db, make_company):
    make_company(name="Acme", domain="acme.com.br", cnpj="19131243000197")
    found, candidates = dedup.find_existing(db, _norm(name="Acme", domain="acme.com.br", cnpj="11222333000181"))
    assert found is None
    assert "CNPJs diferentes" in candidates[0][2]


def test_shared_phone_alone_never_merges(db, make_company):
    existing = make_company(name="Padaria Um", phone="5511987654321")
    found, candidates = dedup.find_existing(db, _norm(name="Mercado Dois", phone="5511987654321"))
    assert found is None
    assert candidates[0][0].id == existing.id
    assert candidates[0][2] == ["telefone compartilhado"]


def test_very_similar_name_same_city_is_candidate(db, make_company):
    existing = make_company(name="Padaria Estrela", city="Campinas")
    found, candidates = dedup.find_existing(db, _norm(name="Padaria Estrela Ltda", city="Campinas"))
    assert found is None
    assert candidates[0][0].id == existing.id
    assert {"nome muito semelhante", "mesma cidade"} <= set(candidates[0][2])


def test_ambiguous_domain_matches_do_not_merge(db, make_company):
    make_company(name="Padaria Sol", domain="padaria.com.br")
    make_company(name="Padaria Sol Filial", domain="padaria.com.br")
    found, candidates = dedup.find_existing(db, _norm(name="Padaria Sol Nova", domain="padaria.com.br"))
    assert found is None
    assert len(candidates) == 2
    assert all("ambíguo: mais de uma empresa com o mesmo domínio" in r for _, _, r in candidates)


def test_register_candidates_orders_pair_and_is_idempotent(db, make_company):
    a = make_company(name="Empresa A")
    b = make_company(name="Empresa B")
    created = dedup.register_candidates(db, b, [(a, 0.5, ["telefone compartilhado"])])
    again = dedup.register_candidates(db, a, [(b, 0.5, ["telefone compartilhado"])])
    db.commit()
    rows = db.scalars(select(DuplicateCandidate)).all()
    assert created == 1 and again == 0 and len(rows) == 1
    assert rows[0].company_a_id == min(a.id, b.id) and rows[0].company_b_id == max(a.id, b.id)
    assert rows[0].status == "pendente"


def test_merge_moves_children_fills_empty_fields_and_marks_drop(db, make_company, admin_user):
    keep = make_company(name="Padaria São João", domain="padariasaojoao.com.br", phone="5511987654321")
    drop = make_company(name="Padaria SJ", legal_name="Padaria São João Ltda", phone="5511987654321",
                        segment="Alimentação", domain="padariasaojoao.com.br", cnpj="19131243000197")
    db.add(CompanyIdentifier(company_id=keep.id, kind="phone", value="5511987654321", is_primary=True))
    db.add(CompanyIdentifier(company_id=drop.id, kind="phone", value="5511987654321"))  # conflito de unicidade
    db.add(CompanyIdentifier(company_id=drop.id, kind="email", value="contato@padaria.com.br"))
    db.add(CompanyContact(company_id=drop.id, name="Maria"))
    db.add(CompanyAddress(company_id=drop.id, city="Campinas"))
    db.add(ManualInformation(company_id=drop.id, category="faturamento", content="x", structured={}))
    db.add(Evidence(company_id=drop.id, stage="import", field="nome", value="Padaria SJ", source_type="lista"))
    db.add(CnpjCandidate(company_id=drop.id, cnpj="19131243000197", status="candidato"))
    db.flush()
    other = make_company(name="Mercado X")
    db.add(DuplicateCandidate(company_a_id=min(drop.id, other.id), company_b_id=max(drop.id, other.id),
                              similarity=0.5, reasons=["telefone compartilhado"]))
    db.commit()

    dedup.merge_companies(db, keep, drop, admin_user)
    db.commit()

    assert drop.merged_into_id == keep.id
    assert keep.legal_name == "Padaria São João Ltda" and keep.segment == "Alimentação"
    assert keep.name == "Padaria São João"  # nome de keep preservado
    assert keep.cnpj == "19131243000197"  # campo vazio preenchido a partir do drop
    phones = db.scalars(select(CompanyIdentifier).where(CompanyIdentifier.company_id == keep.id,
                                                        CompanyIdentifier.kind == "phone")).all()
    assert len(phones) == 1  # conflito descartado, não duplicado
    assert db.scalar(select(CompanyIdentifier.id).where(CompanyIdentifier.company_id == keep.id,
                                                       CompanyIdentifier.kind == "email")) is not None
    for model in (CompanyContact, CompanyAddress, ManualInformation, Evidence, CnpjCandidate):
        assert db.scalar(select(model.company_id).where(model.company_id == keep.id).limit(1)) == keep.id
        assert db.scalar(select(model).where(model.company_id == drop.id).limit(1)) is None
    pairs = db.scalars(select(DuplicateCandidate).where(
        (DuplicateCandidate.company_a_id == other.id) | (DuplicateCandidate.company_b_id == other.id))).all()
    assert len(pairs) == 1 and pairs[0].status == "pendente"  # par com outra empresa é reapontado, não perdido
    assert {pairs[0].company_a_id, pairs[0].company_b_id} == {keep.id, other.id}
    assert db.scalar(select(DuplicateCandidate.id).where(DuplicateCandidate.company_a_id == drop.id)) is None
    assert db.scalar(select(DuplicateCandidate.id).where(DuplicateCandidate.company_b_id == drop.id)) is None


def test_merge_pair_between_both_is_marked_merged(db, make_company, admin_user):
    keep = make_company(name="Acme Ltda")
    drop = make_company(name="Acme")
    db.add(DuplicateCandidate(company_a_id=min(keep.id, drop.id), company_b_id=max(keep.id, drop.id),
                              similarity=0.9, reasons=["mesmo domínio"]))
    db.commit()
    dedup.merge_companies(db, keep, drop, admin_user)
    db.commit()
    assert db.scalar(select(DuplicateCandidate.status)) == "mesclada"


def test_merge_refuses_different_valid_cnpjs(db, make_company, admin_user):
    keep = make_company(name="Acme", cnpj="19131243000197")
    drop = make_company(name="Acme 2", cnpj="11222333000181")
    with pytest.raises(ValueError, match="CNPJs válidos diferentes"):
        dedup.merge_companies(db, keep, drop, admin_user)
    assert drop.merged_into_id is None
