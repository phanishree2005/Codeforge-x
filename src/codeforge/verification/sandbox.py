"""Sandboxed test execution and pre-execution shell risk analysis."""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True, slots=True)
class TestExecutionResult:
    """Outcome of a sandboxed test suite run."""

    tests_selected: int
    tests_passed: int
    tests_failed: int
    output: str


class SandboxRunner(Protocol):
    """Protocol for running tests against a patched workspace in isolation."""

    def run_tests(
        self,
        *,
        workspace: Path,
        patch_diff: str,
        test_paths: list[str],
    ) -> TestExecutionResult:
        """Apply patch to an isolated copy and run selected tests."""
        ...


class ShellRiskAnalyzer:
    """Blocks dangerous, interactive, or exfiltration shell commands."""

    _BLOCKED_PATTERNS: tuple[re.Pattern[str], ...] = (
        re.compile(r"\brm\s+-rf\s+/(?:\s|$)"),
        re.compile(r"\b(?:curl|wget)\b.*\|\s*(?:sh|bash)\b"),
        re.compile(r"\b(?:vim|vi|nano|emacs|less)\b"),
        re.compile(r"(?:~/.ssh|/etc/shadow|\.env\b)"),
    )

    def is_safe(self, command: str) -> bool:
        """Return True if command does not match any blocked risk pattern."""
        return not any(p.search(command) for p in self._BLOCKED_PATTERNS)


class DockerSandboxRunner:
    """Runs pytest inside an ephemeral --network=none Docker container."""

    def __init__(self, *, image: str = "python:3.13-slim", timeout_s: int = 300) -> None:
        self._image = image
        self._timeout_s = timeout_s

    def run_tests(
        self,
        *,
        workspace: Path,
        patch_diff: str,
        test_paths: list[str],
    ) -> TestExecutionResult:
        with tempfile.TemporaryDirectory(prefix="cfx-sbx-") as tmp_dir:
            sandbox_ws = Path(tmp_dir) / "repo"
            shutil.copytree(workspace, sandbox_ws)

            apply_proc = subprocess.run(
                ["git", "-C", str(sandbox_ws), "apply", "-"],
                input=patch_diff,
                text=True,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if apply_proc.returncode != 0:
                return TestExecutionResult(
                    tests_selected=len(test_paths),
                    tests_passed=0,
                    tests_failed=max(1, len(test_paths)),
                    output=f"Patch apply failed: {apply_proc.stderr.strip()}",
                )

            targets = test_paths or ["tests"]
            cmd = [
                "docker",
                "run",
                "--rm",
                "--network=none",
                "--cpus=2",
                "--memory=2g",
                "--pids-limit=256",
                "-v",
                f"{sandbox_ws.resolve()}:/workspace",
                "-w",
                "/workspace",
                self._image,
                "pytest",
                "-q",
                *targets,
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=self._timeout_s,
                check=False,
            )
            combined_out = (proc.stdout + "\n" + proc.stderr).strip()
            if proc.returncode != 0 and (
                "dockerDesktopLinuxEngine" in proc.stderr
                or "Cannot connect to the Docker daemon" in proc.stderr
            ):
                raise RuntimeError(f"Docker sandbox unavailable: {proc.stderr.strip()}")
            passed = len(targets) if proc.returncode == 0 else 0
            failed = 0 if proc.returncode == 0 else max(1, len(targets))
            return TestExecutionResult(
                tests_selected=len(targets),
                tests_passed=passed,
                tests_failed=failed,
                output=combined_out,
            )
