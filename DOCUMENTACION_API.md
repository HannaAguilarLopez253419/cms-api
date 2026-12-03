# Documentación de `cms-api`

API REST del CMS Headless construida con **FastAPI + PostgreSQL**, conectada con `static-sites-generator` (Quarto), `metrics-navigation` (GraphQL/Beacon) y GitHub Pages.

- **URL base en producción:** `https://micmsblog.duckdns.org/api/v1`
- **Documentación interactiva (Swagger UI):** `https://micmsblog.duckdns.org/docs`
- **Salud del servicio:** `GET https://micmsblog.duckdns.org/health`

---

## 1. Autenticación (`/api/v1/auth`)

Todos los endpoints privados requieren cabecera `Authorization: Bearer <access_token>`.

| Método | Ruta | Auth | Descripción |
| --- | --- | --- | --- |
| `POST` | `/auth/register` | Pública (solo primer usuario; luego requiere `ALLOW_REGISTRATION=true`) | Registra un usuario y devuelve `TokenResponse`. |
| `POST` | `/auth/login` | Pública (`application/x-www-form-urlencoded`) | Inicia sesión con `username` (email) y `password`. Devuelve `access_token`, `token_type` y `user`. |
| `GET` | `/auth/me` | Bearer | Devuelve el perfil del usuario autenticado (`UserResponse`). |

Ejemplo de inicio de sesión:

```bash
curl -X POST https://micmsblog.duckdns.org/api/v1/auth/login \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "username=admin@example.com&password=TU_PASSWORD"
```

---

## 2. Sitios (`/api/v1/sites`)

Administra los sitios conectados al CMS (`DEV_BLOG` y `LANDING_PAGE`).

| Método | Ruta | Auth | Descripción |
| --- | --- | --- | --- |
| `GET` | `/sites` | Bearer | Lista todos los sitios registrados. |
| `POST` | `/sites` | Bearer | Crea un sitio (`name`, `slug`, `site_type`, `engine_hint`, `github_owner`, `github_repo`, `github_branch`, `pages_url`, `metrics_site_slug`, `metrics_public_key`). |
| `GET` | `/sites/{site_id}` | Bearer | Obtiene un sitio por su `id`. |
| `PATCH` | `/sites/{site_id}` | Bearer | Actualiza configuración de un sitio existente. |
| `DELETE` | `/sites/{site_id}` | Bearer | Elimina un sitio. |

---

## 3. Publicaciones (`/api/v1/publications`)

Gestiona artículos del blog (`DEV_BLOG`) y secciones de la landing (`LANDING_PAGE`).

| Método | Ruta | Auth | Descripción |
| --- | --- | --- | --- |
| `GET` | `/publications` | Bearer | Lista publicaciones. Filtros opcionales: `?site_id=...&status=DRAFT\|PUBLISHED\|ARCHIVED`. |
| `POST` | `/publications` | Bearer | Crea una nueva publicación en borrador (`DRAFT`). |
| `GET` | `/publications/{pub_id}` | Bearer | Obtiene el detalle completo de una publicación (incluyendo `canvas_blocks` y `metadata_values`). |
| `PATCH` | `/publications/{pub_id}` | Bearer | Actualiza título, resumen, slug (si no está publicada), bloques, metadatos o estado. Al pasar de `PUBLISHED` a `DRAFT`/`ARCHIVED`, limpia GitHub Pages. |
| `DELETE` | `/publications/{pub_id}` | Bearer | Elimina la publicación (y la retira de GitHub si estaba publicada). |
| `POST` | `/publications/{pub_id}/publish` | Bearer | Publica la entrada en GitHub Pages y actualiza `data/cms-content.json`. |

### Bloques soportados en `canvas_blocks`
- `HEADING`: `{ "level": 2, "text": "..." }`
- `PARAGRAPH`: `{ "text": "..." }`
- `CODE`: `{ "language": "python", "code": "..." }`
- `IMAGE`: `{ "url": "https://...", "caption": "..." }`
- `QUOTE`: `{ "text": "...", "author": "..." }`
- `SECTION`: `{ "title": "...", "text": "..." }`

### Flujo de `POST /publications/{pub_id}/publish`
- **`DEV_BLOG`:** compila con `static-sites-generator` (Quarto) → decora el HTML con [post_decorator.py](file:///C:/Users/hanna/.gemini/antigravity/scratch/cms-api/app/services/post_decorator.py) (CSS, nav, footer y tema) → inyecta `beacon.js` → sube `{slug}/index.html` y `data/cms-content.json` al repo en GitHub.
- **`LANDING_PAGE`:** omite Quarto y sube únicamente `data/cms-content.json` al repo de la landing.
- Si falta `GITHUB_TOKEN` o falla GitHub/el generador, devuelve `502 Bad Gateway` sin marcar la entrada como `PUBLISHED`.

---

## 4. Medios (`/api/v1/media`)

Subida y listado de imágenes con validación de magic bytes (PNG, JPEG, WebP, GIF; SVG restringido a `admin`).

| Método | Ruta | Auth | Descripción |
| --- | --- | --- | --- |
| `GET` | `/media` | Bearer | Lista medios subidos. Filtro opcional: `?site_id=...`. |
| `POST` | `/media/upload` | Bearer (`multipart/form-data`) | Sube `file`, opcionalmente con `site_id`, `sync_to_github=true` y `github_folder=img`. Devuelve `public_url` y `github_path`. |
| `DELETE` | `/media/{media_id}` | Bearer | Elimina el registro del archivo. |

---

## 5. Métricas (`/api/v1`)

Integración con `metrics-navigation` vía GraphQL (`/v1/query`).

| Método | Ruta | Auth | Descripción |
| --- | --- | --- | --- |
| `GET` | `/publications/{pub_id}/metrics` | Bearer | Lista snapshots guardados de una publicación. Con `?refresh=true`, consulta `metrics-navigation` antes de responder. |
| `POST` | `/publications/{pub_id}/metrics/sync` | Bearer | Fuerza la sincronización de métricas de una publicación y guarda un nuevo `MetricSnapshot`. |
| `GET` | `/sites/{site_id}/metrics/summary` | Bearer | Devuelve el resumen agregado (`total_publications`, `published_publications`, `total_views`, `total_unique_visitors`). |

---

## 6. Contenido Público y Salud

| Método | Ruta | Auth | Descripción |
| --- | --- | --- | --- |
| `GET` | `/api/v1/public/sites/{site_slug}/content` | Pública | Devuelve el JSON público del sitio con todas sus publicaciones `PUBLISHED`. |
| `GET` | `/health` | Pública | Verifica que `cms-api` esté en línea (`{"status":"ok",...}`). |

---

## 7. Códigos de error frecuentes

- **`401 Unauthorized`:** token JWT faltante, inválido o expirado.
- **`403 Forbidden`:** usuario sin permisos suficientes.
- **`404 Not Found`:** recurso (`site_id`, `pub_id`, `media_id`) inexistente.
- **`422 Unprocessable Entity`:** error de validación (por ejemplo slug inválido o bloque no permitido).
- **`502 Bad Gateway`:** fallo al comunicarse con GitHub, `static-sites-generator` o `metrics-navigation`.
