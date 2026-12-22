"""Controlled ablation experiment runner measuring actual pass rate, recall, and latency."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from codeforge.config import Settings
from codeforge.ingestion import IngestionService
from codeforge.intelligence import RKGService
from codeforge.orchestrator import LLMClient, OrchestratorService
from codeforge.verification import SandboxRunner, StaticAnalysisRunner, VerificationService


@dataclass(frozen=True, slots=True)
class BenchmarkCase:
    """Single reproducible benchmark instance."""

    case_id: str
    repo_url: str
    branch: str
    issue_title: str
    issue_body: str
    gold_files: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AblationConfig:
    """Toggleable engineering capabilities for controlled A/B ablations."""

    name: str
    rkg_enabled: bool = True
    verify_enabled: bool = True
    token_budget: int = 12000


@dataclass(frozen=True, slots=True)
class CaseResult:
    """Observed metrics for one benchmark case under one ablation."""

    case_id: str
    passed: bool
    recall_at_5: float
    latency_ms: int
    total_tokens: int
    total_cost_usd: float
    confidence_score: float | None


@dataclass(slots=True)
class BenchmarkReport:
    """Aggregated empirical metrics across all cases for an ablation config."""

    ablation_name: str
    cases_total: int
    cases_passed: int
    pass_rate: float
    mean_recall_at_5: float
    mean_latency_ms: float
    total_tokens: int
    total_cost_usd: float
    results: list[CaseResult] = field(default_factory=list)


class ExperimentRunner:
    """Runs reproducible ablations and records actual observed metrics."""

    def __init__(
        self,
        settings: Settings,
        *,
        llm_client: LLMClient,
        sandbox_runner: SandboxRunner,
        static_runner: StaticAnalysisRunner,
    ) -> None:
        self._settings = settings
        self._llm = llm_client
        self._sandbox = sandbox_runner
        self._static = static_runner

    def run_ablation(
        self,
        db: Session,
        *,
        cases: list[BenchmarkCase],
        config: AblationConfig,
    ) -> BenchmarkReport:
        """Execute all cases under `config` and aggregate measured results."""
        results: list[CaseResult] = []
        ingestion = IngestionService(self._settings)
        rkg = RKGService()
        orch = OrchestratorService(self._settings, llm_client=self._llm, rkg_service=rkg)
        verifier = VerificationService(
            sandbox_runner=self._sandbox,
            static_runner=self._static,
            rkg_service=rkg,
        )

        for case in cases:
            t0 = time.perf_counter()
            snap = ingestion.ingest_repository(
                db,
                name=case.case_id,
                remote_url=case.repo_url,
                branch=case.branch,
                actor_id="benchmark",
            )
            if config.rkg_enabled:
                rkg.index_snapshot(db, snap.id)
                ctx = rkg.query_context(
                    db,
                    snapshot_id=snap.id,
                    query=f"{case.issue_title}\n{case.issue_body}",
                    token_budget=config.token_budget,
                    include_impact_graph=True,
                )
                top5_files = {c.file_path for c in ctx.chunks[:5]}
                gold_set = set(case.gold_files)
                recall_at_5 = (len(top5_files & gold_set) / len(gold_set)) if gold_set else 0.0
            else:
                recall_at_5 = 0.0

            task = orch.run_task(
                db,
                repo_id=snap.repo_id,
                snapshot_id=snap.id,
                issue_title=case.issue_title,
                issue_body=case.issue_body,
                token_budget=config.token_budget,
                actor_id="benchmark",
            )

            passed = task.state == "Completed"
            conf: float | None = None
            if config.verify_enabled and task.patch_diff:
                v_run = verifier.verify_task(db, task_id=task.id, actor_id="benchmark")
                passed = v_run.passed_gate
                conf = v_run.confidence_score

            latency_ms = int((time.perf_counter() - t0) * 1000)
            results.append(
                CaseResult(
                    case_id=case.case_id,
                    passed=passed,
                    recall_at_5=round(recall_at_5, 4),
                    latency_ms=latency_ms,
                    total_tokens=task.total_tokens,
                    total_cost_usd=round(task.total_cost_usd, 6),
                    confidence_score=conf,
                )
            )

        total = len(results)
        passed_count = sum(1 for r in results if r.passed)
        mean_recall = round(sum(r.recall_at_5 for r in results) / total, 4) if total else 0.0
        mean_lat = round(sum(r.latency_ms for r in results) / total, 2) if total else 0.0
        return BenchmarkReport(
            ablation_name=config.name,
            cases_total=total,
            cases_passed=passed_count,
            pass_rate=round(passed_count / total, 4) if total else 0.0,
            mean_recall_at_5=mean_recall,
            mean_latency_ms=mean_lat,
            total_tokens=sum(r.total_tokens for r in results),
            total_cost_usd=round(sum(r.total_cost_usd for r in results), 6),
            results=results,
        )


def _unused_path_hint(p: Path) -> str:
    return str(p)
