from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import MediaAsset, Publication, Site

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/sites/{site_slug}/content")
def get_public_site_content(site_slug: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Endpoint público para que la Landing Page (HannaLanding) o el Blog consuman contenido e imágenes."""
    site = db.scalar(select(Site).where(Site.slug == site_slug))
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")

    pubs = db.scalars(
        select(Publication)
        .where(Publication.site_id == site.id, Publication.status == "PUBLISHED")
        .order_by(Publication.published_at.desc())
    ).all()

    media_items = db.scalars(
        select(MediaAsset).where(MediaAsset.site_id == site.id).order_by(MediaAsset.created_at.desc())
    ).all()

    return {
        "site": {
            "slug": site.slug,
            "name": site.name,
            "site_type": site.site_type,
            "pages_url": site.pages_url,
        },
        "publications": [
            {
                "id": p.id,
                "slug": p.slug,
                "title": p.title,
                "summary": p.summary,
                "canvas_blocks": p.canvas_blocks,
                "metadata_values": p.metadata_values,
                "published_at": p.published_at.isoformat() if p.published_at else None,
            }
            for p in pubs
        ],
        "media": [
            {
                "id": m.id,
                "filename": m.filename,
                "public_url": m.public_url,
                "github_path": m.github_path,
            }
            for m in media_items
        ],
    }
