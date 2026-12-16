"""Typed adventure fields: campaign-defined definitions, value checks and board filters."""
import re
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from sqlalchemy import Float, cast, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, get_membership, require
from app.modules.adventures.models import Adventure, AdventureAttributeDef
from app.modules.adventures.schemas import (
    AdventureAttributeDefIn,
    AdventureAttributeDefOut,
    AdventureAttributeDefPatch,
)
from app.modules.campaigns.models import Role

router = APIRouter(tags=["adventures"])

KINDS = ("text", "number", "select", "boolean")


def defs_for(db: Session, campaign_id: uuid.UUID) -> list[AdventureAttributeDef]:
    return list(db.scalars(
        select(AdventureAttributeDef).where(AdventureAttributeDef.campaign_id == campaign_id)
        .order_by(AdventureAttributeDef.position, AdventureAttributeDef.label)
    ))


def check_values(
    db: Session, campaign_id: uuid.UUID, values: dict[str, Any], *, existing: dict[str, Any] | None = None,
    creating: bool = False,
) -> dict[str, Any]:
    """Validate a DM's field values against the campaign's definitions; returns the merged dict."""
    defs = {d.key: d for d in defs_for(db, campaign_id)}
    out = dict(existing or {})
    for k, v in values.items():
        d = defs.get(k)
        if d is None:
            raise HTTPException(422, f"Unknown adventure field '{k}'")
        if v is None or v == "":
            out.pop(k, None)
            continue
        match d.kind:
            case "number":
                ok = isinstance(v, (int, float)) and not isinstance(v, bool)
                if ok and d.min_value is not None and v < d.min_value:
                    raise HTTPException(422, f"{d.label} can't be below {d.min_value}")
                if ok and d.max_value is not None and v > d.max_value:
                    raise HTTPException(422, f"{d.label} can't be above {d.max_value}")
            case "boolean":
                ok = isinstance(v, bool)
            case "select":
                ok = isinstance(v, str) and v in d.options
            case _:
                ok = isinstance(v, str) and len(v) <= 2000
                if ok:
                    v = v.strip()
        if not ok:
            raise HTTPException(422, f"Invalid value for '{d.label}'")
        out[k] = v
    if creating:
        missing = [d.label for d in defs.values() if d.required and d.key not in out]
        if missing:
            raise HTTPException(422, f"Required: {', '.join(missing)}")
    return out


def visible_values(values: dict[str, Any] | None, defs: list[AdventureAttributeDef], is_dm: bool) -> dict[str, Any]:
    """What this viewer may see: defined fields only, and DM-only fields for DMs only."""
    values = values or {}
    return {d.key: values[d.key] for d in defs if d.key in values and (is_dm or not d.dm_only)}


_FILTER = re.compile(r"^([a-z0-9_]{1,40}):(>=|<=)?(.*)$")


def apply_filters(stmt, filters: list[str], defs: list[AdventureAttributeDef], is_dm: bool):
    """Filters come as `key:value`, `key:>=n` or `key:<=n` (numbers), e.g. ?attr=danger:<=3&attr=region:North."""
    by_key = {d.key: d for d in defs if is_dm or not d.dm_only}
    col = type_coerce(Adventure.attributes, JSONB)
    for raw in filters[:10]:
        m = _FILTER.match(raw.strip())
        if not m or m.group(1) not in by_key:
            raise HTTPException(422, f"Unknown adventure filter '{raw[:60]}'")
        key, op, val = m.groups()
        d = by_key[key]
        if d.kind == "number":
            try:
                n = float(val)
            except ValueError:
                raise HTTPException(422, f"{d.label} filter needs a number") from None
            num = cast(col[key].astext, Float)
            stmt = stmt.where(col.has_key(key))
            stmt = stmt.where(num >= n if op == ">=" else num <= n if op == "<=" else num == n)
        elif op:
            raise HTTPException(422, f"{d.label} can only be compared with numbers")
        elif d.kind == "boolean":
            want = val.lower() in ("1", "true", "yes")
            stmt = stmt.where(col.contains({key: True})) if want else stmt.where(~col.contains({key: True}))
        else:
            stmt = stmt.where(col[key].astext == val)
    return stmt


# ---- definitions --------------------------------------------------------------


def _check_def(kind: str, options: list[str], lo: int | None, hi: int | None) -> list[str]:
    if kind != "number" and (lo is not None or hi is not None):
        raise HTTPException(422, "Only number fields have a range")
    if lo is not None and hi is not None and lo > hi:
        raise HTTPException(422, "The lowest value can't exceed the highest")
    opts = list(dict.fromkeys(o.strip()[:80] for o in options if o.strip()))
    if kind == "select" and not opts:
        raise HTTPException(422, "A choice field needs at least one option")
    return opts if kind == "select" else []


@router.get("/campaigns/{campaign_id}/adventure-fields", response_model=list[AdventureAttributeDefOut])
def list_fields(campaign_id: uuid.UUID, user: CurrentUser, db: DB) -> list[AdventureAttributeDef]:
    m = get_membership(db, campaign_id, user)
    return [d for d in defs_for(db, campaign_id) if m.is_dm or not d.dm_only]


@router.post("/campaigns/{campaign_id}/adventure-fields", response_model=AdventureAttributeDefOut, status_code=201)
def create_field(
    campaign_id: uuid.UUID, body: AdventureAttributeDefIn, user: CurrentUser, db: DB
) -> AdventureAttributeDef:
    require(get_membership(db, campaign_id, user), Role.admin)
    if db.scalar(select(AdventureAttributeDef.id).filter_by(campaign_id=campaign_id, key=body.key)):
        raise HTTPException(409, "A field with that key already exists")
    opts = _check_def(body.kind, body.options, body.min_value, body.max_value)
    d = AdventureAttributeDef(campaign_id=campaign_id, **{**body.model_dump(), "options": opts})
    db.add(d)
    db.flush()
    audit(db, "adventure.field.create", actor_id=user.id, campaign_id=campaign_id, target_type="adventure_field",
          target_id=d.id, key=d.key)
    db.commit()
    return d


@router.patch("/adventure-fields/{def_id}", response_model=AdventureAttributeDefOut)
def update_field(
    def_id: uuid.UUID, body: AdventureAttributeDefPatch, user: CurrentUser, db: DB
) -> AdventureAttributeDef:
    d = db.get(AdventureAttributeDef, def_id)
    if d is None:
        raise HTTPException(404, "Field not found")
    require(get_membership(db, d.campaign_id, user), Role.admin)
    changes = body.model_dump(exclude_unset=True)
    opts = _check_def(d.kind, changes.get("options", d.options), changes.get("min_value", d.min_value),
                      changes.get("max_value", d.max_value))
    if "options" in changes:
        changes["options"] = opts
    for k, v in changes.items():
        setattr(d, k, v)
    audit(db, "adventure.field.update", actor_id=user.id, campaign_id=d.campaign_id, target_type="adventure_field",
          target_id=d.id, fields=sorted(changes))
    db.commit()
    return d


@router.delete("/adventure-fields/{def_id}", status_code=204)
def delete_field(def_id: uuid.UUID, user: CurrentUser, db: DB) -> None:
    """Removes the definition; values already stored on adventures are kept but no longer shown."""
    d = db.get(AdventureAttributeDef, def_id)
    if d is None:
        raise HTTPException(404, "Field not found")
    require(get_membership(db, d.campaign_id, user), Role.admin)
    db.delete(d)
    audit(db, "adventure.field.delete", actor_id=user.id, campaign_id=d.campaign_id, target_type="adventure_field",
          target_id=d.id, key=d.key)
    db.commit()
