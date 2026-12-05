# Planilha de cases (upload, link do Google Sheets ou service account)

Fonte de verdade da biblioteca de cases, indicadores, argumentos comerciais, critérios de ICP e referências de mercado. A biblioteca de cases é **opcional**: sem ela o app funciona e o matching informa "nenhum case compatível". O sistema **lê** a planilha e **nunca escreve** nela.

## Fontes (Admin → Cases → Planilha de cases)
| Fonte | Como | Atualização | Privacidade |
|---|---|---|---|
| **Upload de .xlsx** | No Google Sheets: Arquivo → Fazer download → .xlsx; enviar em "Enviar arquivo" (`POST /api/cases/upload`) | Pontual: reenviar quando mudar | A mais privada (nada fica público) |
| **Link do Google Sheets** | Compartilhar como "Qualquer pessoa com o link: leitor" e colar o link (`PUT /api/cases/source`) | Agora + automática a cada `cases.sync_interval_hours` (6 h) e pelo botão "Sincronizar agora" | Quem tiver o link vê a planilha |
| **Service account** | `V4SI_GOOGLE_SERVICE_ACCOUNT_FILE` + `V4SI_CASES_SPREADSHEET_ID` | Igual ao link | Planilha privada, compartilhada só com a service account |

Precedência: link configurado no app > service account > nenhuma. Remover o link (`DELETE /api/cases/source`) não apaga os cases já importados. As abas são reconhecidas sem diferenciar maiúsculas/acentos; números, datas e percentuais nativos do XLSX são convertidos para o formato pt-BR antes da validação. O modelo pronto para preencher está em `backend/templates/cases_template.xlsx`, gerado por `backend/scripts/build_cases_template.py`, e pode ser baixado em `GET /api/cases/template`.

Esta página descreve as colunas. A definição das colunas está em `backend/app/services/sheets_sync.py` (fonte única); se ela mudar, regenere o template e atualize esta página.

> Observação: a seção 16 do documento-mestre citada no escopo não está no repositório. As colunas abaixo foram derivadas dos modelos (`app/models/cases.py`, `app/models/companies.py`) e do contrato da API (`docs/API.md`).

## Abas de sincronização

As abas de sincronização têm nomes exatos: `CASES`, `INDICADORES`, `ARGUMENTOS`, `ICP`, `REFERÊNCIAS DE MERCADO`. As abas `LEIA-ME` e `LISTAS` existem no template e são ignoradas pelo sistema. A primeira linha de cada aba é o cabeçalho.

Chave de identidade (upsert):

| Aba | Chave | Campo no banco |
|---|---|---|
| CASES | ID do case | `cases.case_code` |
| INDICADORES | Código do indicador | `case_metrics.metric_code` |
| ARGUMENTOS | Código | `commercial_arguments.code` |
| ICP | Critério | `icp_criteria.criterion` |
| REFERÊNCIAS DE MERCADO | Segmento + Subsegmento + Modelo de negócio | `segment_references` |

ICP e REFERÊNCIAS não têm código próprio no modelo; a chave acima é a identidade usada na sincronização.

## CASES

| Coluna | Campo | Tipo / valores | Obrigatória |
|---|---|---|---|
| ID do case | `case_code` | texto | Sim |
| Nome do cliente (interno) | `client_name` | texto | Sim |
| Nome público | `public_name` | texto | Não |
| Site | `website` | texto | Não |
| Segmento | `segment` | texto | Sim |
| Subsegmento | `subsegment` | texto | Não |
| Modelo de negócio | `business_model` | B2B, B2C ou B2B2C | Sim |
| Produtos | `products` | texto | Não |
| Público-alvo | `target_audience` | texto | Não |
| Ticket médio | `avg_ticket` | texto | Não |
| Ciclo comercial | `sales_cycle` | texto | Não |
| Região | `region` | texto | Não |
| Cenário inicial | `initial_scenario` | texto | Não |
| Problema principal | `main_problem` | texto | Sim |
| Gargalo | `bottleneck` | texto | Não |
| Objetivo | `objective` | texto | Não |
| Estratégia | `strategy` | texto | Não |
| Soluções V4 | `v4_solutions` | lista (separar por ;) | Não |
| Canais | `channels` | lista (separar por ;) | Não |
| Período | `period` | texto | Não |
| Resumo executivo | `executive_summary` | texto | Não |
| Argumento comercial | `commercial_argument` | texto | Não |
| Link de evidência | `evidence_url` | texto | Não |
| Autorização de divulgação | `disclosure_authorized` | Sim/Não | Sim |
| Responsável | `owner` | texto | Não |
| Status | `status` | ativo, inativo, rascunho | Sim |
| Última atualização | `sheet_updated_at` | dd/mm/aaaa | Não |

## INDICADORES

| Coluna | Campo | Tipo / valores | Obrigatória |
|---|---|---|---|
| Código do indicador | `metric_code` | texto | Sim |
| ID do case | `case_code` | texto | Sim |
| Nome do indicador | `name` | texto | Sim |
| Categoria | `category` | Aquisição, Qualificação, Comercial, Financeiro, E-commerce, Retenção | Sim |
| Definição | `definition` | texto | Não |
| Unidade | `unit` | R$, %, un, x, dias | Sim |
| Valor inicial | `initial_value` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Valor final | `final_value` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Numerador inicial | `initial_numerator` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Denominador inicial | `initial_denominator` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Numerador final | `final_numerator` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Denominador final | `final_denominator` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Período inicial | `initial_period` | texto | Não |
| Período final | `final_period` | texto | Não |
| Fonte | `source` | texto | Não |
| Link de evidência | `evidence_url` | texto | Não |
| Autorização de divulgação | `disclosure_authorized` | Sim/Não | Sim |
| Status de validação | `validation_status` | Validado, Pendente, Inválido | Sim |
| Observações | `notes` | texto | Não |
| Variação absoluta (calculada) | — | calculado (conferência) | Não |
| Variação % (calculada) | — | calculado (conferência) | Não |
| Variação p.p. (calculada) | — | calculado (conferência) | Não |

## ARGUMENTOS

| Coluna | Campo | Tipo / valores | Obrigatória |
|---|---|---|---|
| Código | `code` | texto | Sim |
| Gatilho | `trigger` | texto | Sim |
| Categoria | `category` | texto | Não |
| Problema de negócio | `business_problem` | texto | Não |
| Hipótese | `hypothesis` | texto | Não |
| Solução V4 | `v4_solution` | texto | Não |
| Pergunta de validação | `validation_question` | texto | Não |
| Direção | `direction` | texto | Não |
| Restrições | `restrictions` | texto | Não |
| Status | `status` | ativo, inativo | Não |

## ICP

| Coluna | Campo | Tipo / valores | Obrigatória |
|---|---|---|---|
| Critério | `criterion` | texto | Sim |
| Categoria | `category` | texto | Não |
| Condição | `condition` | texto | Sim |
| Peso | `weight` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Eliminatório | `eliminatory` | Sim/Não | Não |
| Prioridade | `priority` | texto | Não |
| Confiança mínima | `required_confidence` | Alta, Média, Baixa | Não |
| Observações | `notes` | texto | Não |
| Status | `status` | ativo, inativo | Não |

## REFERÊNCIAS DE MERCADO

| Coluna | Campo | Tipo / valores | Obrigatória |
|---|---|---|---|
| Segmento | `segment` | texto | Sim |
| Subsegmento | `subsegment` | texto | Não |
| Modelo de negócio | `business_model` | B2B, B2C ou B2B2C | Não |
| Palavras-chave | `keywords` | lista (separar por ;) | Não |
| Prefixos CNAE | `cnae_prefixes` | lista (separar por ;) | Não |
| Potencial de ticket | `ticket_potential` | Muito alto, Alto, Médio, Baixo, Indeterminado | Sim |
| Ticket mínimo | `ticket_min` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Ticket máximo | `ticket_max` | número pt-BR (1.234,56 ou 12,5%) | Não |
| Características | `characteristics` | texto | Não |
| Argumentos | `arguments` | texto | Não |
| Soluções | `solutions` | texto | Não |
| Status | `active` | ativo, inativo | Não |

## Listas (validações de dados)

Os valores de cada lista suspensa vêm da aba `LISTAS` do template:

- **Status (cases):** ativo, inativo, rascunho
- **Status (argumentos e ICP):** ativo, inativo
- **Autorização de divulgação / Eliminatório:** Sim, Não
- **Modelo de negócio:** B2B, B2C, B2B2C
- **Categoria de indicador:** Aquisição, Qualificação, Comercial, Financeiro, E-commerce, Retenção
- **Unidade:** R$, %, un, x, dias
- **Status de validação:** Validado, Pendente, Inválido
- **Potencial de ticket:** Muito alto, Alto, Médio, Baixo, Indeterminado
- **Confiança mínima:** Alta, Média, Baixa

Valores fora da lista são aceitos na planilha, mas são registrados como inválidos na sincronização.

## Regras de processamento

**Formatação de números.** Aceita formato brasileiro (`1.234,56`, `12,5%`, `R$ 85,00`) e também `12.5` (ponto decimal; `1.234` sem vírgula é lido como milhar). Texto sem número válido é registrado como erro.

**Variações.** Variação absoluta, percentual e em pontos percentuais são sempre recalculadas pelo sistema (`app/services/case_metrics.py`). As colunas `Variação ... (calculada)` são só conferência: se o valor da planilha divergir do recalculado, a divergência fica em `calc_notes`.

**Taxas.** Quando a unidade é `%` e numerador e denominador são informados, a taxa é recalculada (numerador ÷ denominador × 100). Divergência superior a 0,5 p.p. em relação ao valor informado é registrada.

**Autorização de divulgação.** Só `Sim` libera o case (e seus indicadores autorizados) para operadores e para a busca de matching. `Não` ou vazio mantém o registro interno.

**Exemplos fictícios.** Cases com `EXEMPLO FICTÍCIO` no nome são marcados como fictícios (`is_fictitious`). Eles nunca são recomendados, não aparecem para operadores e não entram no matching. Apague-os antes do uso real.

**Validação.** Campos obrigatórios ausentes e valores inválidos são registrados em `validation_errors` e contam como **inválidos**. A linha é importada mesmo assim, para que o administrador veja o problema. Não são importados (contam como **erros**):

- linha de CASES sem ID do case ou sem nome do cliente;
- linha de INDICADORES sem código, sem nome ou com case inexistente;
- linha de ARGUMENTOS, ICP ou REFERÊNCIAS sem a chave ou sem o campo obrigatório principal.

Indicador com `Status de validação = Validado` sem `Link de evidência` recebe o erro `validado sem link de evidência`.

**Inativação.** Registro que sai da planilha é marcado como inativo, nunca apagado:

- case: `status = inativo`;
- indicador: `validation_status = invalido` com a marca `removido da planilha`;
- argumento e critério ICP: `status = inativo`;
- referência de mercado: `active = false`.

Guarda de segurança: se uma aba que já tinha registros chega sem nenhuma linha válida, a inativação daquela aba é ignorada e fica um **aviso**. Uma aba inteira ausente ou com cabeçalho obrigatório faltando também é ignorada (aviso ou erro, conforme o caso).

**Estatísticas por aba** (gravadas em `sheet_sync_runs.stats`): `importados` (criados), `alterados` (existentes com mudança), `sem_alteracao`, `inativados`, `invalidos` (importados com `validation_errors`) e `erros` (não importados).

**Status da execução** (`sheet_sync_runs.status`): `ok`, `com_erros`, `nao_configurado` (nenhuma fonte: sem link, sem service account), `falha` (erro ao ler a planilha; a mensagem não inclui credenciais).

**Disparo.** `POST /api/cases/sync` (admin). Não há agendamento periódico nesta versão.

## Configuração

| Variável | Uso |
|---|---|
| `V4SI_GOOGLE_SERVICE_ACCOUNT_FILE` | caminho do JSON da service account (fora do repositório) |
| `V4SI_CASES_SPREADSHEET_ID` | ID da planilha (trecho da URL entre `/d/` e `/edit`) |

A service account precisa de acesso de leitura à planilha. Nunca commitar o arquivo JSON (`.gitignore` já cobre `service-account*.json`).
