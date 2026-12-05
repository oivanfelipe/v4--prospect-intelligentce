# V4 Sales Intelligence · Web

Interface do módulo F: Next.js 15 (App Router), TypeScript, Tailwind v4, TanStack Table/Query v5, react-hook-form + zod, sonner, recharts. Identidade e componentes: [docs/DESIGN_SYSTEM.md](../docs/DESIGN_SYSTEM.md).

## Requisitos

- Node.js 22+
- npm (há `package-lock.json`; use `npm ci`)

## Desenvolvimento

```bash
cd web
npm ci
npm run dev        # http://localhost:3000
```

Sem backend, `/api/*` falha. Para subir a API local, aponte o rewrite:

```bash
API_INTERNAL_URL=http://localhost:8000 npm run dev
```

## Scripts

| Script | Função |
|---|---|
| `npm run dev` | servidor de desenvolvimento na porta 3000 |
| `npm run build` | build de produção (`output: standalone`) |
| `npm start` | sobe o build; porta via `PORT` (padrão 3000) |
| `npm run lint` | ESLint (next/core-web-vitals + next/typescript) |
| `npm run typecheck` | `tsc --noEmit` |

## Variáveis

| Variável | Quando é lida | Padrão | Uso |
|---|---|---|---|
| `API_INTERNAL_URL` | build (rewrite) | `http://localhost:8000` | Destino de `/api/:path*` no servidor Next. Em Docker, precisa ser passada no build. |
| `NEXT_PUBLIC_MOCK` | build | — | `1` ativa o modo mock: a interface responde com dados fictícios de `src/mocks/`, sem rede. |
| `PORT` | runtime (`npm start`) | `3000` | Porta do servidor. |

O navegador sempre chama `/api` (mesma origem); o Next encaminha para a API. Não há URL de API no bundle.

## Modo mock

```bash
NEXT_PUBLIC_MOCK=1 npm run build
PORT=3999 npm start
```

- Login aceita qualquer credencial; o usuário é administrador.
- Há 28 empresas fictícias (CNPJ prefixo `99`, domínios `*.example`), um dossiê completo (Lumen Odonto Serviços), dashboard, cases, laboratório, usuários e auditoria.
- Para ver a visão de operador (sem área admin), defina no navegador `localStorage["v4si.mockRole"] = "operador"`.
- Os dados são fictícios e não devem ser usados como referência comercial.

## Docker

```bash
docker build -t v4si-web --build-arg API_INTERNAL_URL=http://api:8000 .
docker run -p 3000:3000 v4si-web
```

A imagem é multi-stage (`node:22-alpine`), roda com usuário não-root `nextjs` e expõe a porta 3000.

## Estrutura

```
src/
  app/            rotas (login, (app)/empresas, /nova, /importar, /duplicidades, /admin/*)
  components/     ui (primitivos), companies, imports, admin, auth
  lib/            api.ts (cliente único), types.ts (contrato), company-filters.ts, format.ts
  mocks/          dados fictícios e handler do modo mock
  styles/         tokens.css (variáveis V4) e globals.css
```

Toda chamada HTTP passa por `src/lib/api.ts`: cookie de sessão, 401 redireciona para `/login`, erros viram toast com o `detail` do backend.
