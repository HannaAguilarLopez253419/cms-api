from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import auth, media, metrics, public, publications, sites
from app.core.config import get_settings
from app.core.database import Base, engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    Path(get_settings().media_dir).mkdir(parents=True, exist_ok=True)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    Path(settings.media_dir).mkdir(parents=True, exist_ok=True)

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex=r"https://.*\.vercel\.app",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.mount("/uploads", StaticFiles(directory=settings.media_dir), name="uploads")

    @app.get("/health", tags=["health"])
    def health_check():
        return {"status": "ok", "service": settings.app_name, "env": settings.app_env}

    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(sites.router, prefix="/api/v1")
    app.include_router(publications.router, prefix="/api/v1")
    app.include_router(media.router, prefix="/api/v1")
    app.include_router(metrics.router, prefix="/api/v1")
    app.include_router(public.router, prefix="/api/v1")

    return app


app = create_app()
