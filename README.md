<div align="center">

# CODEFORGE X

### Autonomous Software Engineering Infrastructure

**Graph-Guided Repository Intelligence • Multi-Agent Verification • Security-First Sandboxing**

[![Python 3.12+](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Tree-sitter](https://img.shields.io/badge/Tree--sitter-CST%20Parsing-2B7489?style=for-the-badge)](https://tree-sitter.github.io/)
[![OpenHands SDK](https://img.shields.io/badge/OpenHands-Agent%20SDK-6E40C9?style=for-the-badge)](https://github.com/OpenHands/software-agent-sdk)
[![Ruff + Pyright](https://img.shields.io/badge/Lint%20%26%20Types-Ruff%20%2B%20Pyright-000000?style=for-the-badge)](https://docs.astral.sh/ruff/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)](./docs/INTEGRATION_STRATEGY.md)

[Architecture](#-system-architecture) • [Quickstart](#-quickstart-milestone-1) • [API](#-api-v1-surface) • [Security Model](#-security--trust-boundaries) • [Engineering Docs](#-engineering-documentation) • [Roadmap](#-development-roadmap)

</div>

---

## Why CODEFORGE X?

Most AI coding tools operate as **single-loop prompt wrappers**: they grep a few files, dump truncated context into an LLM, apply an unverified diff, and hope tests pass.

**CODEFORGE X** is engineered as a **security-first autonomous software engineering platform** designed for large, untrusted repositories:

1. **Every repository and issue is treated as untrusted input** — validated before a single line of code is parsed or executed.
2. **Cross-file understanding over naive grep** — combining `tree-sitter` AST/symbol extraction, a **Repository Knowledge Graph (RKG)**, and hybrid vector/BM25 retrieval.
3. **Independent verification before human approval** — separating planning, implementation, sandboxed test execution, and `LGPL-2.1`-isolated Semgrep SAST into distinct, auditable gates.

---

## Core Engineering & Research Capabilities

| Capability | Problem Solved | Design |
|---|---|---|
| **Repository Knowledge Graph (RKG)** | Single-file parsers miss cross-module dependencies | Maps files, symbols, `IMPORTS`, `CALLS`, `INHERITS`, and `TESTS` edges in PostgreSQL |
| **Cross-File Root Cause Intelligence** | Semgrep OSS is single-file/single-function only | Joins SARIF findings with RKG call/dependency graphs |
| **Adaptive Context Retrieval** | Full-repo prompts blow token budgets & dilute signal | Graph-guided + hybrid Qdrant/FTS retrieval packed within a strict token budget |
| **Change Impact Prediction** | Blindly running entire test suites is slow | Traverses reverse `CALLS`/`TESTS` edges to select minimal affected tests |
| **Multi-Agent Verification** | Single-loop agents self-approve broken patches | Independent Planner, Implementer, Verifier, and Security Reviewer roles |
| **Patch Confidence Framework** | Binary pass/fail hides regression & security risk | Calibrated score $C \in [0, 1]$ across tests, SAST, diff blast-radius, and evidence |
| **Self-Recovery Infrastructure** | Agents stall on hunk mismatches or tool loops | `git apply --check` feedback, 3-step loop detection, LiteLLM/Groq provider failover |
| **Engineering Experiment Framework** | Unmeasured agent claims are irreproducible | Controlled ablations vs. `SWE-agent` & vanilla `openhands-sdk` |

---

## System Architecture

CODEFORGE X uses a **modular Python monolith** (`codeforge-core`) for low-latency in-process intelligence, with strict **container isolation** for untrusted code execution and copyleft (`LGPL-2.1`) static analysis.

```mermaid
flowchart TB
    Client["CLI / Web UI / GitHub"] --> GW["FastAPI Gateway (/api/v1)"]
    GW --> ING["Untrusted Repo Ingestion Gate"]
    ING --> PARSE["Tree-sitter Parser + Symbol Indexer"]
    PARSE --> RKG[("Repository Knowledge Graph (PostgreSQL + Qdrant)")]

    GW --> ORCH["AI Orchestration Service (OpenHands SDK + Groq/LiteLLM)"]
    ORCH <--> RET["Adaptive Hybrid Retrieval Engine"]
    RET <--> RKG

    ORCH --> SEC["SecurityAnalyzer + Shell AST Guard"]
    SEC --> SBX["DockerWorkspace Sandbox (--network=none)"]
    SBX --> VER["Verification & Patch Confidence Engine"]
    VER --> SEM["Semgrep SARIF Container (LGPL-2.1 Isolated)"]
    VER -->|Explicit Human Approval| GH["GitHub Draft PR + Immutable Audit Log"]
```

---

## Upstream Ecosystem & Clean Boundaries

CODEFORGE X studies and integrates five real-world open-source ecosystems through explicit contracts — **without blindly merging upstream source code**:

| Upstream Project | License | Integration Boundary | Role in CODEFORGE X |
|---|---|---|---|
| **[OpenHands SDK](https://github.com/OpenHands/software-agent-sdk)** | MIT | `uv` / PyPI package | `AgentBase`, `LLM` (LiteLLM + Groq), `SecurityAnalyzer`, `DockerWorkspace` |
| **[Tree-sitter](https://github.com/tree-sitter/tree-sitter)** | MIT | In-process C/Python binding | Incremental CST parsing, S-expression queries, symbol/call extraction |
| **[Semgrep](https://github.com/semgrep/semgrep)** | **LGPL-2.1** | Isolated CLI container (`--sarif`) | SAST & CWE scanning across a strict OS/container boundary |
| **[OpenHands](https://github.com/OpenHands/OpenHands)** | MIT | OpenAPI / UI reference | Canvas UX & session-key architecture reference |
| **[SWE-agent](https://github.com/SWE-agent/SWE-agent)** | MIT | Benchmark baseline only | `unidiff` / ACI reference and Phase 9 evaluation baseline |

---

## Security & Trust Boundaries

- **Zero-Trust Ingestion:** Enforces `https://`-only URLs (blocking `file://`, `localhost`, and RFC 1918/link-local SSRF IPs), disables Git hooks (`core.hooksPath=/dev/null`) and submodules (`--no-recurse-submodules`), enables Windows `core.longpaths=true`, blocks symlink escapes, and enforces file-count and byte-size caps.
- **Secret Protection:** Scans ingested files for high-confidence secret patterns (`AKIA...`, `ghp_...`, `gsk_...`, `sk-...`, private key headers) and records **redacted metadata only** — never raw secret values.
- **Isolated Execution:** Untrusted builds and tests run in `--network=none` containers with zero host secrets mounted.
- **Human-in-the-Loop External Gate:** No branch push or Draft PR can occur without explicit human approval recorded in an immutable `audit_logs` table.

---

## Quickstart

**Current Implementation Status:** **Milestones 1–6 (Phases 1–10)** are implemented and verified (`25/25` unit & contract tests passing, `ruff` + `pyright` clean).

### Prerequisites
- Python `3.12` or `3.13`
- [`uv`](https://docs.astral.sh/uv/)
- `git`

### Setup & Verification

```bash
# 1. Clone the repository
git clone https://github.com/phanishree2005/Codeforge-x.git
cd Codeforge-x

# 2. Install runtime + dev dependencies
uv sync --dev

# 3. Run static analysis, type checking, and unit/contract tests
uv run ruff check src tests
uv run pyright
uv run pytest -v -m "unit or contract"

# 4. Start the FastAPI /api/v1 gateway
uv run uvicorn codeforge.api.app:create_app --factory --reload
```

Interactive OpenAPI docs are served at `http://127.0.0.1:8000/docs`.

---

## API `/api/v1` Surface

Implemented across Milestones 1–5 ([API_SPECIFICATION.md](./docs/API_SPECIFICATION.md)):

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/v1/health` | Database connectivity & service health |
| `POST` | `/api/v1/repositories` | Untrusted repo ingestion + auto Tree-sitter RKG indexing |
| `GET` | `/api/v1/repositories/{repo_id}/snapshots/{snapshot_id}` | SHA-pinned snapshot manifest & secret-scan summary |
| `POST` | `/api/v1/repositories/{repo_id}/snapshots/{snapshot_id}/query` | RKG Adaptive Context Retrieval & impacted tests |
| `POST` | `/api/v1/tasks` | Autonomous diagnosis & patch generation (Groq/LiteLLM + self-recovery) |
| `GET` | `/api/v1/tasks/{task_id}` | Task state, diagnosis, patch diff & confidence score |
| `GET` | `/api/v1/tasks/{task_id}/events` | Immutable ordered `EngineeringEvent` stream |
| `POST` | `/api/v1/tasks/{task_id}/verify` | Sandboxed test run + Semgrep SARIF + Patch Confidence gate |
| `GET` | `/api/v1/tasks/{task_id}/verification` | Detailed verification & SARIF findings report |
| `POST` | `/api/v1/tasks/{task_id}/approve` | Human-in-the-loop approval & GitHub Draft PR creation |
| `POST` | `/api/v1/tasks/{task_id}/reject` | Reject patch & record immutable `AuditLog` |

---

## Engineering Documentation

Every subsystem is specified before implementation in `docs/`:

- [SYSTEM_ARCHITECTURE.md](./docs/SYSTEM_ARCHITECTURE.md) — Subsystems, component/deployment/data-flow diagrams, resource budgets
- [TECHNICAL_DESIGN.md](./docs/TECHNICAL_DESIGN.md) — Upstream contracts, 4-role state machine, self-recovery, Patch Confidence
- [SECURITY_THREAT_MODEL.md](./docs/SECURITY_THREAT_MODEL.md) — STRIDE threat model, prompt-injection defenses, RBAC, audit logging
- [DATA_MODEL.md](./docs/DATA_MODEL.md) — PostgreSQL + Qdrant schemas, ER diagram, indexing, event compatibility
- [API_SPECIFICATION.md](./docs/API_SPECIFICATION.md) — `/api/v1` endpoints, schemas, idempotency, RFC 7807 errors
- [TESTING_STRATEGY.md](./docs/TESTING_STRATEGY.md) — Unit, contract, integration, security, and E2E testing gates
- [BENCHMARK_PLAN.md](./docs/BENCHMARK_PLAN.md) — Research hypotheses (H1–H4), SWE-bench & ablation protocol
- [REPOSITORY_ANALYSIS.md](./docs/REPOSITORY_ANALYSIS.md) — Deep comparative analysis of all five upstream projects
- [INTEGRATION_STRATEGY.md](./docs/INTEGRATION_STRATEGY.md) — Compatibility matrix, licensing review, gap analysis
- [DEVELOPMENT_ROADMAP.md](./docs/DEVELOPMENT_ROADMAP.md) — Phased delivery plan (Milestones M1–M6)

---

## Development Roadmap

- [x] **Phase 1–3:** Environment reconnaissance, 5-repo upstream analysis, and formal architecture/security/data/API specs
- [x] **Phase 4 (M1):** `codeforge-core` foundation, SQLAlchemy models, Untrusted Repo Ingestion Gate, FastAPI `/api/v1`
- [x] **Phase 5 (M2):** `tree-sitter` Language Parsing Service, Symbol Indexing Engine & Repository Knowledge Graph
- [x] **Phase 6 (M3):** Multi-Agent Orchestrator (Groq/LiteLLM), `unidiff` + `git apply --check`, loop detection & self-recovery
- [x] **Phase 7 (M4):** Sandboxed test runner (`DockerWorkspace`), Semgrep SARIF sidecar, Patch Confidence scoring
- [x] **Phase 8 (M5):** Human-approved GitHub Draft PR workflow & immutable `AuditLog`
- [x] **Phase 9–10 (M6):** Reproducible `ExperimentRunner` ablation framework, GitHub Actions CI, `LICENSE`, and `CONTRIBUTING.md`
