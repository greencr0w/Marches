"""Wiki page templates: a few built in, and a campaign's own. DMs only (only DMs write pages)."""

import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, get_membership, require
from app.modules.campaigns.models import Role
from app.modules.users.models import User
from app.modules.wiki.models import WikiTemplate
from app.modules.wiki.schemas import PageTypeT, _clean_attrs

router = APIRouter(tags=["wiki"])


def _b(name: str, page_type: str, attrs: list[str], body: str, dm_notes: str = "", summary: str = "") -> dict:
    return {"id": f"builtin-{page_type}", "name": name, "page_type": page_type, "category": "",
            "attributes": dict.fromkeys(attrs, ""), "summary": summary, "body": body, "dm_notes": dm_notes,
            "builtin": True}


BUILTIN = [
    _b("Character (NPC)", "npc", ["Ancestry", "Role", "Where to find them", "Faction"],
       "## Appearance\n\n\n## Manner\n\n\n## What they want\n\n\n## What the party knows\n\n",
       "## Secrets\n\n\n## If the party…\n\n"),
    _b("Place", "place", ["Region", "Ruler", "Population", "Hex"],
       "## First sight\n\n\n## Notable places\n\n- \n\n## People\n\n- \n\n## Rumours heard here\n\n- \n",
       "## What's really going on\n\n\n## Treasure and dangers\n\n"),
    _b("Faction", "faction", ["Leader", "Headquarters", "Symbol", "Allies", "Enemies"],
       "## What they stand for\n\n\n## How to join\n\n\n## Known members\n\n- \n",
       "## Their real aim\n\n\n## Next move\n\n"),
    _b("Item", "item", ["Rarity", "Attunement", "Found at"],
       "## Description\n\n\n## Properties\n\n\n## History\n\n", "## Hidden properties\n\n"),
    _b("Session recap", "lore", ["Date", "Party", "DM"],
       "## What happened\n\n\n## Who we met\n\n- \n\n## Loot\n\n- \n\n## Loose ends\n\n- \n"),
]


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    page_type: PageTypeT = "lore"
    category: str = Field(default="", max_length=60)
    attributes: dict[str, str] = Field(default_factory=dict)
    summary: str = Field(default="", max_length=500)
    body: str = Field(default="", max_length=100_000)
    dm_notes: str = Field(default="", max_length=100_000)

    _attrs = field_validator("attributes")(_clean_attrs)


class TemplateOut(TemplateIn):
    id: str
    builtin: bool = False


def _out(t: WikiTemplate) -> TemplateOut:
    return TemplateOut(id=str(t.id), name=t.name, page_type=t.page_type, category=t.category,
                       attributes=t.attributes or {}, summary=t.summary, body=t.body, dm_notes=t.dm_notes)


@router.get("/campaigns/{campaign_id}/wiki-templates", response_model=list[TemplateOut])
def list_templates(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[TemplateOut]:
    """The campaign's own templates first, then the built-in ones."""
    require(get_membership(db, campaign_id, user), Role.dm)
    own = db.scalars(select(WikiTemplate).where(WikiTemplate.campaign_id == campaign_id).order_by(WikiTemplate.name))
    return [_out(t) for t in own] + [TemplateOut(**b) for b in BUILTIN]


@router.post("/campaigns/{campaign_id}/wiki-templates", response_model=TemplateOut, status_code=201)
def create_template(campaign_id: uuid.UUID, body: TemplateIn, user: CurrentUser, db: DB) -> TemplateOut:
    require(get_membership(db, campaign_id, user), Role.dm)
    t = WikiTemplate(campaign_id=campaign_id, **body.model_dump())
    db.add(t)
    db.flush()
    audit(db, "wiki.template_create", actor_id=user.id, campaign_id=campaign_id, target_type="wiki_template",
          target_id=t.id, name=t.name)
    db.commit()
    return _out(t)


def _load(db: Session, template_id: uuid.UUID, user: User) -> WikiTemplate:
    t = db.get(WikiTemplate, template_id)
    if t is None:
        raise HTTPException(404, "Template not found")
    require(get_membership(db, t.campaign_id, user), Role.dm)
    return t


@router.put("/wiki-templates/{template_id}", response_model=TemplateOut)
def update_template(template_id: uuid.UUID, body: TemplateIn, user: CurrentUser, db: DB) -> TemplateOut:
    t = _load(db, template_id, user)
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    audit(db, "wiki.template_update", actor_id=user.id, campaign_id=t.campaign_id, target_type="wiki_template",
          target_id=t.id)
    db.commit()
    return _out(t)


@router.delete("/wiki-templates/{template_id}", status_code=204)
def delete_template(template_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    t = _load(db, template_id, user)
    audit(db, "wiki.template_delete", actor_id=user.id, campaign_id=t.campaign_id, target_type="wiki_template",
          target_id=t.id, name=t.name)
    db.delete(t)
    db.commit()
