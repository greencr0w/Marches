# Deploying Marches on hive-swarm02 (behind SWAG)

These files are deployment scaffolding. They expect three images that the Marches
build will produce: `ghcr.io/greencr0w/marches-backend`, `marches-frontend` and
`marches-discord-bot`. Until those exist, `docker compose up` will fail at pull.

## Files

| File | Goes to |
|---|---|
| `docker-compose.yml` | `/opt/marches/docker-compose.yml` (or a Komodo stack) |
| `.env.example` | copy to `/opt/marches/.env`, fill in, `chmod 600` |
| `swag/marches.subdomain.conf` | `<swag config>/nginx/proxy-confs/` |

## One-time setup

1. **DNS**: add an A record `marches.horan-hive.co.uk -> 185.70.8.225` (and AAAA if you use IPv6).
2. **SWAG certificate**: if SWAG uses a wildcard cert (`SUBDOMAINS=wildcard`, DNS validation), nothing to do.
   Otherwise add `marches` to SWAG's `SUBDOMAINS` and recreate the swag container.
3. **SWAG network name**:
   `docker inspect swag --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'`
   Put the result in `SWAG_NETWORK` in `.env`.
4. **Secrets**: `openssl rand -base64 32` for `POSTGRES_PASSWORD`, `openssl rand -hex 64` for `SECRET_KEY`,
   `openssl rand -hex 32` for `BOT_API_TOKEN` (the bot and the API share it; the bot stays idle without it).
5. **Discord app** (https://discord.com/developers/applications):
   - *OAuth2*: copy the client id and secret into `.env` and add the redirect
     `https://marches.horan-hive.co.uk/api/auth/discord/callback`.
   - *Bot*: reset and copy the token into `DISCORD_BOT_TOKEN`. No privileged intents are needed.
   - Put your server's id in `DISCORD_GUILD_ID` so slash commands appear at once.
   - Then, in Marches, a campaign admin opens **Members → Discord**, uses the "add the bot to your
     server" link, and fills in the forum, channel and role ids. In Discord's role list, drag the
     bot's role above the roles it should hand out.
6. **Folders**: `mkdir -p /opt/marches/{storage,backups}`.

## Deploy / upgrade

```sh
cd /opt/marches
docker compose pull
docker compose up -d marches-db marches-redis
docker compose --profile migrate run --rm marches-migrate
docker compose up -d
cp swag/marches.subdomain.conf <swag config>/nginx/proxy-confs/ && docker exec swag nginx -s reload
```

Check: `docker compose ps` (all healthy) and `curl -I https://marches.horan-hive.co.uk/api/health`.

First deploy only: create the site admin (username + password, no Discord) before anyone signs in:

```sh
docker compose exec -it marches-api python -m app.cli create-admin admin
```

## Security notes

- Marches publishes **no ports**. Everything comes in through SWAG on 443.
- Postgres and Redis are on an `internal: true` network: unreachable from the host's public interfaces.
- Uploaded media is served through the API (permission-checked), never straight from nginx,
  so DM-only maps and secret handouts can't be fetched by URL.

### Your existing puzzle apps (unrelated to Marches)

`dungeon`, `genesis-terminal-test` and `lockpick` publish `0.0.0.0:9990-9992`. Docker-published
ports bypass ufw, so they are likely reachable directly at `http://185.70.8.225:999x`, skipping
SWAG and its TLS/auth. If SWAG reaches them by container name, remove their `ports:` entirely;
otherwise bind to loopback:

```yaml
ports:
  - "127.0.0.1:9992:8080"
```

## Backups

`marches-backup` writes a nightly `pg_dump` and a tarball of `storage/` into `./backups`,
keeping `BACKUP_KEEP_DAYS` (14) days. **That is still on this server.** Add an off-site copy, e.g.
with rclone to object storage (Backblaze B2, Hetzner Storage Box, etc.) from the host's cron:

```cron
30 4 * * * rclone sync /opt/marches/backups remote:marches-backups --max-age 15d
```

Restore test (do one before going live):

```sh
docker compose exec -T marches-db createdb -U marches marches_restore_test
docker compose exec -T marches-db pg_restore -U marches -d marches_restore_test < backups/marches-db-<ts>.dump
```

## Resource budget

Memory limits total about 5.3 GB worst case; expected steady use is under 2 GB.
Postgres is tuned for `shared_buffers=512MB`. On a 24-core / 94 GB host this is comfortably small.
