import re
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
RESERVED_SLUGS = {
    "data",
    "img",
    "css",
    "js",
    "assets",
    "static",
    "index",
    "admin",
    "api",
    "uploads",
}
GITHUB_CONTENT_PATH_PATTERN = re.compile(r"^data/[a-z0-9._-]+\.json$")


def _validate_safe_slug(value: str) -> str:
    if not SLUG_PATTERN.match(value):
        raise ValueError(
            "El slug solo puede contener minúsculas, números y guiones internos (sin '/', '..' ni punto inicial)"
        )
    if value in RESERVED_SLUGS:
        raise ValueError(f"El slug '{value}' es un nombre reservado")
    return value


# --- Auth & Users ---
class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=6, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: EmailStr
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# --- Sites (Landing Page / Blog) ---
class SiteCreate(BaseModel):
    slug: str = Field(min_length=2, max_length=120)
    name: str = Field(min_length=2, max_length=255)
    site_type: str = Field(default="DEV_BLOG", pattern="^(LANDING_PAGE|DEV_BLOG)$")
    engine_hint: str = Field(default="quarto", pattern="^(astro|hugo|quarto)$")
    pages_url: Optional[str] = None
    github_owner: Optional[str] = None
    github_repo: Optional[str] = None
    github_branch: str = "main"
    metrics_site_slug: Optional[str] = None
    metrics_public_key: Optional[str] = None

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str) -> str:
        return _validate_safe_slug(v)


class SiteUpdate(BaseModel):
    name: Optional[str] = None
    engine_hint: Optional[str] = Field(default=None, pattern="^(astro|hugo|quarto)$")
    pages_url: Optional[str] = None
    github_owner: Optional[str] = None
    github_repo: Optional[str] = None
    github_branch: Optional[str] = None
    metrics_site_slug: Optional[str] = None
    metrics_public_key: Optional[str] = None


class SiteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    name: str
    site_type: str
    engine_hint: str
    pages_url: Optional[str] = None
    github_owner: Optional[str] = None
    github_repo: Optional[str] = None
    github_branch: str
    metrics_site_slug: Optional[str] = None
    metrics_public_key: Optional[str] = None
    created_at: datetime


ALLOWED_BLOCK_TYPES = {"HEADING", "PARAGRAPH", "CODE", "IMAGE", "QUOTE", "SECTION"}


# --- Publications & Canvas Blocks ---
class CanvasBlockSchema(BaseModel):
    block_id: Optional[str] = None
    block_type: str
    order_index: int = 0
    content_payload: Dict[str, Any]
    style_config: Optional[Dict[str, Any]] = None

    @field_validator("block_type")
    @classmethod
    def validate_block_type(cls, v: str) -> str:
        normalized = v.strip().upper()
        if normalized not in ALLOWED_BLOCK_TYPES:
            raise ValueError(
                f"block_type '{v}' no permitido. Usa uno de: {', '.join(sorted(ALLOWED_BLOCK_TYPES))}"
            )
        return normalized


class PublicationCreate(BaseModel):
    site_id: str
    slug: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=255)
    summary: Optional[str] = None
    content_type: str = "DEV_BLOG"
    frozen_template: Dict[str, Any] = Field(default_factory=dict)
    canvas_blocks: List[CanvasBlockSchema] = Field(default_factory=list)
    metadata_values: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str) -> str:
        return _validate_safe_slug(v)


class PublicationUpdate(BaseModel):
    slug: Optional[str] = None
    title: Optional[str] = None
    summary: Optional[str] = None
    status: Optional[str] = Field(default=None, pattern="^(DRAFT|PUBLISHED|ARCHIVED)$")
    frozen_template: Optional[Dict[str, Any]] = None
    canvas_blocks: Optional[List[CanvasBlockSchema]] = None
    metadata_values: Optional[Dict[str, Any]] = None

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        return _validate_safe_slug(v)


class PublicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    site_id: str
    author_id: Optional[str] = None
    slug: str
    title: str
    summary: Optional[str] = None
    content_type: str
    status: str
    frozen_template: Dict[str, Any]
    canvas_blocks: List[Dict[str, Any]]
    metadata_values: Dict[str, Any]
    build_id: Optional[str] = None
    checksum_sha256: Optional[str] = None
    output_url: Optional[str] = None
    github_dispatch_status: Optional[str] = None
    published_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class PublishRequest(BaseModel):
    async_mode: bool = False
    trigger_github_pages: bool = False
    commit_content_json_to_github: bool = True
    github_content_path: str = "data/cms-content.json"

    @field_validator("github_content_path")
    @classmethod
    def validate_github_content_path(cls, v: str) -> str:
        if ".." in v or not GITHUB_CONTENT_PATH_PATTERN.match(v):
            raise ValueError("github_content_path debe cumplir el patrón ^data/[a-z0-9._-]+\\.json$")
        return v


class PublishResponse(BaseModel):
    publication: PublicationResponse
    public_url: Optional[str] = None
    generator_result: Optional[Dict[str, Any]] = None
    github_html_result: Optional[Dict[str, Any]] = None
    github_dispatch_result: Optional[Dict[str, Any]] = None
    github_commit_result: Optional[Dict[str, Any]] = None


# --- Media / Imágenes ---
class MediaAssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    site_id: Optional[str] = None
    uploaded_by: Optional[str] = None
    filename: str
    content_type: str
    size_bytes: int
    public_url: str
    github_path: Optional[str] = None
    created_at: datetime


# --- Metrics ---
class MetricSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    publication_id: str
    metric_reference_id: str
    views_total: int
    unique_visitors: int
    avg_dwell_time_sec: int
    bounce_rate_bp: int
    conversion_rate_bp: int
    ad_impressions: int
    post_lifecycle_stage: str
    captured_at: datetime


class SiteMetricsSummary(BaseModel):
    site_id: str
    site_slug: str
    total_publications: int
    published_publications: int
    total_views: int
    total_unique_visitors: int
    total_ad_impressions: int
