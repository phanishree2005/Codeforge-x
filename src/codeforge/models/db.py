"""SQLAlchemy 2.0 ORM models aligned with DATA_MODEL.md."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import JSON


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    """Declarative base with cross-dialect JSON support."""

    type_annotation_map = {
        dict[str, Any]: JSON().with_variant(JSONB(), "postgresql"),
    }


class Repository(Base):
    """Registered target repository."""

    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    remote_url: Mapped[str] = mapped_column(Text, nullable=False)
    default_branch: Mapped[str] = mapped_column(String(255), nullable=False, default="main")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    snapshots: Mapped[list[Snapshot]] = relationship(
        back_populates="repository", cascade="all, delete-orphan"
    )


class Snapshot(Base):
    """SHA-pinned immutable repository snapshot."""

    __tablename__ = "snapshots"
    __table_args__ = (UniqueConstraint("repo_id", "commit_sha", name="uq_repo_commit"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    repo_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"))
    commit_sha: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    workspace_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    secret_findings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    idempotency_key: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    repository: Mapped[Repository] = relationship(back_populates="snapshots")
    files: Mapped[list[RepoFile]] = relationship(
        back_populates="snapshot", cascade="all, delete-orphan"
    )


class RepoFile(Base):
    """Tracked source file within a repository snapshot."""

    __tablename__ = "repo_files"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "path", name="uq_snapshot_path"),
        Index("ix_repo_files_sha256", "sha256"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"))
    path: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(String(64), nullable=False, default="unknown")
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    line_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    snapshot: Mapped[Snapshot] = relationship(back_populates="files")


class Symbol(Base):
    """AST-extracted symbol node in the Repository Knowledge Graph."""

    __tablename__ = "symbols"
    __table_args__ = (
        Index("ix_symbols_snapshot_fqn", "snapshot_id", "fqn"),
        Index("ix_symbols_snapshot_name", "snapshot_id", "name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"))
    file_id: Mapped[str] = mapped_column(ForeignKey("repo_files.id", ondelete="CASCADE"))
    fqn: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False)
    end_line: Mapped[int] = mapped_column(Integer, nullable=False)
    signature_hash: Mapped[str] = mapped_column(String(64), nullable=False)


class SymbolEdge(Base):
    """Directed dependency/call/test edge between two symbols in a snapshot."""

    __tablename__ = "symbol_edges"
    __table_args__ = (
        Index("ix_edges_src", "snapshot_id", "source_symbol_id", "edge_type"),
        Index("ix_edges_dst", "snapshot_id", "target_symbol_id", "edge_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"))
    source_symbol_id: Mapped[str] = mapped_column(ForeignKey("symbols.id", ondelete="CASCADE"))
    target_symbol_id: Mapped[str] = mapped_column(ForeignKey("symbols.id", ondelete="CASCADE"))
    edge_type: Mapped[str] = mapped_column(String(32), nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)


class Task(Base):
    """Autonomous software engineering task and its generated patch."""

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    repo_id: Mapped[str] = mapped_column(ForeignKey("repositories.id", ondelete="CASCADE"))
    snapshot_id: Mapped[str] = mapped_column(ForeignKey("snapshots.id", ondelete="CASCADE"))
    idempotency_key: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    issue_title: Mapped[str] = mapped_column(String(500), nullable=False)
    issue_body: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default="Ingesting")
    diagnosis_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    patch_diff: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utc_now, onupdate=_utc_now
    )


class EngineeringEventRecord(Base):
    """Immutable ordered event log for a task."""

    __tablename__ = "engineering_events"
    __table_args__ = (UniqueConstraint("task_id", "seq", name="uq_task_event_seq"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)


class VerificationRun(Base):
    """Independent test + Semgrep verification run and Patch Confidence breakdown."""

    __tablename__ = "verification_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    task_id: Mapped[str] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    tests_selected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tests_passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tests_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    semgrep_blocking_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    s_test: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    s_sast: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    s_diff: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    s_evidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    passed_gate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)

    findings: Mapped[list[StaticFinding]] = relationship(
        back_populates="verification_run", cascade="all, delete-orphan"
    )


class StaticFinding(Base):
    """Normalized Semgrep SARIF finding attached to a verification run."""

    __tablename__ = "static_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    verification_run_id: Mapped[str] = mapped_column(
        ForeignKey("verification_runs.id", ondelete="CASCADE")
    )
    rule_id: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    start_line: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    cwe: Mapped[str | None] = mapped_column(String(64), nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)

    verification_run: Mapped[VerificationRun] = relationship(back_populates="findings")


class AuditLog(Base):
    """Immutable audit trail for ingestion, verification, and approval actions."""

    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_resource_created", "resource_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    actor_id: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utc_now)
