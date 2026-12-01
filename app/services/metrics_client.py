from typing import Any, Dict, Optional
import httpx

from app.core.config import get_settings


class MetricsServiceError(Exception):
    pass


async def fetch_document_metrics(
    document_id: str,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> Dict[str, Any]:
    """Consulta métricas de una publicación en metrics-navigation (GET /api/v1/documents/{id}/metrics)."""
    settings = get_settings()
    url = f"{settings.metrics_service_url.rstrip('/')}/api/v1/documents/{document_id}/metrics"
    params: Dict[str, str] = {}
    if date_from:
        params["date_from"] = date_from
    if date_to:
        params["date_to"] = date_to

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return resp.json()
    except httpx.HTTPError as exc:
        raise MetricsServiceError(
            f"Error al consultar metrics-navigation ({url}): {exc}"
        ) from exc
