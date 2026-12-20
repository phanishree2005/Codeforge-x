# CODEFORGE X — Technical Design Specification

**Status:** Phase 3 Specification (Pre-Implementation)  
**Date:** 2026-12-20

---

## 1. Upstream Integration Contracts

CODEFORGE X integrates the five upstream ecosystems through strict typed interfaces without copying or modifying upstream source trees.

### 1.1 OpenHands Software Agent SDK (`openhands-sdk`, `openhands-tools`, `openhands-workspace`)
- **Agent Base:** `AIOrchestrationService` composes `openhands.sdk.agent.AgentBase` and `openhands.sdk.conversation.LocalConversation` / `RemoteConversation`.
- **LLM Provider Abstraction:** Uses `openhands.sdk.llm.LLM` backed by LiteLLM (`litellm>=1.108.3,<1.109`), configured with **Groq** (`groq/llama-3.3-70b-versatile` or `groq/qwen-qwq-32b` for fast inference) as primary fast-tier provider and configurable fallback providers via `FallbackStrategy`.
- **Tools & MCP:** Custom CODEFORGE X tools (`rkg_query`, `impact_predict`, `select_tests`) implement `openhands.sdk.tool.Tool` / `ToolDefinition` (`Action` -> `Observation` Pydantic schemas) and can be exposed via `fastmcp`.
- **Workspace Isolation:** `AgentExecutionRuntime` wraps `openhands.workspace.DockerWorkspace` with `network_mode="none"` for untrusted builds/tests.
- **Security Pre-Check:** Reuses `openhands.sdk.security.SecurityAnalyzer`, `ConfirmationPolicy`, and `shell_parser.py` (`tree-sitter-bash`) to inspect shell commands before execution.

### 1.2 Tree-sitter (`tree-sitter>=0.27.0`)
- **Interface:** `LanguageParsingService` uses `tree_sitter.Parser` and `tree_sitter.Query` in-process.
- **Extracted Primitives:** For each supported language (Python, TypeScript/JavaScript initially; Go/Rust/Java in Phase 5+), extracts:
  - `SymbolNode`: `fqn`, `kind` (`module|class|function|method`), `file_path`, `start_line`, `end_line`, `signature_hash`.
  - `DependencyEdge`: `source_fqn`, `target_fqn`, `edge_type` (`IMPORTS|CALLS|INHERITS|TESTS`).
- **Incrementalism:** Files are skipped if `(file_path, sha256)` matches the persisted `repo_files` table.

### 1.3 Semgrep (`semgrep` CLI — LGPL-2.1 Boundary)
- **Interface:** `StaticAnalysisService` invokes `semgrep scan --config <policy> --sarif --quiet <repo_mount>` inside an ephemeral read-only Docker container (`--network=none`).
- **Contract:** Parses SARIF 2.1.0 JSON stdout into CODEFORGE X `StaticFinding` Pydantic models (`rule_id`, `severity`, `file_path`, `start_line`, `message`, `cwe`).
- **Cross-File Enrichment:** Because Semgrep OSS is single-file/single-function, `CrossFileRootCauseEngine` joins `StaticFinding` locations with RKG `CALLS`/`IMPORTS` edges to trace upstream callers and downstream impact.

### 1.4 SWE-agent (`SWE-agent` — Reference & Benchmark Baseline)
- **No Runtime Import:** `SWE-agent` is not imported into `codeforge-core`.
- **Adopted Patterns:**
  - `unidiff`-based strict unified diff validation before patch application.
  - Observation clipping (`max_observation_length` guardrails) and command blocklists (`ToolFilterConfig` equivalents for interactive commands like `vim`, `less`).
  - Trajectory export adapter to compare CODEFORGE X runs against `SWE-agent` baselines in Phase 9.

### 1.5 OpenHands UI (`@openhands/agent-canvas`)
- **Boundary:** Consumes CODEFORGE X's OpenAPI-compliant FastAPI endpoints (`/api/v1/conversations`, `/api/v1/events`), or is superseded by a dedicated Next.js frontend in Phase 8/10.

---

## 2. Multi-Agent Lifecycle & Orchestration

CODEFORGE X replaces single-loop prompting with a **4-Role State Machine**:

1. **Planner / Localizer Agent:** Queries `HybridRetrievalEngine` + `RKG` to produce a `DiagnosisPlan` (suspected files, root-cause hypothesis, impacted symbols).
2. **Implementer Agent:** Operates inside `DockerWorkspace` to generate a minimal unified diff (`unidiff` + `git apply --check` validated).
3. **Verifier Agent (Independent):** Runs `TestSelectionEngine`-selected tests + regression tests inside `network_mode="none"` container; triggers `StaticAnalysisService` (Semgrep SARIF).
4. **Security Reviewer Agent (Independent):** Reviews diff + SARIF findings + `SecurityAnalyzer` risk scores; blocks unsafe patches.

```mermaid
stateDiagram-v2
    [*] --> Ingesting
    Ingesting --> Indexing: Snapshot Verified
    Indexing --> Diagnosing: RKG Ready
    Diagnosing --> Implementing: DiagnosisPlan
    Implementing --> Verifying: Valid Unified Diff
    Verifying --> Implementing: Test/Lint Failure (Self-Recovery <= 3 retries)
    Verifying --> SecurityReview: Tests & Semgrep Pass
    SecurityReview --> Implementing: Security Finding Blocked
    SecurityReview --> AwaitingApproval: Confidence >= Threshold
    AwaitingApproval --> Completed: Human Approved -> Draft PR
    Diagnosing --> Failed: Unrecoverable / Budget Exhausted
    Implementing --> Failed: Max Retries / Loop Detected
```

---

## 3. Event Handling & Failure / Self-Recovery Infrastructure

- **Event Sourcing:** Every agent action, tool observation, LLM call, and verification gate is recorded as an immutable `EngineeringEvent` (mirroring `openhands.sdk.event` backward-compatibility rules: permanent `_DEPRECATED_FIELDS` handling, no breaking schema deletions).
- **Self-Recovery Mechanisms:**
  1. **Invalid Patch Recovery:** `git apply --check` failure feeds exact hunk mismatch back to Implementer (max 3 attempts).
  2. **Loop Detection:** Sliding-window hash of `(tool_name, args_hash)` detects 3 consecutive identical tool calls and forces strategy reset or escalation.
  3. **LLM Provider Failover:** LiteLLM `FallbackStrategy` switches from Groq to secondary provider on rate-limit (`429`) or timeout.
  4. **Token & Cost Guardrails:** Per-task `max_tokens`, `max_cost_usd`, and `max_wall_seconds` enforced by orchestrator middleware.

---

## 4. Original Research Engines (Design Contracts)

### 4.1 Adaptive Context Retrieval
- **Input:** `issue_text`, `repo_id`, `token_budget` (e.g., 16k tokens).
- **Pipeline:** (1) Extract entity/symbol mentions -> (2) Qdrant semantic search + Postgres FTS -> (3) RKG 1–2 hop neighbor expansion (`CALLS`, `TESTS`) -> (4) Rank by `0.45 * semantic + 0.35 * graph_centrality + 0.20 * recency` -> (5) Pack within `token_budget`.

### 4.2 Change Impact Prediction & Patch Confidence Framework
- **Impact Prediction:** Given modified `symbol_fqn`s, traverse reverse `CALLS` and `TESTS` edges in RKG to emit `ImpactedModule[]` and `SelectedTest[]`.
- **Patch Confidence Score** $C \in [0, 1]$:
  $$C = w_1 S_{\text{test}} + w_2 S_{\text{sast}} + w_3 S_{\text{diff}} + w_4 S_{\text{evidence}}$$
  where $S_{\text{test}}$ = selected + regression pass rate, $S_{\text{sast}}$ = $1 - \text{penalty(new Semgrep findings)}$, $S_{\text{diff}}$ = inverse blast-radius/diff-size risk, and $S_{\text{evidence}}$ = localization evidence alignment. Patches below threshold (default `0.75`) are held for self-recovery or human triage.
