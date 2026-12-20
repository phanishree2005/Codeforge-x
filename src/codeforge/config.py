"""Runtime configuration for CODEFORGE X."""

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment or `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="CODEFORGE_",
        env_file=".env",
        extra="ignore",
    )

    database_url: str = "sqlite:///./codeforge.db"
    workspaces_dir: Path = Path("./workspaces")

    # Untrusted repository ingestion limits (per SECURITY_THREAT_MODEL.md)
    max_repo_bytes: int = Field(default=500 * 1024 * 1024, ge=1024)
    max_repo_files: int = Field(default=50_000, ge=1)
    allowed_git_schemes: tuple[str, ...] = ("https",)
    allow_local_git_repos: bool = False
    git_clone_timeout_seconds: int = Field(default=120, ge=5)


def get_settings() -> Settings:
    """Return a fresh Settings instance."""
    return Settings()
