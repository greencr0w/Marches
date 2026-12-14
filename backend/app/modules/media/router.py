import io
import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

from app.core.audit import audit
from app.core.config import get_settings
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


@router.post("/campaigns/{campaign_id}/media/portraits", response_model=MediaOut, status_code=201)
async def upload_portrait(campaign_id: uuid.UUID, file: UploadFile, user: CurrentUser, db: DB) -> MediaFile:
    get_membership(db, campaign_id, user)  # any member
    return await _save_image(db, campaign_id, user.id, file, "portrait")


async def _save_image(db, campaign_id: uuid.UUID, user_id: uuid.UUID, file: UploadFile, kind: str) -> MediaFile:
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Images must be under {get_settings().max_upload_mb} MB")
    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = img.format
            if img.width * img.height > MAX_PIXELS:
                raise HTTPException(413, "Image dimensions are too large")
            img.verify()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise HTTPException(415, "That file isn't a PNG, JPEG or WebP image") from None
    if fmt not in ALLOWED:
        raise HTTPException(415, "That file isn't a PNG, JPEG or WebP image")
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


@router.get("/media/{media_id}")
def get_media(media_id: uuid.UUID, user: CurrentUser, db: DB) -> FileResponse:
    mf = db.get(MediaFile, media_id)
    if mf is None:
        raise HTTPException(404, "Not found")
    m = get_membership(db, mf.campaign_id, user)
    if mf.visibility == "dm" and not m.is_dm:
        raise HTTPException(404, "Not found")
    path = (_root() / mf.path).resolve()
    if not path.is_relative_to(_root()) or not path.is_file():
        raise HTTPException(404, "Not found")
    return FileResponse(
        path,
        media_type=mf.content_type,
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )
