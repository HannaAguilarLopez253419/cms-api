import json
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import Publication, Site, User
from app.schemas import (
    PublicationCreate,
    PublicationResponse,
    PublicationUpdate,
    PublishRequest,
    PublishResponse,
)
from app.services.github_pages import commit_file_to_github, trigger_github_pages_deploy
from app.services.static_generator import StaticGeneratorError, compile_publication_page

router = APIRouter(prefix="/publications", tags=["publications"])


@router.get("", response_model=List[PublicationResponse])
def list_publications(
    site_id: Optional[str] = Query(None),
    pub_status: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[PublicationResponse]:
    stmt = select(Publication).order_by(Publication.updated_at.desc())
    if site_id:
        stmt = stmt.where(Publication.site_id == site_id)
    if pub_status:
        stmt = stmt.where(Publication.status == pub_status)
    pubs = db.scalars(stmt).all()
    return [PublicationResponse.model_validate(p) for p in pubs]


@router.post("", response_model=PublicationResponse, status_code=status.HTTP_201_CREATED)
def create_publication(
    payload: PublicationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PublicationResponse:
    site = db.get(Site, payload.site_id)
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")

    existing = db.scalar(
        select(Publication).where(
            Publication.site_id == payload.site_id,
            Publication.slug == payload.slug,
        )
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una publicación con slug '{payload.slug}' en este sitio",
        )

    pub = Publication(
        site_id=payload.site_id,
        author_id=current_user.id,
        slug=payload.slug,
        title=payload.title,
        summary=payload.summary,
        content_type=payload.content_type or site.site_type,
        frozen_template=payload.frozen_template,
        canvas_blocks=[b.model_dump() for b in payload.canvas_blocks],
        metadata_values=payload.metadata_values,
    )
    db.add(pub)
    db.commit()
    db.refresh(pub)
    return PublicationResponse.model_validate(pub)


@router.get("/{pub_id}", response_model=PublicationResponse)
def get_publication(
    pub_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> PublicationResponse:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")
    return PublicationResponse.model_validate(pub)


@router.patch("/{pub_id}", response_model=PublicationResponse)
def update_publication(
    pub_id: str,
    payload: PublicationUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> PublicationResponse:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")

    data = payload.model_dump(exclude_unset=True)
    if "canvas_blocks" in data and payload.canvas_blocks is not None:
        data["canvas_blocks"] = [b.model_dump() for b in payload.canvas_blocks]

    for field, value in data.items():
        setattr(pub, field, value)

    db.commit()
    db.refresh(pub)
    return PublicationResponse.model_validate(pub)


@router.delete("/{pub_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_publication(
    pub_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> None:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")
    db.delete(pub)
    db.commit()


@router.post("/{pub_id}/publish", response_model=PublishResponse)
async def publish_publication(
    pub_id: str,
    payload: PublishRequest = PublishRequest(),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> PublishResponse:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")

    site = db.get(Site, pub.site_id)
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio asociado no encontrado")

    try:
        generator_result = await compile_publication_page(pub, site, async_mode=payload.async_mode)
    except StaticGeneratorError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc

    github_result = None
    if payload.trigger_github_pages:
        github_result = await trigger_github_pages_deploy(site, pub, generator_result)
        pub.github_dispatch_status = github_result.get("status")

    github_commit_result = None
    if payload.commit_content_json_to_github:
        snapshot_json = json.dumps(
            {
                "publication_id": pub.id,
                "site_slug": site.slug,
                "slug": pub.slug,
                "title": pub.title,
                "summary": pub.summary,
                "canvas_blocks": pub.canvas_blocks,
                "metadata_values": pub.metadata_values,
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        github_commit_result = await commit_file_to_github(
            site=site,
            file_path=payload.github_content_path,
            content_bytes=snapshot_json,
            commit_message=f"chore(cms): publish {pub.slug}",
        )

    pub.status = "PUBLISHED"
    pub.build_id = generator_result.get("build_id")
    pub.checksum_sha256 = generator_result.get("checksum_sha256")
    pub.output_url = generator_result.get("output_url")
    pub.published_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(pub)

    return PublishResponse(
        publication=PublicationResponse.model_validate(pub),
        generator_result=generator_result,
        github_dispatch_result=github_result,
        github_commit_result=github_commit_result,
    )
