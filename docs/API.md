# Contrato de API

Base interna (UI): `/api` · autenticação por cookie `v4si_session` (JWT httpOnly) — login em `POST /api/auth/login`.
Base externa (agentes): `/api/v1` · cabeçalho `X-API-Key` com escopos.
Documentação interativa: `/api/docs`.

Convenções: JSON; datas ISO-8601; listas paginadas retornam `{items, total, page, page_size}`; erros `{"detail": "..."}` em pt-BR.
`(A)` = somente administrador; demais = operador ou administrador.

## Auth / Admin (núcleo)
| Método | Rota | Descrição |
|---|---|---|
| POST | /api/auth/login | `{email,password}` → UserOut + cookie |
| POST | /api/auth/logout | |
| GET | /api/auth/me | UserOut `{id,email,name,role,can_import,is_active}` |
| GET/POST | /api/admin/users (A) | listar/criar |
| PATCH | /api/admin/users/{id} (A) | editar/ativar/desativar |
| GET/POST | /api/admin/api-credentials (A) | listar/criar (chave exibida uma vez) |
| POST | /api/admin/api-credentials/{id}/revoke (A) | |
| GET | /api/admin/audit (A) | `?action=&limit=` |

## Empresas (módulo A)
| Método | Rota | Descrição |
|---|---|---|
| GET | /api/companies | lista paginada. Query: `q, page, page_size (≤200), sort (score|-score|priority|ticket|updated_at|name|processing_priority), segment, subsegment, city, state, business_model, financial_status, ticket_potential, maturity_min, maturity_max, score_min, score_max, priority, tech (tech_key detectada), has_cases (bool), origin, processing_status, qualification_status, has_manual (bool), completeness_min` → `Page[CompanyRow]` |
| POST | /api/companies | cadastro individual `CompanyCreate` + `start_enrichment: bool` → CompanyDetail (dedup: retorna 409 com `{duplicate_of}` se CNPJ/domínio já existir, a menos que `force=true`) |
| GET | /api/companies/search-local | `?q=` (nome, site, CNPJ, telefone) → até 20 CompanyRow |
| GET | /api/companies/{id} | CompanyDetail (tudo do dossiê exceto inteligência) |
| PATCH | /api/companies/{id} | editar campos básicos |
| POST | /api/companies/{id}/enrich | inicia/retoma pipeline |
| POST | /api/companies/{id}/reprocess | `{stages?: Stage[]}` reprocessamento parcial |
| POST | /api/companies/{id}/priority | prioridade manual (registrada em auditoria) |
| GET/POST | /api/companies/{id}/manual-info | listar/adicionar informação manual (ver modelo ManualInformation) |
| PATCH | /api/companies/{id}/manual-info/{info_id} | editar (autorizado) |
| GET | /api/companies/{id}/history | status + score history |
| POST | /api/companies/bulk/enrich | `{ids: uuid[]}` |
| GET | /api/duplicates | candidatos a duplicidade pendentes |
| POST | /api/duplicates/{id}/resolve | `{action: "merge"|"distinct", keep_id?}` |
| GET | /api/cnpj-candidates | `?company_id=` candidatos pendentes |
| POST | /api/cnpj-candidates/{id}/resolve | `{action: "accept"|"reject"}` |

`CompanyRow`: `id, name, legal_name, cnpj, domain, website, segment, subsegment, city, state, business_model, financial_status, revenue_confirmed, ticket_potential, marketing_maturity, primary_opportunity, cases_available, score, completeness, confidence, priority, priority_is_final, processing_priority, manual_priority, processing_status, qualification_status, stage_states, has_manual_info, techs_detected: string[], updated_at`.

`CompanyDetail`: `CompanyRow` + `origin, origin_detail, notes, phone, profile{cadastral,financial,ticket,marketing,business}, score_breakdown, identifiers[], contacts[], addresses[], technologies[], signals[], search_demand[{keyword, avg_monthly_searches, range_low, range_high, competition, low_bid, high_bid, intent}], pages[{url,page_type,title}], evidence[], manual_info[], case_matches[{case_id, public_name, score, reason, limitations, metrics[]}], cnpj_candidates[], current_report_id`.

## Importação (módulo A)
| Método | Rota | Descrição |
|---|---|---|
| POST | /api/imports/upload | multipart `file` (csv/xlsx/xls) + `origin_label?` → `{batch_id, headers, sheets?, preview_rows (10), suggested_mapping{header: field|null}, fields[]}` |
| POST | /api/imports/{batch_id}/confirm | `{mapping, start_enrichment: bool}` → `{imported, matched_existing, duplicates_flagged, invalid}` |
| GET | /api/imports | lotes |
| GET | /api/imports/{batch_id} | lote + linhas com status/erros |

Campos padronizados: `name, legal_name, cnpj, phone, website, city, state, segment, revenue, employees, email, address, contact_name, notes, ignore`.

## Processamento e Qualificação (módulo B)
| Método | Rota | Descrição |
|---|---|---|
| GET | /api/processing/overview (A) | contagens por status de tarefa/estágio, prontas hoje vs meta, pausado? |
| GET | /api/processing/tasks (A) | `?status=&stage=&company_id=&page=` |
| POST | /api/processing/pause (A) · /resume (A) | |
| POST | /api/processing/tasks/{id}/retry (A) · /cancel (A) | |
| GET | /api/processing/usage (A) | consumo por provedor/modelo/dia (últimos 14 dias) + estado do rate limiter |
| GET/PUT | /api/settings (A) | todas as configurações (`settings_store`) · PUT `{key, value}` |
| GET/POST/PATCH/DELETE | /api/segment-references[/{id}] | referências de ticket (escrita = A) |

## Conhecimento e Cases (módulo D)
| Método | Rota | Descrição |
|---|---|---|
| GET/POST | /api/knowledge/documents (A) | listar / upload multipart (`file`, `title`, `category`, `classification`) ou JSON `{title, category, classification, content}` |
| GET/PATCH/DELETE | /api/knowledge/documents/{id} (A) | detalhe com versões; metadados; exclusão |
| POST | /api/knowledge/documents/{id}/versions (A) | substituir conteúdo (nova versão) |
| POST | /api/knowledge/documents/{id}/reindex (A) | |
| GET | /api/knowledge/search (A) | `?q=` → trechos |
| GET/PUT | /api/knowledge/instructions (A) | instruções globais (prompt_versions name=`global_instructions`), PUT cria nova versão ativa |
| GET | /api/knowledge/instructions/versions (A) | |
| GET | /api/cases | cases (operador: só autorizados e ativos, sem nome interno) |
| GET | /api/cases/{id} | + métricas |
| POST | /api/cases/sync (A) | sincroniza agora pela fonte configurada (link ou service account) |
| POST | /api/cases/upload (A) | multipart `file` (.xlsx no formato do template): importa e sincroniza |
| GET | /api/cases/source (A) | fonte ativa (`link` \| `service_account` \| `nenhuma`) + última execução |
| PUT | /api/cases/source (A) | `{link}` do Google Sheets compartilhado por link; salva e sincroniza |
| DELETE | /api/cases/source (A) | remove o link (cases importados permanecem) |
| GET | /api/cases/sync-runs (A) | histórico de sincronização |
| GET | /api/cases/template | baixa template XLSX |
| GET | /api/arguments · /api/icp-criteria (A) | espelho das abas |

## Inteligência, Laboratório, Exportação, Dashboard (módulo E)
| Método | Rota | Descrição |
|---|---|---|
| GET | /api/companies/{id}/intelligence | relatório atual `IntelligenceOutput` + metadados (versão, modelo, review_status) |
| GET | /api/companies/{id}/intelligence/versions | versões |
| POST | /api/companies/{id}/intelligence/regenerate | enfileira `intelligence` |
| GET | /api/companies/{id}/context | contexto externo (mesmo schema da API v1) — p/ "copiar contexto" |
| GET | /api/lab/samples (A) | `?status=&reason=&segment=` relatórios na amostra |
| POST | /api/lab/samples/draw (A) | `{mode: random|segment|low_confidence|high_score|new_prompt, n, segment?}` |
| POST | /api/lab/reports/{report_id}/review (A) | `{dimensions{dim: verdict}, overall, feedback{...}, derived_rule?, application_context?, create_example: bool}` |
| POST | /api/lab/reports/{report_id}/regenerate (A) | regenera usando correções |
| GET | /api/lab/reports/{a}/compare/{b} (A) | diff de versões |
| GET | /api/lab/metrics (A) | taxas de aprovação por dimensão/segmento/versão; motivos recorrentes |
| GET/POST/PATCH | /api/lab/rules (A) | regras estratégicas (sugeridas/ativas) |
| POST | /api/lab/rules/suggest (A) | IA sugere regras a partir de feedbacks (ficam "sugerida") |
| GET/PATCH | /api/lab/examples (A) | exemplos de aprendizado |
| GET | /api/exports/companies | `?format=csv|xlsx|json&ids=...&ready_only=&<filtros da lista>` |
| GET | /api/dashboard (A) | KPIs do dashboard administrativo |

## API externa v1 (módulo E) — `X-API-Key`
| Método | Rota | Escopo |
|---|---|---|
| GET | /api/v1/companies | companies:read — `?ready=true&priority=&updated_since=&page=` |
| GET | /api/v1/companies/{id} | companies:read |
| GET | /api/v1/companies/{id}/context | intelligence:read — **Contrato de contexto** `schema_version "1.0"` |
| GET | /api/v1/companies/{id}/intelligence | intelligence:read |
| GET | /api/v1/companies/{id}/evidence | intelligence:read (somente evidências públicas) |
| POST | /api/v1/companies | companies:write |
| POST | /api/v1/enrichment-jobs | enrichment:write `{company_id}` ou `{name, website?, cnpj?, city?, state?}` → `{job_id}` |
| GET | /api/v1/enrichment-jobs/{id} | jobs:read |

A API externa **só** expõe informação autorizada: manual com `external_use_allowed`, cases com `disclosure_authorized`, nunca prompts, documentos internos, feedback do laboratório ou nomes internos de clientes.
