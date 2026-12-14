"""Marches Discord bot (milestone 1 stub).

Runs as its own process/container. It talks to Marches only through the HTTP API
(MARCHES_API_URL), never the database, so it can be restarted or replaced independently.
Signups, notifications and quick actions arrive in milestone 2.
"""

import logging
import os
import time

import discord
import httpx
from discord import app_commands

log = logging.getLogger("marches.bot")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

API = os.environ.get("MARCHES_API_URL", "http://marches-api:8000/api").rstrip("/")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "")
TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "")
GUILD_ID = os.environ.get("DISCORD_GUILD_ID", "")


class MarchesBot(discord.Client):
    def __init__(self) -> None:
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self) -> None:
        group = app_commands.Group(name="marches", description="West Marches campaign tools")

        @group.command(name="status", description="Check that Marches is up")
        async def status(interaction: discord.Interaction) -> None:
            try:
                async with httpx.AsyncClient(timeout=5) as client:
                    r = await client.get(f"{API}/health")
                ok = r.status_code == 200
            except httpx.HTTPError:
                ok = False
            msg = "Marches is up." if ok else "Marches isn't responding right now."
            if ok and PUBLIC_URL:
                msg += f" {PUBLIC_URL}"
            await interaction.response.send_message(msg, ephemeral=True)

        self.tree.add_command(group)
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)  # guild sync is instant; global takes up to an hour
        else:
            await self.tree.sync()

    async def on_ready(self) -> None:
        log.info("Signed in to Discord as %s", self.user)


def main() -> None:
    if not TOKEN:
        # Idle instead of exiting so `restart: unless-stopped` doesn't crash-loop before setup.
        log.warning("DISCORD_BOT_TOKEN is not set; the bot is idle. Set it in .env and restart.")
        while True:
            time.sleep(3600)
    MarchesBot().run(TOKEN, log_handler=None)


if __name__ == "__main__":
    main()
