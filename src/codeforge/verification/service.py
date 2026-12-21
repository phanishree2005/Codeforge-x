"""Independent verification service combining RKG test selection, sandbox, and Semgrep."""

from __future__ import annotations

import time
from pathlib import Path

from sqlalchemy.orm import Session

from codeforge.intelligence import RKGService
from codeforge.models.db import (
    AuditLog,
    EngineeringEventRecord,
    Snapshot,
    StaticFinding,
    Task,
    VerificationRun,
)
from codeforge.verification.confidence import compute_patch_confidence
from codeforge.verification.sandbox import DockerSandboxRunner, SandboxRunner
from codeforge.verification.semgrep_adapter import DockerSemgrepRunner, StaticAnalysisRunner


class VerificationService:
    """Executes independent test + static analysis verification for a generated patch."""

    def __init__(
        self,
        *,
        sandbox_runner: SandboxRunner | None = None,
        static_runner: StaticAnalysisRunner | None = None,
        rkg_service: RKGService | None = None,
        confidence_threshold: float = 0.75,
    ) -> None:
        self._sandbox = sandbox_runner or DockerSandboxRunner()
        self._static = static_runner or DockerSemgrepRunner()
        self._rkg = rkg_service or RKGService()
        self._threshold = confidence_threshold

    def verify_task(
        self,
        db: Session,
        *,
        task_id: str,
        actor_id: str = "verifier",
    ) -> VerificationRun:
        """Run test selection, sandboxed tests, Semgrep SARIF, and confidence scoring."""
        started = time.perf_counter()
        task = db.query(Task).filter(Task.id == task_id).one()
        if not task.patch_diff:
            raise ValueError("Task has no generated patch_diff to verify.")

        snapshot = db.query(Snapshot).filter(Snapshot.id == task.snapshot_id).one()
        if not snapshot.workspace_path:
            raise ValueError("Snapshot has no workspace_path.")
        workspace = Path(snapshot.workspace_path)

        rkg_ctx = self._rkg.query_context(
            db,
            snapshot_id=snapshot.id,
            query=f"{task.issue_title}\n{task.issue_body}",
            include_impact_graph=True,
        )
        selected_test_files = sorted({t.file_path for t in rkg_ctx.impacted_tests})

        test_res = self._sandbox.run_tests(
            workspace=workspace,
            patch_diff=task.patch_diff,
            test_paths=selected_test_files,
        )
        findings = self._static.scan(workspace)
        blocking_count = sum(1 for f in findings if f.severity == "ERROR")

        confidence = compute_patch_confidence(
            test_result=test_res,
            findings=findings,
            diff_text=task.patch_diff,
            evidence_chunks=len(rkg_ctx.chunks),
            threshold=self._threshold,
        )
        duration_ms = int((time.perf_counter() - started) * 1000)

        run = VerificationRun(
            task_id=task.id,
            tests_selected=test_res.tests_selected,
            tests_passed=test_res.tests_passed,
            tests_failed=test_res.tests_failed,
            semgrep_blocking_count=blocking_count,
            s_test=confidence.s_test,
            s_sast=confidence.s_sast,
            s_diff=confidence.s_diff,
            s_evidence=confidence.s_evidence,
            confidence_score=confidence.total,
            passed_gate=confidence.passed_gate,
            duration_ms=duration_ms,
        )
        db.add(run)
        db.flush()

        for f in findings:
            db.add(
                StaticFinding(
                    verification_run_id=run.id,
                    rule_id=f.rule_id,
                    severity=f.severity,
                    file_path=f.file_path,
                    start_line=f.start_line,
                    cwe=f.cwe,
                    message=f.message,
                )
            )

        task.confidence_score = confidence.total
        task.state = "AwaitingApproval" if confidence.passed_gate else "VerificationFailed"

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
                event_type="task.verified",
                payload={
                    "verification_run_id": run.id,
                    "confidence_score": confidence.total,
                    "passed_gate": confidence.passed_gate,
                    "tests_passed": test_res.tests_passed,
                    "tests_failed": test_res.tests_failed,
                    "semgrep_blocking_count": blocking_count,
                },
            )
        )
        db.add(
            AuditLog(
                actor_id=actor_id,
                action="task.verified",
                resource_type="verification_run",
                resource_id=run.id,
                metadata_json={
                    "task_id": task.id,
                    "confidence_score": confidence.total,
                    "passed_gate": confidence.passed_gate,
                },
            )
        )
        db.commit()
        db.refresh(run)
        return run
