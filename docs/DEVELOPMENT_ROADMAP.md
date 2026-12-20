# CODEFORGE X — Development Roadmap

**Status:** Phase 3 Specification (Pre-Implementation)  
**Date:** 2026-12-20

---

## 1. Phased Delivery Plan (Phases 4–10)

| Phase | Milestone | Key Deliverables | Exit Criteria |
|---|---|---|---|
| **Phase 4** | **M1: Platform Foundation** | `uv` workspace (`codeforge-core`), FastAPI `/api/v1/health`, PostgreSQL + Alembic schema, Untrusted Repo Ingestion Gate (`core.longpaths=true`, caps, secret scan) | `pytest -m "unit or contract"` passes; ingestion rejects oversized/hooked repos |
| **Phase 5** | **M2: Code Intelligence** | `LanguageParsingService` (`tree-sitter` Python + TS/JS), `SymbolIndexingEngine`, `RKG` Postgres tables, Qdrant + Hybrid Retrieval | Incremental re-indexing skips unchanged files; RKG query returns callers & tests |
| **Phase 6** | **M3: Autonomous Engineering** | `AIOrchestrationService` (`openhands-sdk` + Groq/LiteLLM), Planner & Implementer roles, `unidiff` validator, loop detector, SSE events | End-to-end patch generation on sample repo with recorded & live Groq runs |
| **Phase 7** | **M4: Verification & Security** | `DockerWorkspace` (`network=none`) test runner, `StaticAnalysisService` (Semgrep SARIF container), `SecurityAnalyzer`, Patch Confidence Score | Malicious/insecure patches blocked; confidence score breakdown persisted |
| **Phase 8** | **M5: GitHub Collaboration** | `GitHubIntegrationService` (branching, review summary, Draft PR), explicit `POST /approve` gate, immutable `audit_logs`, Next.js UI | Draft PR created only after human approval; full audit trail verified |
| **Phase 9** | **M6: Evaluation & Research** | Run `BENCHMARK_PLAN.md` ablations vs. `SWE-agent` & vanilla `openhands-sdk` on SWE-bench Lite slice | Reproducible experiment report with actual measured metrics |
| **Phase 10** | **Public Release** | `CONTRIBUTING.md`, full docs, demo walkthroughs, upstream PRs to `software-agent-sdk` / `tree-sitter` | Clean CI, reproducible `docker compose` setup |

---

## 2. Dependency Graph

```mermaid
flowchart LR
    M1["M1: Foundation & Ingestion"] --> M2["M2: Tree-sitter & RKG"]
    M2 --> M3["M3: Orchestrator & Groq/SDK"]
    M1 --> M4["M4: Docker Sandbox & Semgrep"]
    M3 --> M4
    M4 --> M5["M5: Human Approval & GitHub PR"]
    M4 --> M6["M6: SWE-bench & Ablations"]
```

---

## 3. Technical Risks & Unresolved Research Questions

### Technical Risks
1. **Windows + Docker Desktop Dependency:** `DockerWorkspace` and `Semgrep` containers require Docker Desktop (WSL2) to be running; local dev without Docker can only run M1/M2 unit tests.
2. **Groq / LLM Rate Limits & Context Windows:** Fast inference on Groq models may hit TPM/RPM limits on large multi-file patches; requires `FallbackStrategy` and strict token-budgeted retrieval.
3. **Tree-sitter Grammar Drift:** Grammar packages evolve independently; pin `tree-sitter` and language grammar versions in `pyproject.toml`.

### Unresolved Research Questions
1. Optimal weighting $(w_1, w_2, w_3, w_4)$ for the Patch Confidence Score calibrated against real SWE-bench failures.
2. Best graph-expansion depth ($1$-hop vs $2$-hop) in `HybridRetrievalEngine` before context noise degrades LLM localization accuracy.
3. Whether PostgreSQL recursive CTEs on `symbol_edges` remain sub-100ms at >500k symbols or require an in-memory/dedicated graph index.
