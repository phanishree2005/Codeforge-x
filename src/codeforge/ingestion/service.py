"""Untrusted repository ingestion service."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import uuid
from pathlib import Path

import structlog
from sqlalchemy.orm import Session

from codeforge.config import Settings
from codeforge.ingestion.validator import (
    scan_text_for_secrets,
    validate_remote_url,
    verify_no_symlink_escape,
)
from codeforge.models.db import AuditLog, RepoFile, Repository, Snapshot

logger = structlog.get_logger(__name__)

_EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".js": "javascript",
    ".jsx": "jsx",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".md": "markdown",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
}


class IngestionError(RuntimeError):
    """Base error for repository ingestion failures."""


class IngestionLimitError(IngestionError):
    """Raised when a repository exceeds configured file or size limits."""


class IngestionService:
    """Safely clones, validates, and indexes untrusted Git repositories."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def ingest_repository(
        self,
        db: Session,
        *,
        name: str,
        remote_url: str,
        branch: str = "main",
        actor_id: str = "system",
        idempotency_key: str | None = None,
    ) -> Snapshot:
        """Clone an untrusted repo into an isolated workspace and persist its manifest."""
        if idempotency_key:
            existing = (
                db.query(Snapshot)
                .filter(Snapshot.idempotency_key == idempotency_key)
                .one_or_none()
            )
            if existing is not None:
                return existing

        validate_remote_url(remote_url, self._settings)

        snapshot_id = str(uuid.uuid4())
        workspace = (self._settings.workspaces_dir / snapshot_id).resolve()
        workspace.parent.mkdir(parents=True, exist_ok=True)

        try:
            commit_sha = self._safe_clone(remote_url, branch, workspace)
            repo_files, total_bytes, secret_count = self._scan_workspace(workspace)
        except Exception:
            shutil.rmtree(workspace, ignore_errors=True)
            raise

        repo = (
            db.query(Repository)
            .filter(Repository.remote_url == remote_url)
            .one_or_none()
        )
        if repo is None:
            repo = Repository(name=name, remote_url=remote_url, default_branch=branch)
            db.add(repo)
            db.flush()

        existing_commit = (
            db.query(Snapshot)
            .filter(Snapshot.repo_id == repo.id, Snapshot.commit_sha == commit_sha)
            .one_or_none()
        )
        if existing_commit is not None:
            shutil.rmtree(workspace, ignore_errors=True)
            return existing_commit

        snapshot = Snapshot(
            id=snapshot_id,
            repo_id=repo.id,
            commit_sha=commit_sha,
            status="READY",
            file_count=len(repo_files),
            total_bytes=total_bytes,
            workspace_path=str(workspace),
            secret_findings_count=secret_count,
            idempotency_key=idempotency_key,
        )
        db.add(snapshot)
        db.flush()

        for rf in repo_files:
            rf.snapshot_id = snapshot.id
            db.add(rf)

        db.add(
            AuditLog(
                actor_id=actor_id,
                action="repository.ingested",
                resource_type="snapshot",
                resource_id=snapshot.id,
                metadata_json={
                    "repo_id": repo.id,
                    "commit_sha": commit_sha,
                    "file_count": len(repo_files),
                    "total_bytes": total_bytes,
                    "secret_findings_count": secret_count,
                },
            )
        )
        db.commit()
        db.refresh(snapshot)
        logger.info(
            "repository.ingested",
            repo_id=repo.id,
            snapshot_id=snapshot.id,
            file_count=len(repo_files),
            secret_findings_count=secret_count,
        )
        return snapshot

    def _safe_clone(self, remote_url: str, branch: str, dest: Path) -> str:
        """Clone with hooks disabled, no submodules, and Windows longpaths enabled."""
        cmd = [
            "git",
            "-c",
            "core.longpaths=true",
            "-c",
            "core.hooksPath=/dev/null",
            "clone",
            "--no-recurse-submodules",
            "--depth",
            "1",
            "--branch",
            branch,
            remote_url,
            str(dest),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self._settings.git_clone_timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise IngestionError("Git clone timed out.") from exc

        if proc.returncode != 0:
            raise IngestionError(f"Git clone failed: {proc.stderr.strip()}")

        rev = subprocess.run(
            ["git", "-C", str(dest), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if rev.returncode != 0:
            raise IngestionError("Failed to resolve HEAD commit SHA.")
        return rev.stdout.strip()

    def _scan_workspace(self, workspace: Path) -> tuple[list[RepoFile], int, int]:
        """Walk workspace, enforce caps, check symlinks, hash files, and scan secrets."""
        files: list[RepoFile] = []
        total_bytes = 0
        secret_count = 0

        for path in sorted(workspace.rglob("*")):
            if ".git" in path.parts:
                continue
            verify_no_symlink_escape(workspace, path)
            if not path.is_file():
                continue

            if len(files) >= self._settings.max_repo_files:
                raise IngestionLimitError(
                    f"Repository exceeds max_repo_files ({self._settings.max_repo_files})."
                )

            raw = path.read_bytes()
            total_bytes += len(raw)
            if total_bytes > self._settings.max_repo_bytes:
                raise IngestionLimitError(
                    f"Repository exceeds max_repo_bytes ({self._settings.max_repo_bytes})."
                )

            sha256 = hashlib.sha256(raw).hexdigest()
            rel_path = path.relative_to(workspace).as_posix()
            language = _EXTENSION_LANGUAGE_MAP.get(path.suffix.lower(), "unknown")

            line_count = 0
            if b"\x00" not in raw:
                text = raw.decode("utf-8", errors="replace")
                line_count = len(text.splitlines())
                secret_count += len(scan_text_for_secrets(text))

            files.append(
                RepoFile(
                    path=rel_path,
                    language=language,
                    sha256=sha256,
                    byte_size=len(raw),
                    line_count=line_count,
                )
            )

        return files, total_bytes, secret_count
