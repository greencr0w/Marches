"""Marches Discord bot.

Runs as its own container and talks to Marches only through its HTTP API, never the database:
- every few seconds it fetches the outbox (DMs to send, forum posts to create or edit, roles to set,
  messages to post) and acknowledges what it did;
- buttons and slash commands call the normal Marches API as the Discord user who pressed them, so
  Marches applies the same rules as on the website.

Environment: DISCORD_BOT_TOKEN, BOT_API_TOKEN (same value as the API's), MARCHES_API_URL,
optionally DISCORD_GUILD_ID for instant slash-command registration in one server.
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime
from typing import Any

import discord
import httpx
from discord import app_commands
from discord.ext import tasks

from render import api_error, balance_lines, build_view, parse_custom_id, role_changes, role_diff

log = logging.getLogger("marches.bot")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs every request at INFO: one line every 10 seconds from the outbox poll buries the useful ones.
logging.getLogger("httpx").setLevel(logging.WARNING)

API = os.environ.get("MARCHES_API_URL", "http://marches-api:8000/api").rstrip("/")
TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "")
BOT_API_TOKEN = os.environ.get("BOT_API_TOKEN", "")
GUILD_ID = os.environ.get("DISCORD_GUILD_ID", "")
POLL_SECONDS = float(os.environ.get("OUTBOX_POLL_SECONDS", "10"))

NO_PINGS = discord.AllowedMentions(everyone=False, roles=False, users=True)
WITH_ROLE_PING = discord.AllowedMentions(everyone=False, roles=True, users=True)


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class Marches:
    """The Marches API, as the bot itself or on behalf of a Discord user."""

    def __init__(self) -> None:
        self.http = httpx.AsyncClient(base_url=API, timeout=15,
                                      headers={"Authorization": f"Bot {BOT_API_TOKEN}"})

    async def call(self, method: str, path: str, as_user: int | None = None, **kw: Any) -> Any:
        headers = {"X-Discord-User": str(as_user)} if as_user else {}
        try:
            r = await self.http.request(method, path.lstrip("/"), headers=headers, **kw)
        except httpx.HTTPError as e:
            raise ApiError(0, "Marches isn't responding right now.") from e
        body = r.json() if r.content and r.headers.get("content-type", "").startswith("application/json") else None
        if r.status_code >= 400:
            raise ApiError(r.status_code, api_error(r.status_code, body))
        return body


class MarchesBot(discord.Client):
    def __init__(self, members: bool = True) -> None:
        # The members intent lets the bot see roles given by hand in Discord (on_member_update).
        # It is privileged: "Server Members Intent" must be switched on in the Developer Portal.
        intents = discord.Intents.default()
        intents.members = members
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.tree.on_error = self.on_command_error
        self.api = Marches()
        self.public_url = ""
        self.guild_campaign: dict[int, str] = {}  # Discord server id -> campaign id
        self.config_loaded_at = 0.0

    # ---- startup -------------------------------------------------------------

    async def setup_hook(self) -> None:
        self.tree.add_command(build_commands(self))
        # The loops start first, so a failed command sync doesn't stop posts, DMs and roles.
        self.refresh_config.start()
        self.outbox_loop.start()
        self.roles_loop.start()
        await self.sync_commands()

    async def sync_commands(self) -> None:
        """Register /marches with Discord. Logged loudly, because a failure here means no commands."""
        guild_id = GUILD_ID.strip()
        if guild_id and not guild_id.isdigit():
            log.error("DISCORD_GUILD_ID %r is not a server id (digits only); registering commands globally.", guild_id)
            guild_id = ""
        try:
            if guild_id:
                guild = discord.Object(id=int(guild_id))
                self.tree.copy_global_to(guild=guild)
                synced = await self.tree.sync(guild=guild)  # shows up at once
                names = ", ".join(f"/{c.name}" for c in synced)
                log.info("Slash commands registered in server %s: %s", guild_id, names)
                # Drop any global copy from an earlier start without DISCORD_GUILD_ID, or Discord lists
                # every command twice in that server.
                self.tree.clear_commands(guild=None)
                await self.tree.sync()
            else:
                synced = await self.tree.sync()
                log.info("Slash commands registered globally: %s. New servers can take a while to show them; "
                         "set DISCORD_GUILD_ID for instant registration.", ", ".join(f"/{c.name}" for c in synced))
        except discord.Forbidden as e:
            log.error("Discord refused to register slash commands (%s). The bot must be in server %s, invited "
                      "with the applications.commands scope: re-invite it with the link on the campaign's "
                      "Administration tab.", e.text or e, guild_id or "(global)")
        except discord.HTTPException as e:
            log.error("Could not register slash commands: %s", e)

    async def on_ready(self) -> None:
        log.info("Signed in to Discord as %s (application id %s)", self.user, self.application_id)
        await self.report_servers()

    async def report_servers(self) -> None:
        """Say in the log which servers the bot is in and which of them Marches knows, since a mismatch
        means every command answers "isn't linked"."""
        await self.load_config()
        for g in self.guilds:
            cid = self.guild_campaign.get(g.id)
            if cid:
                log.info("In server %s (%s), linked to campaign %s", g.name, g.id, cid)
            else:
                log.warning("In server %s (%s), but no Marches campaign has this Server ID in its Discord settings",
                            g.name, g.id)
        mine = {g.id for g in self.guilds}
        for gid in set(self.guild_campaign) - mine:
            log.warning("Campaign %s is linked to server %s, but the bot isn't in that server: invite it",
                        self.guild_campaign[gid], gid)
        if GUILD_ID.strip().isdigit() and int(GUILD_ID) not in mine:
            log.warning("DISCORD_GUILD_ID is %s, but the bot isn't in that server, so /marches won't show there",
                        GUILD_ID)

    async def load_config(self) -> bool:
        try:
            cfg = await self.api.call("GET", "/bot/config")
        except ApiError as e:
            if e.status == 404:
                log.error("Marches refused the bot (404 on /bot/config): BOT_API_TOKEN differs between the "
                          "marches-api and marches-discord-bot containers.")
            else:
                log.warning("Could not load config from %s: %s", API, e.message)
            return False
        first = not self.config_loaded_at
        self.public_url = cfg["public_url"]
        self.guild_campaign = {int(c["guild_id"]): c["id"] for c in cfg["campaigns"]}
        self.config_loaded_at = time.monotonic()
        if first:
            log.info("Connected to Marches at %s; %d campaign(s) linked to a Discord server",
                     API, len(self.guild_campaign))
        return True

    @tasks.loop(minutes=5)
    async def refresh_config(self) -> None:
        await self.load_config()

    async def campaign_for(self, interaction: discord.Interaction) -> str | None:
        gid = interaction.guild_id or 0
        if gid not in self.guild_campaign and time.monotonic() - self.config_loaded_at > 15:
            await self.load_config()  # linked in Marches since the last refresh
        return self.guild_campaign.get(gid)

    async def on_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
        """Without this a failing command only shows "The application did not respond"."""
        name = interaction.command.qualified_name if interaction.command else "?"
        log.exception("/%s failed for %s", name, interaction.user.id, exc_info=error)
        msg = "Something went wrong with that command. The bot's log has the details."
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass

    # ---- outbox --------------------------------------------------------------

    @tasks.loop(seconds=POLL_SECONDS)
    async def outbox_loop(self) -> None:
        await self.wait_until_ready()
        try:
            box = await self.api.call("GET", "/bot/outbox")
        except ApiError as e:
            log.warning("Outbox unavailable: %s", e.message)
            return
        touch_heartbeat()
        # Marches marks DMs as sent when it hands them out, so they need no acknowledgement.
        for n in box["notifications"]:
            await self.send_dm(n)
        # Acknowledge each item as soon as it's done: if the bot stops halfway through a batch, the
        # finished ones must not be redone (that would mean duplicate forum posts and messages).
        for item in box["items"]:
            ack = await self.run_item(item)
            try:
                await self.api.call("POST", "/bot/outbox/ack", json={"items": [ack]})
            except ApiError as e:
                log.warning("Could not acknowledge outbox item %s: %s", item["id"], e.message)

    async def send_dm(self, n: dict) -> None:
        try:
            user = self.get_user(int(n["discord_id"])) or await self.fetch_user(int(n["discord_id"]))
            view = build_view(n["buttons"], n.get("url"))
            await user.send(n["text"], view=view or discord.utils.MISSING, allowed_mentions=NO_PINGS)
        except (discord.Forbidden, discord.NotFound):
            log.info("Can't DM %s (DMs closed or not found)", n["discord_id"])
        except discord.HTTPException as e:
            log.warning("DM to %s failed: %s", n["discord_id"], e)

    async def run_item(self, item: dict) -> dict:
        ack: dict[str, Any] = {"id": item["id"], "ok": True}
        made: dict[str, Any] = {}  # ids of what was created, kept even if a later step fails
        try:
            action = item.get("action")
            if action == "upsert":
                await self.upsert_thread(item, made)
                ack.update(made)
            elif action == "roles":
                await self.apply_roles(item)
            elif action == "sync":
                await self.sync_roles(item["campaign_id"])
            elif action == "post":
                channel = await self.fetch_channel(int(item["channel_id"]))
                await channel.send(item["content"], allowed_mentions=NO_PINGS)
            elif action == "archive":
                await self.archive_thread(item)
        except (discord.HTTPException, ApiError, ValueError, KeyError) as e:
            log.warning("Outbox item %s (%s) failed: %s", item["id"], item.get("kind"), e)
            ack = {"id": item["id"], "ok": False, "error": str(e)[:1900], **made}
        return ack

    async def upsert_thread(self, p: dict, out: dict[str, Any]) -> None:
        view = build_view(p.get("buttons", []), p.get("link"))
        thread: Any = None
        if p.get("thread_id"):
            try:
                thread = await self.fetch_channel(int(p["thread_id"]))
            except discord.NotFound:
                thread = None  # deleted by someone: make a new one
        if thread is None:
            forum = await self.fetch_channel(int(p["forum_id"]))
            if not isinstance(forum, discord.ForumChannel):
                raise ValueError(f"Channel {p['forum_id']} is not a forum channel")
            content = p["content"]
            if p.get("ping_role_id"):
                content = f"<@&{p['ping_role_id']}>\n{content}"
            created = await forum.create_thread(name=p["thread_name"], content=content,
                                                view=view or discord.utils.MISSING, allowed_mentions=WITH_ROLE_PING)
            thread = created.thread
            out["thread_id"] = str(thread.id)
        else:
            if thread.archived:
                await thread.edit(archived=False)
            starter = await thread.fetch_message(thread.id)  # a forum post's first message shares its id
            await starter.edit(content=p["content"], view=view, allowed_mentions=NO_PINGS)
            if thread.name != p["thread_name"]:
                await thread.edit(name=p["thread_name"])
        if p.get("event"):
            event_id = await self.upsert_event(thread.guild, p.get("event_id"), p["event"])
            if event_id is not None:
                out["event_id"] = event_id
        if p.get("archive"):
            await thread.edit(archived=True, locked=True)

    async def upsert_event(self, guild: discord.Guild, event_id: str | None, ev: dict) -> str | None:
        """Returns the event id to store, or "" once deleted."""
        existing = None
        if event_id:
            try:
                existing = await guild.fetch_scheduled_event(int(event_id))
            except discord.NotFound:
                existing = None
        if ev.get("delete"):
            if existing:
                await existing.delete()
            return ""
        fields = {
            "name": ev["name"], "description": ev["description"], "location": ev["location"],
            "start_time": datetime.fromisoformat(ev["start"]), "end_time": datetime.fromisoformat(ev["end"]),
        }
        if existing:
            await existing.edit(**fields)
            return str(existing.id)
        created = await guild.create_scheduled_event(
            entity_type=discord.EntityType.external, privacy_level=discord.PrivacyLevel.guild_only, **fields)
        return str(created.id)

    async def archive_thread(self, p: dict) -> None:
        try:
            thread = await self.fetch_channel(int(p["thread_id"]))
        except discord.NotFound:
            return
        if thread.archived:
            await thread.edit(archived=False)
        if p.get("note"):
            await thread.send(p["note"], allowed_mentions=NO_PINGS)
        await thread.edit(archived=True, locked=True)

    # ---- roles ---------------------------------------------------------------

    async def apply_roles(self, p: dict) -> None:
        guild = self.get_guild(int(p["guild_id"])) or await self.fetch_guild(int(p["guild_id"]))
        try:
            member = await guild.fetch_member(int(p["discord_id"]))
        except discord.NotFound:
            return  # not in this server
        add, remove = role_changes({r.id for r in member.roles}, p["add"], p["remove"])
        if add:
            await member.add_roles(*(discord.Object(id=r) for r in add), reason="Marches campaign role")
        if remove:
            await member.remove_roles(*(discord.Object(id=r) for r in remove), reason="Marches campaign role")

    async def sync_roles(self, campaign_id: str) -> None:
        for p in await self.api.call("GET", f"/bot/campaigns/{campaign_id}/members"):
            try:
                await self.apply_roles(p)
            except discord.HTTPException as e:
                log.warning("Role sync for member %s in server %s failed: %s", p["discord_id"], p.get("guild_id"), e)

    @tasks.loop(minutes=30)
    async def roles_loop(self) -> None:
        await self.wait_until_ready()
        for campaign_id in list(self.guild_campaign.values()):
            try:
                await self.sync_roles(campaign_id)
            except ApiError as e:
                log.warning("Role sync failed: %s", e.message)

    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        """A role given or taken in Discord: Marches turns the DM role into its own DM role."""
        added, removed = role_diff({r.id for r in before.roles}, {r.id for r in after.roles})
        if not (added or removed) or after.guild.id not in self.guild_campaign:
            return
        try:
            res = await self.api.call("POST", f"/bot/guilds/{after.guild.id}/role-change",
                                      json={"discord_id": str(after.id), "added": added, "removed": removed})
        except ApiError as e:
            log.warning("Could not send role change for %s: %s", after.id, e.message)
            return
        if res and res.get("result") in ("changed", "pending"):
            log.info("Discord role change for %s: %s", after.id, res["result"])

    # ---- buttons -------------------------------------------------------------

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        parsed = parse_custom_id((interaction.data or {}).get("custom_id", ""))
        if not parsed:
            return
        action, args = parsed
        await interaction.response.defer(ephemeral=True, thinking=True)
        uid = interaction.user.id
        try:
            if action == "signup":
                msg, view = await self.signup_flow(uid, args[0])
                await interaction.followup.send(msg, view=view or discord.utils.MISSING, ephemeral=True)
                return
            if action == "signupchar":
                values = (interaction.data or {}).get("values") or []
                msg = await self.sign_up(uid, args[0], values[0])
            elif action == "withdraw":
                msg = await self.withdraw(uid, args[0])
            elif action == "decide":
                await self.api.call("POST", f"/signups/{args[0]}/decide", as_user=uid, json={"decision": args[1]})
                msg = "Approved." if args[1] == "approve" else "Rejected."
                if interaction.message is not None and interaction.guild_id is None:
                    await interaction.message.edit(content=f"{interaction.message.content}\n**{msg}**", view=None)
            else:
                return
        except ApiError as e:
            msg = e.message
        await interaction.followup.send(msg, ephemeral=True)

    async def signup_flow(self, uid: int, adventure_id: str) -> tuple[str, discord.ui.View | None]:
        adv = await self.api.call("GET", f"/adventures/{adventure_id}", as_user=uid)
        if adv.get("my_signup"):
            return "You're already signed up for this one.", None
        chars = await self.api.call("GET", f"/campaigns/{adv['campaign_id']}/characters",
                                    as_user=uid, params={"mine": "true", "status": "active"})
        eligible = [c for c in chars if adv["level_min"] <= c["level"] <= adv["level_max"]]
        if not eligible:
            return f"None of your active characters is level {adv['level_min']}–{adv['level_max']}.", None
        if len(eligible) == 1:
            return await self.sign_up(uid, adventure_id, eligible[0]["id"]), None
        select = discord.ui.Select(
            custom_id=f"m:signupchar:{adventure_id}", placeholder="Which character?",
            options=[discord.SelectOption(label=c["name"][:100], description=f"Level {c['level']}", value=c["id"])
                     for c in eligible[:25]],
        )
        view = discord.ui.View(timeout=None)
        view.add_item(select)
        return f"Who's going on “{adv['title']}”?", view

    async def sign_up(self, uid: int, adventure_id: str, character_id: str) -> str:
        adv = await self.api.call("POST", f"/adventures/{adventure_id}/signups", as_user=uid,
                                  json={"character_id": character_id})
        mine = adv.get("my_signup") or {}
        return {
            "confirmed": f"You're in for “{adv['title']}”.",
            "waitlisted": f"“{adv['title']}” is full, so you're on the waitlist (#{mine.get('waitlist_position')}).",
            "pending": f"Signed up for “{adv['title']}”. The DM will approve or decline.",
        }.get(mine.get("status", ""), "Signed up.")

    async def withdraw(self, uid: int, adventure_id: str) -> str:
        adv = await self.api.call("GET", f"/adventures/{adventure_id}", as_user=uid)
        mine = adv.get("my_signup")
        if not mine:
            return "You're not signed up for this one."
        await self.api.call("DELETE", f"/signups/{mine['id']}", as_user=uid)
        return f"You've withdrawn from “{adv['title']}”."


def build_commands(bot: MarchesBot) -> app_commands.Group:
    group = app_commands.Group(name="marches", description="West Marches campaign tools", guild_only=True)

    async def need_campaign(interaction: discord.Interaction) -> str | None:
        """Defers first (Discord allows only 3 seconds for a first reply), then finds the campaign."""
        await interaction.response.defer(ephemeral=True, thinking=True)
        cid = await bot.campaign_for(interaction)
        if cid is None:
            await interaction.followup.send(
                f"This server (id {interaction.guild_id}) isn't linked to a Marches campaign yet. An admin can "
                "paste that id as the Server ID in the campaign's Administration tab, Discord card.",
                ephemeral=True)
        return cid

    async def adventure_choices(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        cid = await bot.campaign_for(interaction)
        if not cid:
            return []
        try:
            advs = await bot.api.call("GET", f"/campaigns/{cid}/adventures", as_user=interaction.user.id,
                                      params={"when": "upcoming", "q": current})
        except ApiError:
            return []
        return [app_commands.Choice(name=a["title"][:100], value=a["id"]) for a in advs
                if a["state"] in ("open", "full")][:25]

    async def my_signup_choices(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        cid = await bot.campaign_for(interaction)
        if not cid:
            return []
        try:
            rows = await bot.api.call("GET", f"/bot/campaigns/{cid}/signups",
                                      params={"discord_id": str(interaction.user.id)})
        except ApiError:
            return []
        return [app_commands.Choice(name=r["title"][:100], value=r["adventure_id"]) for r in rows
                if current.lower() in r["title"].lower()][:25]

    async def my_character_choices(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        cid = await bot.campaign_for(interaction)
        if not cid:
            return []
        try:
            chars = await bot.api.call("GET", f"/campaigns/{cid}/characters", as_user=interaction.user.id,
                                       params={"mine": "true", "q": current})
        except ApiError:
            return []
        return [app_commands.Choice(name=f"{c['name']} (level {c['level']})"[:100], value=c["id"]) for c in chars][:25]

    @group.command(name="status", description="Check that Marches is up")
    async def status(interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        cid = await bot.campaign_for(interaction)
        try:
            await bot.api.call("GET", "/health")
            msg = f"Marches is up. {bot.public_url}".strip()
        except ApiError:
            msg = "Marches isn't responding right now."
        msg += ("\nThis server is linked to a campaign." if cid else
                f"\nThis server (id {interaction.guild_id}) isn't linked to a campaign yet.")
        await interaction.followup.send(msg, ephemeral=True)

    @group.command(name="signup", description="Sign up for an adventure")
    @app_commands.describe(adventure="The adventure", character="Which character (if you have more than one)")
    @app_commands.autocomplete(adventure=adventure_choices, character=my_character_choices)
    async def signup(interaction: discord.Interaction, adventure: str, character: str | None = None) -> None:
        if not await need_campaign(interaction):
            return
        view = None
        try:
            if character:
                msg = await bot.sign_up(interaction.user.id, adventure, character)
            else:
                msg, view = await bot.signup_flow(interaction.user.id, adventure)
        except ApiError as e:
            msg = e.message
        await interaction.followup.send(msg, view=view or discord.utils.MISSING, ephemeral=True)

    @group.command(name="withdraw", description="Withdraw from an adventure")
    @app_commands.autocomplete(adventure=my_signup_choices)
    async def withdraw(interaction: discord.Interaction, adventure: str) -> None:
        if not await need_campaign(interaction):
            return
        try:
            msg = await bot.withdraw(interaction.user.id, adventure)
        except ApiError as e:
            msg = e.message
        await interaction.followup.send(msg, ephemeral=True)

    @group.command(name="characters", description="List your characters")
    async def characters(interaction: discord.Interaction) -> None:
        cid = await need_campaign(interaction)
        if not cid:
            return
        try:
            chars = await bot.api.call("GET", f"/campaigns/{cid}/characters", as_user=interaction.user.id,
                                       params={"mine": "true"})
            lines = [f"**{c['name']}**: level {c['level']}, {c['status']}" for c in chars]
            msg = "\n".join(lines or ["You have no characters yet."])
            if bot.public_url:
                msg += f"\n{bot.public_url}/c/{cid}/characters"
        except ApiError as e:
            msg = e.message
        await interaction.followup.send(msg, ephemeral=True)

    @group.command(name="balance", description="XP, gold and other currencies for one of your characters")
    @app_commands.autocomplete(character=my_character_choices)
    async def balance(interaction: discord.Interaction, character: str | None = None) -> None:
        cid = await need_campaign(interaction)
        if not cid:
            return
        uid = interaction.user.id
        try:
            if not character:
                chars = await bot.api.call("GET", f"/campaigns/{cid}/characters", as_user=uid,
                                           params={"mine": "true", "status": "active"})
                if not chars:
                    raise ApiError(404, "You have no active characters.")
                character = chars[0]["id"]
            ch = await bot.api.call("GET", f"/characters/{character}", as_user=uid)
            ledger = await bot.api.call("GET", f"/characters/{character}/ledger", as_user=uid)
            curs = await bot.api.call("GET", f"/campaigns/{cid}/currencies", as_user=uid)
            msg = "\n".join([f"**{ch['name']}** (level {ch['level']})", *balance_lines(ledger["balances"], curs)])
        except ApiError as e:
            msg = e.message
        await interaction.followup.send(msg, ephemeral=True)

    return group


HEARTBEAT = os.environ.get("HEARTBEAT_FILE", "/tmp/marches-bot-alive")


def touch_heartbeat() -> None:
    """The container healthcheck looks at this file's age."""
    try:
        with open(HEARTBEAT, "w") as f:
            f.write(str(time.time()))
    except OSError as e:
        log.warning("Could not write heartbeat: %s", e)


def main() -> None:
    if not TOKEN or len(BOT_API_TOKEN) < 32:
        # Idle instead of exiting so `restart: unless-stopped` doesn't crash-loop before setup.
        log.warning("DISCORD_BOT_TOKEN or BOT_API_TOKEN (32+ characters) is not set; the bot is idle.")
        while True:
            touch_heartbeat()
            time.sleep(60)
    try:
        MarchesBot().run(TOKEN, log_handler=None)
    except discord.PrivilegedIntentsRequired:
        log.warning("Server Members Intent is off in the Discord Developer Portal, so DM roles given in "
                    "Discord won't reach Marches. Starting without it.")
        MarchesBot(members=False).run(TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
