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
# 1. Note what's running, in case you need to roll back
grep MARCHES_VERSION .env
# 2. Take a fresh backup before any upgrade that changes the database
docker compose exec marches-backup sh -c 'pg_dump -Fc -f /backups/pre-upgrade-$(date +%F_%H%M).dump'
# 3. Set MARCHES_VERSION in .env to the new tag, then:
docker compose pull
docker compose up -d
cp swag/marches.subdomain.conf <swag config>/nginx/proxy-confs/ && docker exec swag nginx -s reload
```

The API applies database migrations itself when it starts (under a lock, before it reports healthy),
and the worker and scheduler wait for it. To see the migration output first, run
`docker compose --profile migrate run --rm marches-migrate` before `up -d`.

Check it worked:

- `docker compose ps`: every service should say `healthy`. The worker answers a ping; the scheduler is
  healthy while its every-minute job keeps running; the bot while it polls; the backup service while
  the last good backup is under 26 hours old.
- `curl -s https://marches.horan-hive.co.uk/api/health`: `status` is `ok`, `checks.schema` shows the
  migration version, and `checks.background` how long ago each background job last ran.

Rolling back: set `MARCHES_VERSION` back and `docker compose up -d`. If the upgrade changed the
database, restore the pre-upgrade dump (see Backups) first, because older code may not understand
the newer schema.

First deploy only: create the site admin (username + password, no Discord) before anyone signs in:

```sh
docker compose exec -it marches-api python -m app.cli create-admin admin
```

Discord: follow [docs/discord-setup.md](../docs/discord-setup.md), including the smoke test on a
throwaway server before linking your real one.

## Security notes

- Marches publishes **no ports**. Everything comes in through SWAG on 443.
- Postgres and Redis are on an `internal: true` network: unreachable from the host's public interfaces.
- Uploaded media is served through the API (permission-checked), never straight from nginx,
  so DM-only maps and secret handouts can't be fetched by URL. Uploads are re-encoded, which strips
  EXIF data such as a phone photo's GPS location.
- Password sign-in is throttled per address and account; see the optional nginx limit in the SWAG conf.
- The frontend sends a Content-Security-Policy, X-Frame-Options and related headers from its own nginx.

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

`marches-backup` runs daily at `BACKUP_AT` (03:30 London time by default) and once when first
started. It writes a `pg_dump` (checked with `pg_restore --list`) and a tarball of `storage/` into
`./backups`, keeping `BACKUP_KEEP_DAYS` (14) days. It touches `backups/LAST_OK` only when both
succeed, and its healthcheck turns **unhealthy** when that file is more than 26 hours old, so a
failing backup shows up in `docker compose ps` and in any monitoring that watches container health.

**These copies are still on this server.** Set up an off-site copy as part of the first deploy,
e.g. with rclone to object storage (Backblaze B2, Hetzner Storage Box, etc.) from the host's cron:

```cron
30 4 * * * rclone sync /opt/marches/backups remote:marches-backups --max-age 15d
```

Restore drill (do one before going live, then every few months):

```sh
docker compose exec -T marches-db createdb -U marches marches_restore_test
docker compose exec -T marches-db pg_restore -U marches -d marches_restore_test < backups/marches-db-<ts>.dump
docker compose exec -T marches-db psql -U marches -d marches_restore_test -c "select count(*) from campaigns"
docker compose exec -T marches-db dropdb -U marches marches_restore_test
```

To restore for real: stop the app (`docker compose stop marches-api marches-worker marches-scheduler
marches-discord-bot`), drop and recreate the `marches` database, `pg_restore` the dump into it, unpack the
matching `marches-storage-<ts>.tar.gz` into `./storage`, then `docker compose up -d`.

## Resource budget

Memory limits total about 5.3 GB worst case; expected steady use is under 2 GB.
Postgres is tuned for `shared_buffers=512MB`. On a 24-core / 94 GB host this is comfortably small.
