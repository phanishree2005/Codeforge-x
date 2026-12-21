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


class SymbolOut(BaseModel):
    """Serialized RKG symbol node."""

    fqn: str
    name: str
    kind: str
    file_path: str
    start_line: int
    end_line: int


class CodeChunkOut(BaseModel):
    """Retrieved code context chunk ranked by RKG + lexical relevance."""

    file_path: str
    symbol_fqn: str
    kind: str
    start_line: int
    end_line: int
    score: float
    content: str


class RKGQueryRequest(BaseModel):
    """Query payload for Adaptive Context Retrieval & Impact Graph."""

    query: str = Field(min_length=1, max_length=2000)
    token_budget: int = Field(default=16000, ge=256, le=128000)
    include_impact_graph: bool = True


class RKGQueryResponse(BaseModel):
    """Ranked context chunks and 1-hop impacted symbols/tests."""

    snapshot_id: str
    chunks: list[CodeChunkOut]
    related_symbols: list[SymbolOut]
    impacted_tests: list[SymbolOut]
    total_tokens: int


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


class TaskCreateRequest(BaseModel):
    """Request payload to start an autonomous engineering task."""

    repo_id: str
    snapshot_id: str
    issue_title: str = Field(min_length=1, max_length=500)
    issue_body: str = Field(min_length=1, max_length=20000)
    model: str | None = None
    max_cost_usd: float = Field(default=1.0, ge=0.01, le=50.0)
    token_budget: int = Field(default=12000, ge=512, le=64000)


class TaskResponse(BaseModel):
    """Autonomous engineering task status and generated patch."""

    task_id: str
    repo_id: str
    snapshot_id: str
    state: str
    model: str
    diagnosis_summary: str | None = None
    patch_diff: str | None = None
    confidence_score: float | None = None
    total_tokens: int
    total_cost_usd: float
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime


class TaskEventListResponse(BaseModel):
    """Ordered event stream for a task."""

    task_id: str
    events: list[EngineeringEvent]


class StaticFindingOut(BaseModel):
    """Serialized Semgrep SARIF finding."""

    rule_id: str
    severity: str
    file_path: str
    start_line: int
    cwe: str | None = None
    message: str


class ConfidenceBreakdown(BaseModel):
    """Weighted Patch Confidence score breakdown."""

    s_test: float
    s_sast: float
    s_diff: float
    s_evidence: float
    total: float
    passed_gate: bool


class VerificationRunResponse(BaseModel):
    """Verification gate results and Patch Confidence report."""

    verification_run_id: str
    task_id: str
    tests_selected: int
    tests_passed: int
    tests_failed: int
    semgrep_blocking_count: int
    confidence: ConfidenceBreakdown
    findings: list[StaticFindingOut]
    duration_ms: int
    created_at: datetime


class TaskApproveRequest(BaseModel):
    """Explicit human approval payload to authorize branch/Draft PR creation."""

    create_draft_pr: bool = True
    target_branch: str = Field(default="main", min_length=1, max_length=255)
    comment: str | None = Field(default=None, max_length=4000)
    actor_id: str = Field(default="engineer", min_length=1, max_length=255)


class TaskApproveResponse(BaseModel):
    """Result of an authorized human approval action."""

    task_id: str
    state: str
    branch: str
    pr_url: str | None = None
    audit_id: str
    review_summary: str


class TaskRejectRequest(BaseModel):
    """Human rejection payload."""

    reason: str = Field(min_length=1, max_length=4000)
    actor_id: str = Field(default="engineer", min_length=1, max_length=255)


class TaskRejectResponse(BaseModel):
    """Result of rejecting a candidate patch."""

    task_id: str
    state: str
    audit_id: str
