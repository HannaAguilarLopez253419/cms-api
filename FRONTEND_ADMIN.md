# Contrato de API para el Frontend del Admin (`cms-api`)

Base URL en producción: `https://api.tudominio.com/api/v1` (o `https://micmsblog.duckdns.org/api/v1`).

Todas las rutas protegidas requieren el encabezado:
```http
Authorization: Bearer <access_token>
```

Formato estándar de error:
```json
{ "detail": "Descripción del error" }
```

---

## 1. Autenticación

| Método | Ruta | Body / Params | Respuesta |
|---|---|---|---|
| `POST` | `/auth/register` | JSON `{ "email", "full_name", "password" }` | `201` `{ "access_token", "token_type", "user" }` (solo el primer usuario o si `ALLOW_REGISTRATION=true`; si no, `403`) |
| `POST` | `/auth/login` | `application/x-www-form-urlencoded`: `username` (correo) y `password` | `200` `{ "access_token", "token_type", "user" }` |
| `GET` | `/auth/me` | — | `200` `UserResponse` |

### Ejemplo de login en JavaScript
```js
const form = new URLSearchParams();
form.append("username", email);
form.append("password", password);

const res = await fetch(`${API_URL}/auth/login`, {
  method: "POST",
  headers: { "Content-Type": "application/x-www-form-urlencoded" },
  body: form,
});
if (!res.ok) {
  const err = await res.json();
  throw new Error(err.detail);
}
const { access_token, user } = await res.json();
```

---

## 2. Sitios (Blog y Landing)

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/sites` | Lista los sitios registrados |
| `POST` | `/sites` | Crea un sitio (`slug`: patrón `^[a-z0-9]+(-[a-z0-9]+)*$` sin nombres reservados como `data`/`img`/`admin`, si no `422`; `name`, `site_type`: `DEV_BLOG` \| `LANDING_PAGE`, `engine_hint`: `astro` \| `hugo` \| `quarto`, `github_owner`, `github_repo`, `github_branch`, `pages_url`, `metrics_site_slug`, `metrics_public_key`) |
| `GET` | `/sites/{site_id}` | Obtiene un sitio |
| `PATCH` | `/sites/{site_id}` | Actualiza conexión o `engine_hint` |
| `DELETE` | `/sites/{site_id}` | Elimina un sitio (requiere `role == "admin"`) |

---

## 3. Publicaciones y Publicación a GitHub Pages

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/publications` | Lista publicaciones (filtros opcionales `?site_id=...&status=...`) |
| `POST` | `/publications` | Crea publicación con `site_id`, `slug` (misma validación `422` que en sitios), `title`, `summary`, `content_type`, `canvas_blocks` (ver formatos abajo), `metadata_values` |
| `GET` | `/publications/{pub_id}` | Obtiene una publicación |
| `PATCH` | `/publications/{pub_id}` | Actualiza borrador/publicación; si pasa de `PUBLISHED` a `DRAFT`/`ARCHIVED`, sincroniza y limpia en GitHub Pages |
| `DELETE` | `/publications/{pub_id}` | Elimina publicación y limpia su contenido en GitHub Pages |
| `POST` | `/publications/{pub_id}/publish` | Para `DEV_BLOG` compila con `static-sites-generator`, inyecta beacon y sube `{slug}/index.html` + `data/cms-content.json`. Para `LANDING_PAGE` **no** llama al generador (`generator_result` viene `{}` o `null`) y solo sube `data/cms-content.json`. `github_content_path` debe cumplir `^data/[a-z0-9._-]+\.json$` (`422` si no). Si falta `GITHUB_TOKEN` o falla GitHub/generador devuelve `502` y no marca `PUBLISHED` |

### Bloques válidos (`canvas_blocks`)
`block_type` se normaliza a mayúsculas y solo acepta estos 6 tipos (cualquier otro responde `422`):

| `block_type` | `content_payload` esperado |
|---|---|
| `HEADING` | `{"level": 1..6, "text": "Subtítulo"}` |
| `PARAGRAPH` | `{"text": "Texto del párrafo..."}` |
| `CODE` | `{"language": "python", "code": "print('hola')"}` |
| `IMAGE` | `{"url": "https://...", "caption": "Pie de foto"}` |
| `QUOTE` | `{"text": "Cita...", "author": "Autor opcional"}` |
| `SECTION` | `{"title": "Título de sección", "text": "Contenido opcional"}` |

### Opciones de `metadata_values`
- `theme`: tema HTML de Quarto (ej. `"cosmo"`, `"journal"`, `"litera"`).
- `toc`: `true` o `false` para mostrar tabla de contenidos.
- `author`: nombre del autor de la publicación.

---

## 4. Imágenes (Galería)

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/media` | Lista imágenes subidas (filtro opcional `?site_id=...`) |
| `POST` | `/media/upload` | `multipart/form-data` con `file` (máx. 10 MB; PNG, JPG, WEBP, GIF validados por firma real; SVG solo `admin`), `site_id`, `sync_to_github` (`true`/`false`), `github_folder` (ej. `"img"`, solo letras/números/guiones/`/` internos, si no `422`) |
| `DELETE` | `/media/{media_id}` | Elimina una imagen |

---

## 5. Métricas

| Método | Ruta | Descripción |
|---|---|---|
| `GET` | `/sites/{site_id}/metrics/summary` | Resumen del sitio (`total_publications`, `published_publications`, `total_views`, `total_unique_visitors`, `total_ad_impressions`) |
| `GET` | `/publications/{pub_id}/metrics` | Historial de snapshots de la publicación (`?refresh=true` consulta GraphQL real en `metrics-navigation`; si falla devuelve `502`) |
| `POST` | `/publications/{pub_id}/metrics/sync` | Fuerza sincronización de métricas reales desde GraphQL de `metrics-navigation` (devuelve `502` si no hay `ADMIN_API_KEY` o falla la consulta) |

---

## 6. Consumo público por Blog y Landing (`GET /public/sites/{slug}/content`)

La landing (`HannaLanding`) y el blog pueden consumir `GET /api/v1/public/sites/{slug}/content` o leer el archivo estático `data/cms-content.json` que `cms-api` sube al repositorio en cada publicación, el cual contiene:
- `site`: `{ slug, name, site_type, pages_url }`
- `publications`: arreglo de todas las publicaciones `PUBLISHED` del sitio
- `media`: arreglo de imágenes asociadas al sitio
