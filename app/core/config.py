from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CMS Core API"
    app_env: str = "development"
    port: int = 8080
    secret_key: str = "dev-secret-key-change-in-production-32chars"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440
    allow_registration: bool = False

    database_url: str = "postgresql+psycopg://cms_user:cms_password@localhost:5432/cms_db"
    frontend_origins: str = "http://localhost:3000"

    static_generator_url: str = "http://localhost:8001"
    metrics_service_url: str = "http://localhost:8000"
    admin_api_key: str = ""

    github_token: str = ""
    github_dispatch_event_type: str = "cms-publish"

    media_dir: str = "uploads"
    public_base_url: str = "http://localhost:8080"

    @property
    def cors_origins(self) -> List[str]:
        return [origin.strip() for origin in self.frontend_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
