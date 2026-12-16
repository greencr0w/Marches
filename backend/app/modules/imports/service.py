"""Turn parsed westmarches.games records into Marches characters, adventures, ledger entries and
wiki pages.

The same code runs for the preview and the real import: the preview simply rolls the transaction
back, so what it reports is exactly what an import would do. Re-running an import is safe: anything
already in Marches (same character name, wiki title, or adventure title on the same day) is skipped,
and reward history is only added to characters created by this import, so nothing is counted twice.
Nothing is announced: no notifications, no Discord posts.
"""
import uuid
from collections import defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.core.deps import Membership
from app.modules.adventures.models import Adventure, AdventureStatus, Signup, SignupStatus
from app.modules.campaigns.models import CampaignMember
from app.modules.characters.models import Character, CharacterStatus
from app.modules.imports.parse import Bundle
from app.modules.ledger.models import GOLD, XP, Currency, EntryKind, LedgerEntry
from app.modules.ledger.service import ensure_system_currencies
from app.modules.users.models import User
from app.modules.wiki.models import WikiPage
from app.modules.wiki.router import _apply_links, _record, _relink_wanted, _save
from app.rulesets import get_ruleset

STATUS = {
    "active": "active", "alive": "active", "approved": "active", "pending": "active", "": "active",
    "retired": "retired", "inactive": "retired", "archived": "retired",
    "dead": "deceased", "deceased": "deceased", "died": "deceased", "killed": "deceased",
    "missing": "missing", "lost": "missing",
}
NOTE = "Imported from westmarches.games"


@dataclass
class Report:
    characters: list[dict] = field(default_factory=list)
    adventures: list[dict] = field(default_factory=list)
    rewards: list[dict] = field(default_factory=list)
    pages: list[dict] = field(default_factory=list)
    skipped_files: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for k in ("characters", "adventures", "rewards", "pages"):
            c: dict[str, int] = defaultdict(int)
            for row in getattr(self, k):
                c[row["action"]] += 1
            out[k] = dict(c)
        return out


def _members(db: Session, campaign_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """Lower-cased username and display name -> user id. Ambiguous names map to nobody."""
    seen: dict[str, set[uuid.UUID]] = defaultdict(set)
    for u in db.scalars(select(User).join(CampaignMember, CampaignMember.user_id == User.id)
                        .where(CampaignMember.campaign_id == campaign_id)):
        for n in (u.username, u.display_name):
            if n:
                seen[n.strip().lower().lstrip("@")].add(u.id)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}


def run_import(db: Session, m: Membership, user: User, b: Bundle, default_visibility: str) -> Report:
    cid = m.campaign.id
    rep = Report(skipped_files=list(b.skipped_files), warnings=list(b.warnings))
    members = _members(db, cid)
    ruleset = get_ruleset(m.campaign.ruleset_key)
    ladder = ruleset.xp_ladder()
    ensure_system_currencies(db, cid)
    db.flush()
    cur = {c.key: c.id for c in db.scalars(select(Currency).where(Currency.campaign_id == cid))}

    # ---- characters -------------------------------------------------------------------
    chars: dict[str, Character] = {
        c.name.strip().lower(): c for c in db.scalars(select(Character).where(Character.campaign_id == cid))
    }
    new_chars: dict[str, Character] = {}
    reward_xp: dict[str, int] = defaultdict(int)
    reward_gold: dict[str, int] = defaultdict(int)
    for r in b.rewards:
        reward_xp[r.character.strip().lower()] += r.amounts.get("xp", 0)
        reward_gold[r.character.strip().lower()] += r.amounts.get("gold", 0)
    for row in b.characters:
        key = row.name.strip().lower()
        if key in chars:
            rep.characters.append({"name": row.name, "action": "skip", "note": "Already in Marches"})
            continue
        owner = members.get(row.player.strip().lower().lstrip("@")) if row.player else None
        note = ""
        if row.player and owner is None:
            note = f"No member called “{row.player}” yet: imported without a player, assign one later"
        elif not row.player:
            note = "No player column: imported without a player"
        status = STATUS.get(row.status.strip().lower())
        if status is None:
            status = CharacterStatus.active.value
            rep.warnings.append(f"{row.name}: unknown status “{row.status}”, imported as active")
        xp = row.xp
        if xp is None and row.level:
            xp = ladder[max(1, min(row.level, len(ladder))) - 1]
        # With a reward history the history explains part of the total; start from the rest.
        start_xp = (xp or 0) - reward_xp.get(key, 0) if xp is not None else 0
        start_gold = (row.gold or 0) - reward_gold.get(key, 0) if row.gold is not None else 0
        if start_xp < 0 or start_gold < 0:
            rep.warnings.append(f"{row.name}: the reward log adds up to more than the sheet's total; "
                                "starting values set to 0")
            start_xp, start_gold = max(start_xp, 0), max(start_gold, 0)
        c = Character(
            campaign_id=cid, owner_id=owner, name=row.name, ancestry=row.ancestry, char_class=row.char_class,
            background=row.background, biography=row.biography, sheet_url=row.sheet_url
            if row.sheet_url.startswith("https://") else "", status=status, is_placeholder=owner is None,
            starting_xp=start_xp, starting_gold=start_gold, approved_by_id=user.id, approved_at=utcnow(),
            status_changed_at=utcnow(),
        )
        db.add(c)
        chars[key] = new_chars[key] = c
        rep.characters.append({"name": row.name, "action": "create", "note": note,
                               "player": row.player, "matched_player": owner is not None})
    db.flush()

    # ---- adventures -------------------------------------------------------------------
    existing_adv = {
        (a.title.strip().lower(), a.starts_at.date() if a.starts_at else None)
        for a in db.scalars(select(Adventure).where(Adventure.campaign_id == cid))
    }
    adv_by_title: dict[str, Adventure] = {}
    now = utcnow()
    for row in b.adventures:
        k = (row.title.strip().lower(), row.when.date() if row.when else None)
        if k in existing_adv:
            rep.adventures.append({"title": row.title, "action": "skip", "note": "Already in Marches"})
            continue
        existing_adv.add(k)
        notes = []
        dm_id = members.get(row.dm.strip().lower().lstrip("@")) if row.dm else None
        if row.dm and dm_id is None:
            notes.append(f"DM “{row.dm}” isn't a member; you're listed as DM")
        past = row.when is not None and row.when < now
        lo = max(1, min(row.level_min or 1, 20))
        hi = max(lo, min(row.level_max or 20, 20))
        adv = Adventure(
            campaign_id=cid, dm_id=dm_id or user.id, title=row.title, summary=row.summary, starts_at=row.when,
            duration_minutes=max(15, min(row.duration or 240, 24 * 60)), level_min=lo, level_max=hi,
            min_players=1, max_players=max(5, len(row.party)), tags=row.tags, status=(
                AdventureStatus.completed.value if past else AdventureStatus.draft.value),
            completed_at=row.when if past else None, published_at=row.when if past else None,
            announced_at=row.when if past else None, signup_mode="auto",
        )
        db.add(adv)
        db.flush()
        adv_by_title.setdefault(row.title.strip().lower(), adv)
        seated: set[uuid.UUID] = set()
        attended = 0
        for name in row.party:
            ch = chars.get(name.lower())
            if ch is None:
                notes.append(f"“{name}” isn't a character")
            elif not past:
                continue
            elif ch.owner_id is None:
                notes.append(f"{ch.name} has no player, so isn't recorded as attending")
            elif ch.owner_id in seated:
                notes.append(f"{ch.name}: that player already has a character in this session")
            else:
                seated.add(ch.owner_id)
                db.add(Signup(adventure_id=adv.id, user_id=ch.owner_id, character_id=ch.id,
                              status=SignupStatus.attended.value, queued_at=row.when, decided_at=row.when))
                attended += 1
        rep.adventures.append({
            "title": row.title, "action": "create", "when": row.when.isoformat() if row.when else None,
            "state": "completed" if past else "draft", "attended": attended, "note": "; ".join(notes),
        })
    db.flush()

    # ---- rewards ----------------------------------------------------------------------
    for row in b.rewards:
        key = row.character.strip().lower()
        ch = new_chars.get(key)
        if ch is None:
            rep.rewards.append({"character": row.character, "action": "skip", "amounts": row.amounts,
                                "note": "Character was already in Marches" if key in chars
                                else "No character with that name"})
            continue
        adv = adv_by_title.get(row.adventure.strip().lower()) if row.adventure else None
        for k, amount in row.amounts.items():
            db.add(LedgerEntry(
                campaign_id=cid, character_id=ch.id, currency_id=cur[XP if k == "xp" else GOLD], amount=amount,
                kind=EntryKind.reward.value if adv else EntryKind.manual.value,
                reason=(row.reason or NOTE)[:500], author_id=user.id, adventure_id=adv.id if adv else None,
                created_at=row.when or now,
            ))
        rep.rewards.append({"character": row.character, "action": "create", "amounts": row.amounts, "note": ""})
    db.flush()

    # ---- wiki ---------------------------------------------------------------------------
    taken = {t.lower() for t in db.scalars(select(WikiPage.title).where(WikiPage.campaign_id == cid))}
    created: list[WikiPage] = []
    for row in b.pages:
        if row.title.lower() in taken:
            rep.pages.append({"title": row.title, "action": "skip", "note": "A page with that title exists"})
            continue
        taken.add(row.title.lower())
        vis = row.visibility or default_visibility
        p = WikiPage(campaign_id=cid, author_id=user.id, revision=1)
        # Links are resolved once every page exists, so [[Later page]] works whatever the file order.
        _save(db, m, p, {"title": row.title, "page_type": row.page_type, "category": row.category,
                         "attributes": row.attributes, "summary": row.summary, "body": "", "dm_notes": "",
                         "visibility": vis}, user, NOTE, creating=True)
        p.body, p.dm_notes = row.body, row.dm_notes
        created.append(p)
        rep.pages.append({"title": row.title, "action": "create", "visibility": vis, "category": row.category,
                          "note": "" if row.visibility else "No visibility marker in the file"})
    db.flush()
    for p in created:
        _apply_links(db, m, p, None)
        if p.visibility == "players":
            p.player_updated_at = utcnow()
        _record(db, p, user, NOTE)
    for p in created:
        _relink_wanted(db, m, p)  # existing pages that already linked to these titles
    db.flush()
    return rep

