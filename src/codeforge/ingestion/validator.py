"""Security validators for untrusted repository URLs, symlinks, and secrets."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from codeforge.config import Settings


class UnsafeRepositoryError(ValueError):
    """Raised when an untrusted repository fails security validation."""


@dataclass(frozen=True, slots=True)
class SecretFinding:
    """Redacted metadata for a detected secret pattern."""

    rule_id: str
    line_number: int


_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-pat", re.compile(r"\b(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("groq-api-key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
    ("openai-api-key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("private-key-header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)

_BLOCKED_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "0.0.0.0"})


def validate_remote_url(remote_url: str, settings: Settings) -> None:
    """Validate that a Git remote URL uses an allowed scheme and non-internal host."""
    candidate = remote_url.strip()
    if not candidate:
        raise UnsafeRepositoryError("Remote URL must not be empty.")

    if settings.allow_local_git_repos and Path(candidate).exists():
        return

    parsed = urlparse(candidate)
    if parsed.scheme not in settings.allowed_git_schemes:
        allowed = ", ".join(settings.allowed_git_schemes)
        raise UnsafeRepositoryError(
            f"Disallowed URL scheme '{parsed.scheme}'. Allowed: {allowed}."
        )

    host = (parsed.hostname or "").lower()
    if not host:
        raise UnsafeRepositoryError("Remote URL must include a valid hostname.")

    if host in _BLOCKED_HOSTS:
        raise UnsafeRepositoryError(f"Blocked internal/loopback host '{host}'.")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return

    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
        raise UnsafeRepositoryError(f"Blocked non-public IP address '{host}'.")


def verify_no_symlink_escape(root: Path, candidate: Path) -> None:
    """Reject any symlink whose resolved target escapes the snapshot root."""
    if not candidate.is_symlink():
        return
    resolved_root = root.resolve()
    resolved_target = candidate.resolve()
    if not resolved_target.is_relative_to(resolved_root):
        raise UnsafeRepositoryError(
            f"Symlink escape detected: '{candidate}' -> '{resolved_target}'."
        )


def scan_text_for_secrets(content: str) -> list[SecretFinding]:
    """Scan text for high-confidence secret patterns without retaining raw values."""
    findings: list[SecretFinding] = []
    for line_idx, line in enumerate(content.splitlines(), start=1):
        for rule_id, pattern in _SECRET_PATTERNS:
            if pattern.search(line):
                findings.append(SecretFinding(rule_id=rule_id, line_number=line_idx))
    return findings
