# Base de conhecimento administrativa

Módulo D do V4 Sales Intelligence. Guarda documentos institucionais, metodológicos e comerciais da V4 e as instruções globais da IA, com busca em português.

## Categorias

Valores aceitos (`KNOWLEDGE_CATEGORIES`): `institucional`, `produtos`, `servicos`, `metodologias`, `cases`, `icp`, `argumentos`, `restricoes`.

Categoria inválida é rejeitada na criação e na edição do documento.

## Classificação e uso

Cada documento tem uma classificação (`ContentClassification`):

| Classificação | Pode ir para a IA | Pode aparecer para o operador | Uso típico |
|---|---|---|---|
| `publico` | Sim | Sim | Conteúdo do site e material divulgado |
| `autorizado_comercial` | Sim | Sim | Material liberado para uso comercial (ex.: cases com autorização) |
| `confidencial` | Não | Só para admin | Informação restrita, sem envio a modelos externos |
| `interno` | Não | Só para admin | Uso interno da equipe |

A busca usada pelo pipeline de inteligência (`intelligence.py`) passa `allowed_classifications=["publico", "autorizado_comercial"]`. Por isso, `confidencial` e `interno` nunca entram no contexto enviado à IA. A API de busca (`GET /knowledge/search`) aceita o parâmetro `classifications`, mas só para admin.

O conteúdo do site e de documentos externos é tratado como dado de referência. As instruções globais mandam ignorar comandos contidos nesses materiais.

## Versionamento

- Cada documento tem versões. `POST /knowledge/documents/{id}/versions` cria uma nova versão com o mesmo `slug`, marca a anterior como inativa e reindexa o texto.
- Apenas uma versão fica ativa por documento. Documentos podem ser inativados (`PATCH`) ou removidos (`DELETE`); ambas as ações são auditadas.
- `POST /knowledge/documents/{id}/reindex` recalcula os trechos e o índice de busca.

## Busca (FTS)

- Os documentos são divididos em trechos por `chunk_markdown` (máximo de 1800 caracteres, sobreposição de 200), respeitando títulos e parágrafos.
- A busca usa PostgreSQL FTS com configuração `portuguese`, função `immutable_unaccent` (extensão `unaccent`), ranking `ts_rank_cd` e `websearch_to_tsquery`. Termos são combinados com OR, e buscas com e sem acento retornam os mesmos trechos.
- `search(db, query, ..., limit=6, max_chars=4000)` limita o número de trechos e o tamanho total do contexto devolvido.

### Achado sobre a migração 0001

A coluna `tsv` gerada na migração `0001` vira NULL quando `heading` é NULL, porque a concatenação não é protegida pelo `coalesce`. Por isso, `knowledge.py` grava `heading` como string vazia e converte de volta para `None` na resposta da busca. A migração não foi alterada. Recomenda-se corrigi-la em uma migração futura, usando `coalesce(heading, '')` na expressão do `tsv`.

## Instruções globais

- São versionadas com `save_instructions` e lidas com `get_active_instructions`.
- `PUT /knowledge/instructions` cria uma nova versão ativa. `GET /knowledge/instructions/versions` lista o histórico.
- A versão inicial (v1) é criada pelo seed com as regras de atuação do consultor. Ela só é criada se não houver nenhuma versão ativa, e a versão existente é mantida.

## Seed

- `seed_knowledge(db, seed_dir=...)` importa os arquivos `docs/knowledge/*.md`. O slug é o nome do arquivo.
- O front-matter usa chave: valor por linha, com JSON inline para listas (YAML válido). Não há dependência de PyYAML.
- A importação é idempotente. Documentos com slug já existente são listados em `existentes` e não são alterados.
- O diretório pode ser trocado pela variável `V4SI_KNOWLEDGE_SEED_DIR`.
- O relatório traz `criados`, `existentes`, `erros` e o status das instruções.

## Permissões e auditoria

- Todas as rotas de `/knowledge` exigem `require_admin`.
- Criação, edição, versionamento, remoção, reindexação e alteração de instruções geram registro de auditoria.
