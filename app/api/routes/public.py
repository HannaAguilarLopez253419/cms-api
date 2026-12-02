from typing import Any, Dict
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Site
from app.services.site_content import build_site_public_content

router = APIRouter(prefix="/public", tags=["public"])


@router.get("/sites/{site_slug}/content")
def get_public_site_content(site_slug: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Endpoint público para que la Landing Page (HannaLanding) o el Blog consuman contenido e imágenes."""
    site = db.scalar(select(Site).where(Site.slug == site_slug))
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")
    return build_site_public_content(db, site)
