import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models import Publication, Site, User
from app.schemas import (
    PublicationCreate,
    PublicationResponse,
    PublicationUpdate,
    PublishRequest,
    PublishResponse,
)
from app.services.github_pages import (
    commit_file_to_github,
    delete_file_from_github,
    trigger_github_pages_deploy,
)
from app.services.post_decorator import decorate_post_html
from app.services.site_content import build_site_public_content
from app.services.static_generator import (
    StaticGeneratorError,
    compile_publication_page,
    fetch_compiled_html,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/publications", tags=["publications"])


def _has_github_repo(site: Site) -> bool:
    return bool(site.github_owner and site.github_repo)


def _is_github_failure(result: Optional[Dict[str, Any]], site: Site) -> bool:
    if not result:
        return False
    status_str = str(result.get("status", ""))
    if status_str.startswith("GITHUB_HTTP_") or status_str == "GITHUB_ERROR":
        return True
    if _has_github_repo(site) and status_str == "SKIPPED_NO_TOKEN":
        return True
    return False


def _build_public_url(site: Site, pub: Publication) -> Optional[str]:
    if not site.pages_url:
        return None
    base = site.pages_url.rstrip("/")
    if site.site_type == "DEV_BLOG":
        return f"{base}/{pub.slug}/"
    return f"{base}/"


def inject_beacon_script(html_bytes: bytes, site: Site, public_base_url: str) -> bytes:
    """Inserta el script de beacon.js antes de </body> si el sitio tiene clave y no existe aún."""
    if not site.metrics_public_key:
        return html_bytes

    html = html_bytes.decode("utf-8", errors="replace")
    if "/v1/beacon.js" in html:
        return html_bytes

    base = public_base_url.rstrip("/")
    site_slug = site.metrics_site_slug or site.slug
    script = (
        f'<script defer src="{base}/v1/beacon.js" '
        f'data-key="{site.metrics_public_key}" '
        f'data-site="{site_slug}"></script>'
    )

    lower = html.lower()
    idx = lower.rfind("</body>")
    if idx != -1:
        updated = html[:idx] + script + "\n" + html[idx:]
    else:
        updated = html + "\n" + script
    return updated.encode("utf-8")


async def _cleanup_unlisted_publication(db: Session, site: Site, pub_slug: str) -> None:
    """Regenera data/cms-content.json sin la publicación y borra {slug}/index.html en blogs."""
    if not _has_github_repo(site):
        return

    if site.site_type == "DEV_BLOG":
        del_res = await delete_file_from_github(
            site=site,
            file_path=f"{pub_slug}/index.html",
            commit_message=f"chore(cms): remove unpublished {pub_slug}",
        )
        if _is_github_failure(del_res, site):
            logger.error(
                "Error al eliminar %s/index.html en GitHub (%s/%s): %s",
                pub_slug,
                site.github_owner,
                site.github_repo,
                del_res,
            )

    content_bytes = json.dumps(
        build_site_public_content(db, site),
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")
    commit_res = await commit_file_to_github(
        site=site,
        file_path="data/cms-content.json",
        content_bytes=content_bytes,
        commit_message=f"chore(cms): update site content after removing {pub_slug}",
    )
    if _is_github_failure(commit_res, site):
        logger.error(
            "Error al actualizar data/cms-content.json en GitHub (%s/%s): %s",
            site.github_owner,
            site.github_repo,
            commit_res,
        )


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
async def update_publication(
    pub_id: str,
    payload: PublicationUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> PublicationResponse:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")

    previous_status = pub.status
    data = payload.model_dump(exclude_unset=True)
    if "canvas_blocks" in data and payload.canvas_blocks is not None:
        data["canvas_blocks"] = [b.model_dump() for b in payload.canvas_blocks]

    for field, value in data.items():
        setattr(pub, field, value)

    db.commit()
    db.refresh(pub)

    if previous_status == "PUBLISHED" and pub.status in ("DRAFT", "ARCHIVED"):
        site = db.get(Site, pub.site_id)
        if site:
            await _cleanup_unlisted_publication(db, site, pub.slug)

    return PublicationResponse.model_validate(pub)


@router.delete("/{pub_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_publication(
    pub_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> None:
    pub = db.get(Publication, pub_id)
    if not pub:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Publicación no encontrada")

    was_published = pub.status == "PUBLISHED"
    site = db.get(Site, pub.site_id)
    pub_slug = pub.slug

    db.delete(pub)
    db.commit()

    if was_published and site:
        await _cleanup_unlisted_publication(db, site, pub_slug)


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

    settings = get_settings()
    generator_result: Dict[str, Any] = {}
    github_html_result: Optional[Dict[str, Any]] = None

    # 1. Para DEV_BLOG: compilar en static-sites-generator, inyectar beacon y subir {slug}/index.html
    if site.site_type != "LANDING_PAGE":
        try:
            generator_result = await compile_publication_page(pub, site, async_mode=payload.async_mode)
        except StaticGeneratorError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        page_id = generator_result.get("page_id")
        if not page_id:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="El generador no devolvió page_id para descargar el HTML",
            )
        try:
            html_bytes = await fetch_compiled_html(page_id)
        except StaticGeneratorError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        landing_site = db.scalar(select(Site).where(Site.site_type == "LANDING_PAGE").limit(1))
        landing_url = landing_site.pages_url if landing_site else None
        post_theme = (pub.metadata_values or {}).get("theme")
        decorated_html = decorate_post_html(
            html_bytes.decode("utf-8", errors="replace"),
            site,
            landing_url,
            theme=post_theme,
        )
        html_bytes = inject_beacon_script(decorated_html.encode("utf-8"), site, settings.public_base_url)

        github_html_result = await commit_file_to_github(
            site=site,
            file_path=f"{pub.slug}/index.html",
            content_bytes=html_bytes,
            commit_message=f"chore(cms): publish {pub.slug}/index.html",
        )
        if _is_github_failure(github_html_result, site):
            detail = (
                "GITHUB_TOKEN no configurado para el repositorio del sitio"
                if github_html_result.get("status") == "SKIPPED_NO_TOKEN"
                else f"Error al subir HTML a GitHub: {github_html_result.get('detail') or github_html_result.get('status')}"
            )
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)

    # 2. Subir data/cms-content.json con TODAS las publicaciones PUBLISHED del sitio + esta publicación
    now_utc = datetime.now(timezone.utc)
    previous_published_at = pub.published_at
    pub.published_at = now_utc

    github_commit_result = None
    if payload.commit_content_json_to_github:
        full_content = build_site_public_content(db, site, extra_published_pub=pub)
        snapshot_json = json.dumps(full_content, ensure_ascii=False, indent=2).encode("utf-8")
        github_commit_result = await commit_file_to_github(
            site=site,
            file_path=payload.github_content_path,
            content_bytes=snapshot_json,
            commit_message=f"chore(cms): publish {pub.slug}",
        )
        if _is_github_failure(github_commit_result, site):
            pub.published_at = previous_published_at
            db.rollback()
            detail = (
                "GITHUB_TOKEN no configurado para el repositorio del sitio"
                if github_commit_result.get("status") == "SKIPPED_NO_TOKEN"
                else f"Error al subir cms-content.json a GitHub: {github_commit_result.get('detail') or github_commit_result.get('status')}"
            )
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)

    # 3. Opcional: repository_dispatch
    github_result = None
    if payload.trigger_github_pages:
        github_result = await trigger_github_pages_deploy(site, pub, generator_result)
        pub.github_dispatch_status = github_result.get("status")
    elif github_commit_result:
        pub.github_dispatch_status = github_commit_result.get("status")

    # 4. Solo marcar como PUBLISHED si todo lo anterior tuvo éxito
    pub.status = "PUBLISHED"
    pub.build_id = generator_result.get("build_id")
    pub.checksum_sha256 = generator_result.get("checksum_sha256")
    pub.output_url = generator_result.get("output_url")

    db.commit()
    db.refresh(pub)

    return PublishResponse(
        publication=PublicationResponse.model_validate(pub),
        public_url=_build_public_url(site, pub),
        generator_result=generator_result,
        github_html_result=github_html_result,
        github_dispatch_result=github_result,
        github_commit_result=github_commit_result,
    )
