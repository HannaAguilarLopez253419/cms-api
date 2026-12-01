# CMS Core API (`cms-api`)

API REST en Python (FastAPI + PostgreSQL) para administrar cuentas, sitios (`landing-page` y `blog`), publicaciones con bloques, compilación estática mediante `static-sites-generator`, despliegue hacia GitHub Pages vía `repository_dispatch` y consulta/caché de métricas desde `metrics-navigation`.

## Arquitectura del Ecosistema

- **Frontend CMS (Vercel)**: Consume esta API vía HTTPS con JWT y CORS habilitado (`https://*.vercel.app`).
- **CMS Core API (`:8080`, AWS EC2)**: PostgreSQL para usuarios, sitios, publicaciones y snapshots de métricas.
- **Static Sites Generator (`:8001`, AWS EC2)**: Recibe `POST /api/v1/pages` al publicar y genera el HTML estático.
- **Metrics Navigation (`:8000`, AWS EC2)**: Recibe beacons desde los sitios en GitHub Pages y entrega métricas por documento (`GET /api/v1/documents/{id}/metrics`).
- **Landing Page & Blog (GitHub Pages)**: Repositorios separados que escuchan el evento `repository_dispatch` (`cms-publish`) para actualizar GitHub Pages.

## Desarrollo Local

```bash
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

Swagger UI: `http://localhost:8080/docs`

## Despliegue en AWS EC2 con Docker

1. Copia `env.example` a `.env` y configura `SECRET_KEY`, `DATABASE_URL`, `FRONTEND_ORIGINS` (tu URL de Vercel) y `GITHUB_TOKEN`.
2. Levanta PostgreSQL y la API:
   ```bash
   docker compose up -d --build
   ```
3. Configura Nginx (`deploy/nginx-cms.conf`) + Certbot (HTTPS) en EC2 para exponer el puerto `8080` de forma segura hacia Vercel.
