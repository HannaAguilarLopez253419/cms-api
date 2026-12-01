from typing import Any, Dict, Optional
import httpx

from app.core.config import get_settings
from app.models import Publication, Site


class StaticGeneratorError(Exception):
    pass


async def compile_publication_page(
    publication: Publication,
    site: Site,
    async_mode: bool = False,
) -> Dict[str, Any]:
    """Envía el snapshot de la publicación a static-sites-generator (POST /api/v1/pages)."""
    settings = get_settings()
    url = f"{settings.static_generator_url.rstrip('/')}/api/v1/pages"

    metadata = dict(publication.metadata_values or {})
    metadata.setdefault("title", publication.title)
    metadata.setdefault("summary", publication.summary or "")
    metadata.setdefault("site_slug", site.slug)
    if site.metrics_public_key:
        metadata.setdefault("metrics_public_key", site.metrics_public_key)
        metadata.setdefault("metrics_site_slug", site.metrics_site_slug or site.slug)

    payload: Dict[str, Any] = {
        "document_id": publication.id,
        "slug": publication.slug,
        "content_type": publication.content_type,
        "frozen_template": publication.frozen_template or {},
        "canvas_blocks": publication.canvas_blocks or [],
        "metadata_values": metadata,
        "engine_hint": site.engine_hint,
        "async_mode": async_mode,
    }

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()
    except httpx.HTTPError as exc:
        raise StaticGeneratorError(
            f"Error al comunicarse con static-sites-generator ({url}): {exc}"
        ) from exc
