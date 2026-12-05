"""Sincronização de cases (apply_sheet_data sem rede), visibilidade da API de cases e execução sem configuração."""
import pytest

from app.models import Case, CaseMetric, CommercialArgument, IcpCriterion, SegmentReference, SheetSyncRun
from app.services.sheets_sync import (
    apply_sheet_data, sync_from_sheets, TAB_ARGUMENTS, TAB_CASES, TAB_ICP, TAB_METRICS, TAB_REFS,
)


def case_row(**over):
    row = {
        "ID do case": "CASE-001", "Nome do cliente (interno)": "Cliente Interno Ltda", "Nome público": "Cliente X",
        "Site": "https://cliente.test", "Segmento": "Educação online", "Subsegmento": "Idiomas",
        "Modelo de negócio": "B2C", "Produtos": "Cursos", "Ticket médio": "R$ 350,00", "Região": "Brasil",
        "Problema principal": "Leads sem qualificação", "Gargalo": "Sem medição por venda",
        "Objetivo": "Reduzir custo por venda", "Estratégia": "Qualificação no WhatsApp",
        "Soluções V4": "Mídia Paga; Criativos", "Canais": "Google Ads; Meta Ads", "Período": "jan/2025 a jun/2025",
        "Link de evidência": "https://evidencia.test/cs1", "Autorização de divulgação": "Sim",
        "Status": "ativo", "Última atualização": "01/12/2026",
    }
    row.update(over)
    return row


def metric_row(**over):
    row = {
        "Código do indicador": "MET-001", "ID do case": "CASE-001", "Nome do indicador": "CPL", "Categoria": "Aquisição",
        "Unidade": "R$", "Valor inicial": "85,00", "Valor final": "42,50", "Período inicial": "jan/2025",
        "Período final": "jun/2025", "Link de evidência": "https://evidencia.test/m1",
        "Autorização de divulgação": "Sim", "Status de validação": "Validado",
    }
    row.update(over)
    return row


@pytest.fixture
def base_tabs():
    return {TAB_CASES: [case_row()], TAB_METRICS: [metric_row()]}


def test_creates_case_and_metric_with_recomputed_changes(db, base_tabs):
    result = apply_sheet_data(db, base_tabs)
    db.commit()
    stats = result["tabs"]
    assert stats[TAB_CASES]["importados"] == 1 and stats[TAB_METRICS]["importados"] == 1
    assert not result["errors"]
    case = db.query(Case).one()
    assert case.disclosure_authorized is True and case.is_fictitious is False
    assert case.v4_solutions == ["Mídia Paga", "Criativos"]
    assert str(case.sheet_updated_at) == "2026-12-01"
    metric = db.query(CaseMetric).one()
    assert metric.pct_change == -50.0 and metric.abs_change == -42.5 and metric.case_id == case.id


def test_second_run_is_upsert_and_detects_changes(db, base_tabs):
    apply_sheet_data(db, base_tabs)
    db.commit()
    same = apply_sheet_data(db, base_tabs)
    db.commit()
    assert same["tabs"][TAB_CASES]["sem_alteracao"] == 1 and same["tabs"][TAB_CASES]["importados"] == 0
    changed = apply_sheet_data(db, {TAB_CASES: [case_row(**{"Objetivo": "Novo objetivo"})],
                                    TAB_METRICS: [metric_row(**{"Valor final": "40,00"})]})
    db.commit()
    assert changed["tabs"][TAB_CASES]["alterados"] == 1 and changed["tabs"][TAB_METRICS]["alterados"] == 1
    assert db.query(Case).one().objective == "Novo objetivo"
    assert db.query(CaseMetric).one().pct_change == pytest.approx(-52.94, abs=0.01)
    assert db.query(Case).count() == 1  # nada duplicado


def test_rows_without_id_or_name_are_not_imported(db):
    result = apply_sheet_data(db, {TAB_CASES: [case_row(**{"ID do case": ""}),
                                               case_row(**{"ID do case": "CASE-2", "Nome do cliente (interno)": ""})]})
    db.commit()
    assert result["tabs"][TAB_CASES]["erros"] == 2
    assert db.query(Case).count() == 0
    assert any("sem ID do case" in e for e in result["errors"])
    assert any("sem nome do cliente" in e for e in result["errors"])


def test_cases_missing_from_sheet_are_inactivated(db, base_tabs):
    apply_sheet_data(db, {TAB_CASES: [case_row(), case_row(**{"ID do case": "CASE-002",
                                                              "Nome do cliente (interno)": "Outro"})]})
    db.commit()
    result = apply_sheet_data(db, {TAB_CASES: [case_row()]})
    db.commit()
    assert result["tabs"][TAB_CASES]["inativados"] == 1
    assert db.query(Case).filter(Case.case_code == "CASE-002").one().status == "inativo"
    assert db.query(Case).filter(Case.case_code == "CASE-001").one().status == "ativo"


def test_empty_tab_does_not_mass_inactivate(db, base_tabs):
    apply_sheet_data(db, base_tabs)
    db.commit()
    result = apply_sheet_data(db, {TAB_CASES: []})
    db.commit()
    assert result["tabs"][TAB_CASES]["inativados"] == 0
    assert db.query(Case).one().status == "ativo"
    assert any("inativação ignorada por segurança" in w for w in result["warnings"])
    assert not result["errors"]


def test_metric_removed_from_sheet_is_marked_invalid(db, base_tabs):
    apply_sheet_data(db, {TAB_CASES: [case_row()], TAB_METRICS: [metric_row(), metric_row(**{
        "Código do indicador": "MET-002", "Nome do indicador": "Vendas", "Unidade": "un"})]})
    db.commit()
    result = apply_sheet_data(db, {TAB_CASES: [case_row()], TAB_METRICS: [metric_row()]})
    db.commit()
    assert result["tabs"][TAB_METRICS]["inativados"] == 1
    gone = db.query(CaseMetric).filter(CaseMetric.metric_code == "MET-002").one()
    assert gone.validation_status == "invalido" and "removido da planilha" in gone.validation_errors


def test_required_fields_and_invalid_values_are_counted_but_imported(db):
    row = case_row(**{"Modelo de negócio": "B2X", "Segmento": ""})
    result = apply_sheet_data(db, {TAB_CASES: [row]})
    db.commit()
    stats = result["tabs"][TAB_CASES]
    assert stats["importados"] == 1 and stats["invalidos"] == 1
    case = db.query(Case).one()
    assert any("Modelo de negócio" in e for e in case.validation_errors)
    assert any("Segmento" in e and "obrigatório" in e for e in case.validation_errors)


def test_fictitious_example_is_flagged(db):
    row = case_row(**{"ID do case": "CASE-EX", "Nome do cliente (interno)": "EXEMPLO FICTÍCIO — apagar (cliente A)",
                      "Autorização de divulgação": "Sim"})
    apply_sheet_data(db, {TAB_CASES: [row]})
    db.commit()
    case = db.query(Case).one()
    assert case.is_fictitious is True and case.disclosure_authorized is True


def test_authorization_no_means_false(db):
    apply_sheet_data(db, {TAB_CASES: [case_row(**{"Autorização de divulgação": "Não"})]})
    db.commit()
    assert db.query(Case).one().disclosure_authorized is False


def test_metric_divergence_with_sheet_calculated_columns_is_noted(db):
    metric = metric_row(**{"Variação % (calculada)": "-10", "Variação absoluta (calculada)": "-42,5"})
    apply_sheet_data(db, {TAB_CASES: [case_row()], TAB_METRICS: [metric]})
    db.commit()
    m = db.query(CaseMetric).one()
    assert m.pct_change == -50.0  # recalculado, não copiado
    assert any("planilha informa variação % (calculada) -10" in n for n in m.calc_notes)
    assert not any("absoluta" in n for n in m.calc_notes)  # valor igual ao recalculado não gera divergência


def test_metric_without_existing_case_is_rejected(db):
    result = apply_sheet_data(db, {TAB_METRICS: [metric_row(**{"ID do case": "NAO-EXISTE"})]})
    db.commit()
    assert result["tabs"][TAB_METRICS]["erros"] == 1 and db.query(CaseMetric).count() == 0


def test_validated_metric_without_evidence_is_invalid(db):
    apply_sheet_data(db, {TAB_CASES: [case_row()], TAB_METRICS: [metric_row(**{"Link de evidência": ""})]})
    db.commit()
    m = db.query(CaseMetric).one()
    assert "validado sem link de evidência" in m.validation_errors


def test_pt_br_numbers_are_parsed(db):
    apply_sheet_data(db, {TAB_CASES: [case_row()], TAB_METRICS: [metric_row(**{
        "Valor inicial": "1.234,56", "Valor final": "2.000"})]})
    db.commit()
    m = db.query(CaseMetric).one()
    assert m.initial_value == pytest.approx(1234.56) and m.final_value == pytest.approx(2000.0)


def test_invalid_number_is_reported(db):
    apply_sheet_data(db, {TAB_CASES: [case_row()], TAB_METRICS: [metric_row(**{"Valor inicial": "n/d x"})]})
    db.commit()
    m = db.query(CaseMetric).one()
    assert any("Valor inicial" in e for e in m.validation_errors)


def test_arguments_icp_and_references_upsert_and_inactivation(db):
    tabs = {
        TAB_ARGUMENTS: [{"Código": "ARG-1", "Gatilho": "Vende pelo WhatsApp", "Status": "ativo"},
                        {"Código": "ARG-2", "Gatilho": "Sem CRM", "Status": "ativo"}],
        TAB_ICP: [{"Critério": "Faturamento acima de R$ 100 mil/mês", "Condição": "faturamento > 100000",
                   "Peso": "2,5", "Eliminatório": "Não", "Status": "ativo"}],
        TAB_REFS: [{"Segmento": "Educação online", "Modelo de negócio": "B2C", "Potencial de ticket": "Alto",
                    "Palavras-chave": "curso; idiomas", "Prefixos CNAE": "8599", "Ticket mínimo": "100",
                    "Ticket máximo": "1.500,00", "Status": "ativo"}],
    }
    first = apply_sheet_data(db, tabs)
    db.commit()
    assert first["tabs"][TAB_ARGUMENTS]["importados"] == 2
    assert first["tabs"][TAB_ICP]["importados"] == 1 and first["tabs"][TAB_REFS]["importados"] == 1
    ref = db.query(SegmentReference).one()
    assert ref.keywords == ["curso", "idiomas"] and ref.cnae_prefixes == ["8599"] and ref.source == "planilha"
    assert ref.ticket_max == pytest.approx(1500.0) and ref.active is True
    icp = db.query(IcpCriterion).one()
    assert icp.weight == pytest.approx(2.5) and icp.eliminatory is False

    second = apply_sheet_data(db, {TAB_ARGUMENTS: [{"Código": "ARG-1", "Gatilho": "Vende pelo WhatsApp",
                                                    "Status": "ativo"}]})
    db.commit()
    assert second["tabs"][TAB_ARGUMENTS]["inativados"] == 1
    assert db.query(CommercialArgument).filter(CommercialArgument.code == "ARG-2").one().status == "inativo"
    assert f"{TAB_ICP}: aba ausente; nada foi alterado" in second["warnings"]
    assert db.query(IcpCriterion).one().status == "ativo"


def test_missing_required_header_skips_tab_without_inactivating(db, base_tabs):
    apply_sheet_data(db, base_tabs)
    db.commit()
    broken = {TAB_CASES: [{"Nome do cliente (interno)": "X"}]}  # coluna ID do case ausente
    result = apply_sheet_data(db, broken)
    db.commit()
    assert any("colunas obrigatórias ausentes" in e for e in result["errors"])
    assert db.query(Case).one().status == "ativo"


def test_missing_tab_is_reported_and_ignored(db, base_tabs):
    apply_sheet_data(db, base_tabs)
    db.commit()
    result = apply_sheet_data(db, {})
    db.commit()
    assert any("aba ausente" in w for w in result["warnings"])
    assert db.query(Case).one().status == "ativo"


def test_sync_without_configuration_registers_nao_configurado(db):
    run = sync_from_sheets(db, triggered_by="teste")
    db.commit()
    assert isinstance(run, SheetSyncRun)
    assert run.status == "nao_configurado" and "Google Sheets não configurado" in run.errors[0]
    assert run.finished_at is not None


# ------------------------------------------------------------------ API: visibilidade
def _seed_visibility(db):
    apply_sheet_data(db, {
        TAB_CASES: [case_row(), case_row(**{"ID do case": "CASE-NAO", "Nome do cliente (interno)": "Sem autorização",
                                            "Autorização de divulgação": "Não"}),
                    case_row(**{"ID do case": "CASE-FIC", "Nome do cliente (interno)": "EXEMPLO FICTÍCIO — apagar",
                                "Autorização de divulgação": "Sim"})],
        TAB_METRICS: [metric_row(), metric_row(**{"Código do indicador": "MET-PRIV", "Autorização de divulgação": "Não",
                                                  "Status de validação": "Pendente"})],
    })
    db.commit()


def test_operator_sees_only_authorized_active_cases_without_internal_name(db, operator_client):
    _seed_visibility(db)
    listed = operator_client.get("/api/cases").json()
    assert [c["case_code"] for c in listed] == ["CASE-001"]
    case = listed[0]
    assert "client_name" not in case and case["public_name"] == "Cliente X"
    assert [m["metric_code"] for m in case["metrics"]] == ["MET-001"]
    assert "validation_errors" not in case["metrics"][0] and "calc_notes" not in case["metrics"][0]
    assert case["metrics"][0]["text"] == "CPL: R$ 85,00 → R$ 42,50 (redução de 50,0%) entre jan/2025 e jun/2025"
    assert operator_client.get("/api/cases/1").status_code == 200
    unauthorized = db.query(Case).filter(Case.case_code == "CASE-NAO").one()
    assert operator_client.get(f"/api/cases/{unauthorized.id}").status_code == 404


def test_admin_sees_everything_including_validation_errors(db, admin_client):
    _seed_visibility(db)
    listed = admin_client.get("/api/cases").json()
    assert {c["case_code"] for c in listed} == {"CASE-001", "CASE-NAO", "CASE-FIC"}
    case = next(c for c in listed if c["case_code"] == "CASE-001")
    assert case["client_name"] == "Cliente Interno Ltda"
    assert "validation_errors" in case and "calc_notes" in case["metrics"][0]
    assert {m["metric_code"] for m in case["metrics"]} == {"MET-001", "MET-PRIV"}


def test_operator_cannot_sync_or_read_sync_runs(operator_client):
    assert operator_client.post("/api/cases/sync").status_code == 403
    assert operator_client.get("/api/cases/sync-runs").status_code == 403
    assert operator_client.get("/api/arguments").status_code == 403


def test_admin_sync_without_configuration_returns_status(admin_client):
    r = admin_client.post("/api/cases/sync")
    assert r.status_code == 200 and r.json()["status"] == "nao_configurado"
    runs = admin_client.get("/api/cases/sync-runs").json()
    assert runs and runs[0]["status"] == "nao_configurado"


def test_operator_can_download_template(operator_client):
    from app.api.cases import TEMPLATE_PATH
    if not TEMPLATE_PATH.is_file():
        pytest.skip("template não gerado")
    r = operator_client.get("/api/cases/template")
    assert r.status_code == 200 and r.content[:2] == b"PK"
