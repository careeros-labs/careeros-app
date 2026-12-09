from functools import lru_cache
from pathlib import Path

from pydantic import PostgresDsn
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All config comes from environment variables (prefix CAREEROS_), never from code."""

    model_config = SettingsConfigDict(env_prefix="CAREEROS_", env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: PostgresDsn = PostgresDsn("postgresql://localhost:5433/careeros")
    # The built web app (apps/web/build/client), served at /. Unset in dev, where Vite serves it.
    web_dir: Path | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
