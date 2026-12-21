"""Unit tests for human-in-the-loop approval gate and GitHub Draft PR workflow."""

from pathlib import Path

import pytest

from codeforge.config import Settings
from codeforge.github import (
    ApprovalConflictError,
    GitHubCollaborationService,
    parse_github_owner_repo,
)
from codeforge.models.db import AuditLog, Repository, Snapshot, Task
from codeforge.models.session import build_engine, init_db, make_session_factory


class _FakeGitHubClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def create_draft_pr(
        self,
        *,
        owner: str,
        repo: str,
        branch: str,
        base_branch: str,
        title: str,
        body: str,
    ) -> str:
        self.calls.append(
            {
                "owner": owner,
                "repo": repo,
                "branch": branch,
                "base_branch": base_branch,
                "title": title,
                "body": body,
            }
        )
        return f"https://github.com/{owner}/{repo}/pull/42"


@pytest.mark.unit
def test_parse_github_owner_repo() -> None:
    assert parse_github_owner_repo("https://github.com/phanishree2005/Codeforge-x.git") == (
        "phanishree2005",
        "Codeforge-x",
    )
    assert parse_github_owner_repo("https://gitlab.com/org/repo.git") is None


@pytest.mark.unit
def test_approval_gate_blocks_unverified_and_allows_verified_tasks(tmp_path: Path) -> None:
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'gh.db'}")
    engine = build_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    fake_gh = _FakeGitHubClient()
    svc = GitHubCollaborationService(settings, github_client=fake_gh)

    with session_factory() as db:
        repo = Repository(
            name="Codeforge-x",
            remote_url="https://github.com/phanishree2005/Codeforge-x.git",
        )
        db.add(repo)
        db.flush()

        snap = Snapshot(repo_id=repo.id, commit_sha="a" * 40, status="READY")
        db.add(snap)
        db.flush()

        unverified = Task(
            repo_id=repo.id,
            snapshot_id=snap.id,
            issue_title="Unverified fix",
            issue_body="Body",
            model="groq/llama-3.3-70b-versatile",
            state="Completed",
        )
        db.add(unverified)
        db.commit()

        with pytest.raises(ApprovalConflictError, match="AwaitingApproval"):
            svc.approve_task(db, task_id=unverified.id, actor_id="alice")
        assert len(fake_gh.calls) == 0

        unverified.state = "AwaitingApproval"
        unverified.diagnosis_summary = "Null check missing."
        db.commit()

        outcome = svc.approve_task(
            db,
            task_id=unverified.id,
            create_draft_pr=True,
            target_branch="main",
            comment="Looks good",
            actor_id="alice",
        )
        assert outcome.state == "Approved"
        assert outcome.pr_url == "https://github.com/phanishree2005/Codeforge-x/pull/42"
        assert len(fake_gh.calls) == 1
        assert db.query(AuditLog).filter(AuditLog.id == outcome.audit_id).count() == 1

        rej = svc.reject_task(db, task_id=unverified.id, reason="Needs tests", actor_id="bob")
        assert rej.state == "Rejected"
