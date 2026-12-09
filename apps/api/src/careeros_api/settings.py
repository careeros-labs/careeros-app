from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All config comes from environment variables (prefix CAREEROS_), never from code."""

    model_config = SettingsConfigDict(env_prefix="CAREEROS_", env_file=".env", extra="ignore")

    env: str = "dev"
    # One login per role (architecture book, Data §5). URL or libpq "key=value" string.
    database_url: str = "postgresql://careeros_app@localhost:5433/careeros"
    migrate_database_url: str = "postgresql://careeros_migrator@localhost:5433/careeros"


@lru_cache
def get_settings() -> Settings:
    return Settings()
