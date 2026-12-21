"""Patch Confidence Framework implementing TECHNICAL_DESIGN.md scoring."""

from __future__ import annotations

from codeforge.models.schemas import ConfidenceBreakdown
from codeforge.verification.sandbox import TestExecutionResult
from codeforge.verification.semgrep_adapter import ParsedStaticFinding


def compute_patch_confidence(
    *,
    test_result: TestExecutionResult,
    findings: list[ParsedStaticFinding],
    diff_text: str,
    evidence_chunks: int,
    threshold: float = 0.75,
) -> ConfidenceBreakdown:
    """Compute weighted Patch Confidence score C in [0, 1] and gate status."""
    total_tests = test_result.tests_passed + test_result.tests_failed
    s_test = (test_result.tests_passed / total_tests) if total_tests > 0 else 0.5

    blocking = sum(1 for f in findings if f.severity == "ERROR")
    warnings = sum(1 for f in findings if f.severity == "WARNING")
    s_sast = max(0.0, 1.0 - (0.5 * blocking + 0.1 * warnings))

    changed_lines = sum(
        1
        for line in diff_text.splitlines()
        if (line.startswith("+") and not line.startswith("+++"))
        or (line.startswith("-") and not line.startswith("---"))
    )
    # Minimal surgical diffs score near 1.0; very large diffs decay smoothly.
    s_diff = max(0.2, 1.0 - (changed_lines / 500.0))

    s_evidence = min(1.0, evidence_chunks / 3.0) if evidence_chunks > 0 else 0.3

    total = round(0.45 * s_test + 0.25 * s_sast + 0.15 * s_diff + 0.15 * s_evidence, 4)
    passed_gate = total >= threshold and blocking == 0 and test_result.tests_failed == 0

    return ConfidenceBreakdown(
        s_test=round(s_test, 4),
        s_sast=round(s_sast, 4),
        s_diff=round(s_diff, 4),
        s_evidence=round(s_evidence, 4),
        total=total,
        passed_gate=passed_gate,
    )
