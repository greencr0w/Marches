# Marches

A self-hosted platform for running a West Marches campaign: one shared world, many DMs,
players who come and go. This is the **milestone 1 foundation** from the project proposal,
plus early prototypes of the two defining features, the progressive hex tile map and the
player-written chronicle.

## What works today

- **Sign-in** with Discord (OAuth2), or a development sign-in for local testing.
  A **local site-admin account** (username and password, no Discord) can be created from
  the command line; it can create campaigns and grant or remove roles for Discord accounts.
  If no local admin exists, the first account to sign in becomes the site administrator.
- **Campaigns** with per-campaign roles (player, DM, admin), invite codes and an audit log.
- **World map**: a hex grid (pointy- or flat-top, axial coordinates) where DMs place
  terrain tiles from a library, rotate them, and keep them fogged, revealed or DM-only.
  Bulk reveal after a session; points of interest with their own visibility; DM notes per hex;
  custom tiles with uploaded art (PNG, JPEG, WebP). Players see only what has been revealed,
  with a ring of fog around it. "See what players see" lets a DM check before revealing.
  Pan, zoom and pinch work on desktop and phone.
- **Chronicle**: players submit session notes, which stay private until a DM approves them.
  DMs publish official recaps (canon) and keep DM-only notes. Entries can be linked to hexes,
  so clicking a hex shows what has been written about it.
- **Live updates** over WebSockets: a reveal appears on players' screens without a reload.
- **Discord bot** skeleton with a `/marches status` command.

Not yet: characters, adventures and signups, D&D Beyond, hubs/NPCs/quests, economy. See the
roadmap in the proposal (milestones 2 onwards).

## Layout

```
backend/        FastAPI + SQLAlchemy + Alembic (modular monolith)
  app/core/       config, db, sessions/CSRF, permissions, audit, live events
  app/modules/    users, campaigns, maps, journals, media
  app/rulesets/   ruleset plug-ins (dnd5e_2014)
  migrations/     Alembic
  tests/          pytest (needs Postgres)
frontend/       React + TypeScript + Tailwind (Vite); served by unprivileged nginx on :8080
discord_bot/    discord.py bot; talks to the API only
deploy/         production compose + SWAG proxy-conf for hive-swarm02
```

## Run it locally

With Docker:

```sh
docker compose -f docker-compose.dev.yml up
# open http://localhost:5173 and use the development sign-in
```

Without Docker (Postgres and Redis running locally):

```sh
cd backend && pip install -e '.[dev]'
export DATABASE_URL=postgresql+psycopg://marches:marches@localhost:5432/marches DEV_LOGIN=true PUBLIC_URL=http://localhost:5173
alembic upgrade head && uvicorn app.main:app --reload
cd ../frontend && npm install && npm run dev
```

API docs: http://localhost:8000/api/docs

## Site admin without Discord

Create it before anyone else signs in (otherwise the first Discord user also becomes a site admin):

```sh
docker compose exec -it marches-api python -m app.cli create-admin admin   # prompts for a password (12+ chars)
docker compose exec -it marches-api python -m app.cli set-password admin   # reset, unlock, sign out old sessions
```

Then use "Administrator sign-in" on the login page. Five wrong passwords lock the account for 15 minutes.
Local accounts can change their own password from the campaigns page.

## Tests

```sh
cd backend && pytest        # uses DATABASE_URL, default .../marches_test; it wipes that database
cd frontend && npm test && npm run typecheck
```

## Releasing

Pushing a tag such as `v0.1.0` builds and publishes
`ghcr.io/greencr0w/marches-{backend,frontend,discord-bot}:0.1.0` (see `.github/workflows/images.yml`).
Pushes to `main` publish `:edge`. Then on the server, set `MARCHES_VERSION=0.1.0` and follow
[deploy/README.md](deploy/README.md).

The packages start out private on ghcr. Either make them public or `docker login ghcr.io`
on the server with a token that has `read:packages`.

## Security notes

- Session cookie is HttpOnly, signed with `SECRET_KEY`, `Secure` when `PUBLIC_URL` is https.
- Every state-changing request needs the `X-CSRF-Token` header matching the `marches_csrf` cookie.
- Permissions are enforced in the API. Players never receive fogged hexes, DM notes,
  DM-only markers or unapproved notes; non-members get 404 rather than 403.
- Live events carry ids only; clients refetch through the API, so nothing leaks over the socket.
- Uploads are verified as real PNG/JPEG/WebP (SVG refused), size-limited, stored under
  random names, and served through the API with a membership check.
- `DEV_LOGIN=true` lets anyone sign in as anyone. Never set it in production.
