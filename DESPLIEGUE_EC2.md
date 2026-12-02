# Guía de Despliegue y Actualización en AWS EC2 (`cms-api`)

Esta guía cubre la actualización de tu instancia **AWS EC2** existente (`https://micmsblog.duckdns.org`), el despliegue del panel de administración en **Vercel** y la resolución de problemas.

---

## Parte A. Actualizar la EC2 existente

### 1. Respaldar antes de tocar nada
Conéctate por SSH a tu EC2 y respalda la base de datos PostgreSQL, tus archivos de configuración y anota el commit actual:

```bash
cd ~/apps/cms-api
git rev-parse --short HEAD > ~/commit-anterior.txt
cat ~/commit-anterior.txt

docker exec cms-postgres pg_dump -U cms_user cms_db > ~/backup-$(date +%F).sql
cp .env ~/backup.env
cp deploy/nginx-cms.conf ~/backup-nginx-cms.conf
cp docker-compose.ec2.yml ~/backup-docker-compose.ec2.yml
```

### 2. Advertencia sobre HTTPS y `git pull`
Si tu HTTPS en la EC2 se configuró editando a mano `deploy/nginx-cms.conf` y `docker-compose.ec2.yml`, un `git pull` puede rechazar el pull o pisar cambios locales. Antes de actualizar, revisa:

```bash
git status
git diff
```

Si modificaste esos archivos en la EC2:
- Guarda el respaldo del paso 1.
- Tras hacer `git pull`, vuelve a activar en `docker-compose.ec2.yml` el volumen `- /etc/letsencrypt:/etc/letsencrypt:ro` dentro de `nginx` y descomenta el bloque `server { listen 443 ssl; ... }` en `deploy/nginx-cms.conf`.
- **Nunca uses `docker compose down -v`**, porque borra los volúmenes de PostgreSQL, Mongo, uploads y artefactos compilados.

### 3. Actualizar código y comparar variables nuevas
```bash
cd ~/apps/cms-api
git pull
diff <(cut -d= -f1 env.example | sort) <(cut -d= -f1 .env | sort)
```

Variables nuevas que debes agregar a `.env` si aún no están:
- `ADMIN_API_KEY`: clave privada para consultar GraphQL (`/v1/query`) en `metrics-navigation`.
- `IP_HASH_SALT`: salt privado para anonimizar IPs en `metrics-navigation`.
- `BOOTSTRAP_ON_START`: `true` en el primer arranque para dar de alta los sitios/canales desde `deploy/metrics-bootstrap.yaml`.
- `BEACON_KEY_LANDING` y `BEACON_KEY_BLOG`: claves públicas del beacon. **Formato exacto que exige `metrics-navigation`:** `pk_live_<48 caracteres hex>` (puedes generarlas con `echo "pk_live_$(openssl rand -hex 24)"`).
- `METRICS_CORS_ORIGINS`: origen de GitHub Pages (`https://hannaaguilarlopez253419.github.io`).
- `METRICS_CORS_ORIGIN_REGEX`: `https://.*\.github\.io`.

### 4. Levantar servicios y comprobar salud
En `~/apps`, las carpetas hermanas deben llamarse exactamente `cms-api`, `static-sites-generator` y `metrics-navigation`.

```bash
cd ~/apps/cms-api
docker compose -f docker-compose.ec2.yml up -d --build
curl -s https://micmsblog.duckdns.org/health
```

### 5. Tabla del `.env` de producción

| Variable | Descripción | Ejemplo | Obligatoria |
|---|---|---|---|
| `APP_ENV` | Activa validación estricta de `SECRET_KEY` | `production` | Sí |
| `SECRET_KEY` | Clave JWT (mínimo 32 caracteres) | *(salida de `openssl rand -hex 32`)* | Sí |
| `POSTGRES_USER` | Usuario de PostgreSQL | `cms_user` | Sí |
| `POSTGRES_PASSWORD` | Contraseña de PostgreSQL | *(clave segura)* | Sí |
| `POSTGRES_DB` | Base de datos PostgreSQL | `cms_db` | Sí |
| `PUBLIC_BASE_URL` | URL pública HTTPS de tu API | `https://micmsblog.duckdns.org` | Sí |
| `FRONTEND_ORIGINS` | Orígenes CORS de Vercel y local (sin `/` final) | `http://localhost:5173,https://tu-admin.vercel.app` | Sí |
| `ALLOW_REGISTRATION` | Bloquea registros tras el primer admin | `false` | Sí |
| `GITHUB_TOKEN` | Fine-grained token de GitHub | `github_pat_...` | Sí |
| `ADMIN_API_KEY` | Clave para GraphQL de `metrics-navigation` | *(salida de `openssl rand -hex 32`)* | Sí |
| `IP_HASH_SALT` | Salt para hashes de IP | *(salida de `openssl rand -hex 32`)* | Sí |
| `BOOTSTRAP_ON_START` | Ejecuta el alta automática de `metrics-bootstrap.yaml` | `true` | Sí |
| `BEACON_KEY_LANDING` | Clave pública de `HannaLanding` (`pk_live_` + 48 hex) | `pk_live_...` | Sí |
| `BEACON_KEY_BLOG` | Clave pública del blog (`pk_live_` + 48 hex) | `pk_live_...` | Sí |
| `METRICS_CORS_ORIGINS` | Orígenes permitidos para `beacon.js` | `https://hannaaguilarlopez253419.github.io` | Sí |

> **Token de GitHub (`GITHUB_TOKEN`):** crea un **Fine-grained personal access token** en GitHub con acceso únicamente a tus dos repositorios (el del blog y `HannaLanding`) y permiso **Contents: Read and write**.

### 6. HTTPS
En tu EC2 actual el HTTPS ya está configurado. Para una EC2 nueva:
- **Opción recomendada:** Cloudflare Proxy apuntando a tu Elastic IP (SSL Flexible/Full) sin editar archivos de Nginx.
- **Con Certbot:** primero levanta todo en HTTP (`80`), detén `nginx`, genera el certificado (`sudo certbot certonly --standalone -d api.tudominio.com`), activa `- /etc/letsencrypt:/etc/letsencrypt:ro` en `docker-compose.ec2.yml` y el bloque `443` en `deploy/nginx-cms.conf`, y vuelve a iniciar `nginx`.

### 7. Crear el primer usuario admin
Solo el primer usuario puede registrarse libremente; cualquier intento posterior devuelve `403` mientras `ALLOW_REGISTRATION=false`:

```bash
curl -X POST https://micmsblog.duckdns.org/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "tu-correo@ejemplo.com",
    "full_name": "Hanna Aguilar",
    "password": "TuPasswordSegura123"
  }'
```

### 8. Registrar los 2 sitios (Blog y Landing)
Usa el `access_token` del paso anterior. El blog **debe** usar `"engine_hint": "quarto"` porque los motores `astro` y `hugo` de `static-sites-generator` solo devuelven el markdown dentro de un `<pre>`. Los slugs deben ser válidos (minúsculas, números y guiones; sin nombres reservados como `data`, `img`, `admin`, `api`).

```bash
# 1. Blog (DEV_BLOG)
curl -X POST https://micmsblog.duckdns.org/api/v1/sites \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "slug": "mi-blog",
    "name": "Mi Blog",
    "site_type": "DEV_BLOG",
    "engine_hint": "quarto",
    "github_owner": "HannaAguilarLopez253419",
    "github_repo": "<TU_REPO_BLOG>",
    "github_branch": "main",
    "pages_url": "https://hannaaguilarlopez253419.github.io/<TU_REPO_BLOG>",
    "metrics_site_slug": "mi-blog",
    "metrics_public_key": "<BEACON_KEY_BLOG>"
  }'

# 2. Landing (LANDING_PAGE)
curl -X POST https://micmsblog.duckdns.org/api/v1/sites \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "slug": "hanna-landing",
    "name": "HannaLanding",
    "site_type": "LANDING_PAGE",
    "engine_hint": "quarto",
    "github_owner": "HannaAguilarLopez253419",
    "github_repo": "HannaLanding",
    "github_branch": "main",
    "pages_url": "https://hannaaguilarlopez253419.github.io/HannaLanding",
    "metrics_site_slug": "hanna-landing",
    "metrics_public_key": "<BEACON_KEY_LANDING>"
  }'
```

### 9. Activar GitHub Pages en los repositorios
En GitHub ve a **Settings → Pages** en el repositorio del blog y confirma lo mismo en `HannaLanding`:
- El repositorio debe ser **público**.
- **Source:** `Deploy from a branch`.
- **Branch:** `main` / `/ (root)`.

### 10. Pegar a mano el beacon en `HannaLanding`
En `HannaLanding`, el archivo `index.html` raíz solo redirige a `html/index.html`. Pega este `<script>` justo antes de `</body>` dentro de **`html/index.html`**:

```html
<script defer src="https://micmsblog.duckdns.org/v1/beacon.js" data-key="<BEACON_KEY_LANDING>" data-site="hanna-landing"></script>
```

### 11. Desplegar el panel de administración en Vercel
Sigue la **Parte B** de esta guía.

### 12. Prueba de punta a punta
1. Inicia sesión en el panel admin de Vercel.
2. Crea una entrada en **Mi Blog**, agrega bloques e imagen y pulsa **Publicar**.
3. Abre la portada del blog y la URL `{slug}/` en GitHub Pages: confirma que se ven con el nav, estilo y footer del blog.
4. Revisa en la EC2 que llegó el evento de visita (`POST /v1/collect` con `202`):
   ```bash
   cd ~/apps/cms-api
   docker compose -f docker-compose.ec2.yml logs --tail=40 metrics-navigation
   ```
   y pulsa **Actualizar métricas** en **Estadísticas** del admin.
5. Crea y publica una entrada en **HannaLanding**: confirma que se actualiza `data/cms-content.json` en el repo sin sobrescribir su `index.html`.

---

## Parte B. Desplegar el panel de administración (React + Vite) en Vercel

1. Sube el proyecto `cms-admin` a un repositorio de GitHub (confirma que `.env`, `node_modules` y `dist` estén en `.gitignore`).
2. En Vercel, ve a **Add New → Project**, importa el repositorio y verifica:
   - **Framework Preset:** `Vite`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
   - El archivo `vercel.json` debe estar en la raíz con `{"rewrites":[{"source":"/(.*)","destination":"/index.html"}]}`.
3. En **Settings → Environment Variables**, agrega:
   - `VITE_API_URL=https://micmsblog.duckdns.org/api/v1` (con `/api/v1` y sin `/` final).
   - *(Las variables `VITE_*` se incrustan al construir: si las cambias después, haz **Deployments → ⋯ → Redeploy** sin caché).*
4. La API debe responder por **HTTPS** (de lo contrario el navegador bloqueará las peticiones por Mixed Content).
5. En la EC2, dentro de `~/apps/cms-api/.env`, coloca en `FRONTEND_ORIGINS` la URL exacta de producción de Vercel **sin `/` final** más `http://localhost:5173`, separadas por coma y sin espacios:
   ```dotenv
   FRONTEND_ORIGINS=http://localhost:5173,https://tu-admin.vercel.app
   ```
   y recrea el contenedor de `cms-api`:
   ```bash
   cd ~/apps/cms-api
   docker compose -f docker-compose.ec2.yml up -d --force-recreate cms-api
   ```

---

## Parte C. Si algo falla

| Síntoma | Causa probable | Cómo diagnosticar y corregir |
|---|---|---|
| Error CORS / `Failed to fetch` | Falta la URL de Vercel en `FRONTEND_ORIGINS` o `VITE_API_URL` está mal. | Revisa la consola del navegador (`Network`), verifica `FRONTEND_ORIGINS` en `.env` y ejecuta `docker compose -f docker-compose.ec2.yml up -d --force-recreate cms-api`. |
| Mixed Content en el navegador | `VITE_API_URL` apunta a `http://` en lugar de `https://`. | Usa `https://micmsblog.duckdns.org/api/v1` y haz Redeploy sin caché en Vercel. |
| `502` al publicar (GitHub) | `GITHUB_TOKEN` vacío, expirado o sin permiso `Contents: Read and write`. | Revisa `docker compose -f docker-compose.ec2.yml logs --tail=50 cms-api` y regenera el token sobre ambos repositorios. |
| `502` del generador | `static-sites-generator` caído o sin responder. | Revisa `docker compose -f docker-compose.ec2.yml logs --tail=50 static-sites-generator` y `docker compose -f docker-compose.ec2.yml ps`. |
| GitHub Pages no muestra cambios | Caché de GitHub Pages (~1 minuto tras el commit). | Espera 60 segundos y recarga con `Ctrl+Shift+R`; confirma el commit en GitHub. |
| El post del blog se ve como código `<pre>` | El sitio tiene `engine_hint` distinto de `quarto`. | Cambia `engine_hint` a `quarto` desde el Dashboard del admin o con `PATCH /sites/{id}` y republica. |

### Si el HTTPS se cae tras un `git pull`
Restaura tus archivos respaldados en el Paso 1 de la Parte A y reinicia `nginx`:
```bash
cd ~/apps/cms-api
cp ~/backup-nginx-cms.conf deploy/nginx-cms.conf
cp ~/backup-docker-compose.ec2.yml docker-compose.ec2.yml
docker compose -f docker-compose.ec2.yml up -d --force-recreate nginx
```

### Cómo volver atrás
```bash
cd ~/apps/cms-api
git checkout $(cat ~/commit-anterior.txt)
cp ~/backup.env .env
docker compose -f docker-compose.ec2.yml up -d --build
# Si necesitas restaurar la base de datos:
cat ~/backup-FECHA.sql | docker exec -i cms-postgres psql -U cms_user -d cms_db
```
