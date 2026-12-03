from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import MetricSnapshot, Publication, Site, User
from app.schemas import MetricSnapshotResponse, SiteMetricsSummary
from app.services.metrics_client import (
    MetricsServiceError,
    build_publication_route,
    fetch_document_metrics,
)

router = APIRouter(tags=["metrics"])


@router.post("/publications/{pub_id}/metrics/sync", response_model=MetricSnapshotResponse)
async def sync_publication_metrics(
    pub_id: str,
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> MetricSnapshotResponse:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")

    site = db.get(Site, pub.site_id)
    site_slug = (site.metrics_site_slug or site.slug) if site else None
    route = (
        None
        if (site and site.site_type == "LANDING_PAGE")
        else (build_publication_route(site.pages_url, site.site_type, pub.slug) if site else None)
    )

    try:
        remote = await fetch_document_metrics(
            pub.id,
            date_from=date_from,
            date_to=date_to,
            site_slug=site_slug,
            route=route,
        )
    except MetricsServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    snapshot = MetricSnapshot(
        publication_id=pub.id,
        metric_reference_id=remote["metric_reference_id"],
        views_total=remote["views_total"],
        unique_visitors=remote["unique_visitors"],
        avg_dwell_time_sec=remote["avg_dwell_time_sec"],
        bounce_rate_bp=remote["bounce_rate_bp"],
        conversion_rate_bp=remote["conversion_rate_bp"],
        ad_impressions=remote["ad_impressions"],
        post_lifecycle_stage=remote["post_lifecycle_stage"],
    )
    db.add(snapshot)
    db.commit()
    db.refresh(snapshot)
    return MetricSnapshotResponse.model_validate(snapshot)


@router.get("/publications/{pub_id}/metrics", response_model=List[MetricSnapshotResponse])
async def get_publication_metrics(
    pub_id: str,
    refresh: bool = Query(False, description="Si es true, consulta metrics-navigation antes de responder"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> List[MetricSnapshotResponse]:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")

    if refresh:
        try:
            await sync_publication_metrics(
                pub_id=pub_id, date_from=None, date_to=None, db=db, _=current_user
            )
        except HTTPException:
            pass

    snapshots = db.scalars(
        select(MetricSnapshot)
        .where(MetricSnapshot.publication_id == pub_id)
        .order_by(MetricSnapshot.captured_at.desc())
        .limit(30)
    ).all()
    return [MetricSnapshotResponse.model_validate(s) for s in snapshots]


@router.get("/sites/{site_id}/metrics/summary", response_model=SiteMetricsSummary)
def get_site_metrics_summary(
    site_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> SiteMetricsSummary:
    site = db.get(Site, site_id)
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")

    pubs = db.scalars(select(Publication).where(Publication.site_id == site_id)).all()
    total_views = 0
    total_unique = 0
    total_impressions = 0
    published_count = 0

    for pub in pubs:
        if pub.status == "PUBLISHED":
            published_count += 1
        latest = db.scalar(
            select(MetricSnapshot)
            .where(MetricSnapshot.publication_id == pub.id)
            .order_by(MetricSnapshot.captured_at.desc())
            .limit(1)
        )
        if latest:
            total_views += latest.views_total
            total_unique += latest.unique_visitors
            total_impressions += latest.ad_impressions

    return SiteMetricsSummary(
        site_id=site.id,
        site_slug=site.slug,
        total_publications=len(pubs),
        published_publications=published_count,
        total_views=total_views,
        total_unique_visitors=total_unique,
        total_ad_impressions=total_impressions,
    )
