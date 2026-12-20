"""Unit tests for untrusted repository security validators."""

from pathlib import Path

import pytest

from codeforge.config import Settings
from codeforge.ingestion.validator import (
    UnsafeRepositoryError,
    scan_text_for_secrets,
    validate_remote_url,
    verify_no_symlink_escape,
)


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "file:///etc/passwd",
        "http://github.com/org/repo.git",
        "https://localhost/org/repo.git",
        "https://127.0.0.1/org/repo.git",
        "https://192.168.1.10/org/repo.git",
        "https://10.0.0.5/org/repo.git",
    ],
)
def test_validate_remote_url_rejects_unsafe(bad_url: str) -> None:
    settings = Settings(allow_local_git_repos=False)
    with pytest.raises(UnsafeRepositoryError):
        validate_remote_url(bad_url, settings)


@pytest.mark.unit
def test_validate_remote_url_allows_public_https() -> None:
    settings = Settings(allow_local_git_repos=False)
    validate_remote_url("https://github.com/OpenHands/OpenHands.git", settings)


@pytest.mark.unit
def test_scan_text_for_secrets_redacts_values() -> None:
    sample = (
        "GROQ_API_KEY=gsk_1234567890abcdefghijklmnop\n"
        "AWS=AKIAIOSFODNN7EXAMPLE\n"
        "clean_line = 42\n"
    )
    findings = scan_text_for_secrets(sample)
    assert len(findings) == 2
    assert findings[0].rule_id == "groq-api-key"
    assert findings[0].line_number == 1
    assert findings[1].rule_id == "aws-access-key"
    assert findings[1].line_number == 2


@pytest.mark.unit
def test_verify_no_symlink_escape_rejects_outside_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret", encoding="utf-8")

    link = root / "leak.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        # Windows hosts without Developer Mode disallow unprivileged symlinks;
        # simulate a symlink pointing outside the snapshot root.
        link.write_text("placeholder", encoding="utf-8")
        orig_is_symlink = Path.is_symlink
        orig_resolve = Path.resolve

        def _fake_is_symlink(self: Path) -> bool:
            return True if self == link else orig_is_symlink(self)

        def _fake_resolve(self: Path, strict: bool = False) -> Path:
            return outside.resolve() if self == link else orig_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink)
        monkeypatch.setattr(Path, "resolve", _fake_resolve)

    with pytest.raises(UnsafeRepositoryError, match="Symlink escape"):
        verify_no_symlink_escape(root, link)
