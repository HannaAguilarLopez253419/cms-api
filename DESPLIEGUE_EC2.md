# Guía de Despliegue en AWS EC2 (`cms-api` + Servicios Externos)

Esta guía explica paso a paso cómo desplegar todo el backend en **una sola instancia AWS EC2** copiando los repositorios y sin editar código.

---

## 1. Requisitos previos

- Cuenta de AWS.
- Un dominio o subdominio (ejemplo: `api.midominio.com`).
- Tu repositorio de `cms-api` subido a GitHub.
- URLs de los repositorios externos (del profesor, **no se modifican**):
  - `https://github.com/C1-2026-UPCHIAPAS-Aplicaciones-Web/static-sites-generator.git`
  - `https://github.com/C1-2026-UPCHIAPAS-Aplicaciones-Web/metrics-navigation.git`

---

## 2. Crear la instancia EC2 y apuntar el DNS

1. En la consola de AWS EC2, crea una instancia:
   - **SO**: Ubuntu Server 24.04 LTS
   - **Tipo**: `t3.small` o superior (2 vCPU, 2 GB RAM)
   - **Disco**: al menos 20 GB gp3
2. Configura el **Security Group** abriendo únicamente:
   - `22` (SSH): **Solo tu IP**
   - `80` (HTTP): `0.0.0.0/0`
   - `443` (HTTPS): `0.0.0.0/0`
3. Asigna una **Elastic IP** a la instancia para que su IP pública no cambie al reiniciar.
4. En tu proveedor DNS (DuckDNS, Cloudflare, Route53, etc.), crea un registro **A** de `api.midominio.com` apuntando a esa Elastic IP.

---

## 3. Instalar Docker y Docker Compose en Ubuntu

Conéctate por SSH a la EC2 y ejecuta:

```bash
sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
sudo usermod -aG docker $USER
```

Cierra sesión (`exit`) y vuelve a entrar por SSH para aplicar el grupo `docker`. Verifica con:

```bash
docker compose version
```

---

## 4. Clonar los 3 repositorios en `~/apps`

```bash
mkdir -p ~/apps && cd ~/apps
git clone https://github.com/C1-2026-UPCHIAPAS-Aplicaciones-Web/static-sites-generator.git
git clone https://github.com/C1-2026-UPCHIAPAS-Aplicaciones-Web/metrics-navigation.git
git clone https://github.com/<TU_USUARIO>/<TU_REPO_CMS_API>.git cms-api
```

> Si algún repositorio es privado, usa una **Deploy Key** (`ssh-keygen -t ed25519` y agrégala en GitHub → Settings → Deploy keys) o clona usando un Personal Access Token (`https://<TOKEN>@github.com/...`).

---

## 5. Configurar variables de entorno (`.env`)

Entra a `cms-api` y crea `.env` desde `env.example`:

```bash
cd ~/apps/cms-api
cp env.example .env
```

Genera claves seguras con:

```bash
openssl rand -hex 32
# Para BEACON_KEY_LANDING y BEACON_KEY_BLOG (formato pk_live_<48 hex>):
echo "pk_live_$(openssl rand -hex 24)"
```

Edita `.env` (`nano .env`) siguiendo esta tabla:

| Variable | Qué es | Ejemplo | Obligatoria |
|---|---|---|---|
| `APP_ENV` | Entorno (`production` activa validación estricta de `SECRET_KEY`) | `production` | Sí |
| `SECRET_KEY` | Clave para firmar tokens JWT (mínimo 32 caracteres) | *(salida de `openssl rand -hex 32`)* | Sí |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Duración de sesión JWT en minutos | `1440` | No |
| `ALLOW_REGISTRATION` | Permite crear cuentas adicionales tras el primer admin | `false` | Sí |
| `POSTGRES_USER` | Usuario de PostgreSQL | `cms_user` | Sí |
| `POSTGRES_PASSWORD` | Contraseña de PostgreSQL | *(clave segura)* | Sí |
| `POSTGRES_DB` | Nombre de la base de datos | `cms_db` | Sí |
| `PUBLIC_BASE_URL` | URL pública HTTPS de tu API (para rutas de imágenes y beacon) | `https://api.midominio.com` | Sí |
| `FRONTEND_ORIGINS` | Orígenes permitidos por CORS separados por coma, sin `/` final | `http://localhost:3000,https://mi-admin.vercel.app` | Sí |
| `GITHUB_TOKEN` | Fine-grained token de GitHub para publicar en tus repos | `github_pat_...` | Sí |
| `ADMIN_API_KEY` | Clave privada para consultar GraphQL de `metrics-navigation` | *(salida de `openssl rand -hex 32`)* | Sí |
| `IP_HASH_SALT` | Salt privado para anonimizar IPs en `metrics-navigation` | *(salida de `openssl rand -hex 32`)* | Sí |
| `BOOTSTRAP_ON_START` | Crea sitios/canales desde `deploy/metrics-bootstrap.yaml` al iniciar | `true` | Sí |
| `BEACON_KEY_LANDING` | Clave pública del beacon para `HannaLanding` | `pk_live_<48 hex>` | Sí |
| `BEACON_KEY_BLOG` | Clave pública del beacon para el blog | `pk_live_<48 hex>` | Sí |
| `METRICS_CORS_ORIGINS` | Orígenes permitidos para beacons en métricas | `https://hannaaguilarlopez253419.github.io` | Sí |
| `METRICS_CORS_ORIGIN_REGEX` | Regex de orígenes para GitHub Pages | `https://.*\.github\.io` | No |

---

## 6. Crear el Token de GitHub

1. En GitHub ve a **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. En **Repository access**, selecciona **Only select repositories** y marca únicamente tus dos repositorios: el del **blog** y **`HannaLanding`**.
3. En **Permissions → Repository permissions**, otorga **Contents: Read and write**.
4. Copia el token generado en `GITHUB_TOKEN` dentro de `.env`.

---

## 7. Levantar todo el ecosistema

```bash
cd ~/apps/cms-api
docker compose -f docker-compose.ec2.yml up -d --build
```

Verifica el estado y salud de los servicios:

```bash
docker compose -f docker-compose.ec2.yml ps
curl http://localhost/health
docker compose -f docker-compose.ec2.yml logs -f cms-api
```

> Solo los puertos `80` y `443` de Nginx quedan expuestos al exterior; `cms-api` (8080), `static-sites-generator` (8001) y `metrics-navigation` (8000) solo se comunican internamente.

---

## 8. Configurar HTTPS

Vercel exige que la API responda por HTTPS.

### Opción A (Recomendada): Cloudflare Proxy (sin editar archivos)
1. En Cloudflare, apunta el registro **A** de `api.midominio.com` a tu Elastic IP con el proxy naranja activado.
2. En **SSL/TLS**, selecciona **Flexible** (Cloudflare termina HTTPS y se comunica por el puerto 80 de Nginx sin que tengas que tocar certificados en la EC2).

### Opción B: Certbot (Let's Encrypt) directo en la EC2
Sigue este orden exacto:
1. Primero levanta todo en **HTTP** (`docker compose -f docker-compose.ec2.yml up -d --build`) y confirma que `http://api.midominio.com/health` responde.
2. Detén Nginx temporalmente y obtén el certificado:
   ```bash
   sudo apt install -y certbot
   docker compose -f docker-compose.ec2.yml stop nginx
   sudo certbot certonly --standalone -d api.midominio.com
   ```
3. Activa el volumen de certificados en `docker-compose.ec2.yml` (descomenta `- /etc/letsencrypt:/etc/letsencrypt:ro` en el servicio `nginx`).
4. Activa el bloque `server { listen 443 ssl; ... }` en `deploy/nginx-cms.conf` y reemplaza `api.tudominio.com` por tu dominio real.
5. Inicia Nginx nuevamente:
   ```bash
   docker compose -f docker-compose.ec2.yml up -d nginx
   ```
6. Para renovar en el futuro:
   ```bash
   docker compose -f docker-compose.ec2.yml stop nginx && sudo certbot renew && docker compose -f docker-compose.ec2.yml up -d nginx
   ```

---

## 9. Crear el primer usuario admin y cerrar el registro

El primer usuario registrado se crea automáticamente como `admin`. Con `ALLOW_REGISTRATION=false`, cualquier registro posterior será rechazado con `403`.

```bash
curl -X POST https://api.midominio.com/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{
    "email": "tu-correo@ejemplo.com",
    "full_name": "Hanna Aguilar",
    "password": "TuPasswordSegura123"
  }'
```

Guarda el `access_token` devuelto para el siguiente paso.

---

## 10. Registrar los dos sitios (Blog y Landing)

Puedes hacerlo desde `https://api.midominio.com/docs` o con `curl` usando tu `TOKEN`, incluyendo `metrics_site_slug` y `metrics_public_key` (los mismos valores de `BEACON_KEY_BLOG` y `BEACON_KEY_LANDING` definidos en `.env`):

```bash
# 1. Sitio del Blog (DEV_BLOG)
# Nota: usa "engine_hint": "quarto" porque es el único motor del generador que compila
# HTML estilizado real; los motores "astro" y "hugo" solo devuelven el markdown dentro de un <pre>.
curl -X POST https://api.midominio.com/api/v1/sites \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "slug": "mi-blog",
    "name": "Mi Blog",
    "site_type": "DEV_BLOG",
    "engine_hint": "quarto",
    "github_owner": "<TU_USUARIO>",
    "github_repo": "<TU_REPO_BLOG>",
    "github_branch": "main",
    "pages_url": "https://<TU_USUARIO>.github.io/<TU_REPO_BLOG>",
    "metrics_site_slug": "mi-blog",
    "metrics_public_key": "<BEACON_KEY_BLOG>"
  }'

# 2. Sitio de la Landing (LANDING_PAGE)
curl -X POST https://api.midominio.com/api/v1/sites \
  -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{
    "slug": "hanna-landing",
    "name": "HannaLanding",
    "site_type": "LANDING_PAGE",
    "engine_hint": "astro",
    "github_owner": "HannaAguilarLopez253419",
    "github_repo": "HannaLanding",
    "github_branch": "main",
    "pages_url": "https://HannaAguilarLopez253419.github.io/HannaLanding",
    "metrics_site_slug": "hanna-landing",
    "metrics_public_key": "<BEACON_KEY_LANDING>"
  }'
```

### Pegar el beacon manualmente en `HannaLanding`
Como `HannaLanding` conserva su propio `index.html`, pega este `<script>` justo antes de `</body>` en tu archivo `html/index.html` de `HannaLanding`:

```html
<script defer src="https://api.midominio.com/v1/beacon.js" data-key="<BEACON_KEY_LANDING>" data-site="hanna-landing"></script>
```

> En el blog (`DEV_BLOG`), `cms-api` inyecta este `<script>` automáticamente antes de subir `{slug}/index.html`.

---

## 10.1 Qué debe hacer la landing y el blog para mostrar el contenido

Cada publicación guarda un archivo estático **`data/cms-content.json`** en la raíz del repositorio (ruta relativa `./data/cms-content.json`), por lo que la landing y el índice del blog solo deben hacer `fetch('./data/cms-content.json')` desde JavaScript.

Estructura de `data/cms-content.json`:
- `site`: `{ slug, name, site_type, pages_url }`
- `publications`: arreglo de todas las publicaciones con estado `PUBLISHED` (`id`, `slug`, `title`, `summary`, `canvas_blocks`, `metadata_values`, `published_at`)
- `media`: arreglo de imágenes del sitio (`id`, `filename`, `public_url`, `github_path`)

---

## 11. Configurar GitHub Pages en cada repositorio

En GitHub, entra a **Settings → Pages** tanto en tu repositorio del blog como en `HannaLanding`:
- Asegúrate de que el repositorio sea **público**.
- En **Build and deployment → Source**, elige **Deploy from a branch**.
- Selecciona la rama **`main`** y carpeta **`/ (root)`**, y guarda.

---

## 12. Conectar el Frontend del Admin en Vercel

1. En Vercel, configura las variables de entorno del proyecto admin:
   - `VITE_API_URL=https://api.midominio.com/api/v1`
   - `VITE_ADMIN_EMAIL=tu-correo@ejemplo.com`
2. Agrega la URL exacta de producción de Vercel en `~/apps/cms-api/.env` dentro de `FRONTEND_ORIGINS` (sin `/` al final) y recrea `cms-api`:
   ```bash
   cd ~/apps/cms-api && docker compose -f docker-compose.ec2.yml up -d cms-api
   ```

---

## 13. Probar de punta a punta (Publicación y Métricas)

1. Inicia sesión en el panel admin de Vercel.
2. Sube una imagen en una publicación de prueba y verifica en GitHub que apareció dentro de la carpeta `img/`.
3. Pulsa **Publicar**: confirma que en el repo del blog se creó `{slug}/index.html` (con el beacon) y `data/cms-content.json`, y que en `HannaLanding` se actualizó `data/cms-content.json` sin sobrescribir su `index.html`.
4. Abre la URL de GitHub Pages del sitio publicado.
5. Comprueba en la EC2 que el evento llegó a `metrics-navigation` (`POST /v1/collect` con respuesta `202`):
   ```bash
   cd ~/apps/cms-api
   docker compose -f docker-compose.ec2.yml logs --tail=50 metrics-navigation
   ```
6. En el panel admin (sección **Estadísticas**), verifica que las visitas reales de esa publicación se sincronizan correctamente. (Tras verificar el primer arranque, puedes dejar `BOOTSTRAP_ON_START=false` en `.env` si no quieres re-ejecutar el seed al reiniciar).

---

## 14. Actualizar, respaldar y revisar logs

**Actualizar código de `cms-api`:**
```bash
cd ~/apps/cms-api
git pull
docker compose -f docker-compose.ec2.yml up -d --build
```

**Respaldar PostgreSQL, uploads y artefactos:**
```bash
docker exec cms-postgres pg_dump -U cms_user cms_db > backup_$(date +%F).sql
docker run --rm -v cms-api_cms_uploads:/data -v $(pwd):/backup alpine tar czf /backup/uploads_$(date +%F).tar.gz -C /data .
docker run --rm -v cms-api_static_dist:/data -v $(pwd):/backup alpine tar czf /backup/static_dist_$(date +%F).tar.gz -C /data .
```

**Ver logs en vivo:**
```bash
docker compose -f docker-compose.ec2.yml logs -f cms-api static-sites-generator nginx
```

---

## 15. Problemas comunes

| Problema | Causa / Solución |
|---|---|
| Error de CORS en Vercel | Agrega la URL exacta de producción de Vercel a `FRONTEND_ORIGINS` (sin `/` final) y ejecuta `docker compose -f docker-compose.ec2.yml up -d cms-api`. |
| Mixed Content / bloqueo en navegador | El frontend en Vercel usa HTTPS; la API debe responder por HTTPS (`api.midominio.com`). |
| `502 Bad Gateway` al publicar | El contenedor `static-sites-generator` está caído o tardando. Revisa `docker compose -f docker-compose.ec2.yml logs static-sites-generator`. |
| Error de GitHub (`401` / `403` / `404`) | Verifica que `GITHUB_TOKEN` tenga permiso **Contents: Read and write** sobre ese repo y que `github_owner`/`github_repo`/`github_branch` sean exactos. |
| El sitio en GitHub Pages no muestra cambios al instante | GitHub Pages tarda ~30–60 segundos en reconstruir tras un commit y el navegador puede cachear. Recarga con `Ctrl+Shift+R`. |
