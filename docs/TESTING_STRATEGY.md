# CODEFORGE X — Testing & Quality Assurance Strategy

**Status:** Phase 3 Specification (Pre-Implementation)  
**Date:** 2026-12-20

---

## 1. Testing Pyramid & Isolation Rules

Every subsystem must have a defined contract and automated test suite runnable via `uv run pytest`.

| Layer | Scope | External Dependencies | Target Speed | Marker |
|---|---|---|---|---|
| **Unit Tests** | Pure logic: Tree-sitter symbol extractors, RKG edge builders, `unidiff` validator, Patch Confidence scorer, loop detector | None (in-memory / fixtures) | `< 10s` | `unit` |
| **Contract & Schema Tests** | Pydantic `EngineeringEvent` backward-compat (`_DEPRECATED_FIELDS`), OpenAPI schema stability, Alembic migrations | Ephemeral SQLite / Postgres | `< 15s` | `contract` |
| **Integration Tests** | Ingestion -> Tree-sitter -> Postgres RKG -> Qdrant retrieval; Semgrep CLI SARIF parsing | Dockerized Postgres/Qdrant/Semgrep | `< 60s` | `integration` |
| **Security & Adversarial Tests** | Malicious `.git/hooks`, symlink escape, zip-bomb caps, prompt-injection payloads, secret redaction | `DockerWorkspace` (`network=none`) | `< 60s` | `security` |
| **End-to-End (E2E) Tests** | Full task lifecycle: Issue -> RKG -> Groq/Mock LLM -> Patch -> Test/Semgrep -> Confidence -> Mocked GitHub PR | Full stack + recorded/live LLM | `< 3m` | `e2e` |

---

## 2. Specific Verification Gates

1. **No-Mock-Lie Policy:** Unit tests may mock LLM responses using deterministic recorded fixtures, but `integration` and `security` tests must execute real `tree-sitter` parses, real `git apply --check`, real `semgrep --sarif` containers, and real `DockerWorkspace` network isolation checks (verifying `curl` fails inside `--network=none`).
2. **Static Quality Gates (CI):**
   - `ruff check` & `ruff format --check`
   - `pyright` (strict/standard mode, zero `# type: ignore` without justification)
   - `pytest -m "unit or contract"` on every PR; `integration` + `security` on merge/main.
3. **Event Compatibility Gate:** Following `software-agent-sdk/AGENTS.md`, golden JSON fixtures for every `schema_version` of `EngineeringEvent` must load cleanly across upgrades.
