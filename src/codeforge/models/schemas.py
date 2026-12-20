"""Pydantic v2 API and event schemas aligned with API_SPECIFICATION.md."""

from __future__ import annotations

from datetime import datetime
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ProblemDetail(BaseModel):
    """RFC 7807 Problem Details error response."""

    type: str
    title: str
    status: int
    detail: str
    trace_id: str | None = None


class HealthResponse(BaseModel):
    """System health status."""

    status: str
    db: str
    version: str


class RepositoryCreateRequest(BaseModel):
    """Request payload for registering and ingesting a repository."""

    name: str = Field(min_length=1, max_length=255)
    remote_url: str = Field(min_length=1, max_length=2048)
    branch: str = Field(default="main", min_length=1, max_length=255)


class RepositoryCreateResponse(BaseModel):
    """Response payload for repository ingestion."""

    repo_id: str
    snapshot_id: str
    commit_sha: str
    status: str
    file_count: int
    total_bytes: int
    secret_findings_count: int


class SnapshotStatusResponse(BaseModel):
    """Snapshot status and manifest summary."""

    repo_id: str
    snapshot_id: str
    commit_sha: str
    status: str
    file_count: int
    total_bytes: int
    secret_findings_count: int
    created_at: datetime


class EngineeringEvent(BaseModel):
    """Versioned immutable engineering event with forward-compatible deprecation handling."""

    model_config = ConfigDict(extra="forbid")

    _DEPRECATED_FIELDS: ClassVar[tuple[str, ...]] = ("legacy_agent_step",)

    schema_version: int = 1
    seq: int = Field(ge=0)
    event_type: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _strip_deprecated_fields(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for field_name in cls._DEPRECATED_FIELDS:
                data.pop(field_name, None)
        return data
