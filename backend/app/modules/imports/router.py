import uuid
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile

from app.core.audit import audit
from app.core.deps import DB, CurrentUser, get_membership, require
from app.core.events import publish
from app.modules.campaigns.models import Role
from app.modules.imports.market_export import EXAMPLE, market_rows, to_csv_zip, to_json
from app.modules.imports.market_parse import read_market_files
from app.modules.imports.market_service import run_market_import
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


# ---- market content (items, shops, stock, loot tables) ----------------------------------------


async def _read_uploads(files: list[UploadFile]) -> list[tuple[str, bytes]]:
    blobs: list[tuple[str, bytes]] = []
    total = 0
    for f in files[:500]:
        data = await f.read(MAX_UPLOAD + 1)
        total += len(data)
        if total > MAX_UPLOAD:
            raise HTTPException(413, "Upload at most 40 MB at a time")
        blobs.append((f.filename or "upload", data))
    return blobs


@router.post("/campaigns/{campaign_id}/import/market")
async def import_market(
    campaign_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
    files: Annotated[list[UploadFile], File(description="CSV, Excel (.xlsx) or JSON files, or a zip of them")],
    apply: Annotated[bool, Form()] = False,
    on_existing: Annotated[Literal["skip", "update"], Form()] = "skip",
) -> dict:
    """Bulk-load currencies, catalogue items, shops, shop stock and loot tables. The format is in
    docs/market-import.md. With apply=false (the default) nothing is saved: the answer says what an
    import would do. Things already in Marches are matched by name and left alone (`skip`) or
    overwritten with the cells the file fills in (`update`)."""
    m = get_membership(db, campaign_id, user)
    require(m, Role.dm)
    try:
        bundle = read_market_files(await _read_uploads(files))
    except ImportError_ as e:
        raise HTTPException(422, str(e)) from None
    if bundle.empty():
        detail = "Nothing to import: no items, shops, stock, loot tables or currencies were found"
        if bundle.skipped_files:
            detail += " (" + "; ".join(f"{f['file']}: {f['reason']}" for f in bundle.skipped_files[:5]) + ")"
        raise HTTPException(422, detail)
    report = run_market_import(db, m, user, bundle, on_existing)
    out = {**asdict(report), "counts": report.counts(), "applied": apply}
    if apply:
        audit(db, "import.market", actor_id=user.id, campaign_id=campaign_id, counts=out["counts"],
              on_existing=on_existing)
        db.commit()
        for topic in ("items.updated", "shops.updated"):
            publish(campaign_id, topic)
    else:
        db.rollback()
    return out


def _download(body: bytes | str, fmt: str, stem: str) -> Response:
    if fmt == "json":
        return Response(body, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{stem}.json"'})
    return Response(body, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{stem}.zip"'})


@router.get("/campaigns/{campaign_id}/market/export")
def export_market(campaign_id: uuid.UUID, user: CurrentUser, db: DB,
                  format: Literal["csv", "json"] = "csv", archived: bool = False) -> Response:
    """The campaign's market in the import format (includes DM-only items, so DMs only)."""
    require(get_membership(db, campaign_id, user), Role.dm)
    rows = market_rows(db, campaign_id, include_archived=archived)
    return _download(to_json(rows) if format == "json" else to_csv_zip(rows), format, "market")


@router.get("/import/market/template")
def market_template(user: CurrentUser, format: Literal["csv", "json"] = "csv") -> Response:
    """Filled-in examples of every sheet, to copy the layout from."""
    return _download(to_json(EXAMPLE) if format == "json" else to_csv_zip(EXAMPLE, "market-template"), format,
                     "market-template")
