import asyncio
import json
import os
from unittest.mock import AsyncMock, patch

os.environ["DATABASE_URL"] = "sqlite:///./test_cms.db"
os.environ["SECRET_KEY"] = "test-secret-key-32-characters-minimum"
os.environ["ALLOW_REGISTRATION"] = "false"

import httpx

from app.api.routes.publications import inject_beacon_script
from app.core.config import get_settings
from app.core.database import Base, engine
from app.main import app
from app.models import Site
from app.services.metrics_client import MetricsServiceError, build_publication_route
from app.services.post_decorator import decorate_post_html
from app.services.static_generator import StaticGeneratorError


def setup_module():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


def teardown_module():
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    if os.path.exists("test_cms.db"):
        os.remove("test_cms.db")


def test_beacon_injection_and_route_helpers():
    site = Site(
        slug="mi-blog",
        name="Mi Blog",
        site_type="DEV_BLOG",
        metrics_site_slug="mi-blog",
        metrics_public_key="pk_live_1234567890",
    )
    html = b"<html><body><h1>Hola</h1></body></html>"
    injected = inject_beacon_script(html, site, "https://api.example.com")
    text = injected.decode("utf-8")
    assert text.count("/v1/beacon.js") == 1
    assert 'data-key="pk_live_1234567890"' in text
    assert 'data-site="mi-blog"' in text
    assert text.index("/v1/beacon.js") < text.index("</body>")

    # Si ya existe /v1/beacon.js, no duplica
    injected_twice = inject_beacon_script(injected, site, "https://api.example.com")
    assert injected_twice.decode("utf-8").count("/v1/beacon.js") == 1

    # Cálculo de ruta real desde pages_url (sin diagonal final, igual que normalizar_ruta en metrics-navigation)
    assert build_publication_route("https://usuario.github.io/mi-blog/", "DEV_BLOG", "post-1") == "/mi-blog/post-1"
    assert build_publication_route("https://usuario.github.io/", "DEV_BLOG", "post-1") == "/post-1"
    assert build_publication_route("https://usuario.github.io/HannaLanding", "LANDING_PAGE", "hero") == "/HannaLanding"


def test_post_decorator_idempotent_and_safe():
    site = Site(slug="mi-blog", name='Blog <Hanna>', site_type="DEV_BLOG")
    raw = "<html><head></head><body><article>Contenido</article></body></html>"

    once = decorate_post_html(raw, site, "https://hanna.github.io/HannaLanding/")
    assert once.count("data-cms-post-css") == 1
    assert once.count("data-cms-nav") == 1
    assert once.count("data-cms-footer") == 1
    assert "Blog &lt;Hanna&gt;" in once
    assert "Landing</a>" in once

    # Idempotente al republicar
    twice = decorate_post_html(once, site, "https://hanna.github.io/HannaLanding/")
    assert twice.count("data-cms-post-css") == 1
    assert twice.count("data-cms-nav") == 1
    assert twice.count("data-cms-footer") == 1

    # Omite Landing si no hay landing_url y tolera HTML incompleto
    incomplete = "<article>Solo cuerpo</article>"
    no_landing = decorate_post_html(incomplete, site, None)
    assert "data-cms-post-css" in no_landing
    assert "data-cms-nav" in no_landing
    assert "data-cms-footer" in no_landing
    assert "Landing</a>" not in no_landing
    assert "Visita mi landing" not in no_landing


def test_cms_api_end_to_end():
    async def _run():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Registro del primer usuario (admin) y bloqueo del segundo (403)
            r = await client.post(
                "/api/v1/auth/register",
                json={"email": "admin@example.com", "full_name": "Admin", "password": "password123"},
            )
            assert r.status_code == 201
            token = r.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            r2 = await client.post(
                "/api/v1/auth/register",
                json={"email": "otro@example.com", "full_name": "Otro", "password": "password123"},
            )
            assert r2.status_code == 403

            # 2. Validación de slugs inválidos y reservados (422)
            for bad_slug in ["../hack", "con/barra", ".oculto", "data", "img", "admin"]:
                r_bad = await client.post(
                    "/api/v1/sites",
                    headers=headers,
                    json={"slug": bad_slug, "name": "Bad", "site_type": "DEV_BLOG"},
                )
                assert r_bad.status_code == 422

            # 3. Crear sitios (Blog y Landing)
            r_blog = await client.post(
                "/api/v1/sites",
                headers=headers,
                json={
                    "slug": "mi-blog",
                    "name": "Mi Blog",
                    "site_type": "DEV_BLOG",
                    "engine_hint": "astro",
                    "github_owner": "usuario",
                    "github_repo": "blog-repo",
                    "pages_url": "https://usuario.github.io/blog-repo",
                    "metrics_public_key": "pk_live_abc123",
                },
            )
            assert r_blog.status_code == 201
            blog_id = r_blog.json()["id"]

            r_landing = await client.post(
                "/api/v1/sites",
                headers=headers,
                json={
                    "slug": "hanna-landing",
                    "name": "HannaLanding",
                    "site_type": "LANDING_PAGE",
                    "engine_hint": "astro",
                    "github_owner": "HannaAguilarLopez253419",
                    "github_repo": "HannaLanding",
                    "pages_url": "https://hannaaguilarlopez253419.github.io/HannaLanding",
                },
            )
            assert r_landing.status_code == 201
            landing_id = r_landing.json()["id"]

            # 4. Validación de block_type (rechaza 'markdown' con 422 y normaliza minúsculas)
            r_bad_block = await client.post(
                "/api/v1/publications",
                headers=headers,
                json={
                    "site_id": blog_id,
                    "slug": "bloque-invalido",
                    "title": "Bloque inválido",
                    "canvas_blocks": [{"block_type": "markdown", "order_index": 0, "content_payload": {"text": "x"}}],
                },
            )
            assert r_bad_block.status_code == 422

            # Publicar con GITHUB_TOKEN vacío -> 502 y no queda PUBLISHED
            r_post = await client.post(
                "/api/v1/publications",
                headers=headers,
                json={
                    "site_id": blog_id,
                    "slug": "primer-post",
                    "title": "Primer Post",
                    "canvas_blocks": [{"block_type": "paragraph", "order_index": 0, "content_payload": {"text": "Hola"}}],
                },
            )
            assert r_post.status_code == 201
            assert r_post.json()["canvas_blocks"][0]["block_type"] == "PARAGRAPH"
            post_id = r_post.json()["id"]

            fake_gen = {
                "page_id": "page-1",
                "status": "COMPLETED",
                "build_id": "bld-1",
                "output_url": "/api/v1/pages/page-1/content",
                "checksum_sha256": "abc",
            }
            get_settings().github_token = ""
            with (
                patch("app.api.routes.publications.compile_publication_page", new=AsyncMock(return_value=fake_gen)),
                patch("app.api.routes.publications.fetch_compiled_html", new=AsyncMock(return_value=b"<html><body><h1>Post</h1></body></html>")),
            ):
                r_no_tok = await client.post(f"/api/v1/publications/{post_id}/publish", headers=headers, json={})
                assert r_no_tok.status_code == 502
            assert (await client.get(f"/api/v1/publications/{post_id}", headers=headers)).json()["status"] == "DRAFT"

            # 5. github_content_path fuera de data/ -> 422
            r_bad_path = await client.post(
                f"/api/v1/publications/{post_id}/publish",
                headers=headers,
                json={"github_content_path": "index.html"},
            )
            assert r_bad_path.status_code == 422

            # 6. Publicar post del blog con éxito: sube {slug}/index.html (con beacon) y data/cms-content.json
            committed_files = []

            async def fake_commit(site, file_path, content_bytes, commit_message):
                committed_files.append((site.slug, file_path, content_bytes))
                return {"committed": True, "status": "COMMITTED", "path": file_path}

            with (
                patch("app.api.routes.publications.compile_publication_page", new=AsyncMock(return_value=fake_gen)),
                patch("app.api.routes.publications.fetch_compiled_html", new=AsyncMock(return_value=b"<html><body><h1>Post</h1></body></html>")),
                patch("app.api.routes.publications.commit_file_to_github", side_effect=fake_commit),
            ):
                r_pub = await client.post(f"/api/v1/publications/{post_id}/publish", headers=headers, json={})
                assert r_pub.status_code == 200
                assert r_pub.json()["public_url"] == "https://usuario.github.io/blog-repo/primer-post/"
                html_entry = next(c for (_, p, c) in committed_files if p == "primer-post/index.html")
                assert b"/v1/beacon.js" in html_entry
                assert any(p == "data/cms-content.json" for (_, p, _) in committed_files)

            # 7. Publicar landing con el generador caído -> 200 (no usa static-sites-generator)
            committed_files.clear()
            r_l1 = await client.post(
                "/api/v1/publications",
                headers=headers,
                json={"site_id": landing_id, "slug": "hero", "title": "Hero"},
            )
            l1_id = r_l1.json()["id"]
            with (
                patch(
                    "app.api.routes.publications.compile_publication_page",
                    new=AsyncMock(side_effect=StaticGeneratorError("Generador caído")),
                ),
                patch("app.api.routes.publications.commit_file_to_github", side_effect=fake_commit),
            ):
                r_land_pub = await client.post(f"/api/v1/publications/{l1_id}/publish", headers=headers, json={})
                assert r_land_pub.status_code == 200
                assert r_land_pub.json()["generator_result"] == {}
                assert committed_files[0][1] == "data/cms-content.json"

            # 8. Despublicar post del blog: limpia {slug}/index.html
            deleted_files = []

            async def fake_delete(site, file_path, commit_message):
                deleted_files.append(file_path)
                return {"deleted": True, "status": "DELETED"}

            with (
                patch("app.api.routes.publications.delete_file_from_github", side_effect=fake_delete),
                patch("app.api.routes.publications.commit_file_to_github", side_effect=fake_commit),
            ):
                r_unpub = await client.patch(
                    f"/api/v1/publications/{post_id}",
                    headers=headers,
                    json={"status": "DRAFT"},
                )
                assert r_unpub.status_code == 200
                assert "primer-post/index.html" in deleted_files

            # 9. Métricas sin fallback: cuando GraphQL falla -> 502 en sync
            with patch(
                "app.api.routes.metrics.fetch_document_metrics",
                new=AsyncMock(side_effect=MetricsServiceError("GraphQL no disponible")),
            ):
                r_met_err = await client.post(f"/api/v1/publications/{l1_id}/metrics/sync", headers=headers)
                assert r_met_err.status_code == 502

            # 10. Métricas con refresh=true exitoso
            fake_metrics = {
                "document_id": l1_id,
                "metric_reference_id": "gql-1",
                "views_total": 42,
                "unique_visitors": 30,
                "avg_dwell_time_sec": 0,
                "bounce_rate_bp": 0,
                "conversion_rate_bp": 0,
                "ad_impressions": 0,
                "post_lifecycle_stage": "ACTIVO",
            }
            with patch("app.api.routes.metrics.fetch_document_metrics", new=AsyncMock(return_value=fake_metrics)):
                r_met = await client.get(f"/api/v1/publications/{l1_id}/metrics?refresh=true", headers=headers)
                assert r_met.status_code == 200
                assert r_met.json()[0]["views_total"] == 42

            # 11. Validación de magic bytes al subir imagen falsa
            r_bad_img = await client.post(
                "/api/v1/media/upload",
                headers=headers,
                files={"file": ("fake.png", b"no-es-un-png-real", "image/png")},
            )
            assert r_bad_img.status_code == 400

    asyncio.run(_run())
