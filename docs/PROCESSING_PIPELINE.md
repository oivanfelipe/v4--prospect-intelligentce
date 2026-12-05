# Pipeline de processamento (módulo B)

Código: `backend/app/pipeline/` (fila, orquestrador, worker, registro) e `backend/app/pipeline/stages/` (um arquivo por estágio).
Regras de score: `docs/SCORING.md`.

## Estágios e ordem

| # | Estágio | Arquivo | Custo | Gate de entrada |
|---|---|---|---|---|
| 1 | `identify` | `stages/identify.py` | API gratuita + páginas do site | nome ou domínio |
| 2 | `qualify_financial` | `stages/qualify_financial.py` | regras | — |
| 3 | `ticket` | `stages/ticket.py` | regras | não `desqualificada`/`suspensa` |
| 4 | `website` | (módulo de website) | rede | domínio conhecido |
| 5 | `signals` | (módulo de sinais) | DDGS/RSS | prioridade de processamento >= `processing.min_priority_for_signals` (40) |
| 6 | `demand` | (módulo de demanda) | Google Ads | integração configurada e prioridade >= 50 |
| 7 | `match_cases` | (módulo de cases) | regras + FTS | — |
| 8 | `intelligence` | (módulo de inteligência) | IA (1 chamada) | chave Groq configurada |

O orquestrador (`pipeline/orchestrator.py`) enfileira o próximo estágio ao fim de cada um, pulando os que não passam no gate. Um gate que não passa grava `stage_states[estágio] = ignorada` (ou `indisponivel` quando a integração está desligada).

Após `qualify_financial` o orquestrador aplica o gate de qualificação:
- `inelegivel_confirmado` ⇒ `qualification_status = desqualificada`, tarefas ativas canceladas, **o pipeline para**;
- `provavelmente_inelegivel` ⇒ `suspensa` (aguarda revisão) e **o pipeline para**, conforme `qualification.probably_ineligible_policy` (padrão `suspender`; `revisar` tem o mesmo efeito; `continuar` segue);
- demais ⇒ `qualificada`, segue.

Prioridade manual (`manual_priority`): o gate de montagem de estágios (`orchestrator._gate`) deixa de bloquear por prioridade e por `suspensa`/`desqualificada`. O fluxo automático, porém, continua parando no gate financeiro (`advance`), então uma empresa com inelegibilidade confirmada não avança sozinha. Ver a nota de risco no relatório do módulo B.

## Identificação de CNPJ (`services/cnpj.py`)
1. CNPJ informado e válido. Consulta cadastral (BrasilAPI, com fallback Minha Receita).
2. Empresas existentes com o mesmo domínio que já tenham CNPJ.
3. Site: home e até 4 páginas de contato, sobre, políticas ou termos (mesmo domínio, via `safe_get`). As páginas são gravadas em `website_pages` (reuso pelo estágio `website`).
4. Busca web (DDGS): até 2 consultas. Falha do provedor é registrada em `diagnóstico` (não é "zero resultados").

Aceite automático: confiança >= 0,75 e (candidato único ou vantagem >= 0,25 sobre o segundo). Caso contrário, os candidatos vão para `cnpj_candidates` com status `candidato` e **nenhum CNPJ é atribuído**. A revisão humana chama `services/cnpj.accept_candidate`.

## Estados
- `processing_status` (empresa): `importada`, `em_fila`, `processando`, `aguardando_cota`, `analise_parcial`, `pronta`, `reprocessamento`, `falha_recuperavel`, `falha_definitiva`, ...
- `qualification_status`: `pendente`, `qualificada`, `suspensa`, `desqualificada`.
- `stage_states[estágio]`: `pendente`, `concluida`, `falha`, `ignorada`, `indisponivel`.
- `tasks.status`: `queued`, `running`, `done`, `failed`, `waiting_quota`, `cancelled`.

Uma tarefa por (empresa, estágio) ativa. Reenfileirar não duplica (eleva a prioridade).

## Cotas e limites (`services/rate_limit.py`)
- Limiter genérico persistido em `rate_limit_state` (bloqueio após 429, último instante de chamada) e contado em `api_usage` (somente chamadas não cacheadas).
- Espera até 60 s: dorme com jitter. Espera maior ou cota diária esgotada: `QuotaExceeded(provedor, retry_at)`.
- `QuotaExceeded` faz a tarefa ir para `waiting_quota` com `run_after = retry_at`. **Não conta como tentativa.** O estágio fica `aguardando_cota`.
- Limites atuais:
  - BrasilAPI e Minha Receita: intervalo mínimo 0,35 s; 120 por minuto. Após 429 bloqueio de 10 min (ou `Retry-After`).
  - DDGS: intervalo mínimo 4 s; 400 por dia.
- Falha de rede ou 5xx é tratada como falha da tentativa (retry com backoff da fila), exceto quando ambos os provedores de CNPJ falham: aí é `QuotaExceeded` com espera de 10 min.

## Falhas e retentativas
- Erro não previsto em handler: `queue.fail` com backoff exponencial (30 s x 2^n, até 6 h) até `max_attempts` (5). Depois, `falha_definitiva`, e o pipeline segue para o estágio seguinte.
- `PermanentStageError`: falha definitiva sem retentativa.

## Operação (API, somente administrador)
| Rota | Função |
|---|---|
| `GET /api/processing/overview` | contagens por status e estágio, `ready_today` x `daily_ready_target`, pausa |
| `GET /api/processing/tasks` | lista paginada com filtros `status`, `stage`, `company_id` |
| `POST /api/processing/pause` · `/resume` | `processing.paused` (o worker não reivindica tarefas) |
| `POST /api/processing/tasks/{id}/retry` | reenfileira tarefa `failed`, `cancelled` ou `waiting_quota` (409 se houver outra ativa) |
| `POST /api/processing/tasks/{id}/cancel` | cancela tarefa `queued` ou `waiting_quota` |
| `GET /api/processing/usage` | consumo por dia, provedor e modelo (14 dias) e estado dos limiters |
| `GET/PUT /api/settings` | configurações validadas (chave existente, tipo, regras de domínio); cada alteração é auditada |
| `GET /api/segment-references` | operador e administrador: referências de ticket |
| `POST/PATCH/DELETE /api/segment-references[/{id}]` | somente administrador |

## Operação de dados
- Seed inicial de referências: `seeds/segment_references.py` (`seed_segment_references`, idempotente, só insere se a tabela estiver vazia). Executar com `cd backend && .venv/bin/python -m app.seeds.segment_references`. Revisar antes de usar em decisões.
- Worker: `cd backend && .venv/bin/python -m app.pipeline.worker`.
