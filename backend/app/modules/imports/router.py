import uuid
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import Role
from app.modules.imports.parse import ImportError_, read_files
from app.modules.imports.service import run_import

router = APIRouter(tags=["import"])

MAX_UPLOAD = 40 * 1024 * 1024


@router.post("/campaigns/{campaign_id}/import/westmarches")
async def import_westmarches(
    campaign_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    files: Annotated[list[UploadFile], File(description="The export zip, or its CSV and Markdown files")],
    apply: Annotated[bool, Form()] = False,
    visibility: Annotated[Literal["dm", "players", "draft"], Form()] = "dm",
) -> dict:
    """Bring characters, adventures, reward history and wiki pages over from a westmarches.games
    export. With apply=false (the default) nothing is saved: the answer says what an import would do.
    `visibility` is for wiki pages whose file doesn't say who may see them (DMs-only by default,
    because the export includes GM-only pages)."""
    m = get_membership(db, campaign_id, user)
    require(m, Role.admin)
    blobs: list[tuple[str, bytes]] = []
    total = 0
    for f in files[:500]:
        data = await f.read(MAX_UPLOAD + 1)
        total += len(data)
        if total > MAX_UPLOAD:
            raise HTTPException(413, "Upload at most 40 MB at a time")
        blobs.append((f.filename or "upload", data))
    try:
        bundle = read_files(blobs)
    except ImportError_ as e:
        raise HTTPException(422, str(e)) from None
    if not (bundle.characters or bundle.adventures or bundle.rewards or bundle.pages):
        raise HTTPException(422, "Nothing to import: no characters, adventures, rewards or wiki pages were found")
    report = run_import(db, m, user, bundle, visibility)
    out = {**asdict(report), "counts": report.counts(), "applied": apply}
    if apply:
        audit(db, "import.westmarches", actor_id=user.id, campaign_id=campaign_id, counts=out["counts"])
        db.commit()
        for topic in ("characters.updated", "adventures.updated", "wiki.updated"):
            publish(campaign_id, topic)
    else:
        db.rollback()
    return out
