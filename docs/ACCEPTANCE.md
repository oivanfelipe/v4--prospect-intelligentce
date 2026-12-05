# Critérios de aceite — rastreabilidade

Status: ✅ coberto por teste automatizado · 🔁 validado ponta a ponta com dados reais (2026-12-05) · ⏳ depende de credencial/infra do usuário

| # | Critério | Status | Evidência |
|---|---|---|---|
| 1 | Importar listas com estruturas diferentes | ✅ | `tests/test_importer.py` (CSV latin-1 `;`, XLSX, cabeçalhos variados) |
| 2 | Sugerir mapeamento de colunas | ✅ | `test_importer.py` (sinônimos, fuzzy, inferência por conteúdo) |
| 3 | Preservar dados originais | ✅ | `import_raw_records.raw` — `test_importer.py` |
| 4 | Normalizar registros | ✅ | `test_normalize_core.py`, `test_importer.py` |
| 5 | Identificar duplicidades | ✅ | `test_dedup.py` (CNPJ, domínio, telefone compartilhado não funde, intra-arquivo) |
| 6 | Descobrir CNPJ com evidências | ✅🔁 | `test_cnpj.py`; Tecnisa identificada pela política de privacidade (confiança 0,9) |
| 7 | Não atribuir CNPJ incorreto automaticamente | ✅ | `test_cnpj.py` (múltiplos candidatos → revisão) |
| 8 | Aplicar critério financeiro eliminatório | ✅ | `test_financial.py`, `test_pipeline_flow.py` (MEI para o fluxo) |
| 9 | Não inventar faturamento | ✅ | `test_financial.py`; pós-validação da IA (`unknown_information`) |
| 10 | Classificar potencial de ticket | ✅🔁 | `test_ticket.py`; Tecnisa = muito alto |
| 11 | Identificar maturidade de marketing | ✅🔁 | `test_maturity.py`; Tecnisa N3, Contabilizei N2 |
| 12 | Priorizar processamento progressivamente | ✅ | `test_foundation.py` (fila), `test_scoring.py` (processing_priority), bônus por estágio |
| 13 | Detectar tecnologias com evidências | ✅🔁 | `test_techdetect.py`; GTM/Ads/LinkedIn/RD detectados na Tecnisa |
| 14 | Consultar demanda real quando a API estiver disponível | ✅⏳ | `test_demand.py` (mock); requer credenciais Google Ads |
| 15 | Coletar notícias e vagas | ✅🔁 | `test_signals.py`; Google News RSS real |
| 16 | Sincronizar cases pelo Google Sheets | ✅⏳ | `test_sheets_sync.py`; requer service account |
| 17 | Interpretar indicadores corretamente | ✅ | `test_case_metrics.py` (p.p., inicial zero, custo, períodos) |
| 18 | Recuperar conhecimento relevante | ✅🔁 | `test_knowledge.py` (FTS pt-BR com acentos); 8 docs V4 indexados |
| 19 | Gerar inteligência consultiva | ✅🔁 | `test_intelligence.py`; relatórios reais via Groq |
| 20 | Recomendar cases autorizados | ✅ | `test_case_matching.py`, pós-validação remove códigos não fornecidos |
| 21 | Gerar direcionamento de abertura | ✅🔁 | retry em saída truncada (`test_intelligence.py`) |
| 22 | Uma linha por empresa na tabela | ✅ | `web/` /empresas |
| 23 | Abrir o dossiê completo | ✅ | `web/` /empresas/[id] + painel lateral |
| 24 | Cadastrar empresas manualmente | ✅🔁 | `test_companies_api.py`; 3 empresas reais cadastradas |
| 25 | Adicionar informações manuais | ✅ | `test_companies_api.py` (extração estruturada) |
| 26 | Recalcular após alterações | ✅ | `REPROCESS_MAP`, `test_companies_api.py` |
| 27 | Avaliação administrativa | ✅ | `test_lab.py` |
| 28 | Usar aprendizados aprovados | ✅ | `test_lab.py` (exemplos/regras), `build_context` |
| 29 | Respeitar limites gratuitos | ✅🔁 | `test_llm.py` (rotação, 429, limite diário); headers Groq reais |
| 30 | Recuperar processamento após reinício | ✅🔁 | `test_foundation.py` (lease vencido); worker reiniciado 4× no teste real |
| 31 | Disponibilizar contexto via API | ✅ | `test_external_api.py` |
| 32 | Proteger conhecimento confidencial | ✅ | `test_external_api.py`, `test_intelligence.py`, `test_knowledge.py` |
| 33 | Custo adicional zero | ✅ | só provedores gratuitos; sem fallback pago |
| 34 | Sem funcionalidades de outbound | ✅ | nenhuma integração de envio |
| 35 | Crawler recusa IPs privados (SSRF) | ✅ | `test_foundation.py::test_ssrf_blocked` |
| 36 | Score parcial não penaliza desconhecido | ✅ | `test_scoring.py` |
| 37 | Soluções citadas só do catálogo oficial V4 | ✅🔁 | `test_intelligence.py::test_postvalidate_keeps_only_catalog_solutions` |
