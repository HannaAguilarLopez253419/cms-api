from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from urllib.parse import urlsplit
import httpx

from app.core.config import get_settings


class MetricsServiceError(Exception):
    pass


def build_publication_route(pages_url: Optional[str], site_type: str, pub_slug: str) -> str:
    """Calcula la ruta real a consultar en metrics-navigation a partir de site.pages_url."""
    base_path = ""
    if pages_url:
        parsed = urlsplit(pages_url.strip())
        base_path = parsed.path.rstrip("/")

    if site_type == "LANDING_PAGE":
        return f"{base_path}/" if base_path else "/"

    return f"{base_path}/{pub_slug}/" if base_path else f"/{pub_slug}/"


async def fetch_document_metrics(
    document_id: str,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    site_slug: Optional[str] = None,
    route: Optional[str] = None,
) -> Dict[str, Any]:
    """Consulta métricas reales vía GraphQL (/v1/query) sin fallback a números falsos."""
    settings = get_settings()
    if not settings.admin_api_key:
        raise MetricsServiceError("ADMIN_API_KEY no está configurada para consultar metrics-navigation.")
    if not site_slug:
        raise MetricsServiceError("El sitio no tiene configurado metrics_site_slug ni slug para métricas.")

    now = datetime.now(timezone.utc)
    hasta = date_to or now.isoformat()
    desde = date_from or (now - timedelta(days=30)).isoformat()

    query = """
    query Trafico($sitioSlug: String!, $desde: DateTime!, $hasta: DateTime!, $ruta: String) {
      trafico(sitioSlug: $sitioSlug, desde: $desde, hasta: $hasta, ruta: $ruta) {
        pageviews
        visitantesUnicosEstimados
      }
    }
    """
    url = f"{settings.metrics_service_url.rstrip('/')}/v1/query"
    headers = {"X-Admin-Key": settings.admin_api_key}
    variables = {
        "sitioSlug": site_slug,
        "desde": desde,
        "hasta": hasta,
        "ruta": route,
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json={"query": query, "variables": variables})
            resp.raise_for_status()
            body = resp.json()
    except httpx.HTTPError as exc:
        raise MetricsServiceError(f"Error al consultar metrics-navigation ({url}): {exc}") from exc

    if body.get("errors"):
        msg = "; ".join(str(e.get("message", e)) for e in body["errors"])
        raise MetricsServiceError(f"Error en consulta GraphQL de métricas: {msg}")

    trafico = (body.get("data") or {}).get("trafico")
    if trafico is None:
        raise MetricsServiceError(f"El sitio '{site_slug}' no devolvió datos de tráfico en metrics-navigation.")

    return {
        "document_id": document_id,
        "metric_reference_id": f"gql-{site_slug}-{document_id[:8]}",
        "views_total": int(trafico.get("pageviews") or 0),
        "unique_visitors": int(trafico.get("visitantesUnicosEstimados") or 0),
        "avg_dwell_time_sec": 0,
        "bounce_rate_bp": 0,
        "conversion_rate_bp": 0,
        "ad_impressions": 0,
        "post_lifecycle_stage": "ACTIVO",
    }
