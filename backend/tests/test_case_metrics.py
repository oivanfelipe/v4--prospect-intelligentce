"""Variações de indicadores de cases: crescimento, redução, p.p., zero, numerador/denominador, custo, período."""
import pytest

from app.services.case_metrics import compute_changes, format_br, format_metric_for_context, parse_br_number


def test_growth_absolute_and_percent():
    c = compute_changes({"name": "Vendas", "unit": "un", "initial_value": 100, "final_value": 150})
    assert c["abs_change"] == 50 and c["pct_change"] == 50.0 and c["pp_change"] is None
    assert c["direction"] == "aumento_e_melhora" and c["improved"] is True and c["calc_notes"] == []


def test_cost_reduction_is_improvement():
    c = compute_changes({"name": "CPL", "unit": "R$", "initial_value": 85, "final_value": 42.5,
                         "initial_period": "jan/2025", "final_period": "jun/2025"})
    assert c["direction"] == "reducao_e_melhora" and c["improved"] is True
    assert c["pct_change"] == -50.0 and c["abs_change"] == -42.5
    assert c["calc_notes"] == []


@pytest.mark.parametrize("name", ["Custo por venda", "CAC", "Churn mensal", "Taxa de abandono de carrinho",
                                  "Ciclo comercial", "CPC médio", "Custo por MQL"])
def test_cost_metrics_detected_by_name(name):
    assert compute_changes({"name": name, "unit": "R$", "initial_value": 10, "final_value": 20})["direction"] \
        == "reducao_e_melhora"


def test_cost_increase_is_not_improvement():
    c = compute_changes({"name": "CPA", "unit": "R$", "initial_value": 50, "final_value": 80})
    assert c["improved"] is False and c["pct_change"] == 60.0


def test_rate_percentage_points_and_relative_note():
    c = compute_changes({"name": "Taxa de MQL", "unit": "%", "initial_value": 12, "final_value": 18})
    assert c["pp_change"] == 6.0 and c["pct_change"] == 50.0 and c["improved"] is True
    assert any("variação relativa da taxa" in n for n in c["calc_notes"])


def test_rate_recomputed_from_numerator_and_denominator_with_divergence_note():
    c = compute_changes({"name": "Taxa de MQL", "unit": "%", "initial_value": 15, "final_value": None,
                         "initial_numerator": 120, "initial_denominator": 1000,
                         "final_numerator": 180, "final_denominator": 1000})
    assert c["initial_used"] == pytest.approx(12.0) and c["final_used"] == pytest.approx(18.0)
    assert c["pp_change"] == pytest.approx(6.0)
    assert any("divergência na taxa inicial" in n for n in c["calc_notes"])


def test_rate_within_tolerance_has_no_divergence_note():
    c = compute_changes({"name": "Taxa", "unit": "%", "initial_value": 12.3, "initial_numerator": 123,
                         "initial_denominator": 1000, "final_value": 18, "final_numerator": 18,
                         "final_denominator": 100})
    assert not any("divergência" in n for n in c["calc_notes"])


def test_rate_denominator_zero_is_undefined():
    c = compute_changes({"name": "Taxa", "unit": "%", "initial_numerator": 5, "initial_denominator": 0,
                         "final_value": 10})
    assert c["initial_used"] is None and c["pp_change"] is None
    assert "denominador inicial zero: taxa inicial indefinida" in c["calc_notes"]
    assert "valor inicial ausente: variação não calculada" in c["calc_notes"]


def test_initial_zero_gives_undefined_percent_with_exact_note():
    c = compute_changes({"name": "Vendas", "unit": "un", "initial_value": 0, "final_value": 10})
    assert c["abs_change"] == 10 and c["pct_change"] is None
    assert "variação percentual indefinida (valor inicial zero)" in c["calc_notes"]


def test_missing_values_are_none_with_notes():
    c = compute_changes({"name": "Vendas", "unit": "un", "initial_value": None, "final_value": 10})
    assert c["abs_change"] is None and c["pct_change"] is None and c["pp_change"] is None
    assert "valor inicial ausente: variação não calculada" in c["calc_notes"]
    c2 = compute_changes({"name": "Vendas", "unit": "un", "initial_value": 5, "final_value": None})
    assert "valor final ausente: variação não calculada" in c2["calc_notes"]


def test_incompatible_periods_add_caveat():
    c = compute_changes({"name": "Leads", "unit": "un", "initial_value": 10, "final_value": 20,
                         "initial_period": "jan/2025", "final_period": "T1/2025"})
    assert any("durações diferentes (1 vs 3 meses)" in n for n in c["calc_notes"])
    same = compute_changes({"name": "Leads", "unit": "un", "initial_value": 10, "final_value": 20,
                            "initial_period": "jan/2025", "final_period": "jun/2025"})
    assert not any("durações" in n for n in same["calc_notes"])


def test_explicit_direction_overrides_name():
    c = compute_changes({"name": "Indicador qualquer", "unit": "un", "direction": "reducao_e_melhora",
                         "initial_value": 10, "final_value": 5})
    assert c["improved"] is True


def test_format_cost_metric_exact_sentence():
    txt = format_metric_for_context({"name": "CPL", "unit": "R$", "initial_value": 85, "final_value": 42.5,
                                     "initial_period": "jan/2025", "final_period": "jun/2025"})
    assert txt == "CPL: R$ 85,00 → R$ 42,50 (redução de 50,0%) entre jan/2025 e jun/2025"


def test_format_rate_pp_exact_sentence():
    txt = format_metric_for_context({"name": "Taxa de MQL", "unit": "%", "initial_value": 12, "final_value": 18})
    assert txt == "Taxa de MQL: 12,0% → 18,0% (+6,0 p.p.)"


def test_format_growth_and_zero_initial():
    assert format_metric_for_context({"name": "Vendas", "unit": "un", "initial_value": 40, "final_value": 65,
                                      "initial_period": "jan/2025", "final_period": "jun/2025"}) \
        == "Vendas: 40 un → 65 un (crescimento de 62,5%) entre jan/2025 e jun/2025"
    assert "variação percentual indefinida" in format_metric_for_context(
        {"name": "Leads", "unit": "un", "initial_value": 0, "final_value": 3})


def test_format_missing_values():
    assert format_metric_for_context({"name": "CPL", "unit": "R$", "initial_value": None, "final_value": 3}) \
        == "CPL: indisponível → R$ 3,00 (variação indisponível)"


@pytest.mark.parametrize("raw,expected", [
    ("1.234,56", 1234.56), ("12,5%", 12.5), ("R$ 85,00", 85.0), ("1.234", 1234.0), ("12.5", 12.5),
    ("-3,2", -3.2), (7, 7.0), ("", None), (None, None), ("abc", None), (True, None),
])
def test_parse_br_number(raw, expected):
    assert parse_br_number(raw) == expected


def test_format_br():
    assert format_br(1234.5, 2) == "1.234,50" and format_br(-6, 1) == "-6,0"
