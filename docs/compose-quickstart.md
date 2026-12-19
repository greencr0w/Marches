# Start Marches with Docker Compose (tested quick start)

Two ways, both checked by CI:

- **[One compose file](#one-compose-file-komodo-portainer)** for a stack manager such as Komodo or
  Portainer: paste a file and an environment block. No scripts and no `docker compose exec`.
- **[Install script](#1-get-the-deploy-folder)** on a plain Docker host.

The commands below start a fresh Marches install and create a local site admin called **greencrow**
with the password **`ChangeMePlease`**. That password is a placeholder: change it straight after
your first sign-in (see the end of this page).

CI runs the checked blocks on this page on every pull request that touches the app or `deploy/`,
after every push to `main`, and weekly. If a change breaks these commands, CI fails until this
page is updated, so what you read here matches `main`.

## Which image tag

| Tag | What it is |
|---|---|
| `edge` (also `main`) | The latest `main`, rebuilt on every merge. Use this until there is a release newer than 0.1.0. |
| `sha-<commit>` | One exact `main` commit, e.g. `sha-1abdceb`. Use it to pin a server to a known build. |
| `X.Y.Z` | A release (`vX.Y.Z` on GitHub). `0.1.0` predates many migrations and features on `main`. |

## One compose file (Komodo, Portainer)

Use [`deploy/compose.single.yml`](../deploy/compose.single.yml) as the stack's compose file. In
Komodo, either point a Git-backed stack at this repo with the file path
`deploy/compose.single.yml`, or paste the file into a UI-defined stack. Put this in the stack's
**Environment**:

<!-- quickstart:single-env:begin -->
```env
MARCHES_VERSION=edge
MARCHES_DOMAIN=marches.horan-hive.co.uk
PROXY_NETWORK=swag_default
POSTGRES_PASSWORD=replace-with-openssl-rand-hex-24
SECRET_KEY=replace-with-openssl-rand-hex-64
BOT_API_TOKEN=replace-with-openssl-rand-hex-32
MARCHES_ADMIN_USER=greencrow
MARCHES_ADMIN_PASSWORD=ChangeMePlease
DISCORD_CLIENT_ID=
DISCORD_CLIENT_SECRET=
DISCORD_BOT_TOKEN=
DISCORD_GUILD_ID=
```
<!-- quickstart:single-env:end -->

- Keep the `image:` lines as they are (`ghcr.io/greencr0w/marches-*:${MARCHES_VERSION}`). The tags
  that exist are `edge` (or its alias `main`), `sha-<7-char commit>` and release numbers; there is no
  `main-<commit>` tag.
- While the ghcr packages are private, the server must be signed in to ghcr. In Komodo, add a
  registry account for `ghcr.io` (your GitHub user and a token with `read:packages`) and pick it as
  the stack's image registry account. Otherwise pulls fail with "pull access denied" or "unauthorized".
- Replace the three `replace-with-...` values with real random ones: `openssl rand -hex 24`,
  `openssl rand -hex 64` and `openssl rand -hex 32`. Don't change `POSTGRES_PASSWORD` after the
  first deploy: the database keeps the first one.
- `PROXY_NETWORK` is SWAG's Docker network. Find it with
  `docker inspect swag --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}'`.
- The Discord values can stay empty at first. Marches then runs with the admin sign-in only. See
  [Discord settings](#discord-settings) below.
- The one-shot `marches-admin` service creates greencrow on the first deploy and then exits (Komodo
  shows it as exited, which is expected). Later deploys leave greencrow alone, so a password you change
  in Marches stays changed.
- Uploads live in the `storage` volume. Daily backups go to `./backups` next to the compose file.

### Building from source instead (Komodo builds from its clone)

If Komodo clones this repository and builds the images on the server, use
[`deploy/compose.build.yml`](../deploy/compose.build.yml) instead: a Git-backed stack on this repo
with **Run Directory** `deploy` and **File Paths** `compose.build.yml`, and the same Environment
block as above (`MARCHES_VERSION` is then only the tag given to the local images, e.g. `local`).
It is the same stack, except that the backend, frontend and bot have `build:` and
`pull_policy: build`, so Komodo's `docker compose pull` skips them instead of failing with "pull
access denied", and every deploy rebuilds from the cloned commit. No ghcr account is needed. It
has the same one-shot `marches-admin` service that creates greencrow. CI builds and starts this file on
every pull request too, and fails if it drifts from `compose.single.yml`.

**SWAG**: copy [`deploy/swag/marches.subdomain.conf`](../deploy/swag/marches.subdomain.conf) into
SWAG's `nginx/proxy-confs/` folder (its `server_name marches.*` matches `marches.horan-hive.co.uk`),
make sure the certificate covers that subdomain, and reload SWAG. Then open the site, choose
**Administrator sign-in** and sign in as greencrow.

## Discord settings

At <https://discord.com/developers/applications>, create a **New Application** named after your
campaign. Players see this name on the sign-in screen and on the bot.

| Page | Setting | Value |
|---|---|---|
| OAuth2 | Client ID | into `DISCORD_CLIENT_ID` |
| OAuth2 | Client Secret (Reset Secret) | into `DISCORD_CLIENT_SECRET` |
| OAuth2 | Redirects | `https://marches.horan-hive.co.uk/api/auth/discord/callback` (exactly) |
| Installation | Install Link | **None** (needed before Public Bot can be turned off) |
| Bot | Reset Token | into `DISCORD_BOT_TOKEN` |
| Bot | Public Bot | **Off**, so only you can add it to servers |
| Bot | Privileged Gateway Intents | **Server Members Intent on** (lets a DM role given in Discord make someone a DM in Marches); Presence and Message Content off |
| Discord app | User Settings, Advanced, Developer Mode | **On**, so you can right-click and Copy ID |
| | Your server's id (right-click the server icon, Copy Server ID) | into `DISCORD_GUILD_ID`, so slash commands appear at once |

Redeploy the stack after filling these in.

**Adding the bot to your server.** Sign in to Marches, open a campaign's **Administration, then
Discord**, and use **Add the bot to your server**. That link is built by Marches and always matches
what the bot needs. It is the same as:

<!-- quickstart:bot-invite -->
```
https://discord.com/oauth2/authorize?client_id=<DISCORD_CLIENT_ID>&scope=bot+applications.commands&permissions=17927462145024
```

Scopes `bot` and `applications.commands`. The permissions number grants exactly: View Channels,
Send Messages, Send Messages in Threads, Embed Links, Read Message History, Mention @everyone, @here
and All Roles (only used to ping the role you choose for new adventures), Manage Roles, Manage
Threads, Create Public Threads, Manage Events and Create Events. Players sign in with the
`identify` scope only, so Marches never sees their email or servers.

Then, in Discord:

1. **Server Settings, Roles**: drag the bot's role **above** your player, DM and admin roles.
   Discord only lets a bot hand out roles below its own. This is the most common mistake.
2. Create a **forum channel** for adventures (and optionally one for characters, a text channel for
   rewards, and a role to ping for new adventures).
3. Back in Marches (**Administration, then Discord**), paste the server, forum, channel and role ids,
   and save. Roles sync within a minute.

[discord-setup.md](discord-setup.md) has a smoke test to run on a throwaway server first, and
troubleshooting.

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

# Create the local site admin "greencrow" (no Discord needed). Do this before anyone signs in.
printf '%s\n' 'ChangeMePlease' | docker compose exec -T marches-api python -m app.cli create-admin greencrow --password-stdin

# Every service should show "healthy".
docker compose ps
```
<!-- quickstart:check:end -->

Then open `https://<MARCHES_DOMAIN>`, choose **Administrator sign-in**, and sign in as `greencrow`.

## Already installed?

`.env` keeps every setting, so day to day you only need plain Compose from the `deploy` folder:

```sh
docker compose up -d --wait        # start (or apply .env changes)
docker compose ps                  # status
docker compose down                # stop (data stays in volumes, storage/ and backups/)
```

To move to a newer build, run `./update.sh <tag>` (for example `./update.sh edge` to pull the latest `main`). It backs up the database first.

## Change the admin password

```sh
docker compose exec -it marches-api python -m app.cli set-password greencrow
```

Or, without a prompt: `printf '%s\n' 'new-password-here' | docker compose exec -T marches-api python -m app.cli set-password greencrow --password-stdin`.
Passwords need at least 12 characters. Changing it signs greencrow out everywhere.
