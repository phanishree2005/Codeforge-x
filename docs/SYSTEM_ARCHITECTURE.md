# CODEFORGE X — System Architecture

**Status:** Phase 3 Specification (Pre-Implementation)  
**Date:** 2026-12-20  
**Foundation:** [REPOSITORY_ANALYSIS.md](./REPOSITORY_ANALYSIS.md), [INTEGRATION_STRATEGY.md](./INTEGRATION_STRATEGY.md)

---

## 1. Architectural Principles & Modular Monolith Justification

CODEFORGE X adopts a **modular Python monolith** (`codeforge-core` on Python 3.12/3.13 via `uv`) for its control plane, indexing, retrieval, and orchestration layers, paired with **containerized execution boundaries** for untrusted code (`openhands-workspace` `DockerWorkspace`) and LGPL-2.1 static analysis (`semgrep` CLI).

**Why not microservices initially?**
- Cross-module calls between `LanguageParsingService`, `RepositoryKnowledgeGraph`, `HybridRetrievalEngine`, and `AIOrchestrationService` benefit from in-process typed Pydantic/Python interfaces with zero serialization overhead.
- Distributed boundaries are introduced **only** where required by security isolation (untrusted repo execution), license isolation (`LGPL-2.1` Semgrep), or async worker scaling (Redis/arq background jobs).

---

## 2. Subsystem Responsibilities

| Subsystem | Primary Responsibility | Upstream / Tech Stack |
|---|---|---|
| **API Gateway** | Versioned REST/SSE/WebSocket ingress (`/api/v1`), JWT/API-key auth, rate limiting, idempotency | FastAPI, Pydantic v2 (`openhands-agent-server` patterns) |
| **Repository Ingestion Service** | Clones/imports untrusted repos, enforces size/file caps, `core.longpaths=true`, SHA-pinning, secret scanning | `git`, Python `asyncio` |
| **Language Parsing Service** | Incremental CST parsing, symbol/import/call-site extraction | `tree-sitter` (`TSParser`, `TSQuery`, `tags`) |
| **Symbol Indexing Engine** | Normalizes AST symbols into canonical FQNs and incremental file-hash diffs | Python + PostgreSQL |
| **Repository Knowledge Graph (RKG)** | Stores file, symbol, dependency, call, and test-coverage edges | PostgreSQL (relational + adjacency tables) |
| **Hybrid Retrieval Engine** | Adaptive Context Retrieval combining RKG graph traversal, BM25/FTS, and dense embeddings | PostgreSQL FTS + Qdrant |
| **AI Orchestration Service** | Multi-agent planning, diagnosis, patch synthesis, and self-recovery loop | `openhands-sdk` (`AgentBase`, `LLM`, LiteLLM + Groq) |
| **Agent Execution Runtime** | Isolated file edits, shell commands, and tool execution inside containers | `openhands-workspace` (`DockerWorkspace`) |
| **Static Analysis Service** | Runs Semgrep rulesets in isolated container and normalizes SARIF 2.1.0 findings | `semgrep` CLI (`--sarif`, LGPL-2.1 boundary) |
| **Security Intelligence Service** | Pre-execution shell AST risk checks, prompt-injection sanitization, secret redaction | `openhands.sdk.security` (`SecurityAnalyzer`, `shell_parser.py`) |
| **Test Selection Engine** | Maps changed symbols via RKG `COVERS` edges to minimal affected test suites | RKG + `pytest` / test runner adapters |
| **Verification Engine** | Runs selected + regression tests, static/security gates, and computes Patch Confidence Score | `DockerWorkspace` (`network_mode="none"`) |
| **GitHub Integration Service** | Creates branches, review summaries, and Draft PRs **only after explicit human approval** | GitHub REST/GraphQL API |
| **Observability Infrastructure** | Distributed traces, structured JSON logs, token/cost/latency metrics | OpenTelemetry (`opentelemetry-sdk`) + structlog |

---

## 3. Component Diagram

```mermaid
flowchart TB
    subgraph ClientLayer["Client & Collaboration Layer"]
        UI["Next.js / React Web UI"]
        CLI["CodeForge CLI"]
        GH_EXT["GitHub Webhooks / PRs"]
    end

    subgraph ControlPlane["CODEFORGE X Control Plane (Modular Monolith - Python 3.12/3.13)"]
        GW["API Gateway (FastAPI /api/v1)"]
        QUEUE["Async Task Worker (Redis + arq)"]
        
        subgraph Intelligence["Repository & Engineering Intelligence"]
            ING["Repository Ingestion Service"]
            PARSE["Language Parsing Service (Tree-sitter)"]
            IDX["Symbol Indexing Engine"]
            RKG["Repository Knowledge Graph"]
            RET["Hybrid Retrieval Engine"]
        end

        subgraph Autonomy["Autonomous Engineering & Verification"]
            ORCH["AI Orchestration Service (OpenHands SDK + Groq)"]
            SEC_INT["Security Intelligence (SecurityAnalyzer)"]
            TEST_SEL["Test Selection Engine"]
            VER["Verification & Confidence Engine"]
            GH_SVC["GitHub Integration Service"]
        end
    end

    subgraph DataPlane["Data & State Layer"]
        PG[("PostgreSQL 16 (State + RKG + Audit)")]
        QD[("Qdrant (Code Embeddings)")]
        RD[("Redis (Queue + Cache)")]
    end

    subgraph IsolatedPlane["Containerized Isolation Plane (Docker / WSL2)"]
        SBX["DockerWorkspace Sandbox (network_mode=none)"]
        SEM["Semgrep SARIF Container (LGPL-2.1)"]
    end

    UI --> GW
    CLI --> GW
    GH_EXT --> GW
    GW --> QUEUE
    GW --> ORCH
    QUEUE --> ING --> PARSE --> IDX --> RKG
    RKG --> PG
    IDX --> QD
    QUEUE --> RD
    ORCH <--> RET
    RET --> PG
    RET --> QD
    ORCH --> SEC_INT --> SBX
    ORCH --> VER
    VER --> TEST_SEL --> RKG
    VER --> SBX
    VER --> SEM
    VER --> GH_SVC --> GH_EXT
```

---

## 4. Deployment Diagram

```mermaid
flowchart LR
    subgraph Host["Host / Kubernetes Node (Linux or Windows+WSL2)"]
        subgraph AppNet["Control Plane Network"]
            API["codeforge-api (FastAPI, 2+ workers)"]
            WRK["codeforge-worker (arq async jobs)"]
            PG[("PostgreSQL 16")]
            QD[("Qdrant")]
            RD[("Redis 7")]
        end

        subgraph SandboxNet["Isolated Sandbox Network (No Egress)"]
            DW["DockerWorkspace Containers (ephemeral, CPU/RAM capped)"]
            SG["Semgrep Scanner Container (read-only mount, no network)"]
        end

        API --> PG
        API --> RD
        WRK --> PG
        WRK --> QD
        WRK --> RD
        API -.->|Docker Socket Proxy| DW
        WRK -.->|Docker Socket Proxy| SG
    end
```

---

## 5. Data-Flow Diagram (Ingestion -> Diagnosis -> Verified Patch)

```mermaid
flowchart LR
    A["Untrusted Repo URL / Snapshot"] -->|1. Clone + Secret Scan| B["Verified Snapshot (SHA-pinned)"]
    B -->|2. Tree-sitter Parse| C["CST + Symbols + Imports"]
    C -->|3. Upsert| D[("RKG (Postgres) + Vectors (Qdrant)")]
    E["Issue Description"] -->|4. Sanitize + Query| F["Hybrid Retrieval Engine"]
    D --> F
    F -->|5. Ranked Context| G["Orchestrator (Groq / LLM)"]
    G -->|6. Unified Diff| H["DockerWorkspace (network=none)"]
    H -->|7. Test Results + SARIF| I["Patch Confidence Engine"]
    I -->|8. Score >= Threshold + Human Approval| J["GitHub Draft PR + Audit Log"]
```

---

## 6. Performance, Scalability, Reliability & Resource Requirements

### 6.1 Target Resource Envelope (Local Dev vs. Server)
- **Minimum Local Dev:** 4+ CPU cores, 16 GB RAM, 20+ GB free SSD space, Docker Desktop + WSL2.
- **Recommended Server Node:** 8–16 vCPU, 32–64 GB RAM, NVMe SSD, dedicated Docker volume for ephemeral sandboxes.

### 6.2 Scalability & Reliability Policies
- **Incremental Indexing:** File-level SHA-256 hashing ensures only modified files are re-parsed by `tree-sitter` and re-embedded in Qdrant.
- **Idempotency:** All async ingestion, analysis, and patch-generation jobs accept an `idempotency_key` and state-machine transitions (`PENDING -> RUNNING -> SUCCEEDED | FAILED`) backed by PostgreSQL transactions.
- **Resource Quotas:** Each `DockerWorkspace` enforces `--cpus`, `--memory`, `--pids-limit`, and hard execution timeouts (`300s` default for test suites).
- **Trade-offs:** Keeping RKG in PostgreSQL adjacency tables avoids operating a separate Neo4j cluster in Phase 4–6; if multi-hop graph traversal latency exceeds SLA at >1M symbols, a dedicated graph store can be introduced behind the `RKGStore` protocol.
