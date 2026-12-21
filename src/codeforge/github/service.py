"""Human-in-the-loop approval and GitHub Draft PR workflow."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from codeforge.config import Settings
from codeforge.github.client import GitHubClient, HttpxGitHubClient, parse_github_owner_repo
from codeforge.models.db import (
    AuditLog,
    EngineeringEventRecord,
    Repository,
    Task,
    VerificationRun,
)


class ApprovalConflictError(ValueError):
    """Raised when attempting to approve a task that has not passed verification."""


@dataclass(frozen=True, slots=True)
class ApprovalOutcome:
    """Result of an authorized task approval."""

    task_id: str
    state: str
    branch: str
    pr_url: str | None
    audit_id: str
    review_summary: str


@dataclass(frozen=True, slots=True)
class RejectionOutcome:
    """Result of a task rejection."""

    task_id: str
    state: str
    audit_id: str


class GitHubCollaborationService:
    """Enforces human approval before external GitHub actions and logs audit trails."""

    def __init__(
        self,
        settings: Settings,
        *,
        github_client: GitHubClient | None = None,
    ) -> None:
        self._github = github_client or HttpxGitHubClient(token=settings.github_token)

    def approve_task(
        self,
        db: Session,
        *,
        task_id: str,
        create_draft_pr: bool = True,
        target_branch: str = "main",
        comment: str | None = None,
        actor_id: str = "engineer",
    ) -> ApprovalOutcome:
        """Approve a verified task and optionally create a GitHub Draft PR."""
        task = db.query(Task).filter(Task.id == task_id).one()
        if task.state != "AwaitingApproval":
            raise ApprovalConflictError(
                f"Task '{task.id}' is in state '{task.state}'; must be 'AwaitingApproval'."
            )

        repo = db.query(Repository).filter(Repository.id == task.repo_id).one()
        latest_run = (
            db.query(VerificationRun)
            .filter(VerificationRun.task_id == task.id)
            .order_by(VerificationRun.created_at.desc())
            .first()
        )
        branch = f"codeforge/fix-{task.id[:8]}"
        review_summary = self._build_review_summary(task, latest_run, comment)

        pr_url: str | None = None
        if create_draft_pr:
            gh_target = parse_github_owner_repo(repo.remote_url)
            if gh_target is not None:
                owner, repo_name = gh_target
                pr_url = self._github.create_draft_pr(
                    owner=owner,
                    repo=repo_name,
                    branch=branch,
                    base_branch=target_branch,
                    title=f"[CODEFORGE X] {task.issue_title}",
                    body=review_summary,
                )

        task.state = "Approved"
        next_seq = (
            db.query(EngineeringEventRecord)
            .filter(EngineeringEventRecord.task_id == task.id)
            .count()
        )
        db.add(
            EngineeringEventRecord(
                task_id=task.id,
                seq=next_seq,
                schema_version=1,
                event_type="task.approved",
                payload={"actor_id": actor_id, "branch": branch, "pr_url": pr_url},
            )
        )
        audit = AuditLog(
            actor_id=actor_id,
            action="task.approved",
            resource_type="task",
            resource_id=task.id,
            metadata_json={"branch": branch, "pr_url": pr_url, "comment": comment},
        )
        db.add(audit)
        db.commit()
        db.refresh(audit)

        return ApprovalOutcome(
            task_id=task.id,
            state=task.state,
            branch=branch,
            pr_url=pr_url,
            audit_id=audit.id,
            review_summary=review_summary,
        )

    def reject_task(
        self,
        db: Session,
        *,
        task_id: str,
        reason: str,
        actor_id: str = "engineer",
    ) -> RejectionOutcome:
        """Reject a candidate patch and record the decision in audit_logs."""
        task = db.query(Task).filter(Task.id == task_id).one()
        task.state = "Rejected"

        next_seq = (
            db.query(EngineeringEventRecord)
            .filter(EngineeringEventRecord.task_id == task.id)
            .count()
        )
        db.add(
            EngineeringEventRecord(
                task_id=task.id,
                seq=next_seq,
                schema_version=1,
                event_type="task.rejected",
                payload={"actor_id": actor_id, "reason": reason},
            )
        )
        audit = AuditLog(
            actor_id=actor_id,
            action="task.rejected",
            resource_type="task",
            resource_id=task.id,
            metadata_json={"reason": reason},
        )
        db.add(audit)
        db.commit()
        db.refresh(audit)

        return RejectionOutcome(task_id=task.id, state=task.state, audit_id=audit.id)

    @staticmethod
    def _build_review_summary(
        task: Task,
        run: VerificationRun | None,
        comment: str | None,
    ) -> str:
        lines = [
            f"## CODEFORGE X Automated Review — `{task.issue_title}`",
            "",
            f"**Diagnosis:** {task.diagnosis_summary or 'N/A'}",
        ]
        if run is not None:
            lines.extend(
                [
                    f"**Patch Confidence:** `{run.confidence_score}` "
                    f"(Tests: {run.tests_passed}/{run.tests_selected} passed, "
                    f"Blocking SAST: {run.semgrep_blocking_count})",
                ]
            )
        if comment:
            lines.append(f"**Approver Note:** {comment}")
        return "\n".join(lines)
