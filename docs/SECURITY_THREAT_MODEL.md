# CODEFORGE X — Security Threat Model & Trust Architecture

**Status:** Phase 3 Specification (Pre-Implementation)  
**Date:** 2026-12-20

---

## 1. Trust Boundaries & Assumptions

**Core Invariant:** *Every imported repository, issue description, PR comment, dependency manifest, and test output is treated as **untrusted, potentially adversarial input**.*

| Boundary | Untrusted Side | Trusted Side | Enforcement Mechanism |
|---|---|---|---|
| **B1: Ingestion Gate** | Remote Git URL, archive, issue text | `RepositoryIngestionService` | URL allowlist/scheme check (`https://` only, no `file://` SSRF), `git clone --no-recurse-submodules` (disable hooks via `core.hooksPath=/dev/null`), size/file-count caps |
| **B2: Execution Sandbox** | Target repo build/test scripts, agent shell | Host OS, Control Plane, DBs | Ephemeral `DockerWorkspace` (`--network=none`, non-root UID, read-only rootfs except `/workspace`, `--pids-limit=256`, `--memory=4g`, `--cpus=2`) |
| **B3: SAST Sidecar** | Target source files | Control Plane (MIT core) | Ephemeral Semgrep container (`--network=none`, `:ro` mount), SARIF JSON schema validation |
| **B4: LLM Context** | Repo comments/docstrings/issues | `AIOrchestrationService` | Prompt-injection delimiter framing + instruction hierarchy + output diff/tool validation |
| **B5: External Collaboration** | Agent-generated branch/PR | GitHub API | Mandatory **Human Approval Gate** (`AwaitingApproval` state) + short-lived scoped GitHub App token |

---

## 2. STRIDE Threat Analysis & Mitigations

| Threat | Attack Vector | Impact | Mitigation |
|---|---|---|---|
| **Spoofing** | Forged webhook or unauthorized API caller | Unauthorized job execution or PR creation | HMAC-SHA256 webhook signature verification; JWT/API-key auth (`openhands.agent_server.auth` pattern) |
| **Tampering** | Malicious `.git/hooks`, `postinstall` scripts, or symlink traversal during ingestion | Host RCE or arbitrary file read | Disable Git hooks (`core.hooksPath=/dev/null`), reject symlinks escaping repo root, run all builds/tests in `DockerWorkspace` |
| **Repudiation** | Agent pushes code or alters files without traceability | Unattributable changes | Immutable `audit_logs` table (append-only actor, action, resource, SHA-256 diff hash, timestamp) |
| **Information Disclosure** | Repo contains `.env` / API keys leaked to LLM or logs; SSRF from sandbox | Secret exfiltration | Pre-indexing secret scanner + `openhands.agent_server._secret_redaction` on all LLM prompts/logs; `--network=none` in sandboxes |
| **Denial of Service** | Zip bomb, million-file repo, pathological regex/CST, infinite agent loop | Exhausted disk/CPU/LLM budget | Ingestion caps (`max_repo_mb=500`, `max_files=50000`), Tree-sitter parse timeout, loop detector (3 identical calls), token/cost budget caps |
| **Elevation of Privilege** | Prompt injection in issue/code comments tricks agent into running `curl ... \| sh` or modifying CI secrets | Sandbox escape or token theft | `SecurityAnalyzer` + `shell_parser.py` AST risk scoring, `ConfirmationPolicy` for high-risk actions, zero host secrets mounted in sandbox |

---

## 3. Protection Against Prompt Injection in Repository Content

1. **Structural Separation:** Untrusted code snippets and issue descriptions are wrapped in explicit data-only XML tags (`<untrusted_repo_context>` / `<untrusted_issue>`) with system-prompt instructions forbidding execution of directives found inside data tags.
2. **Pre-Execution Tool Policy:** Even if an LLM is misled by injected text, `SecurityAnalyzer` (`openhands.sdk.security`) parses every shell command's AST (`_shell_ast.py`) and blocks network exfiltration, credential-path access, and destructive commands.
3. **Human-in-the-Loop External Gate:** No `git push` or GitHub PR creation can execute without an explicit `POST /api/v1/tasks/{id}/approve` from an authenticated human user.

---

## 4. Authentication, Authorization, Secret Management & Audit Logging

- **Authentication:** API Gateway enforces Bearer JWT (for UI/users) or scoped API keys (for CLI/CI), with constant-time hash comparison.
- **Authorization (RBAC):** Roles: `viewer` (read repos/reports), `engineer` (run analysis/patches, approve PRs), `admin` (manage providers, policies, quotas).
- **Secret Management:** LLM keys (e.g., `GROQ_API_KEY`) and GitHub App private keys live exclusively in the Control Plane environment/vault—**never** injected into `DockerWorkspace` containers.
- **Audit Logging:** Every ingestion, sandbox command, Semgrep scan, approval decision, and GitHub API call writes a structured record to `audit_logs` and OpenTelemetry traces.
