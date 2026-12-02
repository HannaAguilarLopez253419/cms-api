import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("usr"))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="editor", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    publications: Mapped[List["Publication"]] = relationship(back_populates="author")


class Site(Base):
    """Representa una propiedad administrada por el CMS (ej. landing-page o blog)."""

    __tablename__ = "sites"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("site"))
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    site_type: Mapped[str] = mapped_column(String(50), default="DEV_BLOG", nullable=False)  # LANDING_PAGE | DEV_BLOG
    engine_hint: Mapped[str] = mapped_column(String(32), default="quarto", nullable=False)  # astro | hugo | quarto
    pages_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    # Integración con repositorio separado de GitHub Pages
    github_owner: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    github_repo: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    github_branch: Mapped[str] = mapped_column(String(64), default="main", nullable=False)

    # Integración con metrics-navigation
    metrics_site_slug: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    metrics_public_key: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    publications: Mapped[List["Publication"]] = relationship(
        back_populates="site",
        cascade="all, delete-orphan",
    )


class Publication(Base):
    """Publicación / página administrada en PostgreSQL y compilada vía static-sites-generator."""

    __tablename__ = "publications"
    __table_args__ = (UniqueConstraint("site_id", "slug", name="uq_publication_site_slug"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("doc"))
    site_id: Mapped[str] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True, nullable=False)
    author_id: Mapped[Optional[str]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    slug: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content_type: Mapped[str] = mapped_column(String(50), default="DEV_BLOG", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT", nullable=False)  # DRAFT | PUBLISHED | ARCHIVED

    # Estructura compatible con static-sites-generator (PageCreationPayload)
    frozen_template: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    canvas_blocks: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    metadata_values: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    # Resultado de compilación y despliegue
    build_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    checksum_sha256: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    output_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    github_dispatch_status: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )

    site: Mapped["Site"] = relationship(back_populates="publications")
    author: Mapped[Optional["User"]] = relationship(back_populates="publications")
    metric_snapshots: Mapped[List["MetricSnapshot"]] = relationship(
        back_populates="publication",
        cascade="all, delete-orphan",
        order_by="desc(MetricSnapshot.captured_at)",
    )


class MediaAsset(Base):
    """Imagen o recurso multimedia subido al CMS."""

    __tablename__ = "media_assets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("med"))
    site_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("sites.id", ondelete="SET NULL"),
        index=True,
        nullable=True,
    )
    uploaded_by: Mapped[Optional[str]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    public_url: Mapped[str] = mapped_column(String(500), nullable=False)
    github_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class MetricSnapshot(Base):
    """Snapshot de métricas sincronizado desde metrics-navigation hacia PostgreSQL."""

    __tablename__ = "metric_snapshots"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: _new_id("met"))
    publication_id: Mapped[str] = mapped_column(
        ForeignKey("publications.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    metric_reference_id: Mapped[str] = mapped_column(String(120), nullable=False)
    views_total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unique_visitors: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_dwell_time_sec: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bounce_rate_bp: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    conversion_rate_bp: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ad_impressions: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    post_lifecycle_stage: Mapped[str] = mapped_column(String(64), default="NUEVO", nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    publication: Mapped["Publication"] = relationship(back_populates="metric_snapshots")
