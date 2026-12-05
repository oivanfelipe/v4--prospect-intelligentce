# Deploy (VPS existente, isolado)

A stack é **independente**: projeto Compose `v4si`, rede `v4si_net`, volumes `v4si_*`, containers `v4si_*`. Nenhuma porta pública é aberta — a web escuta em `127.0.0.1:3100` para ser publicada via proxy reverso existente ou Cloudflare Tunnel.

## Pré-requisitos na VPS
- Docker + Docker Compose v2.
- ~1,5 GB de RAM livre, 10 GB de disco.

## Passos
```bash
git clone <repo> /opt/v4si && cd /opt/v4si
cp .env.example .env && nano .env            # preencher segredos
mkdir -p secrets && chmod 700 secrets        # google-ads.yaml, service-account.json (opcionais)
sudo chown -R 10001:10001 secrets             # o container roda como uid 10001 e precisa ler os arquivos
docker compose -f infra/docker-compose.yml up -d --build
docker compose -f infra/docker-compose.yml exec api python -m app.cli seed     # referências, conhecimento V4
docker compose -f infra/docker-compose.yml logs -f worker
```
> No `.env`, comentários ficam em linha própria (nunca depois do valor) e a senha do Postgres aparece literalmente em `V4SI_DATABASE_URL` (use só letras e números).

O administrador inicial é criado a partir de `V4SI_BOOTSTRAP_ADMIN_EMAIL/PASSWORD` se não houver usuários.

## Publicação
- **Cloudflare Tunnel** (recomendado): `cloudflared tunnel route dns <tunnel> inteligencia.seudominio.com.br` apontando para `http://localhost:3100`.
- Ou Nginx/Caddy existente: `reverse_proxy 127.0.0.1:3100`.
- A web faz proxy de `/api/*` para o container `api` (rede interna). A API externa para agentes fica em `https://<host>/api/v1`.

## Backups
```bash
docker compose -f infra/docker-compose.yml exec -T db pg_dump -U v4si -Fc v4si > /backup/v4si_$(date +%F).dump
```
Agende diariamente (cron) e mantenha 14 dias. Restauração: `pg_restore -U v4si -d v4si --clean`.

## Atualização
```bash
git pull && docker compose -f infra/docker-compose.yml up -d --build   # a API roda `alembic upgrade head` ao subir
```
