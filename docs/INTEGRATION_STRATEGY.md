# CODEFORGE X — Integration Strategy & Unified Architecture

**Date:** 2026-12-20  
**Upstream Baseline:** `F:\CODEFORGE-X\upstream\`

---

## 1. Integration Compatibility Matrix

| Upstream Project | Integration Pattern | Runtime / ABI Requirement | Local Host Status | Compatibility Verdict |
|---|---|---|---|---|
| **OpenHands SDK** (`software-agent-sdk`) | **PyPI / `uv` package dependency** (`openhands-sdk`, `openhands-tools`, `openhands-workspace`) | Python `>=3.12` (targets `py313`) | Python 3.14.0 on host; `uv` can pin `3.12`/`3.13` | **Primary Runtime** (pin Python 3.12/3.13 via `uv`) |
| **Tree-sitter** | **PyPI `tree-sitter` + language grammars** (`tree-sitter>=0.27.0`) | C11 ABI v13–v15 | `gcc` (MinGW64) + `cargo`/`rustc` available | **Direct In-Process Library** |
| **Semgrep** | **Isolated Subprocess / Docker Sidecar CLI** (`semgrep scan --sarif`) | Linux/WSL2 container (or CLI binary) | Docker Desktop currently stopped; `LGPL-2.1` | **Process/Container Boundary Only** |
| **OpenHands** (`@openhands/agent-canvas`) | **Reference / Optional UI Client** (Next.js custom UI preferred or Node 24 upgrade) | `node >= 24`, WSL2 for multi-sandbox | Host has `node v22.21.0` | **Optional / Deferred** (upgrade Node or build Next.js UI) |
| **SWE-agent** | **Benchmark & ACI Reference Only** (not imported at runtime) | Python `>=3.11`, `swe-rex`, Docker | Active dev moved to `mini-swe-agent` | **Baseline Benchmark Only** |

---

## 2. Licensing Review & Isolation Policy

- **Permissive Core (MIT):** `OpenHands`, `software-agent-sdk`, `tree-sitter`, and `SWE-agent` are all **MIT**-licensed. CODEFORGE X can safely depend on `openhands-sdk` and `tree-sitter` packages in-process.
- **Copyleft Boundary (`LGPL-2.1` — Semgrep):**
  - CODEFORGE X **must never** import `semgrep`'s internal Python modules or link its OCaml core into CODEFORGE X packages.
  - All Semgrep integration **must** cross an OS process or container boundary: CODEFORGE X invokes `semgrep scan --config <ruleset> --sarif --quiet <target>` in a sandboxed container and ingests the resulting **SARIF 2.1.0 / JSON** artifact.

---

## 3. Architectural Gap Analysis

1. **No Cross-File Semantic Graph:** `tree-sitter` parses single files; `semgrep` OSS analyzes single functions/files; `openhands-tools` relies on `grep`/`glob`. None maintain an incremental **Repository Knowledge Graph (RKG)** linking symbols, call edges, imports, and test coverage.
2. **Static Context Truncation:** `SWE-agent` truncates observations at `100,000` chars; `openhands-sdk` summarizes history via `LLMSummarizingCondenser`. Neither performs **Adaptive Context Retrieval** ranked by graph distance + semantic similarity.
3. **Single-Loop Self-Trust:** Upstream agents generate and apply patches within one loop. Neither enforces **Multi-Agent Verification** (independent Verifier + Security Reviewer) or computes a calibrated **Patch Confidence Score** before human review.
4. **Windows Host Friction:** Native Windows lacks multi-sandbox container support (`OpenHands/README.windows.md`) and hits `MAX_PATH` without `core.longpaths=true`. Heavy untrusted execution must run in Linux Docker/WSL2 containers.

---

## 4. Exact Modules & Integration Interfaces

CODEFORGE X will be built as a **modular Python monolith** (`codeforge-core` + `uv` workspace) with explicit internal contracts, avoiding premature microservices while isolating untrusted execution and LGPL-2.1 tools:

| CODEFORGE X Subsystem | Upstream Module / Tool Used | Exact Integration Interface |
|---|---|---|
| **Agent Orchestration** | `openhands.sdk.agent.AgentBase`, `openhands.sdk.llm.LLM` | Subclass/compose `AgentBase`; configure `LLM` via LiteLLM (supporting **Groq** `groq/...` for fast inference + fallback providers) |
| **Tooling & MCP** | `openhands.sdk.tool.Tool`, `openhands.sdk.mcp.MCPClient` | Register CODEFORGE X RKG query tools (`rkg_lookup`, `impact_predict`, `select_tests`) via `Tool` / `FastMCP` |
| **Sandboxed Execution** | `openhands.workspace.DockerWorkspace` | Wrap `DockerWorkspace` with network-disabled (`network_mode="none"`) test-runner policy & CPU/RAM/timeout caps |
| **Parsing & Symbol Indexing** | `tree-sitter` (`TSParser`, `TSQuery`) | In-process `LanguageParsingService` extracting AST symbols, imports, and call sites into `SymbolIndex` |
| **Security & SAST** | `semgrep` CLI (containerized) | `StaticAnalysisService` running `semgrep scan --sarif` in read-only container, parsing SARIF into `Finding` Pydantic models |
| **Security Pre-Checks** | `openhands.sdk.security.SecurityAnalyzer`, `shell_parser.py` | Reuse `SecurityAnalyzer` + `ConfirmationPolicy` to gate shell/git/PR actions |
| **Observability** | `openhands.agent_server.telemetry` (`opentelemetry`) | Emit OpenTelemetry spans across ingestion, RKG query, LLM calls, and verification gates |
| **Patch & Diff Handling** | `unidiff` (studied from `SWE-agent`) + `git apply --check` | Strict unified diff validation before workspace mutation |

---

## 5. Proposed Unified Architecture

Start as a **modular monolith** (FastAPI API Gateway + Redis/arq or asyncio task queue + PostgreSQL + Qdrant + Docker Sandbox Runner). Only `DockerWorkspace` and `Semgrep` run in isolated containers.

```mermaid
flowchart TD
    UI["Web UI (Next.js / React) & CLI"] --> GW["FastAPI API Gateway + Auth"]
    GW --> ING["Repository Ingestion Service (Untrusted Gate)"]
    ING --> PARSE["Language Parsing Service (Tree-sitter)"]
    PARSE --> RKG["Repository Knowledge Graph (PostgreSQL + Qdrant)"]
    
    GW --> ORCH["AI Orchestration Service (OpenHands SDK + Groq/LiteLLM)"]
    ORCH <--> RET["Adaptive Context Retrieval (RKG + Hybrid Search)"]
    RET <--> RKG
    
    ORCH --> DIAG["Cross-File Root Cause & Change Impact Engine"]
    DIAG --> RKG
    
    ORCH --> EXEC["Agent Execution Runtime (DockerWorkspace Sandbox)"]
    EXEC --> VER["Verification & Patch Confidence Engine"]
    VER --> SAST["Static Analysis Service (Semgrep SARIF Container)"]
    VER --> TEST["Test Selection & Sandboxed Runner"]
    
    VER --> GH["GitHub Integration Service (Human-Approved Draft PRs)"]
```

### Verification & Patch Confidence Sequence

```mermaid
sequenceDiagram
    participant U as Developer
    participant O as Orchestrator (Planner/Coder)
    participant R as RKG + Retrieval
    participant S as Docker Sandbox
    participant V as Verifier + Semgrep
    participant G as GitHub Gate

    U->>O: Submit Issue / Task
    O->>R: Query RKG (symbols, callers, tests)
    R-->>O: Ranked Context + Impacted Modules
    O->>S: Generate & Apply Patch (isolated workspace)
    S-->>V: Candidate Diff
    V->>S: Run Selected + Regression Tests
    V->>V: Run Semgrep SARIF Scan (LGPL boundary)
    V-->>O: Patch Confidence Score + Evidence
    alt Confidence < Threshold
        O->>S: Self-Recovery / Refine Patch
    else Confidence >= Threshold
        O->>U: Present Review Summary & Audit Trail
        U->>G: Explicit Human Approval
        G->>G: Create Branch & Draft PR
    end
```

---

## 6. Readiness for Phase 3

With Phase 2 complete, the next step (**Phase 3 — Architecture Research & Specification**) will produce the formal engineering contracts:
- `SYSTEM_ARCHITECTURE.md`, `TECHNICAL_DESIGN.md`, `SECURITY_THREAT_MODEL.md`, `DATA_MODEL.md`, `API_SPECIFICATION.md`, `TESTING_STRATEGY.md`, `BENCHMARK_PLAN.md`, and `DEVELOPMENT_ROADMAP.md`.
