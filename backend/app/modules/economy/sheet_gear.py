"""The gear on a character's imported sheet, set against what Marches says they carry.

Marches' own inventory stays the record. A DM can copy the sheet's gear into it once (usually right
after approving a new character), creating campaign items for anything the catalogue doesn't have
yet. Copying only adds what Marches is short of, so running it again never doubles anything. After
that the comparison shows where the sheet and Marches disagree, for example a magic item on the
sheet that no DM ever handed out.
"""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, require
from app.core.events import publish
from app.integrations.sheets import SheetSnapshot
from app.modules.campaigns.models import Role
from app.modules.characters.models import Character, CharacterStatus
from app.modules.economy.models import EconomyTxn, Item, TxnKind
from app.modules.economy.router import cur_map, done, load_char, replay, summary, txns_out
from app.modules.economy.schemas import TxnOut
from app.modules.economy.service import Writer, existing_txn, holdings, lock_characters
from app.modules.notifications.service import notify

router = APIRouter(tags=["economy"])

REASON = "Starting gear from the character's sheet"
# The sheet's own item groups, as Marches catalogue categories.
CATEGORY = {
    "armor": "armour", "weapon": "weapon", "potion": "potion", "scroll": "scroll", "wondrous item": "wondrous",
    "ring": "wondrous", "rod": "wondrous", "staff": "wondrous", "wand": "wondrous", "other gear": "gear",
}


class SheetGearLine(BaseModel):
    name: str
    sheet_quantity: int
    category: str
    magic: bool
    rarity: str
    homebrew: bool
    item_id: uuid.UUID | None  # the campaign item with this name, if there is one
    held: int  # how many Marches says the character carries
    short: int  # how many the sheet has beyond that


class SheetGearOut(BaseModel):
    lines: list[SheetGearLine]
    copied_at: str | None
    can_copy: bool


class SheetGearCopyIn(BaseModel):
    names: list[str] | None = Field(default=None, max_length=500)  # None: every line Marches is short of
    request_id: uuid.UUID | None = None


def _sheet(c: Character) -> SheetSnapshot | None:
    raw = (c.system_data or {}).get("sheet")
    return SheetSnapshot.model_validate(raw) if raw else None


def _grouped(snap: SheetSnapshot) -> dict[str, dict]:
    """Sheet lines by item name (case-folded): the same item in two containers counts once."""
    out: dict[str, dict] = {}
    for g in snap.gear:
        key = g.name.strip().casefold()
        line = out.setdefault(key, {"gear": g, "quantity": 0})
        line["quantity"] += g.quantity
    return out


def _catalogue(db: Session, campaign_id: uuid.UUID, keys: set[str]) -> dict[str, Item]:
    """Campaign items by case-folded name, preferring ones not archived."""
    if not keys:
        return {}
    rows = db.scalars(select(Item).where(Item.campaign_id == campaign_id, func.lower(Item.name).in_(keys))
                      .order_by(Item.archived, Item.created_at))
    found: dict[str, Item] = {}
    for i in rows:
        found.setdefault(i.name.strip().casefold(), i)
    return found


def _lines(db: Session, c: Character, snap: SheetSnapshot) -> list[SheetGearLine]:
    groups = _grouped(snap)
    items = _catalogue(db, c.campaign_id, set(groups))
    held = holdings(db, [c.id])[c.id]
    out = []
    for key, line in groups.items():
        g, qty = line["gear"], line["quantity"]
        item = items.get(key)
        have = held.get(item.id, 0) if item else 0
        out.append(SheetGearLine(
            name=g.name, sheet_quantity=qty, category=g.category, magic=g.magic, rarity=g.rarity,
            homebrew=g.homebrew, item_id=item.id if item else None, held=have, short=max(0, qty - have),
        ))
    out.sort(key=lambda x: (not x.magic, x.name.casefold()))
    return out


@router.get("/characters/{char_id}/sheet-gear", response_model=SheetGearOut)
def sheet_gear(char_id: uuid.UUID, user: CurrentUser, db: DB) -> SheetGearOut:
    """Owner and DMs: the sheet's gear beside the Marches inventory."""
    c, m = load_char(db, char_id, user)
    snap = _sheet(c)
    if snap is None:
        raise HTTPException(404, "This character has no imported sheet")
    return SheetGearOut(
        lines=_lines(db, c, snap), copied_at=(c.system_data or {}).get("sheet_gear_copied_at"),
        can_copy=m.is_dm and c.status in (CharacterStatus.active.value, CharacterStatus.missing.value),
    )


def _new_item(c: Character, g, curs, user_id: uuid.UUID) -> Item:
    category = CATEGORY.get(g.category.casefold(), "wondrous" if g.magic else "gear")
    value, cur = 0, curs.get("gp")
    if g.cost_gp:
        # Keep the price exact where the campaign has the smaller coins: 0.1 gp is 1 sp, not 0 gp.
        for key, per_gp in (("gp", 1), ("sp", 10), ("cp", 100)):
            n = g.cost_gp * per_gp
            if key in curs and abs(n - round(n)) < 1e-6 and round(n) >= 1:
                value, cur = round(n), curs[key]
                break
        else:
            value = max(1, round(g.cost_gp)) if "gp" in curs else 0
    return Item(
        campaign_id=c.campaign_id, created_by_id=user_id, name=g.name[:120], category=category,
        rarity=g.rarity.lower()[:20], value=value, value_currency_id=cur.id if cur else None,
        attunement=g.can_attune, consumable=category in ("potion", "scroll"),
    )


@router.post("/characters/{char_id}/sheet-gear/copy", response_model=TxnOut, status_code=201)
def copy_sheet_gear(char_id: uuid.UUID, body: SheetGearCopyIn, user: CurrentUser, db: DB) -> TxnOut:
    """DM: hand the character what their sheet carries and Marches doesn't, as one grant."""
    c, m = load_char(db, char_id, user)
    require(m, Role.dm)
    chars = lock_characters(db, [c.id])
    if (prev := existing_txn(db, c.campaign_id, body.request_id)) is not None:
        return replay(db, prev, c.id)
    if c.status not in (CharacterStatus.active.value, CharacterStatus.missing.value):
        raise HTTPException(409, "Approve the character first; only active characters can receive items")
    snap = _sheet(c)
    if snap is None:
        raise HTTPException(404, "This character has no imported sheet")
    wanted = None if body.names is None else {n.strip().casefold() for n in body.names}
    groups = _grouped(snap)
    lines = [x for x in _lines(db, c, snap) if x.short and (wanted is None or x.name.casefold() in wanted)]
    if not lines:
        raise HTTPException(409, "Marches already has everything on the sheet")

    curs = cur_map(db, c.campaign_id)
    created: list[str] = []
    grant: list[tuple[Item, int]] = []
    for x in lines:
        item = db.get(Item, x.item_id) if x.item_id else None
        if item is None:
            item = _new_item(c, groups[x.name.casefold()]["gear"], curs, user.id)
            db.add(item)
            db.flush()
            created.append(item.name)
        grant.append((item, x.short))
    text = summary([(i.name, q) for i, q in grant], {})
    txn = EconomyTxn(campaign_id=c.campaign_id, kind=TxnKind.grant.value, character_id=c.id, author_id=user.id,
                     request_id=body.request_id, summary=f"{text} ({REASON})")
    w = Writer(db, txn, curs)
    for item, q in grant:
        w.item(c.id, item.id, q, REASON)
    w.commit_checks(chars)
    c.system_data = {**(c.system_data or {}), "sheet_gear_copied_at": utcnow().isoformat()}
    notify(db, c.owner_id, c.campaign_id, "inventory.grant",
           f"A DM copied {c.name}'s gear from their sheet into Marches: {text}.",
           f"/c/{c.campaign_id}/characters/{c.id}")
    audit(db, "inventory.sheet_copy", actor_id=user.id, campaign_id=c.campaign_id, target_type="character",
          target_id=c.id, txn=txn.id, summary=text, created_items=created)
    done(db, c.campaign_id)
    if created:
        publish(c.campaign_id, "items.updated")
    return txns_out(db, [txn], c.id)[0]
