import asyncio
from typing import Any, Dict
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
    base = settings.static_generator_url.rstrip("/")
    url = f"{base}/api/v1/pages"

    metadata = dict(publication.metadata_values or {})
    metadata.setdefault("title", publication.title)
    metadata.setdefault("summary", publication.summary or "")
    metadata.setdefault("site_slug", site.slug)
    if site.metrics_public_key:
        metadata.setdefault("metrics_public_key", site.metrics_public_key)
        metadata.setdefault("metrics_site_slug", site.metrics_site_slug or site.slug)

    # Slug único por sitio para evitar colisiones entre blog y landing en el generador
    generator_slug = f"{site.slug}-{publication.slug}"

    payload: Dict[str, Any] = {
        "document_id": publication.id,
        "slug": generator_slug,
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
            result = resp.json()

            # Si se ejecutó en modo asíncrono o sigue generando, esperar hasta completar
            page_id = result.get("page_id")
            if page_id and result.get("status") != "COMPLETED":
                status_url = f"{base}/api/v1/pages/{page_id}"
                for _ in range(15):
                    await asyncio.sleep(0.5)
                    poll = await client.get(status_url)
                    poll.raise_for_status()
                    polled = poll.json()
                    result.update(polled)
                    if polled.get("status") == "COMPLETED":
                        break
                    if polled.get("status") == "FAILED":
                        raise StaticGeneratorError("La compilación en static-sites-generator falló")

                if result.get("status") != "COMPLETED":
                    raise StaticGeneratorError("Tiempo de espera agotado esperando compilación del generador")

            return result
    except StaticGeneratorError:
        raise
    except httpx.HTTPError as exc:
        raise StaticGeneratorError(
            f"Error al comunicarse con static-sites-generator ({url}): {exc}"
        ) from exc


async def fetch_compiled_html(page_id: str) -> bytes:
    """Descarga el HTML compilado desde GET /api/v1/pages/{page_id}/content."""
    settings = get_settings()
    url = f"{settings.static_generator_url.rstrip('/')}/api/v1/pages/{page_id}/content"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.content
    except httpx.HTTPError as exc:
        raise StaticGeneratorError(
            f"Error al descargar el HTML compilado ({url}): {exc}"
        ) from exc
