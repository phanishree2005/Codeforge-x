"""Unit tests for IngestionService limits, manifest hashing, and audit logging."""

import subprocess
from pathlib import Path

import pytest

from codeforge.config import Settings
from codeforge.ingestion import IngestionLimitError, IngestionService
from codeforge.models import AuditLog, RepoFile
from codeforge.models.session import build_engine, init_db, make_session_factory


def _create_local_git_repo(repo_dir: Path, files: dict[str, str]) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@codeforge.local"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Test"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    for rel, content in files.items():
        target = repo_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True
    )


@pytest.mark.unit
def test_ingest_local_repo_creates_manifest_and_audit(tmp_path: Path) -> None:
    repo_dir = tmp_path / "sample-repo"
    _create_local_git_repo(
        repo_dir,
        {
            "src/app.py": "def hello() -> str:\n    return 'world'\n",
            "README.md": "# Sample\n",
        },
    )

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        workspaces_dir=tmp_path / "workspaces",
        allow_local_git_repos=True,
    )
    engine = build_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    with session_factory() as db:
        snap = IngestionService(settings).ingest_repository(
            db,
            name="sample",
            remote_url=str(repo_dir),
            branch="main",
            actor_id="tester",
        )
        assert snap.status == "READY"
        assert snap.file_count == 2
        assert snap.secret_findings_count == 0
        assert len(snap.commit_sha) == 40

        tracked = db.query(RepoFile).filter(RepoFile.snapshot_id == snap.id).all()
        assert {f.path for f in tracked} == {"README.md", "src/app.py"}

        audits = db.query(AuditLog).filter(AuditLog.resource_id == snap.id).all()
        assert len(audits) == 1
        assert audits[0].action == "repository.ingested"
        assert audits[0].actor_id == "tester"


@pytest.mark.unit
def test_ingest_enforces_max_files_limit(tmp_path: Path) -> None:
    repo_dir = tmp_path / "many-files"
    _create_local_git_repo(
        repo_dir,
        {"a.py": "x=1\n", "b.py": "y=2\n", "c.py": "z=3\n"},
    )

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'limit.db'}",
        workspaces_dir=tmp_path / "workspaces",
        allow_local_git_repos=True,
        max_repo_files=2,
    )
    engine = build_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    with session_factory() as db, pytest.raises(IngestionLimitError, match="max_repo_files"):
        IngestionService(settings).ingest_repository(
            db,
            name="many",
            remote_url=str(repo_dir),
            branch="main",
        )
