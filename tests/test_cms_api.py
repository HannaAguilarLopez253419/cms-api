import asyncio
import os
from unittest.mock import AsyncMock, patch

os.environ["DATABASE_URL"] = "sqlite:///./test_cms.db"
os.environ["SECRET_KEY"] = "test-secret-key-32-characters-minimum"

import httpx

from app.core.database import Base, engine
from app.main import app


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def teardown_module():
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("test_cms.db"):
        os.remove("test_cms.db")


def test_full_cms_flow():
    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Health check
            r = await client.get("/health")
            assert r.status_code == 200
            assert r.json()["status"] == "ok"

            # 2. Registro y token JWT
            r = await client.post(
                "/api/v1/auth/register",
                json={
                    "email": "admin@cms.local",
                    "full_name": "Admin CMS",
                    "password": "password123",
                },
            )
            assert r.status_code == 201
            token = r.json()["access_token"]
            assert r.json()["user"]["role"] == "admin"
            headers = {"Authorization": f"Bearer {token}"}

            # 3. Crear sitio para blog
            r_site = await client.post(
                "/api/v1/sites",
                headers=headers,
                json={
                    "slug": "mi-blog",
                    "name": "Mi Blog Personal",
                    "site_type": "DEV_BLOG",
                    "engine_hint": "astro",
                    "github_owner": "usuario",
                    "github_repo": "blog-pages",
                    "metrics_site_slug": "blog",
                    "metrics_public_key": "pk_pages_123",
                },
            )
            assert r_site.status_code == 201
            site_id = r_site.json()["id"]

            # 4. Crear publicación en borrador
            r_pub = await client.post(
                "/api/v1/publications",
                headers=headers,
                json={
                    "site_id": site_id,
                    "slug": "hola-mundo",
                    "title": "Hola Mundo desde el CMS",
                    "summary": "Primer post",
                    "canvas_blocks": [
                        {
                            "block_type": "markdown",
                            "order_index": 0,
                            "content_payload": {"markdown": "# Hola Mundo"},
                        }
                    ],
                },
            )
            assert r_pub.status_code == 201
            pub_id = r_pub.json()["id"]
            assert r_pub.json()["status"] == "DRAFT"

            # 5. Publicar (mock static-sites-generator + GitHub Pages dispatch)
            fake_gen = {
                "page_id": "page-abc123",
                "document_id": pub_id,
                "slug": "hola-mundo",
                "status": "COMPLETED",
                "build_id": "bld-999",
                "output_url": "/api/v1/pages/page-abc123/content",
                "checksum_sha256": "deadbeef",
            }
            fake_gh = {"dispatched": True, "status": "DISPATCHED"}

            with (
                patch("app.api.routes.publications.compile_publication_page", new=AsyncMock(return_value=fake_gen)),
                patch("app.api.routes.publications.trigger_github_pages_deploy", new=AsyncMock(return_value=fake_gh)),
            ):
                r_publish = await client.post(f"/api/v1/publications/{pub_id}/publish", headers=headers, json={})
                assert r_publish.status_code == 200
                pub_data = r_publish.json()["publication"]
                assert pub_data["status"] == "PUBLISHED"
                assert pub_data["build_id"] == "bld-999"
                assert pub_data["github_dispatch_status"] == "DISPATCHED"

            # 6. Sincronizar métricas desde metrics-navigation hacia PostgreSQL
            fake_metrics = {
                "document_id": pub_id,
                "metric_reference_id": "metric-ref-123",
                "views_total": 1200,
                "unique_visitors": 850,
                "avg_dwell_time_sec": 180,
                "bounce_rate_bp": 3200,
                "conversion_rate_bp": 410,
                "ad_impressions": 2000,
                "post_lifecycle_stage": "CRECIMIENTO",
            }
            with patch("app.api.routes.metrics.fetch_document_metrics", new=AsyncMock(return_value=fake_metrics)):
                r_sync = await client.post(f"/api/v1/publications/{pub_id}/metrics/sync", headers=headers)
                assert r_sync.status_code == 200
                assert r_sync.json()["views_total"] == 1200

            r_summary = await client.get(f"/api/v1/sites/{site_id}/metrics/summary", headers=headers)
            assert r_summary.status_code == 200
            assert r_summary.json()["total_views"] == 1200
            assert r_summary.json()["published_publications"] == 1

            # 7. Crear sitio para HannaLanding y subir imagen + texto
            r_landing = await client.post(
                "/api/v1/sites",
                headers=headers,
                json={
                    "slug": "hanna-landing",
                    "name": "Hanna Landing Page",
                    "site_type": "LANDING_PAGE",
                    "engine_hint": "astro",
                    "github_owner": "HannaAguilarLopez253419",
                    "github_repo": "HannaLanding",
                    "github_branch": "main",
                },
            )
            assert r_landing.status_code == 201
            landing_id = r_landing.json()["id"]

            fake_commit = {"committed": True, "status": "COMMITTED", "path": "img/hero.png"}
            with patch("app.api.routes.media.commit_file_to_github", new=AsyncMock(return_value=fake_commit)):
                r_upload = await client.post(
                    "/api/v1/media/upload",
                    headers=headers,
                    data={"site_id": landing_id, "sync_to_github": "true", "github_folder": "img"},
                    files={"file": ("hero.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
                )
                assert r_upload.status_code == 201
                assert r_upload.json()["github_path"].startswith("img/")

            r_public = await client.get("/api/v1/public/sites/hanna-landing/content")
            assert r_public.status_code == 200
            assert len(r_public.json()["media"]) == 1

    asyncio.run(_run(), loop_factory=lambda: asyncio.SelectorEventLoop())
