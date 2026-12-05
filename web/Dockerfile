# syntax=docker/dockerfile:1
# Imagem de produção do frontend (Next.js standalone).
# Build: docker build -t v4si-web --build-arg API_INTERNAL_URL=http://api:8000 web
# Run:   docker run -p 3000:3000 v4si-web

FROM node:22-alpine AS base
ENV NEXT_TELEMETRY_DISABLED=1

# 1. Dependências (cache por package-lock)
FROM base AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

# 2. Build. API_INTERNAL_URL é lida em build time pelo rewrite /api -> API.
FROM base AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ARG API_INTERNAL_URL=http://localhost:8000
ENV API_INTERNAL_URL=${API_INTERNAL_URL}
RUN npm run build

# 3. Runtime mínimo e não-root
FROM base AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV PORT=3000
ENV HOSTNAME=0.0.0.0

RUN addgroup --system --gid 1001 nodejs \
 && adduser --system --uid 1001 nextjs

COPY --from=builder /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs
EXPOSE 3000
CMD ["node", "server.js"]
