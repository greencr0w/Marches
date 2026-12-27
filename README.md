# Marches

**A self-hosted campaign platform for West Marches games.** One shared world, many DMs, and
players who come and go. DMs map the frontier hex by hex as it is explored. Players write up what
happened, and DMs decide what becomes canon. Everyone can catch up on what they missed.

![The campaign dashboard: the explored land, what changed since the last visit, and the next sessions](docs/screenshots/dashboard.png)

![The DM's view of the world map: placed tiles, fogged hexes and the hex inspector](docs/screenshots/dm-map.png)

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
| ![Members, roles and campaign settings](docs/screenshots/admin.png) | ![A character's purse and ledger history](docs/screenshots/character-ledger.png) |
| *A site admin manages roles; every change is in the audit log.* | *Every XP and gold change has a reason and an author.* |
| ![Handing out rewards after a session](docs/screenshots/dm-rewards.png) | ![Linking a campaign to a Discord server](docs/screenshots/discord-settings.png) |
| *After a session the DM rewards everyone who attended in one go.* | *Admins link a Discord server: forums, channels and roles to sync.* |

> Status: feature-complete for running a West Marches campaign and in testing before a first
> production release. See the [roadmap](#roadmap) for what's done and what's next. The Discord bot
> and D&D Beyond import have not yet been tested against a live Discord server or a real sheet.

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
  deleted. Level comes from the ruleset's XP ladder (D&D 5e 2014), or from milestone levels the DM
  hands out, per campaign; both are always recorded so a campaign can switch.
  New characters can **roll ability scores and hit points** in the app (4d6 drop lowest by default,
  formula set per campaign); every roll is kept, DMs can void one, and rolls are posted to Discord.
  **D&D Beyond import**: paste a public sheet link (or the sheet's JSON) to fill in a new character;
  refreshing later shows a diff, and changes to level, class, magic items or feats wait for a DM. The
  character page shows the sheet's saves, skills, senses, languages, proficiencies, full gear list
  (with containers), spells (prepared, source, slots) and feats and features; rules text stays on
  D&D Beyond behind a link. A DM can copy the sheet's gear into the Marches inventory in one click
  (only what Marches is short of, creating catalogue items as needed). Players can hide parts of
  their sheet (abilities, skills, spells, coin, gear...) from other players, never from DMs.
- **Adventures and signups**: DMs post adventures with a time (entered in the campaign's time
  zone, shown to each player in theirs too), length, seats, level range, starting hex, destination,
  tags and a game-table link that only the party sees. Publish now, at a set time, or keep as a
  draft; clone to run again; log sessions that happened before Marches. Players sign up with an
  eligible character (level range and double-booking are checked). Signups are automatic or
  DM-approved. When the table is full, players join a **waitlist that promotes automatically**
  when a seat opens, first come first served or whoever has played least in the last 30 days.
  DMs see a fairness column (new player, last played, sessions this month), mark attendance when
  the adventure is done, and can check a weekly **availability heatmap**.
  Every member gets a private **calendar address** (iCal) for Google, Apple or Outlook calendars, with
  their own adventures or a whole campaign's, kept up to date as times change. DMs can make an adventure
  **repeat** every one to four weeks (each copy opens for signups a set number of days ahead; dates can
  be skipped) and ask players **which of a few times suits them** before posting a draft.
  Admins can add **typed adventure fields** (danger level, region...: number, choice, yes/no or
  text, optionally required or DM-only) and players filter the board by them. Players can
  **propose adventures** that others mark interest in and a DM claims and turns into a real one.
- **Table safety**: admins set the campaign's lines and veils, how players pause or skip a scene, and
  a list of **content notes** DMs put on adventures. Each member keeps private limits that only they and
  the DMs see; adventures that touch one of your lines are marked and can be hidden from your list, and
  the DM sees the party's limits (and any clash) on the adventure. Anyone can **raise a concern** with
  the admins, anonymously (no author is stored) or with their name for a reply.
- **World calendar**: admins describe the world's calendar (months of any length, festival days, week
  days, an era such as "DR"), starting from a preset. Time passes one world day per real day, or only
  when a DM moves it on (completing an adventure can add the days it took). The dashboard shows today's
  in-world date, completed adventures and session summaries are dated in it, and timeline events in the
  wiki can be pinned to a calendar date and sorted by it.
- **Factions and reputation**: DMs track what guilds, temples and houses think of each character, with
  named ranks (Hostile to Exalted by default, editable). Standing changes are kept as a history with
  reasons, can be given to everyone who went on an adventure, and are told to the player. Adventures
  can **require a standing** to sign up (checked again before a waitlisted player is promoted), and a
  shop can **price by standing** with its faction. Hidden factions stay DM-only.
- **Downtime and crafting**: DMs set up activities (training, carousing, research) and crafting
  recipes with a coin cost, items used up, and items or coins they give. Players spend downtime from
  the Market; activities either happen at once or wait for a DM, who can write what happened and add
  something extra. Everything moves in one economy entry that a DM can reverse.
- **Hub tradesmen** (instead of bastions): DMs put smiths, alchemists, sages, temples, tavern keepers
  and others in their hubs, from ready-made sets of bastion-style services or their own. Each
  character records which hub they are staying in (where they ended their last session), and can
  only work with that hub's tradesmen. Activities can have a cooldown, such as once a week.
- **Random tables** (DMs only): encounters, weather, rumours or anything else, rolled by weight. Entries
  can roll dice (`{2d6} wolves`) and other tables (`[[Merchant wares]]`), and a table can have a chance
  that nothing happens. Limit a table to some terrain or to the area round a hub, then "Roll for this
  hex" on the map rolls the ones that fit. Every roll is logged, and a rolled rumour becomes a secret
  rumour lead in one click.
- **Travel planner**: "Plan a journey" on a hex map finds the quickest way between two hexes over the
  land the viewer can see (players: only explored hexes), going round open water. It gives miles and
  days at a slow, normal or fast pace, with forest and hills slower and roads quicker, and the arrival
  date on the world calendar. DMs can roll encounters and weather for where each day ends.
- **Handouts**: DMs write letters, maps and pictures on an adventure and give them to the party
  (whoever is confirmed at the time), to chosen characters, or to everyone. Players see them only
  once given out, on the adventure and their character page, and the picture can't be fetched before.
- **Known only to some**: a wiki page or a map marker can be "Known to some characters". Only DMs and
  the players of those characters see it (a known marker shows even on a fogged hex), links to it
  read as plain text for everyone else, and players are told when a character learns of something.
  DMs tick characters one by one or add everyone from an adventure.
- **Wiki page templates**: start a new page from a template that sets its type, facts box and
  skeleton text (with DM-only notes headings). Built-in templates for characters, places, factions,
  items and session recaps; DMs save any page as a template of their own.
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
  painted terrain tiles (including river pieces) from a library, rotate them, and keep them fogged, revealed or DM-only.
  Bulk reveal after a session; points of interest with their own visibility; DM notes per hex;
  custom tiles with uploaded art (PNG, JPEG, WebP). Players see only what has been revealed,
  with a ring of fog around it. "See what players see" lets a DM check before revealing.
  Pan, zoom and pinch work on desktop and phone.
  Players can sketch their own cartography on explored hexes for a DM to accept. Besides hex maps
  there are **picture maps** (an uploaded regional map or city plan with pins), close-ups linked to
  a hex, a party marker, and markers that link to wiki pages, other maps or chronicle entries.
  Save the map as a picture (players' version or DM's), share links to a hex, and a compass rose.
  Map markers have symbols for settlements by size (hamlet to city), caves, lairs and landmarks.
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
  **Timeline pages** list dated in-world events (in the world's own calendar), some DM-only.
- **Catch-up**: "since you were last here" on the dashboard and a Catch up page with sessions
  played, new chronicle entries, newly explored hexes, wiki updates, new adventures and your
  rewards. Switch to "since my character last played" or "around a place" (hexes within a
  radius). A timeline lists sessions and recaps by day, and each session has a summary page
  (party, recaps linked to it, hexes revealed, rewards). Chronicle entries can be tied to the
  session they describe. Everything follows the same visibility rules as the rest of the app.
- **Hubs**: hub towns with their own DMs, quests and rumours. A hub is discovered when its hex is
  revealed (or by hand), and adventures can be **gated** behind a hub, a revealed hex, a known
  rumour or a quest (started or done), so players only see what their parties have found. After a
  session the DM records what changed in the world (hexes revealed, hubs found, rumours learned,
  quests advanced, NPCs met) in one form, and it shows on the session summary. Each hub can have
  its own wiki pages.
- **Economy**: an item catalogue, character inventories (shared party stashes too), loot tables
  handed out with rewards, **shops** (per hub, hidden until the hub is found) with stock and prices,
  and **player-to-player trades** that both sides confirm. Every purchase, sale and trade is one
  transaction that a DM can reverse as a whole; balances can't go below zero, even with two tabs open.
  Whole catalogues, shops with their stock and loot tables can be **imported in bulk** from CSV,
  Excel or JSON, with a preview first: see [docs/market-import.md](docs/market-import.md).
- **Statistics**: a page for every member with sessions per month, DMs by sessions run, players
  and characters by sessions played, characters by level and class, hexes explored and rewards
  handed out (campaign-wide sums only, so balances stay private).
- **Import and API**: import a westmarches.games export (characters, adventures, reward history,
  wiki) with a preview before anything is written; members can create **API keys** for their own
  tools (read-only, or allowed to post rewards when a DM grants it). See `docs/api.md`.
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
3. **Journals and knowledge**: chronicle, world wiki with revisions and a connections graph,
   catch-up views, session summaries, timeline, Obsidian export *(done)*
4. **World maps**: tiles, fog of war, progressive reveal, player cartography, picture maps,
   close-ups, links to the wiki, map export *(done)*
5. **Hubs and world**: hub towns with their own DMs, quests, rumours, adventure gating, recording
   world changes after a session *(done)*
6. **Economy and downtime**: item catalogue, inventories, loot, shops, trades, crafting and
   downtime activities *(done)*
7. **Integrations**: D&D Beyond sheet import *(done, untested against a real sheet)*; still to do:
   PDF sheet upload, scheduled sheet refresh, other sheet providers, optional AI summaries, more rulesets
8. **Production release**: security review, load and restore tests, documentation *(in progress:
   Docker Compose quick start and CI are done)*

9. **Running the table** *(in progress)*: calendar feeds (iCal) for each member, repeating
   adventures, a vote to pick a session time; safety tools (lines and veils, players' private
   limits, content notes on adventures) *(done)*
10. **A living world**: a world calendar with an in-game date that moves on as sessions are played
    *(done)*;
    factions with reputation per character, usable for adventure requirements and shop prices *(done)*;
    downtime activities and crafting *(done)*; hub tradesmen in place of bastions *(done)*
11. **Exploring**: random tables for encounters, weather and rumours by terrain or region *(done)*; a travel
    planner over revealed hexes *(done)*; handouts for one session's party *(done)*; wiki pages and pins known only
    to the characters who found them *(done)*; wiki page templates *(done)*
12. **Reach**: install as a phone app with push notifications, an optional email digest, an
    onboarding checklist for admins and a "how this table works" page for new players
13. **Optional extras**: an AI recap helper (draft recaps and wiki updates from notes or a
    transcript, for a DM to approve), a Foundry VTT module, an MCP server for AI assistants, more
    rulesets (D&D 2024, Daggerheart, Pathfinder 2e, Shadowdark), play-by-post threads, and a public
    recruiting page per campaign

Steps 9 to 13 come from a review of similar tools (Kanka, World Anvil, LegendKeeper, Sesh,
Archivist, Hexroll and Foundry VTT bridges) in December 2026.

The smaller gaps against other West Marches tools (typed adventure fields, westmarches.games
import, map symbols, wiki timeline pages, stat and HP rolls, player-proposed adventures, statistics,
API keys) are done. The westmarches.games import still needs checking against a real export.

Battle maps and combat stay in your VTT. Marches is for the world between sessions.

## Tech

FastAPI, SQLAlchemy and Alembic on PostgreSQL; Redis and Celery; React, TypeScript and Tailwind; discord.py.
Ships as three Docker images on ghcr.io and runs behind any reverse proxy (a SWAG config is included).

## Layout

```
backend/        FastAPI + SQLAlchemy + Alembic (modular monolith)
  app/core/       config, db, sessions/CSRF, permissions, audit, live events
  app/modules/    users, campaigns, characters, adventures, ledger, maps, journals, wiki,
                  catchup, hubs, economy, discord, notifications, media, export
  app/integrations/ character sheet providers (D&D Beyond)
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
