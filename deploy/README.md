# Deploying Marches

Marches runs on any Linux host with Docker Engine and the Compose v2 plugin. Recommended
minimum: 2 vCPU, 4 GB RAM, 40 GB SSD. Expected steady use is under 2 GB RAM.

## Quick start (any server)

Copy-paste version with a site admin, checked by CI on every change: [docs/compose-quickstart.md](../docs/compose-quickstart.md).
For Komodo or Portainer (one compose file plus an environment block, no scripts) use `compose.single.yml` (pulls images from ghcr) or `compose.build.yml` (builds them from a clone of this repo, `pull_policy: build`), both described there too.
Until a release newer than 0.1.0 exists, use `MARCHES_VERSION=edge` (latest `main`): 0.1.0 is far behind.

```sh
# 1. Get the deploy folder: the release bundle, or deploy/ from a clone of this repo
curl -fLO https://github.com/greencr0w/marches/releases/download/v0.1.0/marches-deploy-0.1.0.tar.gz
tar xzf marches-deploy-0.1.0.tar.gz && cd marches

# 2. If the ghcr packages are private: a GitHub token with read:packages
docker login ghcr.io -u <github user>

# 3. Install
./install.sh
```

The release bundle is a private-repo download. Fetch it with `gh release download v0.1.0 -R greencr0w/marches`
or from the GitHub web page, or just copy `deploy/` over with `scp`.

`install.sh` asks for the version, hostname, proxy mode and (optionally) Discord details, then:
generates `.env` with random secrets, prepares `storage/` and `backups/`, pulls images, runs
migrations, starts everything, installs the SWAG proxy-conf if you chose SWAG, and offers to create
the site admin. It is safe to re-run; an existing `.env` is kept.

Non-interactive (CI, Ansible, cloud-init). Add `SKIP_PULL=1` to use images already on the machine:

```sh
MARCHES_VERSION=edge MARCHES_DOMAIN=marches.example.com PROXY=caddy ./install.sh --yes
printf '%s\n' 'ChangeMePlease' | docker compose exec -T marches-api python -m app.cli create-admin greencrow --password-stdin
```

## Proxy modes

| `PROXY` | Use when | What runs | Compose files |
|---|---|---|---|
| `caddy` | Fresh server, nothing on 80/443 | Bundled Caddy with automatic Let's Encrypt HTTPS | `docker-compose.yml` + `compose.caddy.yml` |
| `swag` | linuxserver/SWAG already owns 80/443 | Frontend and API join SWAG's network; `swag/marches.subdomain.conf` routes to them | `docker-compose.yml` + `compose.swag.yml` |
| `port` | Any other proxy (Nginx, Traefik, Nginx Proxy Manager, Cloudflare Tunnel) | Bundled Caddy on plain HTTP at `127.0.0.1:<port>`; point your proxy's TLS site at it | `docker-compose.yml` + `compose.caddy.yml` |

The choice is stored as `COMPOSE_FILE` in `.env`, so plain `docker compose ...` commands always use
the right files. In `port` mode your proxy must pass WebSocket upgrades for `/ws/`.

## Day-2 operations

| Task | Command |
|---|---|
| Upgrade | `./update.sh 0.2.0` (backs up the DB, pulls, migrates, restarts) |
| Roll back | `./update.sh 0.1.0`, plus `./restore.sh backups/marches-db-pre-<ts>.dump` if a migration must be undone |
| Restore | `./restore.sh backups/marches-db-<ts>.dump [backups/marches-storage-<ts>.tar.gz]` |
| Status / logs | `docker compose ps`, `docker compose logs -f marches-api` |
| Reset admin password | `docker compose exec -it marches-api python -m app.cli set-password admin` |
| Health check URL | `https://<domain>/api/health` (point Uptime Kuma or similar at it) |

## Releasing a version

Create a GitHub release with a tag `vX.Y.Z` on `main` (Releases, then "Draft a new release").
The Images workflow publishes `ghcr.io/greencr0w/marches-{backend,frontend,discord-bot}:X.Y.Z` and
attaches `marches-deploy-X.Y.Z.tar.gz` to the release. Pushes to `main` publish `:edge`.

## Discord app (once per deployment)

The full walkthrough, with a smoke test to run on a throwaway server first, is in
[docs/discord-setup.md](../docs/discord-setup.md). In short, at https://discord.com/developers/applications:

- *OAuth2*: copy the client id and secret into `.env` and add the redirect
  `https://<MARCHES_DOMAIN>/api/auth/discord/callback`.
- *Bot*: reset and copy the token into `DISCORD_BOT_TOKEN`. No privileged intents are needed.
- Put your server's id in `DISCORD_GUILD_ID` so slash commands appear at once.
- In Marches, a campaign admin opens **Members, then Discord**, uses the "add the bot to your
  server" link, and fills in the forum, channel and role ids. In Discord's role list, drag the
  bot's role above the roles it should hand out.

After editing `.env`, apply it with `./update.sh`.

## Checking it worked

- `docker compose ps`: every service should say `healthy`. The API applies migrations itself when it
  starts (under a lock, so a second migrate from `update.sh` is harmless). The worker answers a ping;
  the scheduler is healthy while its every-minute job keeps running; the bot while it polls; the
  backup service while the last good backup is under 26 hours old.
- `curl -s https://<domain>/api/health`: `status` is `ok`, `checks.schema` shows the migration
  version, and `checks.background` how long ago each background job last ran. It answers 503 when
  the database is down, so an uptime monitor can watch it.
- When someone reports an error, the message they saw ends in `(error id abc123…)`. Find it with
  `docker compose logs marches-api | grep abc123`: every log line for that request carries the id.

## Security notes

- Marches publishes no ports except the bundled Caddy's (when used). Postgres and Redis are on an
  `internal: true` network, unreachable from outside.
- `.env` is created mode 600. `BOT_API_TOKEN`, `SECRET_KEY` and the DB password are random per install.
- Uploaded media is served through the API with permission checks, never straight from disk,
  so DM-only maps and secret handouts can't be fetched by URL. Uploads are re-encoded, which strips
  EXIF data such as a phone photo's GPS location.
- Password sign-in is throttled per address and per account. SWAG users can add the optional nginx
  limit described in `swag/marches.subdomain.conf`.
- The frontend sends a Content-Security-Policy, X-Frame-Options and related headers from its own nginx.
- Create the site admin before anyone signs in, or the first Discord user also becomes a site admin.

## Backups

`marches-backup` runs daily at `BACKUP_AT` in `BACKUP_TZ` (03:30 London time by default) and once when
first started. It writes a `pg_dump` (checked with `pg_restore --list`) and a tarball of `storage/`
into `./backups`, keeping `BACKUP_KEEP_DAYS` (14) days, and touches `backups/LAST_OK` only when both
succeed. Its healthcheck turns **unhealthy** when that file is over 26 hours old, so a failing backup
shows in `docker compose ps`. `update.sh` also takes a dump before every upgrade.
**These are still on the same server.** Copy them off it, e.g. rclone to object storage from cron:

```cron
30 4 * * * rclone sync /opt/marches/backups remote:marches-backups --max-age 15d
```

Test a restore before going live (`./restore.sh` on a scratch install is the easiest way).

Or a quick drill inside the running database container, which leaves the real database alone:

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

Memory limits total about 5.4 GB worst case; expected steady use is under 2 GB.
Postgres is tuned for `shared_buffers=512MB`; Celery runs 2 worker processes regardless of core count.

## Notes for hive-swarm02 (the first deployment)

- Use `PROXY=swag`. The installer finds SWAG's network and config folder and installs the
  proxy-conf with `server_name` set from the hostname's first label (e.g. `marches.*`).
- If SWAG's certificate isn't a wildcard, add the subdomain to SWAG's `SUBDOMAINS` and recreate it.
- Unrelated to Marches: the `dungeon`, `genesis-terminal-test` and `lockpick` containers publish
  `0.0.0.0:9990-9992`. Docker-published ports bypass ufw, so they are likely reachable directly by
  IP, skipping SWAG. Remove their `ports:` if SWAG reaches them by name, or bind to `127.0.0.1`.
