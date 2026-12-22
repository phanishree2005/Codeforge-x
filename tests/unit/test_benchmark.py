"""Unit tests for the reproducible Benchmark & Ablation ExperimentRunner."""

import subprocess
from pathlib import Path

import pytest

from codeforge.benchmark import AblationConfig, BenchmarkCase, ExperimentRunner
from codeforge.config import Settings
from codeforge.models.session import build_engine, init_db, make_session_factory
from codeforge.orchestrator import LLMResult
from codeforge.verification import ParsedStaticFinding, TestExecutionResult


class _BenchLLM:
    def complete(self, *, model: str, system_prompt: str, user_prompt: str) -> LLMResult:
        if "unified diff" in system_prompt.lower():
            return LLMResult(
                content=(
                    "```diff\n"
                    "--- a/src/calc.py\n"
                    "+++ b/src/calc.py\n"
                    "@@ -1,2 +1,2 @@\n"
                    " def add(a: int, b: int) -> int:\n"
                    "-    return a - b\n"
                    "+    return a + b\n"
                    "```"
                ),
                prompt_tokens=80,
                completion_tokens=40,
                cost_usd=0.001,
            )
        return LLMResult(
            content="Fix add()", prompt_tokens=60, completion_tokens=20, cost_usd=0.0005
        )


class _BenchSandbox:
    def run_tests(
        self, *, workspace: Path, patch_diff: str, test_paths: list[str]
    ) -> TestExecutionResult:
        return TestExecutionResult(tests_selected=1, tests_passed=1, tests_failed=0, output="ok")


class _BenchSemgrep:
    def scan(self, workspace: Path) -> list[ParsedStaticFinding]:
        return []


@pytest.mark.unit
def test_experiment_runner_compares_rkg_ablations(tmp_path: Path) -> None:
    repo_dir = tmp_path / "bench-repo"
    (repo_dir / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "b@codeforge.local"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "B"], cwd=repo_dir, check=True, capture_output=True
    )
    (repo_dir / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n")
    subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo_dir, check=True, capture_output=True)

    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'bench.db'}",
        workspaces_dir=tmp_path / "workspaces",
        allow_local_git_repos=True,
    )
    engine = build_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    runner = ExperimentRunner(
        settings,
        llm_client=_BenchLLM(),
        sandbox_runner=_BenchSandbox(),
        static_runner=_BenchSemgrep(),
    )
    case = BenchmarkCase(
        case_id="calc-001",
        repo_url=str(repo_dir),
        branch="main",
        issue_title="add subtracts",
        issue_body="Fix add in src/calc.py",
        gold_files=("src/calc.py",),
    )

    with session_factory() as db:
        with_rkg = runner.run_ablation(
            db, cases=[case], config=AblationConfig(name="rkg-on", rkg_enabled=True)
        )
        assert with_rkg.cases_total == 1
        assert with_rkg.cases_passed == 1
        assert with_rkg.pass_rate == 1.0
        assert with_rkg.mean_recall_at_5 == 1.0

        without_rkg = runner.run_ablation(
            db, cases=[case], config=AblationConfig(name="rkg-off", rkg_enabled=False)
        )
        assert without_rkg.mean_recall_at_5 == 0.0
