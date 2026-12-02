from typing import Any, Dict, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MediaAsset, Publication, Site


def build_site_public_content(
    db: Session,
    site: Site,
    extra_published_pub: Optional[Publication] = None,
) -> Dict[str, Any]:
    """Construye el payload público completo (sitio + todas las publicaciones PUBLISHED + media)."""
    pubs = list(
        db.scalars(
            select(Publication)
            .where(Publication.site_id == site.id, Publication.status == "PUBLISHED")
            .order_by(Publication.published_at.desc())
        ).all()
    )

    # Si se está publicando una publicación aún en curso (antes de commit), incluirla sin duplicar
    if extra_published_pub is not None:
        pubs = [p for p in pubs if p.id != extra_published_pub.id]
        pubs.insert(0, extra_published_pub)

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
