"""GitHub REST API client for authorized branch and Draft PR creation."""

from __future__ import annotations

import re
from typing import Protocol

import httpx

_GH_URL_RE = re.compile(r"https?://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?$")


def parse_github_owner_repo(remote_url: str) -> tuple[str, str] | None:
    """Extract (owner, repo) from a GitHub HTTPS URL, or return None."""
    match = _GH_URL_RE.match(remote_url.strip())
    if not match:
        return None
    return match.group(1), match.group(2)


class GitHubClient(Protocol):
    """Protocol for creating a branch and Draft PR on GitHub."""

    def create_draft_pr(
        self,
        *,
        owner: str,
        repo: str,
        branch: str,
        base_branch: str,
        title: str,
        body: str,
    ) -> str:
        """Create a Draft PR and return its HTML URL."""
        ...


class HttpxGitHubClient:
    """GitHub REST API v3 client using a control-plane token."""

    def __init__(self, *, token: str | None) -> None:
        self._token = token

    def create_draft_pr(
        self,
        *,
        owner: str,
        repo: str,
        branch: str,
        base_branch: str,
        title: str,
        body: str,
    ) -> str:
        if not self._token:
            raise RuntimeError("GITHUB_TOKEN is not configured for Draft PR creation.")

        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        with httpx.Client(timeout=20.0) as client:
            ref_resp = client.get(
                f"https://api.github.com/repos/{owner}/{repo}/git/ref/heads/{base_branch}",
                headers=headers,
            )
            ref_resp.raise_for_status()
            base_sha = ref_resp.json()["object"]["sha"]

            branch_resp = client.post(
                f"https://api.github.com/repos/{owner}/{repo}/git/refs",
                headers=headers,
                json={"ref": f"refs/heads/{branch}", "sha": base_sha},
            )
            if branch_resp.status_code not in (201, 422):
                branch_resp.raise_for_status()

            pr_resp = client.post(
                f"https://api.github.com/repos/{owner}/{repo}/pulls",
                headers=headers,
                json={
                    "title": title,
                    "head": branch,
                    "base": base_branch,
                    "body": body,
                    "draft": True,
                },
            )
            pr_resp.raise_for_status()
            return str(pr_resp.json()["html_url"])
