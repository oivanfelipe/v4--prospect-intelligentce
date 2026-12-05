# O que depende de você

Tudo o que era possível sem acesso à sua infraestrutura e às suas credenciais já está pronto, testado (451 testes automatizados) e validado de ponta a ponta com empresas reais (BrasilAPI → crawler → score → Groq). O que falta está abaixo, em ordem de execução.

## 1. Decisões (resolvidas em 2026-12-05)
| # | Decisão | Resultado |
|---|---|---|
| 1 | Associações, ONGs, órgãos públicos e organizações internacionais | **Excluídos** (inelegível confirmado, por natureza jurídica — D16) |
| 2 | MEI = inelegível confirmado; ME = provável inelegível (revisão) | Confirmado |
| 3 | Pesos do score 30/25/20/10/10/5 e A exige completude ≥ 60% | Mantido |
| 4 | Análise reprovada no Laboratório continua visível na API externa, sem a mensagem sugerida | Padrão mantido |
| 5 | Amostragem do Laboratório: 10% + críticos | Padrão mantido (`lab.sample_rate`) |

## 2. Deploy na VPS (≈ 30 min)
Siga `docs/DEPLOYMENT.md`. Resumo:
1. `git clone` do repositório em `/opt/v4si`.
2. `cp .env.example .env` e preencher: `V4SI_SECRET_KEY`, `POSTGRES_PASSWORD`, `V4SI_DATABASE_URL`, `V4SI_BOOTSTRAP_ADMIN_EMAIL/PASSWORD`, `V4SI_CORS_ORIGINS`, **`V4SI_GROQ_API_KEY`** (console.groq.com → API Keys).
3. `docker compose -f infra/docker-compose.yml up -d --build`.
4. Publicar `127.0.0.1:3100` via Cloudflare Tunnel ou proxy reverso existente (subdomínio à sua escolha).
5. Agendar backup diário (`pg_dump`, comando no doc).

A stack é isolada (containers, rede e volumes `v4si_*`) e não altera nada nas aplicações existentes.

## 3. Credenciais
| Integração | Liga | Como obter | Custo |
|---|---|---|---|
| **Groq** (obrigatória p/ IA) | Inteligência estratégica | console.groq.com → API Keys → `V4SI_GROQ_API_KEY` | Grátis |
| **PageSpeed Insights** | Performance mobile | Chave em `V4SI_PAGESPEED_API_KEY` | Grátis (25k/dia) |
| **Google Ads API** (conta V4) | Demanda de busca (Keyword Planner) | Developer token **Basic ou Standard** + OAuth (client id/secret + refresh token) em `secrets/google-ads.yaml`; `V4SI_GOOGLE_ADS_CUSTOMER_ID` (conta cliente) e `login_customer_id` (MCC) no yaml. Só leitura | Grátis (não cria campanhas) |
| **Cases** (opcional) | Biblioteca de cases | **Sem credencial**: Admin → Cases → enviar o .xlsx ou colar o link do Google Sheets ("qualquer pessoa com o link: leitor"). Service account fica como alternativa | Grátis |

Sem essas credenciais a aplicação funciona: as etapas correspondentes aparecem como **"indisponível"** e não bloqueiam o pipeline.

## 4. Conteúdo (o que dá inteligência real)
1. **Revisar** os 8 documentos institucionais em Admin → Conhecimento (coletados do site oficial em 2026-12-05). Foram registradas inconsistências do próprio site — ex.: os pilares Saber/Ter/Executar/Performar só aparecem no FAQ de /atendimento.
2. **Cadastrar cases reais** a partir do template (Admin → Cases → Baixar template; apague os 2 exemplos fictícios) e enviar o .xlsx ou o link. Sem cases, o app funciona e o matching informa "nenhum case compatível".
3. Revisar a tabela de **referências de ticket por segmento** (42 segmentos-semente marcados "revisar").
4. Ajustar as **Instruções globais** (identidade/tom) se quiser.

## 5. Validação operacional (Fase 10)
1. Importe uma lista real de 50 empresas → revise o mapeamento → acompanhe em Admin → Processamento.
2. Avalie ~10 análises no Laboratório (é isso que alimenta o aprendizado).
3. Repita com 100. Acompanhe: cobertura de CNPJ, % desqualificadas, tokens/empresa, prontas/dia.

### Capacidade esperada (medida)
- Uma análise completa consome ~5,3 mil tokens na Groq (≈ 3,8k entrada + 1,5k saída, incluindo raciocínio do gpt-oss).
- Limite de 8k tokens/min por modelo ⇒ ~1 análise/min/modelo; 3 modelos gratuitos em rotação.
- **Limites confirmados** (docs oficiais da Groq, plano gratuito): gpt-oss-120b, gpt-oss-20b e qwen3.8-27b com 30 RPM, 1K RPD, 8K TPM e **200K TPD** cada. Dá ≈ 35–40 análises por modelo ⇒ **~100–120 empresas/dia** com os 3 modelos. As etapas sem IA (CNPJ, site, tags, score) não têm esse teto. A meta de 150/dia depende do limite efetivo da conta.

## 6. Limitações conhecidas
- **Busca web (DDGS)** foi bloqueada/limitada no ambiente de desenvolvimento ("No results"). Na VPS tende a funcionar melhor; se não funcionar, a descoberta de CNPJ depende do site da empresa (rodapé/política de privacidade — que funcionou no teste real) e da lista importada.
- Detecção de tags usa HTML estático; tags carregadas só via GTM aparecem como "inconclusiva". O modo navegador (Playwright) está implementado mas desligado (`V4SI_USE_BROWSER=true` + imagem com Playwright).
- Rate limit da API externa e reserva de cota da Groq são por processo — rode **um** worker (o padrão).
- Cases por link: sincronização automática a cada 6 h (`cases.sync_interval_hours`) e manual pelo botão "Sincronizar agora". Upload de .xlsx é pontual (reenviar quando mudar).
