# Guía de Despliegue Unificado en AWS EC2 + Vercel + GitHub Pages

Esta guía explica cómo levantar **todo el backend en una sola instancia AWS EC2** usando el archivo unificado [`docker-compose.ec2.yml`](docker-compose.ec2.yml):
- `postgres` (PostgreSQL 16: cuentas, sitios, publicaciones, imágenes y snapshots de métricas)
- `cms-api` (Puerto `8080`: API principal del CMS, subida de imágenes, publicación y sync)
- `static-sites-generator` (Puerto `8001`: compilación de sitios estáticos)
- `metrics-navigation` + `mongo` (Puerto `8000`: recolección de beacons y analíticas)
- `nginx` (Puerto `80`: gateway único)

---

## 1. Preparar la instancia AWS EC2

1. Crea una instancia EC2 (Ubuntu 22.04/24.04, `t3.small` o superior recomendada).
2. En el **Security Group**, abre los puertos:
   - `22` (SSH, solo tu IP)
   - `80` (HTTP) y `443` (HTTPS) hacia `0.0.0.0/0`
3. Conéctate por SSH e instala Docker y Docker Compose:
   ```bash
   sudo apt update && sudo apt install -y docker.io docker-compose-v2 git
   sudo usermod -aG docker $USER
   # Cierra y vuelve a abrir la sesión SSH para aplicar el grupo docker
   ```

---

## 2. Clonar los 3 repositorios en EC2

El archivo `docker-compose.ec2.yml` espera que los 3 repositorios estén en la misma carpeta padre (`~/apps`):

```bash
mkdir -p ~/apps && cd ~/apps
git clone https://github.com/C1-2026-UPCHIAPAS-Aplicaciones-Web/metrics-navigation.git
git clone https://github.com/C1-2026-UPCHIAPAS-Aplicaciones-Web/static-sites-generator.git
git clone https://github.com/<TU_USUARIO>/<TU_REPO_CMS_API>.git cms-api
```

> Reemplaza `<TU_USUARIO>/<TU_REPO_CMS_API>` por la URL de tu repositorio donde subiste `cms-api`.

Cuando actualices el código de `cms-api` en el futuro, solo entra a la carpeta y actualiza:

```bash
cd ~/apps/cms-api
git pull
docker compose -f docker-compose.ec2.yml up -d --build
```

---

## 3. Configurar variables de entorno (`.env`)

Dentro de `~/apps/cms-api`:

```bash
cp env.example .env
nano .env
```

Configura al menos estos valores:

```dotenv
APP_ENV=production
SECRET_KEY=genera-una-clave-aleatoria-larga-de-mas-de-32-caracteres
PUBLIC_BASE_URL=https://api.tudominio.com
FRONTEND_ORIGINS=http://localhost:3000,https://tu-cms.vercel.app

# Token de GitHub (Fine-grained o Classic con permiso "repo" y "workflow")
# Necesario para actualizar HannaLanding y tu Blog en GitHub Pages
GITHUB_TOKEN=ghp_tu_token_aqui
```

---

## 4. Levantar todo el ecosistema en EC2

```bash
cd ~/apps/cms-api
docker compose -f docker-compose.ec2.yml up -d --build
```

Verifica que todos los contenedores estén arriba:

```bash
docker compose -f docker-compose.ec2.yml ps
curl http://localhost/health
```

---

## 5. Habilitar HTTPS (Recomendado para Vercel y GitHub Pages)

Vercel y GitHub Pages corren sobre HTTPS, por lo que bloquearán peticiones a HTTP plano (Mixed Content). Apunta un subdominio (ej. `api.tudominio.com`) a la IP pública de tu EC2 y usa **Certbot** o **Cloudflare Proxy** delante del puerto `80`.

---

## 6. Conectar el Frontend del CMS en Vercel

En tu proyecto de **Vercel**, agrega la variable de entorno apuntando a tu EC2:

```dotenv
NEXT_PUBLIC_API_URL=https://api.tudominio.com/api/v1
```

---

## 7. Conectar `HannaLanding` y el Blog (GitHub Pages)

1. Registra ambos sitios en el CMS (`POST /api/v1/sites`):
   - **Landing Page**: `slug: "hanna-landing"`, `site_type: "LANDING_PAGE"`, `github_owner: "HannaAguilarLopez253419"`, `github_repo: "HannaLanding"`, `github_branch: "main"`.
   - **Blog**: `slug: "mi-blog"`, `site_type: "DEV_BLOG"`, con su `github_owner` y `github_repo`.
2. **Subir imágenes**: usa `POST /api/v1/media/upload` con `sync_to_github=true` y `github_folder=img` para subir imágenes directamente a la carpeta `img/` de `HannaLanding` (y obtener su `public_url`).
3. **Publicar texto / contenido**: usa `POST /api/v1/publications/{pub_id}/publish` con `commit_content_json_to_github=true` para guardar `data/cms-content.json` en el repo o `trigger_github_pages=true` para disparar un workflow de GitHub Actions (`cms-publish`), o consume directamente `GET https://api.tudominio.com/api/v1/public/sites/hanna-landing/content` desde el `js/main.js` de `HannaLanding`.
