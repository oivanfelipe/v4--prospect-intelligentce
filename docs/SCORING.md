# Score, completude e prioridade

Implementação: `backend/app/services/scoring.py` (`recompute_scores`). Financeiro: `services/financial.py`.
Ticket: `services/ticket.py`. Pesos e pontos ficam em configurações administráveis (`GET/PUT /api/settings`).

## Princípio: desconhecido não é negativo
Um critério só entra no score quando foi **avaliado**. Critério não avaliado:
- não reduz o score (sai do denominador);
- não reduz a completude;
- aparece no `score_breakdown` com `avaliado: false` e `motivo`;
- é contado no `max_possible` (teto do score se o que falta der 100%).

## Critérios e pesos (padrão)

| Critério | Peso | Quando é avaliado | Fração (`fracao`) |
|---|---|---|---|
| financeiro | 30 | status diferente de `indeterminado`, ou `indeterminado` após `qualify_financial` concluído | `score.financial_points[status]` (indeterminado = 0,4) |
| ticket | 25 | potencial diferente de `indeterminado` | `score.ticket_points` (muito_alto 1,0; alto 0,8; médio 0,5; baixo 0,2) |
| maturidade | 20 | `marketing_maturity` medido (estágio `website`) | `score.maturity_points` por nível: N0 0,2; N1 0,4; N2 1,0; N3 1,0; N4 0,7 |
| icp | 10 | cadastro presente | proporção de 4 critérios: situação ATIVA, segmento com referência ativa, modelo de negócio conhecido, UF presente |
| case | 10 | estágio `match_cases` concluído | `min(1, melhor CaseMatch.score / 100)`; sem case compatível = 0 |
| momento | 5 | estágio `signals` concluído | 0 sinais = 0; 1 sinal = 0,5; 2+ = 1,0 (sinal com relevância >= 0,6, ou vaga comercial/marketing) |

Pesos somam 100. O `score.weights` pode ser alterado, desde que tenha exatamente esses seis critérios e soma positiva.

## Fórmulas

- `pontos = peso x fração` (só para critérios avaliados)
- `score = 100 x soma(pontos) / soma(pesos avaliados)` — `null` se nada foi avaliado
- `completude = soma(pesos avaliados) / soma(pesos)`
- `max_possible = 100 x (soma(pontos) + soma(pesos não avaliados)) / soma(pesos)`

Exemplo: só o financeiro avaliado, como `provavelmente_elegivel` (fração 0,75):
pontos = 30 x 0,75 = 22,5; score = 75; completude = 0,30; max_possible = (22,5 + 70) = 92,5.

## Prioridade comercial (A–D)

1. `financial_status = inelegivel_confirmado` ⇒ **D**, sempre.
2. Nenhum critério avaliado ⇒ `null` (sem prioridade ainda).
3. Bandas (`score.priority_bands`): A ≥ 80, B ≥ 60, C ≥ 40, senão D.
4. **A exige completude ≥ 60%** (`score.min_completeness_for_A`). Score alto com completude baixa vira **B provisória** (motivo registrado em `score_breakdown.prioridade.motivo`).
5. `priority_is_final` = estágio `intelligence` concluído. Antes disso a prioridade é parcial.

## Confiança (`confidence`)
- `baixa`: sem score, ou completude < 50%.
- `alta`: completude >= 80% **e** (`revenue_confirmed` **ou** financeiro `provavelmente_elegivel` com CNPJ aceito).
- `media`: demais casos com completude >= 50%.

## Prioridade de processamento (`processing_priority`, 0–100)
Separada do score comercial. **Não usa o critério case.** Decide a ordem da fila de estágios caros.

```
valor = 100 x (0,4 x f_financeiro + 0,3 x f_ticket + 0,3 x f_maturidade)
  f_financeiro = score.financial_points[status]   (indeterminado = 0,4)
  f_ticket     = score.ticket_points[potencial]   (indeterminado/desconhecido = 0,5)
  f_maturidade = score.maturity_points[nível]     (desconhecido = 0,5)
+ processing.manual_boost (30) se prioridade manual
inelegivel_confirmado => 0; limitado a [0, 100]
```
O envelhecimento (`processing.aging_points_per_day`, padrão 1 ponto/dia) é aplicado pela fila, não aqui.

## Histórico
`company_score_history` recebe um registro somente quando **score, completude ou prioridade mudam**. Guarda o `score_breakdown` e uma versão dos pesos (`pesos-<hash>`), para explicar mudanças ao longo do tempo.

## Regras financeiras (`services/financial.py`, versão `fin-1.0`)

Ordem (a primeira que se aplica decide):
1. **Faturamento manual confirmado** (`is_verified` ou `kind=confirmada`, `structured.monthly_revenue`): `elegivel_confirmado` se >= `qualification.min_monthly_revenue` (R$ 100 mil/mês), senão `inelegivel_confirmado`. Marca `revenue_confirmed = true`.
2. **Regulatório**:
   - MEI (`opcao_pelo_mei` ou porte MEI): política `qualification.mei_policy` (padrão `inelegivel_confirmado`; teto legal R$ 81 mil/ano).
   - Natureza jurídica fora do ICP (decisão do solicitante, 2026-12-05): grupos `qualification.excluded_legal_nature_groups` (padrão `1` administração pública, `3` entidades sem fins lucrativos — associações, fundações, organizações religiosas, sindicatos, partidos, condomínios —, `5` organizações internacionais) e códigos avulsos `qualification.excluded_legal_nature_codes` (ex.: `2011` empresa pública, não excluída por padrão). Política `qualification.legal_nature_policy` (padrão `inelegivel_confirmado`). Usa o código da Receita; sem código, reconhece pelo texto. **Vence até faturamento manual confirmado**, porque é critério de ICP, não de porte.
   - Situação cadastral diferente de ATIVA: política `qualification.inactive_policy` (padrão `inelegivel_confirmado`).
3. **Faturamento manual sem confirmação** (relato/estimativa): `provavelmente_elegivel` ou `provavelmente_inelegivel`.
4. **Indicadores de porte**: ME ⇒ `provavelmente_inelegivel`; EPP ⇒ `indeterminado` (faixa cruza R$ 1,2 mi); DEMAIS ⇒ `provavelmente_elegivel`; sem porte ⇒ `indeterminado`.

Sinais fracos: para ME, capital social >= R$ 1 mi **e** >= 5 anos de atividade, ou empresas da mesma raiz de CNPJ na base, elevam para `indeterminado`. Capital social **nunca** vira faturamento; optante do Simples é só informativo.

Conflitos: se o dado automático e o manual divergem (elegível x inelegível), grava `Evidence(field="conflito:faturamento")`. O manual prevalece, e o regulatório só cede ao manual **confirmado**.

## Regras de ticket (`services/ticket.py`, versão `ticket-1.0`)
1. Ticket médio manual (`structured.avg_ticket`): `muito_alto` >= R$ 50 mil; `alto` >= R$ 10 mil; `medio` >= R$ 1 mil; senão `baixo`. Vence as demais fontes.
2. Referência de segmento ativa (`segment_references`), nesta ordem: segmento igual ao da empresa; prefixo CNAE principal (o mais longo vence); palavras-chave com RapidFuzz `partial_ratio >= 90` em segmento, nome, CNAE e texto do site.
3. Heurística (ajuste de um nível): 2 ou mais termos de venda consultiva (`orçamento`, `solicite uma proposta`, `fale com um consultor`, `projetos`, `contratos`...) elevam; 2 ou mais termos de varejo (`delivery`, `cardápio`, `promoção`...) reduzem. Um termo isolado só é registrado.

Preços públicos (`R$`) encontrados no site são gravados como `Evidence(field="preco_publico")` e em `profile.ticket.prices`. Não alteram o potencial.

## Exemplos de leitura

- Empresa com CNPJ ATIVA, porte DEMAIS, sem outros dados: financeiro 0,75 avaliado, score ~75, completude ~0,3, prioridade **B provisória** (completude abaixo de 60%).
- MEI ativo com ticket alto e maturidade N2: prioridade **D** e `processing_priority = 0`, mesmo com score alto.
- Ticket desconhecido e site sem sinais: critério ticket não avaliado; nenhuma penalidade.
