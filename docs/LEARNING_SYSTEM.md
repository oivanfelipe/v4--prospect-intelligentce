# Sistema de aprendizado (Laboratório de inteligência)

Aprendizado **supervisionado sem fine-tuning**: a revisão humana vira exemplos e regras que entram no prompt
de relatórios futuros. Nada é treinado; o que muda é o contexto enviado à IA, sempre rastreável por versão.

## Fluxo

```
relatório (IntelligenceReport, versão N)
   │  amostragem (sorteio manual pelo admin, ou in_sample automático)
   ▼
revisão (IntelligenceReview): veredito por dimensão + geral + feedback
   │
   ├─ aprovada / parcialmente_aprovada ─► LearningExample "positivo" (campos das dimensões aprovadas)
   ├─ reprovada COM correção ───────────► LearningExample "negativo_corrigido" (bad_output → good_output)
   ├─ reprovada SEM correção ───────────► nada (não vira exemplo nem regra)
   └─ regra derivada (qualquer veredito, exceto reprovação sem correção)
                                        ► StrategyRule status "sugerida", origin "feedback"
                                          └─ admin aprova ─► status "ativa"
```

Regras são sempre **sugeridas** até ação explícita de administrador (`PATCH /api/lab/rules/{id}` com
`status: "ativa"`, que grava `approved_by` e `approved_at`). A IA também pode sugerir regras
(`POST /api/lab/rules/suggest`, origin "ia"), com o mesmo tratamento.

## Amostragem

Modos de `POST /api/lab/samples/draw`:

| Modo | Seleção |
|---|---|
| `random` | sorteio aleatório entre relatórios atuais ainda não aprovados |
| `segment` | só o segmento informado (obrigatório) |
| `low_confidence` | `confidence = baixa` |
| `high_score` | score ≥ `lab.auto_sample_score` (80) |
| `new_prompt` | relatórios da versão de instruções mais recente |

Amostragem automática (`in_sample`, com `sample_reason`) ao gerar o relatório: sorteio com probabilidade
`lab.sample_rate` (10%), confiança baixa, score alto, ou as primeiras `lab.new_prompt_sample_size` (5)
gerações de cada versão de instruções (para ver o efeito de uma mudança de prompt logo cedo).

## Exemplos (`learning_examples`)

- **Situação** (`situation`): resumo sem identificação — segmento, modelo de negócio, maturidade, ticket,
  prioridade. Nunca o nome da empresa.
- **Recuperação**: `find_examples` faz busca FTS (`tsv`, configuração `portuguese`, sem acentos) com segmento,
  subsegmento, rótulo de maturidade e modelo; sem termos, usa os mais recentes ativos. Limite: 2 exemplos por
  geração, para caber no orçamento de contexto.
- **Desativação**: `PATCH /api/lab/examples/{id}` com `active: false` tira o exemplo de circulação sem apagá-lo.

## Correções para a mesma empresa

`POST /api/lab/reports/{id}/regenerate` enfileira o estágio `intelligence` com o payload
`{corrections, parent_report_id}`. O contexto ganha o bloco `correcoes_do_administrador_para_esta_empresa`
(prioridade máxima) e a nova versão é gravada com `parent_report_id` apontando para o relatório revisado.
A execução passa pelo rate limiter normal, então respeita a cota.

## Comparação e métricas

- `GET /api/lab/reports/{a}/compare/{b}`: diferença campo a campo. Listas mostram `adicionados` e `removidos`;
  textos e objetos mostram os dois valores quando alterados.
- `GET /api/lab/metrics`: taxa de aprovação geral, por dimensão (sem contar `nao_avaliada`), por segmento,
  por versão de instruções e motivos recorrentes (texto normalizado em minúsculas).
- **Amostra pequena**: abaixo de `lab.min_sample_for_conclusions` (30), o campo `aviso` diz
  "amostra pequena — não conclusivo". Não tome decisões de prompt com menos de 30 revisões.

## Limites e cuidados

- Aprendizado é feito por revisão humana. Um único revisor é um viés: prefira duas revisões em amostras
  de segmentos novos antes de ativar uma regra.
- Exemplos e regras entram no prompt, então um exemplo ruim afeta todas as empresas do mesmo perfil.
  Desative o exemplo se a métrica da versão cair.
- O feedback do laboratório **nunca** sai pela API externa nem pela exportação.
- A sugestão de regras por IA envia apenas veredito, dimensões e motivo truncado (200 caracteres) dos
  feedbacks: sem nome de empresa, sem texto do relatório, sem contexto de aplicação.
