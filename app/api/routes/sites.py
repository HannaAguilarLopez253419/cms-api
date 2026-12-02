from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.core.database import get_db
from app.models import Site, User
from app.schemas import SiteCreate, SiteResponse, SiteUpdate

router = APIRouter(prefix="/sites", tags=["sites"])


@router.get("", response_model=List[SiteResponse])
def list_sites(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> List[SiteResponse]:
    sites = db.scalars(select(Site).order_by(Site.created_at.asc())).all()
    return [SiteResponse.model_validate(s) for s in sites]


@router.post("", response_model=SiteResponse, status_code=status.HTTP_201_CREATED)
def create_site(
    payload: SiteCreate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> SiteResponse:
    existing = db.scalar(select(Site).where(Site.slug == payload.slug))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un sitio con slug '{payload.slug}'",
        )

    site = Site(**payload.model_dump())
    db.add(site)
    db.commit()
    db.refresh(site)
    return SiteResponse.model_validate(site)


@router.get("/{site_id}", response_model=SiteResponse)
def get_site(
    site_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> SiteResponse:
    site = db.get(Site, site_id)
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")
    return SiteResponse.model_validate(site)


@router.patch("/{site_id}", response_model=SiteResponse)
def update_site(
    site_id: str,
    payload: SiteUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> SiteResponse:
    site = db.get(Site, site_id)
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(site, field, value)

    db.commit()
    db.refresh(site)
    return SiteResponse.model_validate(site)


@router.delete("/{site_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_site(
    site_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> None:
    site = db.get(Site, site_id)
    if not site:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sitio no encontrado")
    db.delete(site)
    db.commit()
