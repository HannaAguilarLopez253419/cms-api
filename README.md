# CMS Core API (`cms-api`)

API principal del CMS en **FastAPI + PostgreSQL** para gestionar cuentas, sitios, publicaciones, imágenes y métricas, desplegada junto con los servicios externos del profesor (`static-sites-generator` y `metrics-navigation`) en una sola instancia AWS EC2.

> **Importante:** `static-sites-generator` y `metrics-navigation` son servicios externos que **no se modifican**.

---

## Arquitectura del flujo de publicación

```text
Panel Admin (Vercel)
   │
   ▼  POST /api/v1/publications/{id}/publish
cms-api (FastAPI + PostgreSQL, :8080)
   │
   ├──► 1. Compila HTML en static-sites-generator (:8001) usando slug "{site.slug}-{pub.slug}"
   ├──► 2. Si es Blog (DEV_BLOG), descarga el HTML y hace commit a {slug}/index.html en GitHub
   └──► 3. Sube data/cms-content.json (todas las publicaciones PUBLISHED + media) a GitHub Pages
```

### Métricas
- `cms-api` consulta primero la superficie GraphQL (`/v1/query` con `X-Admin-Key`) de `metrics-navigation` por sitio y ruta, y si no hay datos disponibles hace fallback al endpoint REST `GET /api/v1/documents/{id}/metrics` del servicio externo (el cual devuelve valores de ejemplo fijos).

---

## Desarrollo local

```bash
python -m venv .venv
.\.venv\Scripts\activate      # En Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy env.example .env         # En Linux/macOS: cp env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

- Documentación interactiva Swagger UI: `http://localhost:8080/docs`
- Contratos para el frontend en Vercel: ver [FRONTEND_ADMIN.md](FRONTEND_ADMIN.md)
- Guía de despliegue paso a paso en AWS EC2: ver [DESPLIEGUE_EC2.md](DESPLIEGUE_EC2.md)

## Pruebas automatizadas

```bash
pytest -v
```
