# Integrações do Módulo C — site, tecnologias, sinais, demanda e PageSpeed

Escopo: estágios `website`, `signals` e `demand` do pipeline. Todas as fontes são gratuitas. Nenhum
provedor pago é usado. Toda chamada externa registra uso em `api_usage`.

---

## 1. Website / Crawler

Arquivos: `services/crawler.py`, `services/business_extract.py`, `services/maturity.py`,
`pipeline/stages/website.py`.

- **Ponto de partida:** `https://{domínio}`. Profundidade 1 (home + links internos do mesmo domínio registrável).
  Aceita `www.` e subdomínios (ex.: `loja.`). Não segue links para outros domínios.
- **robots.txt:** obtido via `safe_get` e interpretado com `urllib.robotparser`.
  - Página proibida no robots não é baixada.
  - robots.txt bloqueando tudo: a coleta é encerrada. O resultado é "bloqueado por robots.txt" e a
    maturidade fica **indeterminada** (`None`), pois não há como avaliar o site.
  - robots.txt inacessível (erro de rede ou 5xx): a coleta segue de forma conservadora, com no máximo 3 páginas.
  - 4xx no robots.txt significa "sem regras" (permitido).
- **Limites:** `V4SI_CRAWLER_MAX_PAGES` (padrão 8), `V4SI_CRAWLER_TIMEOUT_S` (15 s), `V4SI_CRAWLER_MAX_BYTES` (2 MB).
  Só `text/html` é processado. Extensões de arquivo (PDF, imagens, etc.) são ignoradas.
- **Segurança (SSRF):** toda requisição passa por `safe_get`, que valida o IP de destino (bloqueia privados,
  loopback, link-local e metadados), valida cada redirecionamento e aceita apenas portas 80/443.
- **Priorização de links** (maior prioridade primeiro): sobre/quem-somos/empresa/institucional →
  produtos/serviços/soluções/o-que-fazemos → clientes/cases/portfólio → contato/fale-conosco/orçamento →
  trabalhe-conosco/carreiras/vagas → blog → privacidade/termos → demais.
- **Cache:** páginas já salvas com `fetched_at` dentro de `cache.website_days` (30 dias) são reaproveitadas.
  A home é sempre refeita, porque precisa do HTML para descobrir links e tags.
- **Conteúdo:** título, meta description, até 10 `h1` e 10 `h2`, texto principal (trafilatura, `favor_recall`;
  fallback em selectolax) limitado a 30.000 caracteres. O HTML bruto não vai para o banco.
- **Browser opcional** (`V4SI_USE_BROWSER=true`): usa Playwright apenas na home, para detectar tags
  injetadas por JavaScript. Imagens, fontes e mídia são bloqueadas. Requisições para IPs não públicos são
  abortadas. O pacote `playwright` não faz parte das dependências padrão (extra `browser`). Em caso de
  falha, o estágio segue com o HTML HTTP e registra "navegador: indisponível".
- **Site inacessível:** `StageResult(concluida, "site inacessível")` com maturidade 0 e evidência. Falha de
  rede transitória em todas as páginas levanta exceção e o worker reagenda.
- **SEO técnico básico** (`profile.marketing.seo`): HTTPS, título (20–70 caracteres), meta description
  (50–160), h1 único, canonical, sem `noindex`, viewport, sitemap.xml (ou listado no robots) e robots.txt
  que não bloqueia tudo. Score = checks atendidos / 9.
- **Negócio** (`profile.business`): produtos/serviços, público (B2B/B2C/misto por termos), regiões
  (UFs, cidades "Cidade - UF", "todo o Brasil"), clientes (logos e títulos da página de clientes),
  certificações (ISO, ANVISA, INMETRO, ABNT), estrutura comercial, modelo de conversão, CTAs e indícios de
  porte ("+ de 300 clientes", "fundada em 1998", "4 unidades"). Tudo por regras, sem IA. Cada categoria
  gera `Evidence` com `source_url`.

### PageSpeed Insights (opcional)

- Requer chave gratuita em `V4SI_PAGESPEED_API_KEY` (obtenha em Google Cloud Console, API PageSpeed Insights).
  Sem a chave, o campo fica `nao_analisado`. Sem chave, a API responde 429.
- Estratégia mobile; categorias performance e SEO. Extraídos: score de performance, LCP, CLS, TBT e SEO.
- Cache de 30 dias por URL. Cota esgotada (429) não bloqueia o estágio: registra `cota_esgotada` com horário de retorno.
- A chave nunca é gravada em cache, log ou evidência.

---

## 2. Tecnologias detectadas

Arquivo: `services/techdetect.py`. Tabela: `company_technologies` (unique empresa + tecnologia).
Evidências: `Evidence(stage="website", field="tech:<chave>")`.

Regras por regex sobre o HTML, os scripts, as URLs de rede (modo browser) e a estrutura dos formulários.
Tecnologias principais, sempre com um status:

| Chave | Detecção |
|---|---|
| `gtm` | `GTM-XXXX` ou `googletagmanager.com/gtm.js` |
| `ga4` | `gtag/js?id=G-…` ou `gtag('config','G-…')` |
| `google_ads` | `AW-\d+` em gtag, `googleadservices.com/pagead/conversion` |
| `meta_pixel` | `fbq('init', id)` ou `connect.facebook.net/…/fbevents.js` |
| `clarity`, `hotjar` | `clarity.ms`, `hjid`, `static.hotjar.com` |
| `rd_station`, `hubspot` | `d335luupugsy2.cloudfront.net`, `js.hs-scripts.com` |
| `whatsapp` | `wa.me/…`, `api.whatsapp.com/send` |
| `forms` | `<form>` com campo de e-mail, telefone ou nome de contato |
| `ecommerce` | plataforma (VTEX, Shopify, Nuvemshop, Tray, WooCommerce, Magento) ou fluxo de compra |

Outras detectadas (quando presentes): UA, LinkedIn Insight, TikTok Pixel, Pinterest, Google Optimize,
Wix, WordPress, Elementor, Typeform, JotForm, chats (JivoChat, Zendesk, Tawk.to, Intercom, Blip, Octadesk),
CRM (Pipedrive, Pardot, Agendor), reCAPTCHA e banners de consentimento (Cookiebot, OneTrust, Adopt).

**Status:**
- `detectada`: encontrada, com o ID ou trecho como evidência.
- `nao_detectada`: analisada e ausente. **Ausência no HTML não comprova ausência.** A evidência registra isso.
- `inconclusiva`: há GTM (a tag pode estar dentro do container) ou banner de consentimento (o script
  pode estar bloqueado até o aceite). Vale para as tags que o GTM também carrega.
- `nao_analisada`: página não coletada.

---

## 3. Sinais: notícias e vagas

Arquivos: `services/signals.py`, `pipeline/stages/signals.py`. Tabela: `company_signals` (unique empresa + URL).

### Notícias: Google News RSS
- Consulta: `https://news.google.com/rss/search?q="<nome>" when:365d&hl=pt-BR&gl=BR&ceid=BR:pt-419`.
- Uma consulta por empresa. Intervalo mínimo de 2 s entre chamadas, medido em `api_usage`.
- **Homônimos:** o título precisa conter o nome com RapidFuzz `partial_ratio >= 85` sobre `name_key`.
  Nomes com menos de 4 caracteres normalizados não geram sinais.
- Categorias: expansão, investimento, comercial, lançamento, liderança, parceria, feira.
  Relevância = peso da categoria × recência (≤90 dias: 1,0; ≤180: 0,85; ≤365: 0,7) × similaridade do nome.
- Máximo de 10 notícias.

### Vagas
1. **Página de carreiras** (já coletada pelo crawler): títulos de vagas extraídos de `h2` e linhas do texto.
2. **Busca DDGS** (1 consulta): `"<nome>" vaga site:gupy.io OR site:vagas.com.br OR site:br.linkedin.com/jobs`,
   região `br-pt`, até 8 resultados. Só entram resultados cujo título ou trecho contém o nome (`>= 85`).
- Cargos de área comercial ou marketing (SDR, BDR, vendedor, representante comercial, gerente comercial,
  marketing, growth, CRM, e-commerce, performance, dados, BI) recebem `vaga_comercial`. Os demais, `vaga_outras_areas`.
- Máximo de 10 vagas no total.

### Limitações
- Google News é um feed informal, sem SLA. Pode falhar ou mudar o formato.
- DDGS é busca web sem API oficial. Pode bloquear por volume ou devolver resultados de baixa qualidade.
  Por isso há limite de uma consulta por empresa e o erro é tratado como **falha de pesquisa**, diferente de
  **sem resultados**.
- Homônimos com nome igual ou parecido ainda podem passar: o filtro é textual. Revisão humana é necessária
  para empresas com nome genérico.
- **Vaga aberta não comprova crescimento nem orçamento.** Os textos das vagas são neutros por construção.
- Se todas as fontes de pesquisa falharem, o estágio termina como `falha` (registrada). Se não houver
  resultados, termina como `concluida`.

---

## 4. Google Ads Keyword Planner (somente leitura)

Arquivos: `services/demand.py`, `pipeline/stages/demand.py`. Tabelas: `keyword_metrics` (cache) e
`company_search_demand` (associação por empresa).

### Pré-requisitos

1. **Developer token** com acesso **Basic** ou **Standard** (o nível de teste não serve).
   - Com **conta de teste** (test account), a API devolve **dados fictícios**. Não use esses números.
   - Sem o nível Basic ou Standard, a API recusa a consulta.
2. **Conta com histórico de gasto** (campanhas ativas, faturamento na conta). Sem gasto, o Google devolve
   volumes arredondados ou faixas, e não o volume exato.
3. **Arquivo `google-ads.yaml`** (caminho em `V4SI_GOOGLE_ADS_CONFIG_FILE`) com:
   ```yaml
   developer_token: <token>
   client_id: <id>.apps.googleusercontent.com
   client_secret: <segredo>
   refresh_token: <token de atualização OAuth2>
   login_customer_id: <id da conta gerente, opcional>
   use_proto_plus: True
   ```
   Este arquivo contém segredos: **nunca commite**. Mantenha-o fora do repositório.
4. **ID da conta** em `V4SI_GOOGLE_ADS_CUSTOMER_ID` (somente dígitos, sem traços).

Sem as duas variáveis, o estágio fica `indisponivel` ("Google Ads não configurado") e nenhuma chamada é feita.

### Como funciona
- **Sementes** (máximo 15, sem variantes duplicadas) a partir de `profile.business.products` (ou do segmento
  se não houver produtos). Modificadores: "preço", "orçamento", "comprar", "contratar", "empresa de", "aluguel"
  e "locação" (só para produtos de locação) e a cidade.
- **Cache:** `keyword_metrics` por (termo, geo, idioma 1014), válido por `cache.keyword_days` (90 dias).
  Termos em cache não geram chamada. Sementes sem resultado também são guardadas, para não repetir a consulta.
- **Uma chamada por empresa** (até 20 sementes por requisição). Idioma `languageConstants/1014`, rede
  `GOOGLE_SEARCH`, `include_adult_keywords=False`.
- **Geo:** Brasil (`geoTargetConstants/2076`). Se a UF tiver mapeamento em `demand.uf_geo_targets`
  (configuração administrativa, vazia por padrão), usa o geo do estado. Escolhi um geo por requisição porque o
  Keyword Planner devolve volume agregado e somar geos duplicaria a contagem. Os IDs de estado não estão no
  código, porque não os conferi com certeza.
- **Intenção:** transacional (comprar, preço, orçamento, contratar, aluguel, loja, perto de mim…),
  comercial (melhor, empresa de, fornecedor…) ou informacional (o que é, como…).
- **Associação:** até 15 termos por empresa, por similaridade com as sementes e volume.
- **Demanda total estimada:** soma do maior volume de cada grupo de variantes (mesmas palavras, sem
  stopwords, em qualquer ordem). Não se somam variantes sobrepostas.
- **Aviso obrigatório:** é volume de buscas mensais, não de compradores nem potencial de venda.

### Erros
- `RESOURCE_EXHAUSTED` (cota): o worker reagenda a tarefa em +1 h.
- Outros erros da API: a falha fica registrada no estágio, sem derrubar o pipeline.
- Credencial ausente ou inválida: falha registrada.

### Somente leitura
A integração só usa `KeywordPlanIdeaService.generate_keyword_ideas`. Não cria, altera nem remove campanhas.

---

## 5. Configurações relacionadas

| Chave (`app_settings`) | Padrão | Uso |
|---|---|---|
| `cache.website_days` | 30 | reaproveitamento de páginas |
| `cache.keyword_days` | 90 | cache de métricas do Keyword Planner |
| `processing.min_priority_for_signals` | 40 | limiar para sinais |
| `processing.min_priority_for_demand` | 50 | limiar para demanda |
| `demand.uf_geo_targets` | `{}` | mapa UF → geoTargetConstant (administrativo) |

Variáveis de ambiente: `V4SI_CRAWLER_*`, `V4SI_USE_BROWSER`, `V4SI_PAGESPEED_API_KEY`,
`V4SI_GOOGLE_ADS_CONFIG_FILE`, `V4SI_GOOGLE_ADS_CUSTOMER_ID`. Ver `.env.example`.
