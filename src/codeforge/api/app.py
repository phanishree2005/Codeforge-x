"""FastAPI /api/v1 gateway for CODEFORGE X."""

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from codeforge import __version__
from codeforge.config import Settings, get_settings
from codeforge.github import (
    ApprovalConflictError,
    GitHubClient,
    GitHubCollaborationService,
)
from codeforge.ingestion import (
    IngestionError,
    IngestionLimitError,
    IngestionService,
    UnsafeRepositoryError,
)
from codeforge.intelligence import RKGService
from codeforge.models import (
    ConfidenceBreakdown,
    EngineeringEvent,
    EngineeringEventRecord,
    HealthResponse,
    ProblemDetail,
    RepositoryCreateRequest,
    RepositoryCreateResponse,
    RKGQueryRequest,
    RKGQueryResponse,
    Snapshot,
    SnapshotStatusResponse,
    StaticFinding,
    StaticFindingOut,
    Task,
    TaskApproveRequest,
    TaskApproveResponse,
    TaskCreateRequest,
    TaskEventListResponse,
    TaskRejectRequest,
    TaskRejectResponse,
    TaskResponse,
    VerificationRun,
    VerificationRunResponse,
)
from codeforge.models.session import build_engine, init_db, make_session_factory, session_scope
from codeforge.observability import traced_span
from codeforge.orchestrator import LLMClient, OrchestratorService
from codeforge.verification import SandboxRunner, StaticAnalysisRunner, VerificationService


def _problem_response(
    status_code: int,
    error_slug: str,
    title: str,
    detail: str,
) -> JSONResponse:
    problem = ProblemDetail(
        type=f"https://codeforge-x.local/errors/{error_slug}",
        title=title,
        status=status_code,
        detail=detail,
    )
    return JSONResponse(status_code=status_code, content=problem.model_dump())


def create_app(
    settings: Settings | None = None,
    llm_client: LLMClient | None = None,
    sandbox_runner: SandboxRunner | None = None,
    static_runner: StaticAnalysisRunner | None = None,
    github_client: GitHubClient | None = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = settings or get_settings()
    engine = build_engine(cfg.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    app = FastAPI(
        title="CODEFORGE X API",
        version=__version__,
        openapi_url="/api/v1/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_db() -> Generator[Session]:
        yield from session_scope(session_factory)

    @app.exception_handler(UnsafeRepositoryError)
    async def _handle_unsafe_repo(_: Request, exc: UnsafeRepositoryError) -> JSONResponse:
        return _problem_response(400, "unsafe-repository", "Unsafe Repository", str(exc))

    @app.exception_handler(IngestionLimitError)
    async def _handle_limit(_: Request, exc: IngestionLimitError) -> JSONResponse:
        return _problem_response(
            422, "ingestion-limit-exceeded", "Ingestion Limit Exceeded", str(exc)
        )

    @app.exception_handler(IngestionError)
    async def _handle_ingestion(_: Request, exc: IngestionError) -> JSONResponse:
        return _problem_response(502, "ingestion-failed", "Repository Ingestion Failed", str(exc))

    @app.exception_handler(ApprovalConflictError)
    async def _handle_approval_conflict(
        _: Request, exc: ApprovalConflictError
    ) -> JSONResponse:
        return _problem_response(409, "approval-conflict", "Approval Not Allowed", str(exc))

    @app.exception_handler(HTTPException)
    async def _handle_http_exc(_: Request, exc: HTTPException) -> JSONResponse:
        return _problem_response(exc.status_code, "http-error", "Request Error", str(exc.detail))

    @app.get("/api/v1/health", response_model=HealthResponse, tags=["health"])
    def health(db: Annotated[Session, Depends(get_db)]) -> HealthResponse:
        db.execute(text("SELECT 1"))
        return HealthResponse(status="ok", db="up", version=__version__)

    @app.post(
        "/api/v1/repositories",
        response_model=RepositoryCreateResponse,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["repositories"],
    )
    def create_repository(
        payload: RepositoryCreateRequest,
        db: Annotated[Session, Depends(get_db)],
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> RepositoryCreateResponse:
        with traced_span("api.ingest_repository", repo_name=payload.name):
            service = IngestionService(cfg)
            snapshot = service.ingest_repository(
                db,
                name=payload.name,
                remote_url=payload.remote_url,
                branch=payload.branch,
                idempotency_key=idempotency_key,
            )
            RKGService().index_snapshot(db, snapshot.id)
        return RepositoryCreateResponse(
            repo_id=snapshot.repo_id,
            snapshot_id=snapshot.id,
            commit_sha=snapshot.commit_sha,
            status=snapshot.status,
            file_count=snapshot.file_count,
            total_bytes=snapshot.total_bytes,
            secret_findings_count=snapshot.secret_findings_count,
        )

    @app.get(
        "/api/v1/repositories/{repo_id}/snapshots/{snapshot_id}",
        response_model=SnapshotStatusResponse,
        tags=["repositories"],
    )
    def get_snapshot(
        repo_id: str,
        snapshot_id: str,
        db: Annotated[Session, Depends(get_db)],
    ) -> SnapshotStatusResponse:
        snapshot = (
            db.query(Snapshot)
            .filter(Snapshot.id == snapshot_id, Snapshot.repo_id == repo_id)
            .one_or_none()
        )
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Snapshot not found.")
        return SnapshotStatusResponse(
            repo_id=snapshot.repo_id,
            snapshot_id=snapshot.id,
            commit_sha=snapshot.commit_sha,
            status=snapshot.status,
            file_count=snapshot.file_count,
            total_bytes=snapshot.total_bytes,
            secret_findings_count=snapshot.secret_findings_count,
            created_at=snapshot.created_at,
        )

    @app.post(
        "/api/v1/repositories/{repo_id}/snapshots/{snapshot_id}/query",
        response_model=RKGQueryResponse,
        tags=["intelligence"],
    )
    def query_snapshot(
        repo_id: str,
        snapshot_id: str,
        payload: RKGQueryRequest,
        db: Annotated[Session, Depends(get_db)],
    ) -> RKGQueryResponse:
        snapshot = (
            db.query(Snapshot)
            .filter(Snapshot.id == snapshot_id, Snapshot.repo_id == repo_id)
            .one_or_none()
        )
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Snapshot not found.")
        return RKGService().query_context(
            db,
            snapshot_id=snapshot.id,
            query=payload.query,
            token_budget=payload.token_budget,
            include_impact_graph=payload.include_impact_graph,
        )

    def _task_to_response(t: Task) -> TaskResponse:
        return TaskResponse(
            task_id=t.id,
            repo_id=t.repo_id,
            snapshot_id=t.snapshot_id,
            state=t.state,
            model=t.model,
            diagnosis_summary=t.diagnosis_summary,
            patch_diff=t.patch_diff,
            confidence_score=t.confidence_score,
            total_tokens=t.total_tokens,
            total_cost_usd=t.total_cost_usd,
            error_message=t.error_message,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )

    @app.post(
        "/api/v1/tasks",
        response_model=TaskResponse,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["tasks"],
    )
    def create_task(
        payload: TaskCreateRequest,
        db: Annotated[Session, Depends(get_db)],
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> TaskResponse:
        snapshot = (
            db.query(Snapshot)
            .filter(Snapshot.id == payload.snapshot_id, Snapshot.repo_id == payload.repo_id)
            .one_or_none()
        )
        if snapshot is None:
            raise HTTPException(status_code=404, detail="Snapshot not found.")

        orch = OrchestratorService(cfg, llm_client=llm_client)
        task = orch.run_task(
            db,
            repo_id=payload.repo_id,
            snapshot_id=payload.snapshot_id,
            issue_title=payload.issue_title,
            issue_body=payload.issue_body,
            model=payload.model,
            max_cost_usd=payload.max_cost_usd,
            token_budget=payload.token_budget,
            idempotency_key=idempotency_key,
        )
        return _task_to_response(task)

    @app.get("/api/v1/tasks/{task_id}", response_model=TaskResponse, tags=["tasks"])
    def get_task(task_id: str, db: Annotated[Session, Depends(get_db)]) -> TaskResponse:
        task = db.query(Task).filter(Task.id == task_id).one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found.")
        return _task_to_response(task)

    @app.get(
        "/api/v1/tasks/{task_id}/events",
        response_model=TaskEventListResponse,
        tags=["tasks"],
    )
    def get_task_events(
        task_id: str, db: Annotated[Session, Depends(get_db)]
    ) -> TaskEventListResponse:
        task = db.query(Task).filter(Task.id == task_id).one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found.")
        records = (
            db.query(EngineeringEventRecord)
            .filter(EngineeringEventRecord.task_id == task_id)
            .order_by(EngineeringEventRecord.seq.asc())
            .all()
        )
        return TaskEventListResponse(
            task_id=task_id,
            events=[
                EngineeringEvent(
                    schema_version=r.schema_version,
                    seq=r.seq,
                    event_type=r.event_type,
                    payload=r.payload,
                )
                for r in records
            ],
        )

    def _verification_to_response(
        run: VerificationRun, findings: list[StaticFinding]
    ) -> VerificationRunResponse:
        return VerificationRunResponse(
            verification_run_id=run.id,
            task_id=run.task_id,
            tests_selected=run.tests_selected,
            tests_passed=run.tests_passed,
            tests_failed=run.tests_failed,
            semgrep_blocking_count=run.semgrep_blocking_count,
            confidence=ConfidenceBreakdown(
                s_test=run.s_test,
                s_sast=run.s_sast,
                s_diff=run.s_diff,
                s_evidence=run.s_evidence,
                total=run.confidence_score,
                passed_gate=run.passed_gate,
            ),
            findings=[
                StaticFindingOut(
                    rule_id=f.rule_id,
                    severity=f.severity,
                    file_path=f.file_path,
                    start_line=f.start_line,
                    cwe=f.cwe,
                    message=f.message,
                )
                for f in findings
            ],
            duration_ms=run.duration_ms,
            created_at=run.created_at,
        )

    @app.post(
        "/api/v1/tasks/{task_id}/verify",
        response_model=VerificationRunResponse,
        tags=["verification"],
    )
    def verify_task(
        task_id: str,
        db: Annotated[Session, Depends(get_db)],
    ) -> VerificationRunResponse:
        task = db.query(Task).filter(Task.id == task_id).one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found.")
        if not task.patch_diff:
            raise HTTPException(status_code=422, detail="Task has no patch_diff to verify.")

        svc = VerificationService(
            sandbox_runner=sandbox_runner,
            static_runner=static_runner,
        )
        run = svc.verify_task(db, task_id=task_id)
        findings = (
            db.query(StaticFinding)
            .filter(StaticFinding.verification_run_id == run.id)
            .all()
        )
        return _verification_to_response(run, findings)

    @app.get(
        "/api/v1/tasks/{task_id}/verification",
        response_model=VerificationRunResponse,
        tags=["verification"],
    )
    def get_task_verification(
        task_id: str,
        db: Annotated[Session, Depends(get_db)],
    ) -> VerificationRunResponse:
        run = (
            db.query(VerificationRun)
            .filter(VerificationRun.task_id == task_id)
            .order_by(VerificationRun.created_at.desc())
            .first()
        )
        if run is None:
            raise HTTPException(status_code=404, detail="Verification run not found.")
        findings = (
            db.query(StaticFinding)
            .filter(StaticFinding.verification_run_id == run.id)
            .all()
        )
        return _verification_to_response(run, findings)

    @app.post(
        "/api/v1/tasks/{task_id}/approve",
        response_model=TaskApproveResponse,
        tags=["collaboration"],
    )
    def approve_task(
        task_id: str,
        payload: TaskApproveRequest,
        db: Annotated[Session, Depends(get_db)],
    ) -> TaskApproveResponse:
        task = db.query(Task).filter(Task.id == task_id).one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found.")
        svc = GitHubCollaborationService(cfg, github_client=github_client)
        outcome = svc.approve_task(
            db,
            task_id=task_id,
            create_draft_pr=payload.create_draft_pr,
            target_branch=payload.target_branch,
            comment=payload.comment,
            actor_id=payload.actor_id,
        )
        return TaskApproveResponse(
            task_id=outcome.task_id,
            state=outcome.state,
            branch=outcome.branch,
            pr_url=outcome.pr_url,
            audit_id=outcome.audit_id,
            review_summary=outcome.review_summary,
        )

    @app.post(
        "/api/v1/tasks/{task_id}/reject",
        response_model=TaskRejectResponse,
        tags=["collaboration"],
    )
    def reject_task(
        task_id: str,
        payload: TaskRejectRequest,
        db: Annotated[Session, Depends(get_db)],
    ) -> TaskRejectResponse:
        task = db.query(Task).filter(Task.id == task_id).one_or_none()
        if task is None:
            raise HTTPException(status_code=404, detail="Task not found.")
        svc = GitHubCollaborationService(cfg, github_client=github_client)
        outcome = svc.reject_task(
            db,
            task_id=task_id,
            reason=payload.reason,
            actor_id=payload.actor_id,
        )
        return TaskRejectResponse(
            task_id=outcome.task_id,
            state=outcome.state,
            audit_id=outcome.audit_id,
        )

    return app
