"""Runtime configuration for CODEFORGE X."""

from pathlib import Path

from pydantic import AliasChoices, Field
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

    # AI Orchestration & Groq / LiteLLM settings
    groq_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("CODEFORGE_GROQ_API_KEY", "GROQ_API_KEY"),
    )
    default_llm_model: str = "groq/openai/gpt-oss-120b"
    max_task_retries: int = Field(default=3, ge=1, le=10)
    max_task_cost_usd: float = Field(default=1.0, ge=0.01)

    # GitHub integration (control-plane only; never mounted in sandboxes)
    github_token: str | None = Field(
        default=None,
        validation_alias=AliasChoices("CODEFORGE_GITHUB_TOKEN", "GITHUB_TOKEN"),
    )
    cors_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")


def get_settings() -> Settings:
    """Return a fresh Settings instance."""
    return Settings()
