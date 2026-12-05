# V4 Sales Intelligence

Motor de **inteligência pré-prospecção** da V4 Company. Recebe listas de empresas (ou cadastro individual), identifica, qualifica economicamente (corte: R$ 100 mil/mês), prioriza, enriquece com evidências públicas e gera um **dossiê consultivo**: oportunidade, hipóteses, cases V4 compatíveis, perguntas de validação e direcionamento de abertura. O dossiê fica disponível para operadores (tabela + dossiê) e para agentes externos (API v1).

> Não é CRM nem ferramenta de outbound.

## Como funciona
```
importar/cadastrar → normalizar → deduplicar → identify (CNPJ) → qualify_financial (gate eliminatório)
→ ticket → website (tags, maturidade, negócio) → signals (notícias/vagas) → demand (Keyword Planner)
→ match_cases → intelligence (1 chamada LLM) → pronta
```
Cada estágio é uma tarefa numa fila PostgreSQL. A prioridade é dinâmica: as etapas baratas rodam para todo o lote, e as caras rodam só para quem passou nos gates, por ordem de potencial.

## Stack
FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL 16 (FTS) · worker Python · Next.js 15 + Tailwind + TanStack Table · Groq (camada gratuita) · BrasilAPI/Minha Receita · DDGS · Google News RSS · Google Ads API (somente leitura) · Google Sheets API.

## Rodar localmente
```bash
cd backend && uv venv .venv && uv pip install -e ".[dev,ads]"
export V4SI_DATABASE_URL=postgresql+psycopg://postgres@localhost:5433/v4si
.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload          # API em :8000, docs em /api/docs
.venv/bin/python -m app.pipeline.worker           # worker
cd ../web && npm install && npm run dev           # interface em :3000 (NEXT_PUBLIC_MOCK=1 para dados fictícios)
```
Testes: `cd backend && .venv/bin/pytest -q` (banco `v4si_test`).

## Deploy
Veja `docs/DEPLOYMENT.md` (Docker Compose isolado, prefixo `v4si_`).

## Documentação
| Documento | Conteúdo |
|---|---|
| `docs/PRODUCT.md` | Produto e escopo |
| `docs/ARCHITECTURE_REVIEW.md` | Revisão técnica, riscos e decisões (Fase 0) |
| `docs/DECISIONS.md` | Registro de decisões |
| `docs/API.md` | Contrato de API (interna e externa) |
| `docs/DATABASE.md` | Modelo de dados |
| `docs/PROCESSING_PIPELINE.md` · `docs/SCORING.md` | Pipeline, gates e score |
| `docs/KNOWLEDGE_BASE.md` · `docs/CASES_SHEET.md` | Conhecimento e planilha de cases |
| `docs/LEARNING_SYSTEM.md` | Laboratório de Inteligência |
| `docs/INTEGRATIONS.md` · `docs/SECURITY.md` · `docs/DESIGN_SYSTEM.md` | Integrações, segurança, design |
| `docs/NEXT_STEPS.md` | **O que depende de você** |
