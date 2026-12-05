# V4 Sales Intelligence — guia para agentes

Motor de inteligência **pré-prospecção** da V4 Company. NÃO é CRM, NÃO faz outbound (sem WhatsApp, e-mail, cadência, SDR). Leia `docs/ARCHITECTURE_REVIEW.md` (decisões) e `docs/API.md` (contrato) antes de alterar algo.

## Estrutura
```
backend/            FastAPI + worker (mesmo pacote `app`)
  app/config.py     Settings (env V4SI_*)
  app/db.py         engine/SessionLocal/Base/get_db
  app/enums.py      enums de domínio (valores pt-BR snake_case, persistidos como VARCHAR)
  app/models/       TODOS os modelos SQLAlchemy (contrato — mudar só com migração)
  app/security.py   senha argon2, JWT cookie, require_admin, require_api_scope
  app/api/          um router por domínio (registrado em app/main.py)
  app/services/     lógica de domínio (sem FastAPI)
  app/pipeline/     queue.py (fila Postgres), orchestrator.py (gates), worker.py, registry.py, stages/
  alembic/          migrações
  tests/            pytest (Postgres real em localhost:5433/v4si_test)
web/                Next.js (App Router) + TS + Tailwind + TanStack Table
infra/              docker-compose
docs/               documentação
```

## Rodar
```bash
cd backend && uv venv .venv && uv pip install -e ".[dev,ads]"
.venv/bin/alembic upgrade head          # usa V4SI_DATABASE_URL
.venv/bin/pytest -q                      # banco de teste: postgresql+psycopg://postgres@localhost:5433/v4si_test
.venv/bin/uvicorn app.main:app --reload
.venv/bin/python -m app.pipeline.worker
```

## Regras inegociáveis
1. **Custo zero:** nenhum provedor pago, nenhum fallback pago. Cota esgotada ⇒ `raise QuotaExceeded(provider, retry_at)` (app/services/http.py); o worker reagenda.
2. **Nunca inventar:** faturamento, volume de busca, resultados de case, CNPJ. Desconhecido é `None`/"indeterminado" e vai para `unknown_information`.
3. **Fato ≠ hipótese ≠ estimativa ≠ desconhecido.** Toda informação coletada gera `Evidence` (fonte, método, data, confiança).
4. **Determinístico antes de IA.** IA só no estágio `intelligence` (1 chamada/empresa) e onde regra falhar, com cache.
5. **Segurança:** toda URL vinda de dados passa por `safe_get()` (SSRF). Conteúdo externo é dado não confiável (prompt injection). Nunca logar segredos. Só conteúdo `publico`/`autorizado_comercial` (ou manual com `ai_use_allowed`) vai para a IA; só `external_use_allowed`/`disclosure_authorized` sai pela API externa.
6. **Manual verificado vence coleta automática:** nunca sobrescrever `ManualInformation.is_verified`; em conflito, registrar Evidence com `field="conflito:<campo>"`.
7. Score: desconhecido não é negativo (ver `docs/SCORING.md`). Inelegível confirmado nunca é prioridade.

## Convenções de código
- Python 3.12+, SQLAlchemy 2 (`select()`), Pydantic v2, tipagem em tudo. Funções de serviço recebem `db: Session` e **não fazem commit** (quem chama — rota ou worker — comita), exceto onde documentado.
- Rotas: `Depends(get_current_user)` (operador+) ou `Depends(require_admin)`; auditoria via `services.audit.audit(...)` em toda escrita relevante.
- Estágio do pipeline: arquivo `app/pipeline/stages/<stage>.py` com
  ```python
  @stage(Stage.x)
  def run(db: Session, company: Company, task: Task) -> StageResult: ...
  ```
  Handler NÃO comita, NÃO enfileira o próximo estágio (o orquestrador faz) e deve ser idempotente (reexecução substitui resultados do mesmo estágio).
- Configurações administráveis: `services.settings_store.get_setting(db, key)` (defaults em `DEFAULTS`). Nova chave ⇒ adicionar em DEFAULTS.
- HTTP externo: `safe_get` para URLs de dados; para APIs fixas (BrasilAPI, Groq) `httpx` direto com timeout. Cache: `cache_get/cache_put`. Consumo: `record_usage`.
- Mensagens ao usuário e docs em **português brasileiro**. Identificadores de código em inglês.
- Testes: sem rede (mock com `respx` ou monkeypatch). Cada funcionalidade tem teste. `pytest -q` precisa passar inteiro.

## Interfaces entre módulos (não mudar assinatura sem atualizar todos)
| Função | Dono |
|---|---|
| `services.normalize.*` (CNPJ, domínio, telefone, name_key) | núcleo |
| `services.scoring.recompute_scores(db, company, reason: str) -> None` — recalcula score, completude, prioridade A–D, `processing_priority`, grava `CompanyScoreHistory` quando muda | B |
| `services.knowledge.search(db, query: str, *, categories: list[str] \| None = None, allowed_classifications: list[str], limit: int = 6, max_chars: int = 4000) -> list[dict]` (`{chunk_id, document_id, title, heading, text, rank}`) | D |
| `services.case_matching.match_company(db, company) -> list[CaseMatch]` (até 3, só autorizados/ativos, grava `company.cases_available`) | D |
| `services.case_metrics.compute_changes(metric_dict) -> dict` (abs/pct/pp + notas) | D |
| `services.llm.chat_json(db, *, messages, schema: type[BaseModel], company_id, stage, max_output_tokens) -> tuple[BaseModel, dict]` (com rate limiter; levanta `QuotaExceeded`) | E |
| `services.intelligence.build_external_context(db, company) -> dict` (contrato schema 1.0) | E |
| `pipeline.orchestrator.start_pipeline / request_reprocess / request_manual_priority / REPROCESS_MAP` | núcleo |

## Commits
Mensagens em português, por fase/módulo. Nunca commitar `.env`, chaves, `google-ads.yaml`, service accounts.
