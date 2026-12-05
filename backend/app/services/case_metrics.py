"""Cálculo determinístico de variações de indicadores de cases e formatação para contexto.

Nunca copiar variação da planilha: tudo é recalculado aqui. Divergências são anotadas em calc_notes.
"""
from __future__ import annotations

import re
from typing import Any

from app.services.knowledge import strip_accents

LOWER_IS_BETTER_TOKENS = {"cpl", "cpa", "cac", "cpc", "churn", "abandono", "ciclo"}
LOWER_IS_BETTER_PHRASES = ("custo por",)
RATE_DIVERGENCE_PP = 0.5
_PERIOD_MONTHS = {"jan": 1, "fev": 1, "mar": 1, "abr": 1, "mai": 1, "jun": 1, "jul": 1, "ago": 1, "set": 1,
                  "out": 1, "nov": 1, "dez": 1}


# ------------------------------------------------------------------ números pt-BR
def parse_br_number(value: Any) -> float | None:
    """Converte número em texto pt-BR ('1.234,56', '12,5%', 'R$ 85,00') ou numérico. None se vazio/inválido."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    s = re.sub(r"[^\d,.\-]", "", s)  # remove R$, %, x, espaços, letras
    if not s or s in {"-", ",", "."}:
        return None
    negative = s.startswith("-")
    s = s.lstrip("-")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    elif s.count(".") == 1 and len(s.split(".")[1]) == 3:
        s = s.replace(".", "")  # '1.234' lido como milhar (pt-BR)
    try:
        number = float(s)
    except ValueError:
        return None
    return -number if negative else number


def format_br(value: float, decimals: int = 2) -> str:
    """1234.5 -> '1.234,50'."""
    raw = f"{value:,.{decimals}f}"
    return raw.replace(",", "§").replace(".", ",").replace("§", ".")


def _num(value: Any) -> float | None:
    return parse_br_number(value)


# ------------------------------------------------------------------ direção e períodos
def _norm(text_: str) -> str:
    return strip_accents(text_ or "").lower()


def is_lower_better(metric: dict[str, Any]) -> bool:
    """CPL, CPA, CAC, CPC, custo por X, churn, abandono de carrinho e ciclo comercial: redução é melhora."""
    direction = metric.get("direction")
    if direction == "reducao_e_melhora":
        return True
    if direction == "aumento_e_melhora":
        return False
    name = _norm(str(metric.get("name") or ""))
    tokens = set(re.findall(r"[a-z0-9]+", name))
    return bool(tokens & LOWER_IS_BETTER_TOKENS) or any(p in name for p in LOWER_IS_BETTER_PHRASES)


def period_months(period: str | None) -> int | None:
    """Duração em meses: 'jan/2025' = 1, 'T1/2025' ou 'Q1/2025' = 3, 'S1/2025' = 6, '2025' = 12."""
    if not period:
        return None
    p = _norm(str(period)).strip().replace(" ", "")
    if re.fullmatch(r"(jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-z]*\.?/\d{4}", p):
        return 1
    if re.fullmatch(r"(t|q)[1-4]/\d{4}", p):
        return 3
    if re.fullmatch(r"s[12]/\d{4}", p):
        return 6
    if re.fullmatch(r"\d{4}", p):
        return 12
    return None


def _rate(num: float | None, den: float | None, given: float | None, label: str, notes: list[str]) -> float | None:
    """Taxa em %: recalcula por numerador/denominador quando fornecidos; anota divergência > 0,5 p.p."""
    if num is None or den is None:
        return given
    if den == 0:
        notes.append(f"denominador {label} zero: taxa {label} indefinida")
        return None
    calc = num / den * 100
    if given is not None and abs(given - calc) > RATE_DIVERGENCE_PP:
        notes.append(f"divergência na taxa {label}: informado {format_br(given, 1)}%, calculado "
                     f"{format_br(calc, 1)}% a partir de numerador/denominador; usado o calculado")
    return calc


# ------------------------------------------------------------------ cálculo
def compute_changes(m: dict[str, Any]) -> dict[str, Any]:
    """Variações de um indicador: abs_change, pct_change, pp_change, direction, improved, calc_notes.

    Entrada: dict com name, unit, initial_value, final_value, initial_numerator, initial_denominator,
    final_numerator, final_denominator, initial_period, final_period e, opcionalmente, direction.
    Valores podem vir como número ou texto pt-BR.
    """
    notes: list[str] = []
    unit = str(m.get("unit") or "").strip()
    i_num, i_den = _num(m.get("initial_numerator")), _num(m.get("initial_denominator"))
    f_num, f_den = _num(m.get("final_numerator")), _num(m.get("final_denominator"))
    i_val, f_val = _num(m.get("initial_value")), _num(m.get("final_value"))
    is_rate = unit == "%" or any(v is not None for v in (i_num, i_den, f_num, f_den))
    lower = is_lower_better(m)

    if is_rate:
        i_val = _rate(i_num, i_den, i_val, "inicial", notes)
        f_val = _rate(f_num, f_den, f_val, "final", notes)

    result: dict[str, Any] = {
        "abs_change": None, "pct_change": None, "pp_change": None,
        "direction": "reducao_e_melhora" if lower else "aumento_e_melhora",
        "improved": None, "is_rate": is_rate, "initial_used": i_val, "final_used": f_val, "calc_notes": notes,
    }

    if i_val is None:
        notes.append("valor inicial ausente: variação não calculada")
    if f_val is None:
        notes.append("valor final ausente: variação não calculada")

    if i_val is not None and f_val is not None:
        diff = f_val - i_val
        result["abs_change"] = round(diff, 6)
        result["improved"] = diff < 0 if lower else diff > 0
        if i_val == 0:
            notes.append("variação percentual indefinida (valor inicial zero)")
        else:
            result["pct_change"] = round(diff / abs(i_val) * 100, 4)
        if is_rate:
            result["pp_change"] = round(diff, 6)
            if result["pct_change"] is not None:
                notes.append("pct_change é variação relativa da taxa; a variação em pontos percentuais está em pp_change")

    di, df = period_months(m.get("initial_period")), period_months(m.get("final_period"))
    if di and df and di != df:
        notes.append(f"períodos de durações diferentes ({di} vs {df} meses): comparação com ressalva")
    return result


# ------------------------------------------------------------------ formatação
def _fmt_value(value: float | None, unit: str, is_rate: bool) -> str:
    if value is None:
        return "indisponível"
    if is_rate or unit == "%":
        return f"{format_br(value, 1)}%"
    if unit == "R$":
        return f"R$ {format_br(value, 2)}"
    if unit == "x":
        return f"{format_br(value, 1)}x"
    if unit in ("un", "dias"):
        return f"{format_br(value, 0 if float(value).is_integer() else 1)} {unit}"
    return format_br(value, 2)


def format_metric_for_context(metric: dict[str, Any]) -> str:
    """Frase objetiva para contexto da IA ou para a UI. Ex.: 'CPL: R$ 85,00 → R$ 42,50 (redução de 50,0%) entre jan/2025 e jun/2025'."""
    name = str(metric.get("name") or metric.get("metric_code") or "Indicador")
    unit = str(metric.get("unit") or "").strip()
    c = compute_changes(metric)
    is_rate = c["is_rate"]
    i_txt = _fmt_value(c["initial_used"], unit, is_rate)
    f_txt = _fmt_value(c["final_used"], unit, is_rate)

    if c["initial_used"] is None or c["final_used"] is None:
        body = f"{name}: {i_txt} → {f_txt} (variação indisponível)"
    elif is_rate:
        if c["pp_change"] is None:
            body = f"{name}: {i_txt} → {f_txt} (variação indisponível)"
        else:
            d = c["pp_change"]
            sign = "+" if d > 0 else ""
            body = f"{name}: {i_txt} → {f_txt} ({sign}{format_br(d, 1)} p.p.)"
    elif c["pct_change"] is None:
        body = f"{name}: {i_txt} → {f_txt} (variação percentual indefinida: valor inicial zero)"
    else:
        pct = c["pct_change"]
        if pct == 0:
            change = "sem variação"
        elif c["direction"] == "reducao_e_melhora":
            change = f"redução de {format_br(abs(pct), 1)}%" if pct < 0 else f"aumento de {format_br(pct, 1)}%"
        else:
            change = f"crescimento de {format_br(pct, 1)}%" if pct > 0 else f"queda de {format_br(abs(pct), 1)}%"
        body = f"{name}: {i_txt} → {f_txt} ({change})"

    ip, fp = metric.get("initial_period"), metric.get("final_period")
    if ip and fp:
        body += f" entre {ip} e {fp}"
    elif ip or fp:
        body += f" ({ip or fp})"
    return body
