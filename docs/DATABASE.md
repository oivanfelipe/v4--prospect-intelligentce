# Banco de dados

PostgreSQL 16, migrações Alembic (`backend/alembic/versions`). Modelos em `backend/app/models/`. Extensão `unaccent` + função `immutable_unaccent()` para colunas `tsvector` geradas.

| Grupo | Tabelas |
|---|---|
| Núcleo | `users`, `api_credentials`, `audit_logs`, `app_settings` |
| Importação | `import_batches`, `import_raw_records` (linha original preservada em JSONB) |
| Empresas | `companies` (dados + estados + score desnormalizados para a tabela operacional), `company_profiles` (1:1: cadastral, financial, ticket, marketing, business em JSONB), `company_identifiers` (cnpj/domain/phone/email/name_key para dedup), `company_contacts`, `company_addresses`, `cnpj_candidates`, `duplicate_candidates`, `company_manual_information`, `evidence`, `website_pages`, `company_technologies`, `company_signals`, `keyword_metrics` (cache reutilizável) + `company_search_demand`, `company_score_history`, `company_status_history`, `segment_references` |
| Processamento | `tasks` (fila; índice único parcial garante 1 tarefa ativa por empresa+estágio), `task_attempts`, `api_usage`, `rate_limit_state`, `http_cache` |
| Conhecimento | `knowledge_documents`, `knowledge_document_versions`, `knowledge_chunks` (tsvector GIN), `prompt_versions`, `strategy_rules`, `learning_examples` (tsvector) |
| Cases | `cases` (tsvector), `case_metrics` (variações calculadas pelo sistema), `commercial_arguments`, `icp_criteria`, `sheet_sync_runs`, `case_matches` |
| Inteligência | `intelligence_reports` (versionado, `is_current`), `intelligence_reviews` |

Status separados em `companies`: `processing_status` (fila/execução) × `qualification_status` (elegibilidade) × `stage_states` (JSONB por estágio).

Idempotência: `tasks` (índice parcial), `company_technologies (company_id, tech_key)`, `company_signals (company_id, url)`, `keyword_metrics (keyword, geo, language)`, `case_matches (company_id, case_id)`.
