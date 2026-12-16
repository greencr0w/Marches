# Marches

**A self-hosted campaign platform for West Marches games.** One shared world, many DMs, and
players who come and go. DMs map the frontier hex by hex as it is explored. Players write up what
happened, and DMs decide what becomes canon. Everyone can catch up on what they missed.

![The DM's view of the world map: placed tiles, fogged hexes, a DM-only dungeon and the hex inspector](docs/screenshots/dm-map.png)

<table>
  <tr>
    <td width="32%"><img src="docs/screenshots/player-map-mobile.png" alt="A player's view on a phone: only revealed hexes, with fog around the edges"></td>
    <td><img src="docs/screenshots/chronicle.png" alt="The chronicle: official recaps and DM-approved player accounts"></td>
  </tr>
  <tr>
    <td><em>Players see only what has been explored, on any device.</em></td>
    <td><em>The chronicle keeps official recaps apart from players' own accounts.</em></td>
  </tr>
</table>

| | |
|---|---|
| ![Placing terrain tiles from the tile library](docs/screenshots/dm-tiles.png) | ![A DM reviewing player notes](docs/screenshots/dm-review.png) |
| *DMs place and rotate tiles from a library, with custom art.* | *Player notes stay private until a DM approves them.* |
| ![Members, roles and the audit log](docs/screenshots/admin.png) | ![A character's purse and ledger history](docs/screenshots/character-ledger.png) |
| *A site admin manages roles; every change is in the audit log.* | *Every XP and gold change has a reason and an author.* |
| ![Handing out rewards after a session](docs/screenshots/dm-rewards.png) | ![Linking a campaign to a Discord server](docs/screenshots/discord-settings.png) |
| *After a session the DM rewards everyone who attended in one go.* | *Admins link a Discord server: forums, channels and roles to sync.* |

> Status: early development. Milestones 1 and 2 of the [roadmap](#roadmap) are done,
> plus working prototypes of the map and the chronicle. Not yet tested against a live Discord server.

## What works today

- **Sign-in** with Discord (OAuth2), or a development sign-in for local testing.
  A **local site-admin account** (username and password, no Discord) can be created from
  the command line; it can create campaigns and grant or remove roles for Discord accounts.
  If no local admin exists, the first account to sign in becomes the site administrator.
- **Campaigns** with per-campaign roles (player, DM, admin), invite codes, an audit log and a
  campaign time zone.
- **Characters**: portrait, ancestry, class, background, sheet link (D&D Beyond or any https link),
  biography and admin-defined custom fields (text, number, choice, yes/no; optionally DM-only).
  New characters wait for DM approval (or are approved automatically, per campaign). Starting XP
  and gold lock on approval. Each player has a configurable character limit; DMs can add placeholder
  characters that skip it. Statuses: active, retired, deceased, missing; nothing approved is ever
  deleted. Level comes from the ruleset's XP ladder (D&D 5e 2014).
- **Adventures and signups**: DMs post adventures with a time (entered in the campaign's time
  zone, shown to each player in theirs too), length, seats, level range, starting hex, destination,
  tags and a game-table link that only the party sees. Publish now, at a set time, or keep as a
  draft; clone to run again; log sessions that happened before Marches. Players sign up with an
  eligible character (level range and double-booking are checked). Signups are automatic or
  DM-approved. When the table is full, players join a **waitlist that promotes automatically**
  when a seat opens, first come first served or whoever has played least in the last 30 days.
  DMs see a fairness column (new player, last played, sessions this month), mark attendance when
  the adventure is done, and can check a weekly **availability heatmap**.
- **Rewards ledger**: every change to XP, gold or a custom currency is an entry with a reason,
  an author and (for rewards) the adventure it came from. After a session the DM hands out rewards
  to everyone who attended in one form, with extras per character; levels follow from XP.
  Mistakes are fixed with correction entries, never edits, so the history stays honest. Players
  can give gold (or any currency the admin allows) to other characters. Admins can add currencies
  such as downtime days, with an optional weekly or monthly reset in the campaign's time zone.
  Balances are visible only to the character's player and the DMs.
- **Notifications** in the app for confirmations, promotions, approvals, cancellations,
  reschedules, rewards and a reminder 30 minutes before a session. Players can opt in to hear
  about new adventures that one of their characters qualifies for.
- **World map**: a hex grid (pointy- or flat-top, axial coordinates) where DMs place
  terrain tiles from a library, rotate them, and keep them fogged, revealed or DM-only.
  Bulk reveal after a session; points of interest with their own visibility; DM notes per hex;
  custom tiles with uploaded art (PNG, JPEG, WebP). Players see only what has been revealed,
  with a ring of fog around it. "See what players see" lets a DM check before revealing.
  Pan, zoom and pinch work on desktop and phone.
- **Chronicle**: players submit session notes, which stay private until a DM approves them.
  DMs publish official recaps (canon) and keep DM-only notes. Entries can be linked to hexes,
  so clicking a hex shows what has been written about it.
- **World wiki**: DMs write pages for NPCs, places, factions, items and lore, grouped in folders,
  with a category, a facts box and a DM-notes box players never see. Each page is a draft (its
  author only), DM only, or shared with players, enforced by the server. Links are written as
  `[[Page title]]` or `[[@Character name]]` and stored by id, so renames never break them; links to
  pages that don't exist yet show as "wanted". Pages show what links to them, can be tied to map
  hexes, and are searchable. Every save keeps a revision that DMs can compare and restore. A
  connections graph shows which pages link to which. Export the wiki and chronicle as an
  Obsidian vault (Markdown, only what you can see), and characters as a CSV spreadsheet.
- **Catch-up**: "since you were last here" on the dashboard and a Catch up page with sessions
  played, new chronicle entries, newly explored hexes, wiki updates, new adventures and your
  rewards. Switch to "since my character last played" or "around a place" (hexes within a
  radius). A timeline lists sessions and recaps by day, and each session has a summary page
  (party, recaps linked to it, hexes revealed, rewards). Chronicle entries can be tied to the
  session they describe. Everything follows the same visibility rules as the rest of the app.
- **Live updates** over WebSockets: a reveal appears on players' screens without a reload.
- **Themes**: six colour themes (Parchment, Frost, Verdant, Arcane, Ember, Tide), each in
  light and dark, or following the device's setting. Chosen from the header and saved per browser.
  Palettes live in `frontend/src/theme/palettes.ts`; a test checks WCAG contrast for every combination.
- **Discord**: link a campaign to a Discord server in its settings and the bot
  - keeps Discord roles in step with campaign roles (player, DM, admin), with Marches in charge;
  - posts each adventure in a forum channel and edits the post as seats fill, times change or
    it's cancelled, with Sign up and Withdraw buttons, an optional role ping and a Discord event;
  - opens a forum post per new character for approval talk, renamed as its status changes;
  - sends notifications as DMs, including signup requests to the DM with Approve and Reject buttons;
  - announces rewards and official recaps in their own channels;
  - has slash commands: `/marches signup`, `withdraw`, `characters`, `balance` and `status`.

  The bot only uses the Marches API. It authenticates with a shared secret and can act for a
  Discord user only to read, sign up, withdraw and approve signups; everything else needs the
  website.

## Roadmap

1. **Foundations**: sign-in, campaigns, roles, audit log *(done)*
2. **Characters and sessions**: characters, adventures, signups and waitlists, rewards ledger,
   Discord integration *(done)*
3. **Journals and knowledge**: catch-up views, search, links to NPCs and places *(started)*
4. **World maps**: tile placement, fog of war, progressive reveal *(started)*; regional image maps, annotations, imports
5. **Hubs and world**: hub towns with their own DMs, NPCs, factions, quests, rumours
6. **Economy and downtime**: item catalogue, merchants, trades, crafting (the currency ledger is done)
7. **Integrations**: D&D Beyond where possible, VTT links, optional AI summaries, more rulesets
8. **Production release**: security review, load and restore tests, documentation

Battle maps and combat stay in your VTT. Marches is for the world between sessions.

## Tech

FastAPI, SQLAlchemy and Alembic on PostgreSQL; Redis and Celery; React, TypeScript and Tailwind; discord.py.
Ships as three Docker images on ghcr.io and runs behind any reverse proxy (a SWAG config is included).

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

Outside tools can call the API with per-member API keys: see [docs/api.md](docs/api.md).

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

## Releasing and deploying

Create a GitHub release with a tag such as `v0.1.0` on `main`. That publishes
`ghcr.io/greencr0w/marches-{backend,frontend,discord-bot}:0.1.0` and attaches a deploy bundle
(`marches-deploy-0.1.0.tar.gz`) to the release. Pushes to `main` publish `:edge`.

To deploy on any Docker host, unpack the bundle (or copy `deploy/`) and run `./install.sh`.
It supports a bundled Caddy with automatic HTTPS, an existing SWAG, or any other reverse proxy.
Upgrades are `./update.sh <version>`. See [deploy/README.md](deploy/README.md).
Copy-paste start commands with a site admin, re-checked by CI: [docs/compose-quickstart.md](docs/compose-quickstart.md).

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
