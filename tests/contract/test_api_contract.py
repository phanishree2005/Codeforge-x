"""API, schema, and backward-compatibility contract tests."""

import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeforge.api import create_app
from codeforge.config import Settings
from codeforge.models import EngineeringEvent
from codeforge.orchestrator import LLMResult
from codeforge.verification import ParsedStaticFinding, TestExecutionResult


class _ContractSandbox:
    def run_tests(
        self, *, workspace: Path, patch_diff: str, test_paths: list[str]
    ) -> TestExecutionResult:
        return TestExecutionResult(
            tests_selected=max(1, len(test_paths)),
            tests_passed=max(1, len(test_paths)),
            tests_failed=0,
            output="ok",
        )


class _ContractSemgrep:
    def scan(self, workspace: Path) -> list[ParsedStaticFinding]:
        return []


class _ContractMockLLM:
    def complete(self, *, model: str, system_prompt: str, user_prompt: str) -> LLMResult:
        if "unified diff" in system_prompt.lower():
            return LLMResult(
                content=(
                    "```diff\n"
                    "--- a/main.py\n"
                    "+++ b/main.py\n"
                    "@@ -1,1 +1,1 @@\n"
                    "-print('ok')\n"
                    "+print('fixed')\n"
                    "```"
                ),
                prompt_tokens=50,
                completion_tokens=20,
                cost_usd=0.0005,
            )
        return LLMResult(
            content="Root cause in main.py",
            prompt_tokens=40,
            completion_tokens=15,
            cost_usd=0.0004,
        )


@pytest.mark.contract
def test_health_and_error_contracts(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'api.db'}",
        workspaces_dir=tmp_path / "workspaces",
    )
    client = TestClient(
        create_app(
            settings,
            llm_client=_ContractMockLLM(),
            sandbox_runner=_ContractSandbox(),
            static_runner=_ContractSemgrep(),
        )
    )

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["db"] == "up"

    bad_repo = client.post(
        "/api/v1/repositories",
        json={"name": "bad", "remote_url": "http://127.0.0.1/repo.git", "branch": "main"},
    )
    assert bad_repo.status_code == 400
    body = bad_repo.json()
    assert body["title"] == "Unsafe Repository"
    assert body["status"] == 400

    missing = client.get("/api/v1/repositories/nonexistent/snapshots/nonexistent")
    assert missing.status_code == 404
    assert missing.json()["status"] == 404


@pytest.mark.contract
def test_repository_ingestion_and_idempotency(tmp_path: Path) -> None:
    repo_dir = tmp_path / "api-repo"
    repo_dir.mkdir()
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "ci@codeforge.local"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "CI"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    (repo_dir / "main.py").write_text("print('ok')\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'idem.db'}",
        workspaces_dir=tmp_path / "workspaces",
        allow_local_git_repos=True,
    )
    client = TestClient(
        create_app(
            settings,
            llm_client=_ContractMockLLM(),
            sandbox_runner=_ContractSandbox(),
            static_runner=_ContractSemgrep(),
        )
    )

    first = client.post(
        "/api/v1/repositories",
        headers={"Idempotency-Key": "req-001"},
        json={"name": "api-repo", "remote_url": str(repo_dir), "branch": "main"},
    )
    assert first.status_code == 202
    first_data = first.json()

    second = client.post(
        "/api/v1/repositories",
        headers={"Idempotency-Key": "req-001"},
        json={"name": "api-repo", "remote_url": str(repo_dir), "branch": "main"},
    )
    assert second.status_code == 202
    assert second.json()["snapshot_id"] == first_data["snapshot_id"]

    status_resp = client.get(
        f"/api/v1/repositories/{first_data['repo_id']}/snapshots/{first_data['snapshot_id']}"
    )
    assert status_resp.status_code == 200
    assert status_resp.json()["file_count"] == 1

    query_resp = client.post(
        f"/api/v1/repositories/{first_data['repo_id']}/snapshots/{first_data['snapshot_id']}/query",
        json={"query": "main", "token_budget": 4096, "include_impact_graph": True},
    )
    assert query_resp.status_code == 200
    assert "chunks" in query_resp.json()
    assert "impacted_tests" in query_resp.json()

    task_resp = client.post(
        "/api/v1/tasks",
        headers={"Idempotency-Key": "task-001"},
        json={
            "repo_id": first_data["repo_id"],
            "snapshot_id": first_data["snapshot_id"],
            "issue_title": "Fix greeting",
            "issue_body": "Change ok to fixed in main.py",
        },
    )
    assert task_resp.status_code == 202
    task_data = task_resp.json()
    assert task_data["state"] == "Completed"
    assert "+print('fixed')" in task_data["patch_diff"]

    events_resp = client.get(f"/api/v1/tasks/{task_data['task_id']}/events")
    assert events_resp.status_code == 200
    assert len(events_resp.json()["events"]) == 4

    verify_resp = client.post(f"/api/v1/tasks/{task_data['task_id']}/verify")
    assert verify_resp.status_code == 200
    v_data = verify_resp.json()
    assert v_data["confidence"]["passed_gate"] is True
    assert v_data["semgrep_blocking_count"] == 0

    get_verify = client.get(f"/api/v1/tasks/{task_data['task_id']}/verification")
    assert get_verify.status_code == 200
    assert get_verify.json()["verification_run_id"] == v_data["verification_run_id"]

    approve_resp = client.post(
        f"/api/v1/tasks/{task_data['task_id']}/approve",
        json={"create_draft_pr": False, "target_branch": "main", "actor_id": "lead"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["state"] == "Approved"

    # Re-approving an already Approved task returns 409 Conflict
    second_approve = client.post(
        f"/api/v1/tasks/{task_data['task_id']}/approve",
        json={"create_draft_pr": False, "target_branch": "main", "actor_id": "lead"},
    )
    assert second_approve.status_code == 409


@pytest.mark.contract
def test_engineering_event_backward_compatibility() -> None:
    historical_payload = {
        "schema_version": 1,
        "seq": 0,
        "event_type": "agent.planned",
        "payload": {"files": ["src/app.py"]},
        "legacy_agent_step": "deprecated-value",
    }
    event = EngineeringEvent.model_validate(historical_payload)
    assert event.event_type == "agent.planned"
    assert event.seq == 0
