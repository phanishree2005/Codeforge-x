"""Unit tests for PatchValidator and OrchestratorService self-recovery."""

import subprocess
from pathlib import Path

import pytest

from codeforge.config import Settings
from codeforge.ingestion import IngestionService
from codeforge.intelligence import RKGService
from codeforge.models.db import EngineeringEventRecord
from codeforge.models.session import build_engine, init_db, make_session_factory
from codeforge.orchestrator import (
    LLMResult,
    OrchestratorService,
    PatchValidationError,
    extract_unified_diff,
    validate_unified_diff,
)


class _ScriptedLLM:
    """Deterministic fake LLM returning scripted responses in sequence."""

    def __init__(self, responses: list[str]) -> None:
        self._responses = responses
        self._idx = 0

    def complete(self, *, model: str, system_prompt: str, user_prompt: str) -> LLMResult:
        text = self._responses[min(self._idx, len(self._responses) - 1)]
        self._idx += 1
        return LLMResult(content=text, prompt_tokens=100, completion_tokens=50, cost_usd=0.001)


@pytest.mark.unit
def test_patch_validator_rejects_unsafe_and_malformed_diffs() -> None:
    with pytest.raises(PatchValidationError, match="empty"):
        validate_unified_diff("")

    traversal_diff = (
        "--- a/../../etc/passwd\n"
        "+++ b/../../etc/passwd\n"
        "@@ -1,1 +1,1 @@\n"
        "-old\n"
        "+new\n"
    )
    with pytest.raises(PatchValidationError, match="Unsafe patch target"):
        validate_unified_diff(traversal_diff)

    fenced = "```diff\n--- a/app.py\n+++ b/app.py\n@@ -1,1 +1,1 @@\n-a\n+b\n```"
    extracted = extract_unified_diff(fenced)
    assert validate_unified_diff(extracted) == ["app.py"]


@pytest.mark.unit
def test_orchestrator_self_recovery_and_loop_detection(tmp_path: Path) -> None:
    repo_dir = tmp_path / "orch-repo"
    repo_dir.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "t@codeforge.local"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "T"], cwd=repo_dir, check=True, capture_output=True
    )
    (repo_dir / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'orch.db'}",
        workspaces_dir=tmp_path / "workspaces",
        allow_local_git_repos=True,
        max_task_retries=3,
    )
    engine = build_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    bad_diff = "```diff\n--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n-nonexistent\n+fixed\n```"
    good_diff = (
        "```diff\n"
        "--- a/calc.py\n"
        "+++ b/calc.py\n"
        "@@ -1,2 +1,2 @@\n"
        " def add(a: int, b: int) -> int:\n"
        "-    return a - b\n"
        "+    return a + b\n"
        "```"
    )

    with session_factory() as db:
        snap = IngestionService(settings).ingest_repository(
            db, name="orch-repo", remote_url=str(repo_dir), branch="main"
        )
        RKGService().index_snapshot(db, snap.id)

        # Case 1: Self-recovery succeeds on attempt 2 after hunk mismatch on attempt 1
        orch = OrchestratorService(
            settings,
            llm_client=_ScriptedLLM(
                ["Root cause: subtraction instead of addition.", bad_diff, good_diff]
            ),
        )
        task = orch.run_task(
            db,
            repo_id=snap.repo_id,
            snapshot_id=snap.id,
            issue_title="add() subtracts instead of adding",
            issue_body="Calling add(2, 3) returns -1 instead of 5.",
        )
        assert task.state == "Completed"
        assert task.patch_diff is not None
        assert "+    return a + b" in task.patch_diff
        events = (
            db.query(EngineeringEventRecord)
            .filter(EngineeringEventRecord.task_id == task.id)
            .order_by(EngineeringEventRecord.seq.asc())
            .all()
        )
        assert [e.event_type for e in events] == [
            "task.diagnosing",
            "task.diagnosed",
            "task.implementing",
            "task.recovery_retry",
            "task.completed",
        ]

        # Case 2: Loop detection triggers on 3 identical invalid diffs
        loop_orch = OrchestratorService(
            settings,
            llm_client=_ScriptedLLM(["Diagnosis", bad_diff, bad_diff, bad_diff]),
        )
        loop_task = loop_orch.run_task(
            db,
            repo_id=snap.repo_id,
            snapshot_id=snap.id,
            issue_title="Loop test",
            issue_body="Trigger loop detection.",
        )
        assert loop_task.state == "Failed"
        assert loop_task.error_message is not None
        assert "Loop detected" in loop_task.error_message
