# V4 Sales Intelligence — Revisão Técnica (Fase 0)

> Data: 2026-12-05 · Autor: revisão arquitetural assistida por IA · Status: **aprovada pelo solicitante para execução** (instrução: "analise, ajuste e execute tudo que for possível").
> Itens marcados **[VALIDADO]** foram testados neste ambiente. Itens **[A VALIDAR]** dependem de credenciais/infra do usuário.

---

## 1. Compreensão do produto

Um **motor de pré-prospecção**: recebe empresas (lista ou cadastro manual), descobre quem são, elimina rápido as que não têm porte (≥ R$ 100 mil/mês), ordena as restantes por potencial econômico × ticket × maturidade digital, e só então gasta recursos caros (crawling profundo, demanda de busca, IA) nas mais promissoras. A saída é um **dossiê consultivo com evidências** (fatos ≠ hipóteses ≠ desconhecidos) consumido por humanos (tabela + dossiê) e por agentes externos (API versionada). O sistema aprende por **feedback supervisionado** (exemplos aprovados + regras aprovadas), sem fine-tuning.

Não é CRM, não é outbound. O "produto" é a pergunta *"por que essa empresa, por que agora, com qual case e com qual pergunta de abertura?"*.

## 2. Análise crítica do escopo

### 2.1 Gargalo real: cota do LLM (não CPU, não crawling)
Medido nos cabeçalhos da Groq **[VALIDADO]**, conta atual, por modelo:

| Modelo | Req/min | Req/dia | Tokens/min |
|---|---|---|---|
| openai/gpt-oss-120b | — | 1.000 | 8.000 |
| openai/gpt-oss-20b | — | 1.000 | 8.000 |
| qwen/qwen3.8-27b | — | 1.000 | 8.000 |

O plano gratuito da Groq também impõe **tokens/dia** (historicamente ~200k para modelos grandes), que **não aparece nos headers** → o rate limiter precisa aprender o teto a partir de respostas 429 e da configuração administrativa.

**Consequência:** com 8k TPM, uma análise de ~5k tokens (entrada+saída) ≈ 1 análise/min/modelo. 150 empresas/dia × 5k = 750k tokens/dia → **excede um único modelo**. Decisões:
1. **Uma única chamada de IA por empresa na etapa final** (dossiê estruturado em JSON) — todo o resto é determinístico.
2. Contexto compacto: **orçamento de ~3.500 tokens de entrada + ~1.200 de saída**, com extratos selecionados, não páginas inteiras.
3. Rotação entre modelos com limites próprios (cada modelo tem cota independente), com o 120b como primário.
4. Classificações auxiliares (segmento, produtos) por regra + IA *apenas* quando a regra falha, com **cache por domínio**.
5. Meta de 100–150/dia é plausível **só** com esses quatro pontos; o limiter reduz o ritmo automaticamente.

### 2.2 Complexidades desnecessárias (cortadas ou adiadas)
| Proposto | Decisão | Motivo |
|---|---|---|
| Crawl4AI | **Não usar no MVP** | Puxa Playwright + dependências pesadas e LLM-extraction que não usaremos. `httpx` + `selectolax` + `trafilatura` resolvem 90%; Playwright só para DOM renderizado/rede na detecção de tags. |
| Sentence Transformers + pgvector | **Adiar (Fase 2 do produto)** | Torch (~2 GB) e pgvector exigem imagem custom. Base de conhecimento inicial é pequena (dezenas de docs): **PostgreSQL FTS (`portuguese` + `unaccent`) + metadados** basta. Colunas preparadas para embeddings futuros. |
| SearXNG | **Não usar** | Mais um container para manter; DDGS + Google News RSS cobrem a necessidade superficial. |
| JobSpy | **Não usar** | Raspa LinkedIn/Indeed/Glassdoor (ToS + bloqueios). Vagas: busca DDGS `site:gupy.io`/páginas de carreira + página "Trabalhe Conosco" do próprio site. |
| Redis/Celery | **Não usar** | Fila em Postgres com `FOR UPDATE SKIP LOCKED` + lease atende folgadamente ~5–10k tarefas/dia. |
| Base nacional de CNPJ local (Minha Receita self-hosted) | **Não importar agora** | Dump da Receita ≈ 6 GB zip / 60M+ estabelecimentos → ~80–100 GB em Postgres com índices. Usar API pública Minha Receita + BrasilAPI com cache permanente local. Reavaliar se o volume justificar (import filtrado por UF/CNAE). |
| 40+ tabelas listadas | **Consolidar para ~30** | Ver seção 8. Perfis 1:1 (financeiro, ticket, marketing) viram colunas JSONB + colunas indexáveis em `company_profiles`. |
| Next.js | **Manter** | Pedido explícito e adequado (TanStack Table). Sem SSR complexo: app autenticado, client-side contra a API FastAPI. |

### 2.3 Inconsistências nas regras de qualificação (corrigidas)
1. **Score parcial vs. desconhecido:** "não tratar desconhecido como negativo" conflita com faixas A/B/C/D absolutas. **Correção:** `score = pontos_obtidos / pontos_máximos_avaliados × 100` + `completude = pontos_máximos_avaliados / 100`. A prioridade A exige score ≥ 80 **e** completude ≥ 60%; abaixo disso, a prioridade é rotulada "provisória".
2. **Maturidade não é monotônica** (níveis 2–3 preferidos sobre 4). Tabela de pontos configurável: N0=4, N1=8, N2=20, N3=20, N4=14 (de 20).
3. **Aderência ao ICP (10) sobrepõe Potencial financeiro (30).** ICP passa a medir *apenas* critérios não financeiros (segmento-alvo, modelo B2B/B2C, região, situação cadastral).
4. **Case compatível (10) é circular** (só existe no fim, mas influencia prioridade de processamento). Separado: entra só no **score comercial final**, nunca na **prioridade de processamento**.
5. **MEI:** não é "indicador", é **teto legal** (R$ 81 mil/ano). MEI ativo ⇒ *inelegível confirmado* (evidência regulatória), salvo informação manual em contrário.
6. **Porte ME** (≤ R$ 360 mil/ano declarado) ⇒ *provavelmente inelegível* (autodeclarado, pode estar desatualizado). **EPP** (R$ 360 mil–4,8 mi) ⇒ *indeterminado* (faixa cruza o corte de R$ 1,2 mi). **"Demais"** ⇒ *provavelmente elegível*. Optante do Simples ≠ pequena.
7. **Capital social** nunca decide sozinho; entra como sinal fraco com peso baixo.
8. **Anti-starvation:** prioridade de processamento envelhece (`+1 ponto/dia na fila`, configurável).

### 2.4 Limitações das fontes brasileiras
- **Faturamento real não é público** para limitadas fechadas. A maioria ficará "provavelmente elegível/indeterminado". Isso é esperado e deve ser comunicado na UI.
- **Descoberta de CNPJ por nome** não tem API gratuita oficial. Estratégia: site (rodapé/políticas — melhor taxa de acerto) → busca web com regex de CNPJ nos snippets → validação cruzada (razão social/município via BrasilAPI) → score de confiança. Múltiplos candidatos ⇒ revisão humana.
- BrasilAPI/Minha Receita são **gratuitos sem SLA**, com limites informais. Usar cache permanente + backoff + alternância entre os dois.
- **CNPJ alfanumérico** (IN RFB 2.229/2024, vigência julho/2026): validador já suporta (DV calculado sobre `ord(c) - 48`).

### 2.5 Riscos técnicos
| Risco | Mitigação |
|---|---|
| DDGS bloqueia por volume (rate limit/CAPTCHA) | ≤ 3 consultas/empresa, pausa aleatória, circuit breaker; "falha de pesquisa" ≠ "sem resultado". |
| Google Ads Keyword Planner exige developer token **Basic/Standard** e conta com gasto para volumes exatos (senão faixas) | Validar credenciais existentes; armazenar faixa quando vier faixa; cache longo (90 dias) por termo+região. **[A VALIDAR]** |
| PageSpeed API sem chave retorna 429 **[VALIDADO]** | Exigir API key gratuita (25k/dia). Opcional no pipeline. |
| Prompt injection via conteúdo de sites | Conteúdo externo entra delimitado como dado, instrução de sistema explícita, saída validada por schema Pydantic, nenhuma ferramenta/ação disponível ao modelo. |
| SSRF no crawler | Resolução DNS + bloqueio de IPs privados/loopback/link-local/metadata, só http/https, portas 80/443, revalidação em cada redirect. |
| Dados confidenciais indo para a Groq | Só conteúdo com classificação `publico`/`autorizado_comercial` entra no prompt; manual `interno` só se marcado "autorizado para IA". |

### 2.6 Consumo estimado (VPS)
| Componente | RAM | CPU | Disco |
|---|---|---|---|
| Postgres 16 | 256–512 MB | baixo | ~50 KB/empresa (texto extraído limitado a 30 KB) → 100k empresas ≈ 5 GB |
| API FastAPI | ~150 MB | baixo | — |
| Worker (sem browser) | ~200 MB | baixo | — |
| Worker + Chromium headless (1 contexto) | +350 MB | picos | — |
| Next.js (standalone) | ~150 MB | baixo | — |
| **Total** | **~1,3–1,5 GB** | 1–2 vCPU | 10 GB reservados |

Capacidade não-IA: crawling de 8 páginas/empresa com 3 de concorrência ≈ 1.500+ empresas/dia. **O teto diário é o LLM (2.1).**

## 3. Arquitetura recomendada

```
                ┌──────────── Next.js (web) ─────────────┐
                │ tabela, dossiê, admin, laboratório      │
                └───────────────┬─────────────────────────┘
                                │ REST (cookie JWT)
 agentes externos ── API key ──►│
                ┌───────────────▼─────────────────────────┐
                │ FastAPI (api)  /api/v1  + /api/admin     │
                └───────────────┬─────────────────────────┘
                                │ SQLAlchemy
                ┌───────────────▼─────────────────────────┐
                │ PostgreSQL 16 (dados, fila, FTS, cache)  │
                └───────────────▲─────────────────────────┘
                                │ SKIP LOCKED + lease
                ┌───────────────┴─────────────────────────┐
                │ worker (mesmo código Python)             │
                │ estágios: identify→qualify→ticket→       │
                │ website→signals→demand→match→intelligence│
                │ rate limiter por provedor/modelo         │
                └─────────────────────────────────────────┘
   fontes: BrasilAPI · Minha Receita · sites · DDGS · Google News RSS
           Google Ads API · Google Sheets API · PageSpeed · Groq
```

- **Monorepo:** `backend/` (FastAPI + worker, um pacote `app`), `web/` (Next.js), `docs/`, `infra/` (compose).
- **Pipeline por estágios** como tarefas independentes na fila; cada estágio grava resultado + evidências e **reenfileira o próximo** com prioridade recalculada. Isso implementa o "processamento por degraus" naturalmente: o estágio 1 roda para todos; o 2 só para quem passou; e a ordem é decidida pelo score parcial.
- **Idempotência:** chave `(company_id, stage, input_hash)`; reexecução com mesmo input reutiliza resultado.

## 4. Repositórios e componentes

| Componente | Licença | Uso | Decisão |
|---|---|---|---|
| FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, psycopg 3 | MIT/BSD | base backend | **Usar** |
| httpx, selectolax | BSD/MIT | HTTP + parsing rápido | **Usar** |
| trafilatura 2.x | Apache-2.0 **[VALIDADO]** | extração de texto principal | **Usar** |
| Playwright (Python) | Apache-2.0 | DOM renderizado + requisições de rede (tags) | **Usar, opcional** (flag) |
| ddgs 9.x | MIT **[VALIDADO]** | busca web/notícias | **Usar** com limiter |
| feedparser | BSD | Google News RSS **[VALIDADO 200]** | **Usar** |
| RapidFuzz | MIT **[VALIDADO]** | deduplicação/matching de nomes | **Usar** |
| google-ads 35.x | Apache-2.0 **[VALIDADO]** | KeywordPlanIdeaService | **Usar** (somente leitura) |
| gspread 6.x | MIT **[VALIDADO]** | sync de cases | **Usar** |
| openpyxl, xlrd, pandas(não) | MIT/BSD | import XLSX/XLS | **Usar openpyxl + xlrd**, sem pandas |
| pypdf, python-docx | BSD/MIT | upload de conhecimento | **Usar** |
| argon2-cffi, PyJWT | MIT | auth | **Usar** |
| Crawl4AI 0.9 | Apache-2.0 | crawling LLM-friendly | **Não** (peso; ver 2.2) |
| JobSpy 1.5 | MIT | vagas | **Não** (ToS) |
| SearXNG | AGPL | metabusca | **Não** |
| Minha Receita | MIT | API CNPJ | **Usar API pública**, não self-host |
| pgvector, sentence-transformers | PostgreSQL/Apache | RAG semântico | **Adiar** |
| open-enrich, OpenGTM, autonitia-intel | — | referência | Apenas referência conceitual; não acoplar (plataformas de outbound/LLM-heavy). |
| Next.js 15, TanStack Table v8, Tailwind v4, lucide-react | MIT | frontend | **Usar** |

## 5. APIs e limitações

| API | Custo | Limite | Observação |
|---|---|---|---|
| Groq | grátis | 1k req/dia, 8k TPM por modelo **[VALIDADO]**; TPD não exposto | Gargalo principal |
| BrasilAPI CNPJ | grátis | informal (~3 req/s tolerado) **[VALIDADO 200]** | Cache permanente |
| Minha Receita (pública) | grátis | informal **[VALIDADO 200]** | Fallback da BrasilAPI |
| Google News RSS | grátis | informal **[VALIDADO 200]** | 1 consulta/empresa |
| DDGS | grátis | bloqueio adaptativo | ≤ 3 consultas/empresa |
| Google Ads API | grátis (sem mídia) | 15k ops/dia (Basic) | **[A VALIDAR]** token e conta |
| Google Sheets API | grátis | 300 req/min/projeto | Service account **[A VALIDAR]** |
| PageSpeed Insights | grátis com key | 25k/dia | Sem key: 429 **[VALIDADO]** |

## 6. Custo adicional zero
- Nenhum provedor pago no código; **nenhum fallback pago**. Provedores de IA configuráveis apenas entre gratuitos autorizados.
- Ao atingir cota: tarefa vai para `waiting_quota` com `run_after` = reset estimado (header `retry-after`/`x-ratelimit-reset-*`).
- Painel de consumo por provedor/modelo/dia (`api_usage`).

## 7. Processamento progressivo
Estágios (cada um é uma tarefa na fila):

| # | Estágio | Custo | Gate de entrada |
|---|---|---|---|
| S1 | `normalize` | CPU | importação |
| S2 | `identify` (CNPJ) | API grátis + 1 fetch | — |
| S3 | `qualify_financial` | regras | CNPJ ou dados manuais |
| S4 | `ticket` | regras + tabela de referência | não `inelegivel_confirmado` |
| S5 | `website` (crawl + tags + maturidade) | rede | idem + domínio conhecido |
| S6 | `signals` (notícias/vagas) | DDGS/RSS | prioridade ≥ limiar |
| S7 | `demand` (Keyword Planner) | Ads API | prioridade ≥ limiar + integração ativa |
| S8 | `match_cases` | regras + FTS | após S5 |
| S9 | `intelligence` | **LLM** | após S8, por ordem de prioridade |

Prioridade de processamento = `w1·econômico + w2·ticket + w3·maturidade + manual_boost + aging` — recalculada ao fim de cada estágio. Empresas `provavelmente_inelegivel` vão para `suspended` (configurável).

## 8. Banco de dados (consolidado)
Ver `docs/DATABASE.md`. Consolidações em relação à proposta:
- `company_financial_profiles` + `company_ticket_profiles` + `company_marketing_profiles` → **`company_profiles`** (1:1, colunas de status indexáveis + JSONB de detalhes).
- `company_sources` + `company_evidence` → **`evidence`** (toda afirmação tem fonte, método, data, confiança).
- `processing_jobs` + `processing_attempts` → **`tasks`** + **`task_attempts`**; `processing_queue` = a própria tabela `tasks`.
- `roles` → enum em `users.role` (2 perfis + escopos de API em `api_credentials`).
- `intelligence_reports` + `_versions` → **`intelligence_reports`** com `version` e `is_current`.
- `source_cache` + `keyword_cache` → **`http_cache`** (genérico) + **`keyword_metrics`** (estruturado, reutilizável entre empresas).

## 9. Interfaces
1. **Empresas** (tabela densa, TanStack, filtros combináveis, colunas configuráveis, chips de etapas).
2. **Dossiê** (painel lateral/página: resumo executivo no topo — leitura em 30 s — e abas).
3. **Importar** (upload → mapeamento sugerido editável → preview → confirmar).
4. **Cadastro rápido / pesquisa individual**.
5. **Admin:** Dashboard, Conhecimento, Cases, Qualificação (pesos/regras/referências), Laboratório, Processamento (fila/limites/pausa), Integrações, Usuários, Auditoria.

Identidade: a V4 usa **IBM Plex Sans** (fonte servida em `/fontes/ibm-plex-sans-latin.woff2` no site oficial) — adotada no lugar de Inter. Tokens em `web/src/styles/tokens.css` e `docs/DESIGN_SYSTEM.md`.

## 10. Plano por fases (execução)
| Fase | Entregável | Status nesta sessão |
|---|---|---|
| 0 | Esta revisão + docs | ✅ |
| 1 | Fundação: monorepo, modelos, migrações, auth, permissões, compose | executar |
| 2 | Import/normalização/dedup/cadastro/manual | executar |
| 3 | CNPJ, qualificação, ticket, score, fila | executar |
| 4 | Crawling, tags, maturidade, sinais, demanda (cliente Ads pronto, desligado sem credencial) | executar |
| 5 | Conhecimento V4 (coleta do site), uploads, FTS, Sheets (template + sync), matching | executar |
| 6 | Motor de inteligência (Groq + limiter + schema) | executar |
| 7 | Interface completa | executar |
| 8 | Laboratório | executar (MVP) |
| 9 | API externa + exportações | executar |
| 10 | Validação operacional com 50/100 empresas reais | **depende do usuário (VPS + lista real)** |

## 11. Critérios de aceite
Os 34 critérios do documento-mestre são mantidos; cada um mapeado para teste em `docs/ACCEPTANCE.md`. Acrescentados:
- A35. Nenhuma chamada a provedor pago existe no código (teste estático).
- A36. O crawler recusa IPs privados (teste unitário de SSRF).
- A37. Score parcial nunca penaliza critério não avaliado (teste).

## 12. Riscos, dúvidas e decisões para aprovação
Decisões **tomadas por padrão** (reversíveis), sinalizadas ao usuário:
1. Sem Crawl4AI/JobSpy/SearXNG/Redis/pgvector no MVP.
2. IBM Plex Sans como fonte institucional.
3. MEI ativo = inelegível confirmado; ME = provavelmente inelegível; EPP = indeterminado; Demais = provavelmente elegível.
4. Score normalizado + completude (A exige completude ≥ 60%).
5. Prioridade A/B/C/D só é "definitiva" após S9.

Pendências que **exigem o usuário** (lista final em `docs/NEXT_STEPS.md`):
- Acesso à VPS (deploy, portas, Cloudflare).
- Credenciais Google Ads (developer token nível, customer ID, OAuth) — validar Keyword Planner.
- Service account Google + planilha de cases compartilhada.
- Chave PageSpeed (gratuita).
- Confirmação do tokens/dia da conta Groq (console Groq → Limits).
- Lista real para validação (Fase 10) e primeiros cases autorizados.
