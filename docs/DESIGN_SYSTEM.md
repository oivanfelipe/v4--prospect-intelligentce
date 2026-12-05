# Design system · V4 Sales Intelligence (web)

Documento de referência da interface em `web/`. Fonte única dos valores: `web/src/styles/tokens.css`. Componentes em `web/src/components/ui/`.

## 1. Princípios

- Densidade alta: linhas de tabela de 40px, texto base 13px, espaçamento compacto.
- Ferramenta de trabalho, não landing page: sem cards para listar empresas; listas são tabelas.
- Vermelho com uso restrito: a cor da marca aparece em poucos pontos por tela.
- Informação com origem: scores, status e evidências sempre mostram estado e motivo.
- Nunca cor hex direta em componente. Usar classes geradas pelos tokens.

## 2. Cor

Tokens em `:root` e expostos ao Tailwind pelo bloco `@theme inline`.

| Token | Valor | Uso |
|---|---|---|
| `--v4-red` | `#FF0000` | acentos, foco (`--focus-ring`), navegação ativa, indicador de seção |
| `--v4-red-dark` | `#CC0000` | fundo do botão primário, hover de link, prioridade A |
| `--v4-red-deeper` | `#A30000` | hover do botão primário |
| `--v4-red-tint` | `#FFF0F0` | destaque suave (ex.: oportunidade principal) |
| `--graphite` | `#141414` | sidebar, barra de ações em massa, login |
| `--gray-*` | escala neutra | texto, bordas, superfícies |
| `--success` / `--warning` / `--danger` / `--info` / `--neutral` | cor base + `-soft` (fundo), `-ink` (texto), `-line` (borda) | badges e estados |

Classes Tailwind: `bg-v4-red`, `bg-v4-red-dark`, `text-v4-red-dark`, `bg-graphite`, `bg-neutral-soft`, `text-danger-ink`, `border-gray-300`.

### Regra do vermelho

- `#FF0000` não é usado como fundo com texto branco: o contraste é 4.0:1, abaixo de AA (4.5:1).
- Botão primário e prioridade A usam `#CC0000` (contraste 5.9:1 com texto branco).
- Esse é um desvio consciente da marca pura para atender acessibilidade AA. Se a marca exigir `#FF0000` em botões, o texto precisa passar para preto ou a fonte para peso/tamanho que atenda à leitura.
- Vermelho nunca aparece em gráficos de série comum nem como cor de fundo de seção inteira.

## 3. Tipografia

- Sans: IBM Plex Sans (`next/font/google`), variável `--font-plex-sans`.
- Mono: IBM Plex Mono, para CNPJ, IDs, valores técnicos e métricas.
- Base: 13px, `line-height` padrão do Tailwind. Títulos de página 20px semibold.
- Números em tabelas: `tabular-nums`, alinhados à direita.

## 4. Forma, espaço e sombra

- Raio: `--radius` 6px (`rounded-md`); `--radius-sm` 4px para elementos pequenos.
- Altura de linha de tabela: `--row-h` 40px. Topbar `--topbar-h` 52px. Sidebar `--sidebar-w` 232px.
- Sombras: `--shadow-pop` (popovers e menus), `--shadow-sheet` (painéis laterais). Sem sombra em cards estáticos.
- Foco: `--focus-ring` (anel branco de 2px + anel vermelho de 2px) em `:focus-visible`.
- Movimento: transições curtas; `prefers-reduced-motion` desliga animações (`globals.css`).

## 5. Layout

- Sidebar grafite fixa com dois grupos: Prospecção (Empresas, Cadastro individual, Importar planilha, Duplicidades) e Administração (visível só a admin).
- Topbar com busca global (`search-local`) e menu do usuário com papel.
- Cabeçalho de página: `PageHeader` (título, descrição curta, ações à direita).
- Seção dentro da página: `Section` com título e descrição de uma linha.

## 6. Componentes

| Componente | Arquivo | Notas |
|---|---|---|
| Button | `ui/button.tsx` | variantes `primary` (`#CC0000`), `secondary`, `ghost`, `danger`, `link`; prop `loading` |
| Input / Select / Textarea / Field | `ui/input.tsx` | sempre com `Field` (label, erro, ajuda) |
| Checkbox | `ui/checkbox.tsx` | suporta estado indeterminado na tabela |
| Badge | `ui/badge.tsx` | tom: success, warning, danger, info, neutral |
| PriorityBadge | `ui/priority-badge.tsx` | A: vermelho V4 (`#CC0000`); B: preto; C: cinza; D: contorno |
| ScoreBar / Maturity | `ui/score-bar.tsx` | barra + número (o número é sempre visível, não só cor); maturidade em níveis |
| StageChips | `ui/stage-chips.tsx` | estado de cada etapa do pipeline com tooltip `Etapa: estado. motivo` |
| Table | `ui/table.tsx` | TanStack Table v8; colunas fixadas à esquerda/direita; cabeçalho sticky |
| Tabs | `ui/tabs.tsx` | abas do dossiê e do admin |
| Sheet / Dialog | `ui/overlay.tsx` | `Sheet` é o painel lateral do dossiê (880px); `Dialog` para formulários e confirmações |
| Popover / Tooltip | `ui/popover.tsx`, `ui/tooltip.tsx` | menus de exportação e colunas |
| ConfirmDialog | `ui/confirm-dialog.tsx` | ações destrutivas e substituição |
| Pagination | `ui/pagination.tsx` | paginação server-side |
| EmptyState | `ui/empty-state.tsx` | estado vazio e acesso restrito |
| Skeleton | `ui/skeleton.tsx` | carregamento sem layout shift |
| KeyValue | `ui/key-value.tsx` | pares de dados no dossiê |

## 7. Padrões de tela

### Tabela de empresas
- Colunas: seleção (fixa), empresa (fixa, com domínio em mono), score (fixa, 200px), prioridade, segmento, cidade/UF, ticket, maturidade, status de processamento, atualização, ações (fixa à direita).
- Colunas ocultas por padrão: confiança, completude, cases, CNPJ. Configuráveis pelo menu Colunas.
- Filtros refletidos na URL (`company-filters.ts`). Ordenação e paginação também.
- Seleção em massa mostra barra grafite no topo com ações (enriquecer, exportar, prioridade).

### Dossiê (painel lateral 880px)
- Abre por `?dossie=<id>` sem sair da lista.
- Resumo executivo no topo: score grande, fatos principais e bloco de oportunidade com borda vermelha de 3px.
- Ações rápidas: copiar contexto, resumo comercial, sugestão de abertura, abrir site, adicionar informação, solicitar atualização, prioridade, exportar JSON.
- Abas (9): Empresa, Diagnóstico digital, Demanda, Notícias e vagas, Cases, Inteligência comercial, Informações manuais, Evidências, Histórico. Contadores aparecem nas abas com itens.

### Pesquisa individual
- Busca local com debounce de 250ms antes de cadastrar.
- Descoberta em andamento: cartão de job com polling não bloqueante (`refetchInterval` até estado terminal). O usuário pode navegar enquanto o job roda.
- Duplicata (409) leva ao cadastro existente, com opção de forçar.

### Importação
- Wizard em etapas: upload, mapeamento (um select por coluna), prévia de 10 linhas, confirmação, resultado. Histórico de lotes ao lado.

### Admin
- Acesso restrito: operador vê `AdminGuard` com mensagem e link de volta.
- Configurações: o botão salvar só habilita quando há alteração em relação ao valor salvo.
- Laboratório: revisão lado a lado com dimensões em radiogroup e rótulos de motivo em português (ex.: "Nova versão").

## 8. Estados e feedback

- Erros de API: toast (sonner) com o `detail` do backend, pt-BR. Duplicata (409) não gera toast genérico.
- Carregamento: skeleton do mesmo tamanho do conteúdo.
- Vazio: `EmptyState` com uma frase e uma ação quando houver.
- Não usar `window.alert`.

## 9. Acessibilidade

- Contraste AA em texto e botões (ver seção 2).
- Foco visível em todos os controles; ordem de tabulação segue o layout.
- Ícones sem texto têm `aria-label`.
- Estado nunca só por cor: badges têm texto, scores têm número.

## 10. Modo mock

`NEXT_PUBLIC_MOCK=1` troca a camada de API por dados fictícios (`web/src/mocks/`). O visual é o mesmo do modo real. Os dados não representam clientes reais.
