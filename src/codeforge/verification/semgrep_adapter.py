"""LGPL-2.1-isolated Semgrep SARIF 2.1.0 adapter."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ParsedStaticFinding:
    """Normalized finding parsed from Semgrep SARIF 2.1.0 output."""

    rule_id: str
    severity: str
    file_path: str
    start_line: int
    cwe: str | None
    message: str


class StaticAnalysisRunner(Protocol):
    """Protocol for running static analysis across an isolated process/container boundary."""

    def scan(self, workspace: Path) -> list[ParsedStaticFinding]:
        """Scan a workspace directory and return normalized static findings."""
        ...


def _map_sarif_level(level: str) -> str:
    mapping = {"error": "ERROR", "warning": "WARNING", "note": "INFO"}
    return mapping.get(level.lower(), "WARNING")


def parse_sarif_report(sarif_json: str) -> list[ParsedStaticFinding]:
    """Parse SARIF 2.1.0 JSON into normalized ParsedStaticFinding records."""
    if not sarif_json.strip():
        return []

    data: dict[str, Any] = json.loads(sarif_json)
    findings: list[ParsedStaticFinding] = []

    for run in data.get("runs", []):
        rules_meta: dict[str, str | None] = {}
        driver = run.get("tool", {}).get("driver", {})
        for rule in driver.get("rules", []):
            rid = str(rule.get("id", ""))
            tags = rule.get("properties", {}).get("tags", [])
            cwe_tag = next((str(t) for t in tags if str(t).upper().startswith("CWE-")), None)
            rules_meta[rid] = cwe_tag

        for result in run.get("results", []):
            rule_id = str(result.get("ruleId", "unknown-rule"))
            severity = _map_sarif_level(str(result.get("level", "warning")))
            message = str(result.get("message", {}).get("text", "")).strip()

            file_path = ""
            start_line = 1
            locations = result.get("locations", [])
            if locations:
                phys = locations[0].get("physicalLocation", {})
                file_path = str(phys.get("artifactLocation", {}).get("uri", ""))
                start_line = int(phys.get("region", {}).get("startLine", 1) or 1)

            findings.append(
                ParsedStaticFinding(
                    rule_id=rule_id,
                    severity=severity,
                    file_path=file_path,
                    start_line=start_line,
                    cwe=rules_meta.get(rule_id),
                    message=message,
                )
            )

    return findings


class DockerSemgrepRunner:
    """Invokes Semgrep strictly inside an isolated --network=none read-only container."""

    def __init__(self, *, image: str = "returntocorp/semgrep", timeout_s: int = 120) -> None:
        self._image = image
        self._timeout_s = timeout_s

    def scan(self, workspace: Path) -> list[ParsedStaticFinding]:
        cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "-v",
            f"{workspace.resolve()}:/src:ro",
            self._image,
            "semgrep",
            "scan",
            "--config",
            "auto",
            "--sarif",
            "--quiet",
            "/src",
        ]
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=self._timeout_s,
            check=False,
        )
        # Semgrep returns 0 (clean) or 1 (findings found); >1 indicates tool error.
        # Docker CLI on Windows may also return 1 when the daemon pipe is unavailable.
        if proc.returncode not in (0, 1) or (
            proc.returncode == 1 and not proc.stdout.strip() and proc.stderr.strip()
        ):
            raise RuntimeError(
                f"Semgrep container failed (exit {proc.returncode}): {proc.stderr.strip()}"
            )
        return parse_sarif_report(proc.stdout)
