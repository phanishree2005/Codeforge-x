"""FastAPI /api/v1 gateway for CODEFORGE X."""

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from codeforge import __version__
from codeforge.config import Settings, get_settings
from codeforge.ingestion import (
    IngestionError,
    IngestionLimitError,
    IngestionService,
    UnsafeRepositoryError,
)
from codeforge.models import (
    HealthResponse,
    ProblemDetail,
    RepositoryCreateRequest,
    RepositoryCreateResponse,
    Snapshot,
    SnapshotStatusResponse,
)
from codeforge.models.session import build_engine, init_db, make_session_factory, session_scope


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


def create_app(settings: Settings | None = None) -> FastAPI:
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
        service = IngestionService(cfg)
        snapshot = service.ingest_repository(
            db,
            name=payload.name,
            remote_url=payload.remote_url,
            branch=payload.branch,
            idempotency_key=idempotency_key,
        )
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

    return app
