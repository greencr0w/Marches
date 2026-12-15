# Start Marches with Docker Compose (tested quick start)

The commands below start a fresh Marches install and create a local site admin called **Fred**
with the password **`CHANGEMEpls!`**. That password is a placeholder: change it straight after
your first sign-in (see the end of this page).

CI runs the checked block on this page on every pull request that touches the app or `deploy/`,
after every push to `main`, and weekly. If a change breaks these commands, CI fails until this
page is updated, so what you read here matches `main`.

## Which image tag

| Tag | What it is |
|---|---|
| `edge` | The latest `main`, rebuilt on every merge. Use this until there is a release newer than 0.1.0. |
| `sha-<commit>` | One exact `main` commit, e.g. `sha-1abdceb`. Use it to pin a server to a known build. |
| `X.Y.Z` | A release (`vX.Y.Z` on GitHub). `0.1.0` predates many migrations and features on `main`. |

## 1. Get the deploy folder

```sh
git clone https://github.com/greencr0w/marches.git
cd marches/deploy
# Only while the ghcr packages are private (a GitHub token with read:packages):
docker login ghcr.io -u <github user>
```

## 2. Install, start, and create the admin

Change the first line for your server. `PROXY` is `caddy` (fresh server, Marches gets its own HTTPS
on 80/443), `swag` (an existing linuxserver/SWAG owns 80/443) or `port` (another proxy in front;
add `MARCHES_PORT=8088`).

<!-- quickstart:check:begin -->
```sh
export MARCHES_VERSION=edge MARCHES_DOMAIN=marches.example.com PROXY=caddy

# Writes .env with random secrets, pulls images, migrates the database, starts every service.
./install.sh --yes

# Create the local site admin "Fred" (no Discord needed). Do this before anyone signs in.
printf '%s\n' 'CHANGEMEpls!' | docker compose exec -T marches-api python -m app.cli create-admin Fred --password-stdin

# Every service should show "healthy".
docker compose ps
```
<!-- quickstart:check:end -->

Then open `https://<MARCHES_DOMAIN>`, choose **Administrator sign-in**, and sign in as `Fred`.

## Already installed?

`.env` keeps every setting, so day to day you only need plain Compose from the `deploy` folder:

```sh
docker compose up -d --wait        # start (or apply .env changes)
docker compose ps                  # status
docker compose down                # stop (data stays in volumes, storage/ and backups/)
```

To move to a newer build, run `./update.sh <tag>` (for example `./update.sh edge` to pull the latest `main`). It backs up the database first.

## Change Fred's password

```sh
docker compose exec -it marches-api python -m app.cli set-password Fred
```

Or, without a prompt: `printf '%s\n' 'new-password-here' | docker compose exec -T marches-api python -m app.cli set-password Fred --password-stdin`.
Passwords need at least 12 characters. Changing it signs Fred out everywhere.
