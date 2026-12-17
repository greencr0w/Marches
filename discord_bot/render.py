"""Pure helpers: turning Marches payloads into Discord components. No network, so they're unit-tested."""

from __future__ import annotations

import discord

STYLES = {
    "primary": discord.ButtonStyle.primary,
    "secondary": discord.ButtonStyle.secondary,
    "success": discord.ButtonStyle.success,
    "danger": discord.ButtonStyle.danger,
}


def build_view(
    buttons: list[dict], link: str | None = None, link_label: str = "Open in Marches"
) -> discord.ui.View | None:
    """Buttons with custom ids are handled in MarchesBot.on_interaction, so they keep working after restarts."""
    view = discord.ui.View(timeout=None)
    for b in buttons[:5]:
        if b.get("url"):
            view.add_item(discord.ui.Button(label=b["label"][:80], url=b["url"]))
        else:
            view.add_item(discord.ui.Button(label=b["label"][:80], custom_id=b["custom_id"][:100],
                                            style=STYLES.get(b.get("style", ""), discord.ButtonStyle.secondary)))
    if link and link.startswith(("https://", "http://")) and len(view.children) < 5:
        view.add_item(discord.ui.Button(label=link_label, url=link))
    return view if view.children else None


def parse_custom_id(custom_id: str) -> tuple[str, list[str]] | None:
    """'m:decide:<id>:approve' -> ('decide', ['<id>', 'approve']). None if it isn't ours."""
    parts = custom_id.split(":")
    if len(parts) < 3 or parts[0] != "m":
        return None
    return parts[1], parts[2:]


def api_error(status: int, body: object) -> str:
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list) and detail and isinstance(detail[0], dict):
        return str(detail[0].get("msg", "That didn't work."))
    if status >= 500:
        return "Marches had a problem. Try again in a minute."
    return "That didn't work."


def role_changes(current: set[int], add: list[str], remove: list[str]) -> tuple[set[int], set[int]]:
    """Which role ids to add and remove, touching only the roles Marches manages."""
    want = {int(r) for r in add}
    drop = {int(r) for r in remove} - want
    return want - current, drop & current


def role_diff(before: set[int], after: set[int]) -> tuple[list[str], list[str]]:
    """Role ids added and removed, as strings for the API."""
    return sorted(str(r) for r in after - before), sorted(str(r) for r in before - after)


def balance_lines(balances: dict[str, int], currencies: list[dict]) -> list[str]:
    names = {c["key"]: ("XP" if c["key"] == "xp" else c["name"]) for c in currencies}
    order = [c["key"] for c in currencies] + sorted(set(balances) - {c["key"] for c in currencies})
    return [f"**{names.get(k, k)}**: {balances[k]:,}" for k in order if k in balances]
