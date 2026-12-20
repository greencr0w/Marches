import io
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from app.core.audit import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import DB, CurrentUser, get_membership, require
from app.modules.campaigns.models import Role
from app.modules.media.models import MediaFile
from app.modules.media.schemas import MediaOut

router = APIRouter(tags=["media"])

# SVG is deliberately excluded: it can carry script.
ALLOWED = {"PNG": ("image/png", "png"), "JPEG": ("image/jpeg", "jpg"), "WEBP": ("image/webp", "webp")}
MAX_PIXELS = 4096 * 4096


def _root() -> Path:
    return Path(get_settings().storage_path).resolve()


@router.post("/campaigns/{campaign_id}/media/tiles", response_model=MediaOut, status_code=201)
async def upload_tile_image(campaign_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: DB) -> MediaFile:
    require(get_membership(db, campaign_id, user), Role.dm)
    return await _save_image(db, campaign_id, user.id, file, "tile")


@router.post("/campaigns/{campaign_id}/media/maps", response_model=MediaOut, status_code=201)
async def upload_map_image(campaign_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: DB) -> MediaFile:
    """A picture for a picture map (regional map, city plan, dungeon). Players can only fetch it
    once a map they can see uses it."""
    require(get_membership(db, campaign_id, user), Role.dm)
    return await _save_image(db, campaign_id, user.id, file, "map")


def image_size(mf: MediaFile) -> tuple[int, int]:
    path = (_root() / mf.path).resolve()
    if not path.is_relative_to(_root()) or not path.is_file():
        raise HTTPException(422, "That picture is missing")
    with Image.open(path) as img:
        return img.width, img.height


@router.post("/campaigns/{campaign_id}/media/portraits", response_model=MediaOut, status_code=201)
async def upload_portrait(campaign_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: DB) -> MediaFile:
    get_membership(db, campaign_id, user)  # any member
    return await _save_image(db, campaign_id, user.id, file, "portrait")


def _clean_copy(data: bytes) -> tuple[bytes, str]:
    """Decode and re-encode the image. This drops EXIF (phone photos carry GPS location and device
    details) and anything else riding along in the file, and applies the EXIF rotation first so the
    picture still faces the right way."""
    try:
        with Image.open(io.BytesIO(data)) as probe:
            fmt = probe.format
            if probe.width * probe.height > MAX_PIXELS:
                raise HTTPException(413, "Image dimensions are too large")
            probe.verify()
        if fmt not in ALLOWED:
            raise HTTPException(415, "That file isn't a PNG, JPEG or WebP image")
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            img = ImageOps.exif_transpose(img)
            out = io.BytesIO()
            icc = img.info.get("icc_profile")
            extra = {"icc_profile": icc} if icc else {}
            if fmt == "JPEG":
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                img.save(out, "JPEG", quality=90, optimize=True, **extra)
            elif fmt == "PNG":
                img.save(out, "PNG", optimize=True, **extra)
            else:
                img.save(out, "WEBP", quality=90, **extra)
            return out.getvalue(), fmt
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, SyntaxError, ValueError):
        raise HTTPException(415, "That file isn't a PNG, JPEG or WebP image") from None


def _check_quota(db, campaign_id: uuid.UUID, user_id: uuid.UUID, size: int) -> None:
    s = get_settings()
    hour_ago = utcnow() - timedelta(hours=1)
    recent = db.scalar(select(func.count()).select_from(MediaFile).where(
        MediaFile.uploader_id == user_id, MediaFile.created_at > hour_ago))
    if recent >= s.uploads_per_hour:
        raise HTTPException(429, f"That's {recent} uploads in the last hour. Try again later.")
    used = db.scalar(select(func.coalesce(func.sum(MediaFile.size_bytes), 0)).where(
        MediaFile.campaign_id == campaign_id)) or 0
    if used + size > s.campaign_storage_mb * 1024 * 1024:
        raise HTTPException(413, f"This campaign has used its {s.campaign_storage_mb} MB of image storage. "
                                 "Ask an admin to remove unused images.")


async def save_upload(db, campaign_id: uuid.UUID, user_id: uuid.UUID, file: UploadFile, kind: str) -> MediaFile:
    return await _save_image(db, campaign_id, user_id, file, kind)


async def _save_image(db, campaign_id: uuid.UUID, user_id: uuid.UUID, file: UploadFile, kind: str) -> MediaFile:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Images must be under {get_settings().max_upload_mb} MB")
    data, fmt = await run_in_threadpool(_clean_copy, data)
    return _write(db, campaign_id, user_id, data, fmt, kind)


def save_image_bytes(db, campaign_id: uuid.UUID, user_id: uuid.UUID, data: bytes, kind: str) -> MediaFile:
    """Store an image that came from somewhere other than an upload (a portrait copied from an
    imported sheet). Same checks and clean re-encode as an upload."""
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Images must be under {get_settings().max_upload_mb} MB")
    data, fmt = _clean_copy(data)
    return _write(db, campaign_id, user_id, data, fmt, kind)


def _write(db, campaign_id: uuid.UUID, user_id: uuid.UUID, data: bytes, fmt: str, kind: str) -> MediaFile:
    _check_quota(db, campaign_id, user_id, len(data))
    content_type, ext = ALLOWED[fmt]

    media_id = uuid.uuid4()
    rel = Path(f"{kind}s") / str(campaign_id) / f"{media_id}.{ext}"
    dest = _root() / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)

    mf = MediaFile(
        id=media_id, campaign_id=campaign_id, uploader_id=user_id, kind=kind, content_type=content_type,
        size_bytes=len(data), path=str(rel),
    )
    db.add(mf)
    audit(db, "media.upload", actor_id=user_id, campaign_id=campaign_id, target_type="media", target_id=media_id,
          kind=kind, size=len(data))
    db.commit()
    return mf


def remove_orphans(db, older_than: timedelta = timedelta(days=1)) -> int:
    """Delete uploads nothing points at any more (a replaced portrait, a deleted tile), with their files.
    Fresh uploads are kept for a day: the form that uses them may not have been saved yet."""
    from app.modules.characters.models import Character
    from app.modules.maps.models import HexMap, TileDefinition

    used = select(Character.portrait_id).where(Character.portrait_id.is_not(None)).union(
        select(TileDefinition.image_id).where(TileDefinition.image_id.is_not(None)),
        select(HexMap.image_id).where(HexMap.image_id.is_not(None)))
    rows = list(db.scalars(select(MediaFile).where(
        MediaFile.created_at < utcnow() - older_than, MediaFile.id.not_in(used))))
    root = _root()
    for mf in rows:
        path = (root / mf.path).resolve()
        if path.is_relative_to(root):
            path.unlink(missing_ok=True)
        db.delete(mf)
    db.commit()
    return len(rows)


def _tile_image_public(db, mf: MediaFile) -> bool:
    """A tile picture is visible to players when its tile is, by the same rule as the tile list."""
    from app.modules.maps.models import TileDefinition
    from app.modules.maps.router import revealed_tile_ids

    return db.scalar(select(TileDefinition.id).where(
        TileDefinition.image_id == mf.id,
        (TileDefinition.dm_only.is_(False)) | TileDefinition.id.in_(revealed_tile_ids(mf.campaign_id)),
    ).limit(1)) is not None


def _map_image_public(db, mf: MediaFile) -> bool:
    """A map picture is visible to players only while a map they can see uses it."""
    from app.modules.maps.models import HexMap

    return db.scalar(select(HexMap.id).where(
        HexMap.image_id == mf.id, HexMap.visible_to_players.is_(True)).limit(1)) is not None


def _handout_image_public(db, mf: MediaFile, user) -> bool:
    from app.modules.handouts.router import can_see_image

    return can_see_image(db, mf, user)


@router.get("/media/{media_id}")
def get_media(media_id: uuid.UUID, user: CurrentUser, db: DB) -> FileResponse:
    mf = db.get(MediaFile, media_id)
    if mf is None:
        raise HTTPException(404, "Not found")
    m = get_membership(db, mf.campaign_id, user)
    if not m.is_dm and (
        mf.visibility == "dm"
        or (mf.kind == "tile" and not _tile_image_public(db, mf))
        or (mf.kind == "map" and not _map_image_public(db, mf))
        or (mf.kind == "handout" and not _handout_image_public(db, mf, user))
    ):
        raise HTTPException(404, "Not found")
    path = (_root() / mf.path).resolve()
    if not path.is_relative_to(_root()) or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(
        path,
        media_type=mf.content_type,
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )
