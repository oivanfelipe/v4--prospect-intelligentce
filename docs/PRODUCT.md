# Produto — V4 Sales Intelligence

Resumo do documento-mestre (briefing original do solicitante, 36 seções). Ajustes da revisão técnica estão em `ARCHITECTURE_REVIEW.md`.

## Propósito
Inteligência que **antecede** a prospecção: transformar listas não padronizadas de empresas em oportunidades qualificadas, priorizadas e contextualizadas, para que humanos ou agentes externos conquistem uma **reunião** com abordagem consultiva. Fora do escopo: outbound, WhatsApp/Evolution API, SDR, cadências, follow-up, CRM, agendamento.

Perguntas que o sistema responde: quem é a empresa; modelo de negócio; aderência ao ICP; potencial econômico; por que prospectar e por que agora; oportunidade estratégica; case V4 com identificação; solução V4 relevante; como abrir a conversa; que perguntas validam as hipóteses.

## Restrições
- Repositório, banco, containers, credenciais e API **independentes**; pode compartilhar a VPS sem interferir.
- **Custo adicional zero**: só open source, APIs/cotas gratuitas, processamento local. Cota esgotada ⇒ aguardar/reagendar. Sem fallback pago.
- Qualidade, estabilidade e custo zero acima de velocidade.

## Postura
Consultor estratégico de crescimento da V4 (marketing + vendas + receita + eficiência), não vendedor de tráfego pago. Converte evidência técnica em **pergunta estratégica**; não diagnostica sem conhecer a operação; não promete resultado; não vende tudo na primeira interação; não entrega o diagnóstico completo de graça.

## Fluxo
Importação/cadastro → padronização → deduplicação → CNPJ → qualificação econômica (eliminatória: **≥ R$ 100 mil/mês**) → potencial de ticket → maturidade de marketing → priorização → enriquecimento (site, tags, demanda, notícias, vagas) → conhecimento interno → matching de cases → inteligência → score final → entrega (tabela, dossiê, API, exportação) → avaliação administrativa e aprendizado contextual. Processamento progressivo por degraus, sem rodar tudo em todas.

## Módulos (seções do briefing)
- §6–7 Importação inteligente (CSV/XLSX/XLS, mapeamento sugerido e revisável, normalização, dedup com revisão manual) e cadastro/informação manual (categoria, fonte, data, confiança, confidencialidade, uso externo; reprocessamento parcial; manual verificado não é sobrescrito).
- §8–9 CNPJ (validação, descoberta no site/busca, candidatos sem escolha arbitrária) e qualificação financeira em 5 estados, sem inventar faturamento.
- §10–11 Degraus (elegibilidade, ticket, maturidade 0–4, enriquecimento, inteligência) e score configurável (30/25/20/10/10/5; A ≥ 80, B ≥ 60, C ≥ 40), com score parcial, completude, confiança e anti-starvation.
- §12 Website: inteligência empresarial e técnica (GTM, GA4, Ads, Meta Pixel, Clarity, Hotjar, RD, HubSpot, CRM, WhatsApp, e-commerce, SEO, performance), com status detectada/não detectada/inconclusiva/não analisada e evidência.
- §13 Demanda via Google Ads Keyword Planner (somente leitura), com cache e sem inventar volume.
- §14 Notícias e vagas superficiais, como sinal contextual.
- §15 Base de conhecimento administrativa (instruções globais, uploads, categorias, classificação interna/confidencial/autorizado/público, recuperação seletiva).
- §16–17 Cases via Google Sheets (abas CASES, INDICADORES, ARGUMENTOS, ICP, REFERÊNCIAS DE MERCADO), validação matemática de indicadores, matching por desafio (30), modelo (25), segmento (20), solução (15) e resultados (10), até 3 cases autorizados.
- §18 Inteligência estratégica em 19 blocos (resumo → fontes).
- §19 Laboratório: amostragem (~10%), avaliação por dimensão, correções, exemplos e regras aprovadas pelo admin, versões, métricas de evolução. Sem fine-tuning.
- §20–21 Interface: tabela densa (uma linha por empresa) e dossiê legível em ~30 s, identidade V4.
- §22–23 Fila persistente resiliente; meta de **100–150 empresas prontas/dia** condicionada às cotas; rate limiter real (tokens/requisições por minuto/dia, 429, Retry-After, backoff, jitter).
- §24 API REST autenticada (schema de contexto versionado 1.0) e exportações CSV/XLSX/JSON.
- §25–27 Área administrativa, permissões (admin, operador, agente externo com escopos), segurança (SSRF, prompt injection, LGPD).
- §33 34 critérios de aceite; §34 indicadores de sucesso (meta de aprovação: 85% por amostragem representativa).
