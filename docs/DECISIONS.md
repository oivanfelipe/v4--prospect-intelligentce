# Registro de decisões arquiteturais (ADR resumido)

| # | Data | Decisão | Motivo | Reversível? |
|---|---|---|---|---|
| D1 | 2026-12-05 | Monorepo `backend/` (FastAPI+worker no mesmo pacote) + `web/` (Next.js) | Um único modelo de dados, deploy simples | Sim |
| D2 | 2026-12-05 | Fila em PostgreSQL (`FOR UPDATE SKIP LOCKED` + lease) | Sem Redis/Celery; volume ≪ 10k tarefas/dia | Sim |
| D3 | 2026-12-05 | Sem Crawl4AI; `httpx`+`selectolax`+`trafilatura`, Playwright opcional | Peso/dependências; extração LLM não usada | Sim |
| D4 | 2026-12-05 | Sem JobSpy/SearXNG; vagas via site da empresa + DDGS `site:gupy.io` | ToS de LinkedIn/Indeed; menos infraestrutura | Sim |
| D5 | 2026-12-05 | RAG por PostgreSQL FTS (`portuguese`+`unaccent`); sem pgvector no MVP | Base pequena; evita torch (~2 GB) | Sim (colunas prontas para embeddings) |
| D6 | 2026-12-05 | Sem base local de CNPJ; BrasilAPI → Minha Receita com cache permanente | Dump nacional ~80–100 GB | Sim (reavaliar por volume) |
| D7 | 2026-12-05 | Uma chamada de LLM por empresa (estágio `intelligence`) | Cota Groq: 8k TPM/1k RPD por modelo (medido) | — |
| D8 | 2026-12-05 | Rotação entre modelos gratuitos da Groq (120b → qwen 27b → 20b) | Cotas independentes por modelo | Sim |
| D9 | 2026-12-05 | Score normalizado pelos critérios avaliados + completude; A exige completude ≥ 60% | "Desconhecido não é negativo" sem inflar prioridade | Configurável |
| D10 | 2026-12-05 | MEI ativo = inelegível confirmado; ME = provável inelegível; EPP = indeterminado; Demais = provável elegível | MEI tem teto legal; porte é autodeclarado | Configurável |
| D11 | 2026-12-05 | Case compatível só entra no score comercial final, não na prioridade de processamento | Evita circularidade | — |
| D12 | 2026-12-05 | Perfis 1:1 consolidados em `company_profiles` (JSONB) + colunas desnormalizadas em `companies` | Menos joins na tabela operacional | — |
| D13 | 2026-12-05 | Fonte IBM Plex Sans (identidade atual do site da V4) | Fonte institucional encontrada no site oficial | Sim |
| D14 | 2026-12-05 | Cookie httpOnly JWT para humanos; API key (hash SHA-256, prefixo) com escopos para agentes | Simplicidade + revogação | — |
| D15 | 2026-12-05 | Valores de enums em pt-BR snake_case como VARCHAR | Evolução sem migração de tipo enum | — |
| D16 | 2026-12-05 | Natureza jurídica de administração pública (grupo 1), sem fins lucrativos (3) e organização internacional (5) = inelegível confirmado, acima até de faturamento manual | Decisão do solicitante: fora do ICP | Sim (`qualification.excluded_legal_nature_*`) |
| D17 | 2026-12-05 | MEI = inelegível confirmado; ME = provável inelegível (suspensa para revisão); pesos 30/25/20/10/10/5 e A exige completude ≥ 60% | Confirmado pelo solicitante | Sim (Admin → Qualificação) |
| D18 | 2026-12-05 | Cases por upload de .xlsx ou link do Google Sheets (export público), além da service account; biblioteca opcional | Dispensa credencial Google; app funciona sem cases | Sim |
| D19 | 2026-12-05 | Groq: limites confirmados na documentação oficial (gpt-oss-120b, gpt-oss-20b, qwen3.8-27b: 30 RPM, 1K RPD, 8K TPM, 200K TPD) | Orçamento diário `llm.daily_token_budget_per_model = 200000` | Sim |
