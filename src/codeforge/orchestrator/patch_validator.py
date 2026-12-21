"""Strict unified diff parser and git-apply validator."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path, PurePosixPath

from unidiff.errors import UnidiffParseError
from unidiff.patch import PatchSet

_FENCE_RE = re.compile(r"```(?:diff|patch)?\s*\n(.*?)```", re.DOTALL)


class PatchValidationError(ValueError):
    """Raised when a generated patch is malformed, unsafe, or fails git apply --check."""


def extract_unified_diff(raw_text: str) -> str:
    """Extract unified diff content from raw LLM output (stripping markdown fences)."""
    match = _FENCE_RE.search(raw_text)
    text = match.group(1) if match else raw_text
    cleaned = text.strip()
    if cleaned and not cleaned.endswith("\n"):
        cleaned += "\n"
    return cleaned


def _validate_rel_path(raw_path: str) -> str:
    cleaned = raw_path.strip()
    if cleaned.startswith(("a/", "b/")):
        cleaned = cleaned[2:]
    if not cleaned or cleaned == "/dev/null":
        return ""
    pure = PurePosixPath(cleaned)
    if pure.is_absolute() or ".." in pure.parts or ".git" in pure.parts:
        raise PatchValidationError(f"Unsafe patch target path: '{raw_path}'.")
    return pure.as_posix()


def validate_unified_diff(diff_text: str, workspace: Path | None = None) -> list[str]:
    """Validate unified diff syntax, path safety, and optional git apply --check."""
    if not diff_text.strip():
        raise PatchValidationError("Generated patch is empty.")

    try:
        patch_set = PatchSet(diff_text)
    except UnidiffParseError as exc:
        raise PatchValidationError(f"Malformed unified diff: {exc}") from exc

    if len(patch_set) == 0:
        raise PatchValidationError("Patch contains no file hunks.")

    touched_files: list[str] = []
    for patched_file in patch_set:
        src = _validate_rel_path(patched_file.source_file)
        dst = _validate_rel_path(patched_file.target_file)
        target = dst or src
        if not target:
            raise PatchValidationError("Patch hunk has no valid source or target path.")
        touched_files.append(target)

    if workspace is not None and workspace.is_dir():
        proc = subprocess.run(
            ["git", "-C", str(workspace), "apply", "--check", "-"],
            input=diff_text,
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
        if proc.returncode != 0:
            raise PatchValidationError(
                f"git apply --check failed: {proc.stderr.strip() or proc.stdout.strip()}"
            )

    return touched_files
