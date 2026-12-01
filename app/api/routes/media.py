import os
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models import MediaAsset, Site, User
from app.schemas import MediaAssetResponse
from app.services.github_pages import commit_file_to_github

router = APIRouter(prefix="/media", tags=["media"])

ALLOWED_IMAGE_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "image/gif",
    "image/svg+xml",
}
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB


@router.get("", response_model=List[MediaAssetResponse])
def list_media(
    site_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[MediaAssetResponse]:
    stmt = select(MediaAsset).order_by(MediaAsset.created_at.desc())
    if site_id:
        stmt = stmt.where(MediaAsset.site_id == site_id)
    items = db.scalars(stmt).all()
    return [MediaAssetResponse.model_validate(item) for item in items]


@router.post("/upload", response_model=MediaAssetResponse, status_code=status.HTTP_201_CREATED)
async def upload_image(
    file: UploadFile = File(...),
    site_id: Optional[str] = Form(None),
    sync_to_github: bool = Form(False),
    github_folder: str = Form("img"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MediaAssetResponse:
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tipo de archivo no permitido ({file.content_type}). Usa PNG, JPG, WEBP, GIF o SVG.",
        )

    content = await file.read()
    if len(content) > MAX_IMAGE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="La imagen supera el límite de 10 MB.",
        )

    site: Optional[Site] = None
    if site_id:
        site = db.get(Site, site_id)
        if not site:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")

    settings = get_settings()
    media_root = Path(settings.media_dir)
    media_root.mkdir(parents=True, exist_ok=True)

    original_name = Path(file.filename or "image.png").name
    ext = Path(original_name).suffix.lower() or ".png"
    safe_stem = "".join(c if c.isalnum() or c in ("-", "_") else "-" for c in Path(original_name).stem)
    stored_name = f"{safe_stem}-{uuid.uuid4().hex[:8]}{ext}"
    storage_path = media_root / stored_name
    storage_path.write_bytes(content)

    public_url = f"{settings.public_base_url.rstrip('/')}/uploads/{stored_name}"
    github_path: Optional[str] = None

    if sync_to_github and site:
        target_path = f"{github_folder.strip('/')}/{stored_name}"
        gh_res = await commit_file_to_github(
            site=site,
            file_path=target_path,
            content_bytes=content,
            commit_message=f"chore(cms): upload image {stored_name}",
        )
        if gh_res.get("committed"):
            github_path = target_path

    asset = MediaAsset(
        site_id=site_id,
        uploaded_by=current_user.id,
        filename=original_name,
        content_type=file.content_type or "image/png",
        size_bytes=len(content),
        storage_path=str(storage_path),
        public_url=public_url,
        github_path=github_path,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return MediaAssetResponse.model_validate(asset)


@router.delete("/{media_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_media(
    media_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> None:
    asset = db.get(MediaAsset, media_id)
    if not asset:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Imagen no encontrada")

    if asset.storage_path and os.path.exists(asset.storage_path):
        os.remove(asset.storage_path)

    db.delete(asset)
    db.commit()
