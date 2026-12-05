"""Gera backend/templates/cases_template.xlsx (modelo da planilha de cases).

Uso (a partir de backend/):
    .venv/bin/python scripts/build_cases_template.py

As colunas vêm de app/services/sheets_sync.py (fonte única). Os dois cases de exemplo são FICTÍCIOS,
marcados como "EXEMPLO FICTÍCIO — apagar", e nunca são recomendados pelo sistema.
"""
from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation  # noqa: E402

from app.services.sheets_sync import (  # noqa: E402
    ARGUMENT_COLUMNS, CASE_COLUMNS, ICP_COLUMNS, METRIC_COLUMNS, OPTIONS, REF_COLUMNS,
    TAB_ARGUMENTS, TAB_CASES, TAB_ICP, TAB_LISTS, TAB_METRICS, TAB_README, TAB_REFS,
)

OUT = BACKEND / "templates" / "cases_template.xlsx"
MAX_ROW = 500
HEADER_FILL = PatternFill("solid", fgColor="000000")
HEADER_FONT = Font(bold=True, color="FFFFFF")

# validações por tipo de coluna -> chave em OPTIONS
KIND_LIST = {
    "sim_nao": "Autorização de divulgação / Eliminatório",
    "modelo": "Modelo de negócio",
    "status_case": "Status (cases)",
    "status_simples": "Status (argumentos e ICP)",
    "status_bool": "Status (argumentos e ICP)",
    "categoria_indicador": "Categoria de indicador",
    "unidade": "Unidade",
    "validacao": "Status de validação",
    "potencial": "Potencial de ticket",
    "confianca": "Confiança mínima",
}

CASE_EXAMPLES = [
    ["CASE-EX-001", "EXEMPLO FICTÍCIO — apagar (cliente A)", "EXEMPLO FICTÍCIO — apagar", "https://exemplo.invalid",
     "Educação online", "Cursos livres", "B2C", "Cursos de idiomas", "Adultos de 25 a 40 anos", "R$ 350,00",
     "30 dias", "Brasil", "Tráfego pago sem acompanhamento de vendas", "Leads sem qualificação",
     "Falta de medição de venda por canal", "Reduzir custo por venda", "Qualificação no WhatsApp",
     "Mídia Paga; Criativos", "Google Ads; Meta Ads", "jan/2025 a jun/2025", "Exemplo de resumo executivo.",
     "Exemplo de argumento comercial.", "https://exemplo.invalid/relatorio", "Não", "Responsável exemplo",
     "ativo", "01/12/2026"],
    ["CASE-EX-002", "EXEMPLO FICTÍCIO — apagar (cliente B)", "EXEMPLO FICTÍCIO — apagar", "https://exemplo.invalid",
     "Indústria de alimentos", "Massas", "B2B", "Atacado de massas", "Restaurantes e pizzarias", "R$ 4.800,00",
     "60 dias", "Sudeste", "Atacado sem canal próprio", "Vendas sem processo comercial",
     "Atendimento lento a novos contatos", "Aumentar receita do atacado", "WhatsApp como balcão de vendas",
     "Mídia Paga; CRM; Consultoria de vendas", "WhatsApp; Meta Ads", "out/2025 a dez/2025",
     "Exemplo de resumo executivo.", "Exemplo de argumento comercial.", "https://exemplo.invalid/relatorio",
     "Não", "Responsável exemplo", "ativo", "01/12/2026"],
]

METRIC_EXAMPLES = [
    # código, caso, nome, categoria, definição, unidade, ini, fin, num_i, den_i, num_f, den_f, per_i, per_f,
    # fonte, evidência, autorização, validação, observações
    ["MET-EX-001-1", "CASE-EX-001", "CPL", "Aquisição", "Custo por lead", "R$", "85,00", "42,50", "", "", "", "",
     "jan/2025", "jun/2025", "Exemplo", "https://exemplo.invalid/relatorio", "Não", "Pendente", "Exemplo fictício"],
    ["MET-EX-001-2", "CASE-EX-001", "Taxa de MQL", "Qualificação", "Leads qualificados / leads", "%", "12,0", "18,0",
     "120", "1000", "180", "1000", "jan/2025", "jun/2025", "Exemplo", "https://exemplo.invalid/relatorio", "Não",
     "Pendente", "Exemplo fictício"],
    ["MET-EX-001-3", "CASE-EX-001", "Custo por venda", "Comercial", "Investimento / vendas", "R$", "210,00", "150,00",
     "", "", "", "", "jan/2025", "jun/2025", "Exemplo", "https://exemplo.invalid/relatorio", "Não", "Pendente",
     "Exemplo fictício"],
    ["MET-EX-001-4", "CASE-EX-001", "Vendas", "Comercial", "Contratos fechados no período", "un", "40", "65", "", "",
     "", "", "jan/2025", "jun/2025", "Exemplo", "https://exemplo.invalid/relatorio", "Não", "Pendente",
     "Exemplo fictício"],
    ["MET-EX-002-1", "CASE-EX-002", "Leads", "Aquisição", "Contatos de compra recebidos", "un", "120", "300", "", "",
     "", "", "out/2025", "dez/2025", "Exemplo", "https://exemplo.invalid/relatorio", "Não", "Pendente",
     "Exemplo fictício"],
    ["MET-EX-002-2", "CASE-EX-002", "Taxa de conversão em reunião", "Comercial", "Reuniões / leads", "%", "7,5", "9,0",
     "9", "120", "27", "300", "out/2025", "dez/2025", "Exemplo", "https://exemplo.invalid/relatorio", "Não",
     "Pendente", "Exemplo fictício"],
    ["MET-EX-002-3", "CASE-EX-002", "Ciclo comercial", "Comercial", "Dias entre primeiro contato e contrato", "dias",
     "60", "45", "", "", "", "", "out/2025", "dez/2025", "Exemplo", "https://exemplo.invalid/relatorio", "Não",
     "Pendente", "Exemplo fictício"],
    ["MET-EX-002-4", "CASE-EX-002", "Receita do atacado", "Financeiro", "Receita mensal do canal atacado", "R$",
     "50.000,00", "120.000,00", "", "", "", "", "out/2025", "dez/2025", "Exemplo",
     "https://exemplo.invalid/relatorio", "Não", "Pendente", "Exemplo fictício"],
]

README = [
    "PLANILHA DE CASES — V4 SALES INTELLIGENCE",
    "",
    "Esta planilha alimenta a biblioteca de cases do sistema. O sistema LÊ esta planilha e nunca a altera.",
    "",
    "Abas de sincronização (o nome da aba deve ser exatamente este):",
    f"  • {TAB_CASES}: um case por linha. ID do case é obrigatório e único. Nome do cliente (interno) é obrigatório.",
    f"  • {TAB_METRICS}: um indicador por linha, vinculado ao ID do case. Código do indicador é obrigatório e único.",
    f"  • {TAB_ARGUMENTS}: argumentos comerciais. Código é obrigatório e único.",
    f"  • {TAB_ICP}: critérios de ICP. Critério é obrigatório e único.",
    f"  • {TAB_REFS}: referências de ticket e mercado por segmento (segmento + subsegmento + modelo formam a chave).",
    f"  • {TAB_LISTS}: opções das listas suspensas. Não editar; são usadas pelas validações.",
    "",
    "Regras:",
    "  1. Não renomear, remover nem reordenar cabeçalhos. Uma coluna obrigatória ausente faz a aba ser ignorada.",
    "  2. Autorização de divulgação = Sim somente com autorização formal do cliente. Sem Sim, o case não aparece para operadores.",
    "  3. Números podem ser escritos em formato brasileiro (1.234,56 ou 12,5%).",
    "  4. Colunas 'Variação ... (calculada)' são conferência. O sistema recalcula tudo e só registra divergências.",
    "  5. Cases com 'EXEMPLO FICTÍCIO' no nome são fictícios: nunca são recomendados. Apague-os antes do uso real.",
    "  6. Linha sem ID (ou, em CASES, sem nome do cliente) não é importada e aparece nos erros da sincronização.",
    "  7. Registro que sai da planilha é marcado como inativo no sistema (nunca apagado).",
    "  8. Link de evidência é obrigatório para indicador com Status de validação = Validado.",
    "",
    "Campos de uma linha de INDICADORES:",
    "  • Taxa (unidade %): preencha numerador e denominador (inicial e final). O sistema recalcula a taxa.",
    "  • Variação: o sistema calcula variação absoluta, percentual e em pontos percentuais.",
    "  • Indicadores de custo (CPL, CPA, CAC, CPC, custo por X, churn, abandono, ciclo) são lidos com redução = melhora.",
    "",
    "Documentação completa: docs/CASES_SHEET.md no repositório.",
]


def _header_row(ws, headers: list[str]) -> None:
    ws.append(headers)
    for idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        width = max(14, min(48, len(header) + 4))
        ws.column_dimensions[get_column_letter(idx)].width = width
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"


def _add_validation(ws, col_idx: int, formula: str, prompt: str) -> None:
    dv = DataValidation(type="list", formula1=formula, allow_blank=True, showErrorMessage=True,
                        errorTitle="Valor inválido", error="Escolha um valor da lista.")
    dv.prompt = prompt
    dv.showInputMessage = True
    ws.add_data_validation(dv)
    letter = get_column_letter(col_idx)
    dv.add(f"{letter}2:{letter}{MAX_ROW}")


def build() -> Path:
    wb = Workbook()
    readme = wb.active
    readme.title = TAB_README
    for line in README:
        readme.append([line])
    readme["A1"].font = Font(bold=True, size=13)
    readme.column_dimensions["A"].width = 120

    # LISTAS: uma coluna por lista de OPTIONS
    lists = wb.create_sheet(TAB_LISTS)
    list_ref: dict[str, str] = {}
    for col, (name, values) in enumerate(OPTIONS.items(), start=1):
        lists.cell(row=1, column=col, value=name).font = Font(bold=True)
        for r, v in enumerate(values, start=2):
            lists.cell(row=r, column=col, value=v)
        letter = get_column_letter(col)
        list_ref[name] = f"{TAB_LISTS}!${letter}$2:${letter}${len(values) + 1}"
        lists.column_dimensions[letter].width = max(18, len(name) + 2)

    specs = [
        (TAB_CASES, CASE_COLUMNS, CASE_EXAMPLES),
        (TAB_METRICS, METRIC_COLUMNS, METRIC_EXAMPLES),
        (TAB_ARGUMENTS, ARGUMENT_COLUMNS, []),
        (TAB_ICP, ICP_COLUMNS, []),
        (TAB_REFS, REF_COLUMNS, []),
    ]
    for tab, columns, examples in specs:
        ws = wb.create_sheet(tab)
        _header_row(ws, [c[0] for c in columns])
        for row in examples:
            ws.append(row + [""] * (len(columns) - len(row)))  # colunas calculadas ficam vazias
        for idx, (header, _field, kind, _required) in enumerate(columns, start=1):
            list_name = KIND_LIST.get(kind)
            if list_name:
                _add_validation(ws, idx, f"={list_ref[list_name]}", header)

    wb.move_sheet(TAB_LISTS, offset=len(wb.sheetnames) - 1 - wb.sheetnames.index(TAB_LISTS))  # LISTAS por último
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    return OUT


if __name__ == "__main__":
    print(f"template gerado: {build()}")
