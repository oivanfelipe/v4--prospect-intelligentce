# Segurança, privacidade e uso de IA

Escopo: autenticação, permissões, chaves de API, SSRF, prompt injection, classificação de conteúdo, LGPD e
o que sai do sistema (inclusive para a Groq).

## Autenticação e permissões

| Perfil | Pode |
|---|---|
| Operador (sessão por cookie `v4si_session`, JWT httpOnly) | consultar empresas, relatórios, contexto; exportar dados autorizados |
| Administrador | tudo do operador + usuários, chaves de API, configurações, Laboratório, dashboard, regras |

- Senhas com argon2. Rotas administrativas usam `require_admin` (router ou dependência por rota).
- Toda escrita relevante gera linha em `audit_logs` (`services.audit.audit`), com `actor_type` `user` ou `api`.
  Nunca gravamos segredos nos detalhes da auditoria.

## Chaves de API para agentes (`/api/v1`)

- Cabeçalho `X-API-Key`. A chave completa aparece **uma única vez**, na criação; o banco guarda só o SHA-256.
- Prefixo (`v4si_xxxxxxxx`) identifica a credencial sem expor o segredo; comparação com `compare_digest`.
- Escopos explícitos: `companies:read`, `companies:write`, `intelligence:read`, `enrichment:write`, `jobs:read`.
  Escopo errado = 403; chave ausente, inválida, revogada ou inativa = 401.
- **Rate limit** por credencial (`rate_limit_per_minute`, janela de 60 s, em memória do processo). Excedido =
  429 com `Retry-After`. Limite por processo: com várias réplicas da API, o limite efetivo é multiplicado.
- Revogação: `POST /api/admin/api-credentials/{id}/revoke` (efeito imediato).
- Saídas da API externa não contêm campos internos: notas, prioridade manual, prioridade de processamento,
  estados de estágio, prompts, feedback do laboratório, documentos internos, `client_name` de cases.

## SSRF

- Toda URL vinda de dados (sites de empresas, links de notícias) passa por `services.http.safe_get`:
  só `http`/`https`, portas 80/443, resolução DNS com bloqueio de IPs privados, loopback, link-local,
  multicast, reservados e metadados de nuvem; revalidação em cada redirecionamento; corte de tamanho.
- O motor de inteligência não faz requisições a URLs: só lê o que o pipeline já coletou.
- Chamadas a APIs fixas (Groq, BrasilAPI) usam `httpx` com timeout e URL de configuração, não de dados.

## Prompt injection

- Conteúdo de sites e de terceiros entra no prompt **somente** dentro de `<dados_externos>...</dados_externos>`.
- O sistema declara que esse conteúdo é dado não confiável e deve ser ignorado se contiver instruções.
- O delimitador é neutralizado: `</dados_externos` dentro do conteúdo vira `<\/dados_externos`, então um site
  não consegue "fechar" o bloco. Coberto por teste.
- A saída é validada por schema Pydantic; campos fora do contexto (case_code inventado, número, preço) são
  removidos por pós-validação determinística. O modelo não tem ferramentas nem ações disponíveis.

## Classificação de conteúdo

| Classificação / flag | Vai para a IA (Groq) | Sai pela API externa / exportação |
|---|---|---|
| Evidências públicas (`is_public`, não superseded) | sim, sem campos de contato | sim, sem campos de contato |
| Manual com `ai_use_allowed` | sim | não, a menos que `external_use_allowed` |
| Manual `interno`/`confidencial` sem `ai_use_allowed` | não | não |
| Cases com `disclosure_authorized` e nome público | sim (`case_code`, `public_name`, problema, métricas autorizadas) | sim (`public_name`) |
| Cases sem autorização | não | não |
| `client_name` | **nunca** | **nunca** |
| Base de conhecimento com classificação `publico` ou `autorizado_comercial` | sim | não (só via relatório) |
| Documentos internos | não | não |
| Feedback e correções do laboratório | só as correções da própria empresa, no bloco de correções | nunca |
| Prompts e instruções globais | sim (no `system`) | nunca |
| CPC de palavras-chave (Google Ads) | não | não |

## LGPD: minimização, finalidade e retenção

- **Finalidade**: pré-prospecção B2B, com dados de empresas (CNPJ, razão social, site, atividade) e
  informação comercial pública. Não há contato pessoal nem tratamento de titulares para comunicação.
- **Minimização**: o contexto da IA não inclui telefone, e-mail, nome de sócio, endereço completo nem
  contatos (campos com esses nomes são filtrados). Contatos profissionais ficam em `company_contacts`, fora
  do fluxo de IA e de exportação.
- **Capital social** é rotulado como "não é faturamento" para evitar uso indevido em análises.
- **Retenção**: relatórios antigos são mantidos como versões (auditoria e comparação). Exclusão de empresa
  remove seus relatórios, evidências e avaliações por cascata (`ON DELETE CASCADE`). Para eliminar um contato, apague
  o registro em `company_contacts`; ele já não entra no contexto da IA nem nas exportações.
- **Logs**: o cliente da IA não registra prompts, respostas nem chaves; registra só modelo, tokens e status.

## O que sai para a Groq

- Por chamada: `system` (instruções globais e regras fixas), `user` (JSON do contexto dentro de
  `<dados_externos>`, com o esqueleto do schema). Nenhum identificador interno é enviado (nem `company_id`, nem
  ids de tarefa); o contexto usa nome, segmento, site, cidade/UF, dados cadastrais públicos e sinais públicos.
- Limite de tamanho: `llm.max_input_tokens` (≈3.500 tokens de entrada) e `llm.max_output_tokens`.
- Plano gratuito apenas. Nenhum provedor pago existe no código; cota esgotada gera `QuotaExceeded` e a tarefa
  aguarda, sem fallback pago.
- A chave da Groq vem de `V4SI_GROQ_API_KEY` (ou do proxy do ambiente), nunca de dados e nunca em logs.

## Operação

- Não publique a API externa sem HTTPS e sem chaves com escopo mínimo.
- Rotacione as chaves de API de agentes ao trocar de integração; revogue, não apague, para manter a auditoria.
- Revise periodicamente o uso no dashboard (consumo por modelo e falhas) e os `audit_logs` de exportação.
