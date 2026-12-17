# Setting up Discord

Marches works without Discord. With it, people sign in with their Discord account, and the bot
keeps campaign roles in step, posts adventures to a forum, sends DMs with buttons and offers
`/marches` slash commands. This guide takes about 20 minutes.

## 1. Create the Discord application

1. Go to <https://discord.com/developers/applications> and choose **New Application**. Name it
   after your campaign (players see this name on the sign-in screen and on the bot).
2. **OAuth2** page:
   - Copy the **Client ID** and **Client Secret** into `.env` as `DISCORD_CLIENT_ID` and
     `DISCORD_CLIENT_SECRET`.
   - Under **Redirects**, add `https://<your Marches domain>/api/auth/discord/callback` exactly.
3. **Bot** page:
   - Choose **Reset Token**, copy it into `DISCORD_BOT_TOKEN`.
   - Under **Privileged Gateway Intents**, switch on **Server Members Intent** only. It lets a DM
     role given by hand in Discord reach Marches. Leave Presence and Message Content off. Without it
     the bot still runs, but DM roles only go from Marches to Discord.
   - Turn **Public Bot** off, so only you can add it to servers. Discord refuses this while the
     **Installation** page's **Install Link** is set, so set that to **None** first.
4. In Discord itself, turn on **Developer Mode** (User Settings → Advanced) so you can right-click
   servers, channels and roles and choose **Copy ID**. Put your server's id in `DISCORD_GUILD_ID`:
   slash commands then appear at once instead of after up to an hour.
5. Generate `BOT_API_TOKEN` with `openssl rand -hex 32`, then restart: `docker compose up -d`.

## 2. Prepare the Discord server

- Create a **forum channel** for adventures (for example `#adventures`) and, if you want character
  approval threads, a second forum for characters.
- Optionally create a text channel for rewards posts and a role to ping when an adventure opens.
- Create (or pick) one role each for **player**, **DM** and **admin**. Marches adds and removes
  these roles to match campaign roles. It never touches any other role.

## 3. Link the campaign

1. In Marches, as a campaign admin, open **Administration → Discord**.
2. Use **Add the bot to your server** and pick your server. The link asks for exactly the
   permissions the bot uses.
3. In Discord's **Server Settings → Roles**, drag the bot's role **above** the player, DM and admin
   roles. Discord only lets a bot assign roles below its own; this is the most common setup mistake.
4. Back in Marches, paste the server id, forum and channel ids and the three role ids, and save.
   The bot syncs everyone's roles within a minute.

### Making a Discord player a DM

Everyone who signs in with Discord and joins with the invite code starts as a **player**. There are
two ways to make someone a DM:

- In Marches, a campaign admin opens **Administration** and picks **DM** next to their name in the
  Members list. The bot then gives them the Discord DM role.
- In Discord, give them the DM role you linked in Marches above. Marches makes them a DM within seconds.
  Taking the role away makes them a player again. If they haven't joined the campaign yet, Marches
  remembers and makes them a DM when they join. This needs **Server Members Intent** (Bot page, above) and
  the bot running when the role changes; a change made while the bot is down is undone at the next
  role sync.

A DM can run adventures, review characters and award loot, but can't change campaign settings,
Discord settings or other people's roles; those stay with admins. Admin is only ever given in
Marches: the Discord admin role is set by Marches but never read back, and a campaign admin's role
isn't changed from Discord.

## 4. Smoke test (do this on a throwaway server first)

Make a test server and a second Discord account, link a test campaign to it, and check each line:

- [ ] Roles: a player, a DM and an admin each get the right Discord roles. Removing someone from the
      campaign removes their roles.
- [ ] Publish an adventure: exactly one forum post appears, the ping role is mentioned once, and
      **Sign up** works for a player with one character and for one with two (a picker appears).
- [ ] Edit, reschedule, then cancel it: the same post is edited each time, the scheduled event moves
      and is then deleted, and the thread ends up locked.
- [ ] Turn on signup approval: the DM gets a DM with **Approve** and **Reject**, and both still work
      after `docker compose restart marches-discord-bot`.
- [ ] Close DMs on the test account (Privacy Settings for the server) and check the bot logs it and
      carries on: `docker compose logs --tail 50 marches-discord-bot`.
- [ ] Run `/marches signup`, `/marches withdraw`, `/marches characters` and `/marches balance`.
- [ ] Stop the API for a minute (`docker compose stop marches-api`) while publishing something, start
      it again, and check no post was duplicated.

When everything passes, link the real server the same way.

## Troubleshooting

- **Nothing happens in Discord.** `docker compose ps` should show the bot as healthy. Its logs say
  why an item failed (for example "Missing Permissions"). Marches retries a failed item 5 times,
  5 minutes apart, then gives up on it.
- **Roles aren't assigned.** Check the bot's role is above the managed roles (step 3.3) and that it
  has **Manage Roles**.
- **Slash commands are missing.** Without `DISCORD_GUILD_ID`, Discord can take up to an hour to show
  them. Also check the bot was invited with the `applications.commands` scope (the link in Marches
  includes it).
- **"Marches doesn't know your Discord account yet".** A Discord account is only linked to Marches
  after that person signs in on the website with Discord, or, for an account that signs in with a
  password (such as the site admin), chooses **Link Discord** in the My notifications card on the
  campaign dashboard.
- **Commands say the server "isn't linked".** The Server ID in the campaign's Discord settings must be
  the id of the server you type the command in. `/marches status` shows that id. The bot's log lists
  every server it is in and whether a campaign is linked to it.
- **No `/marches` commands, or "The application did not respond".** Check the bot's log right after
  it starts: it says where the commands were registered, or why Discord refused.
