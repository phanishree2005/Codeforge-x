# CODEFORGE X — Upstream Repository Analysis

**Workspace:** `F:\CODEFORGE-X\upstream\`  
**Date:** 2026-12-20

This document provides an engineering-level investigation of the five upstream open-source projects studied for CODEFORGE X, distinguishing existing upstream capabilities from genuinely new research and engineering contributions.

---

## 1. Executive Summary & Inventory

| Project | Commit (`HEAD`) | Branch | License | Primary Language / Runtime | Core Role in Ecosystem |
|---|---|---|---|---|---|
| **OpenHands** | `eac4f8f` | `main` | **MIT** | TypeScript / React 19 / Vite (`@openhands/agent-canvas` v1.57.0, `node >= 24`) | Visual Agent Canvas UI, Electron wrapper, ingress CLI (`bin/agent-canvas.mjs`) |
| **OpenHands SDK** (`software-agent-sdk`) | `63e73d8` | `main` | **MIT** | Python `>=3.12` (`uv` workspace: `openhands-sdk` v1.73.1, `openhands-tools`, `openhands-workspace`, `openhands-agent-server`) | Core agent runtime, typed tool/event system, FastAPI server, Docker/Apptainer/Cloud workspaces |
| **Tree-sitter** | `dd90945` | `master` | **MIT** | Pure C runtime (`lib/`) + Rust CLI/crates (`v0.28.0`, `rust-version = 1.95`) | Incremental concrete syntax tree (CST) parsing, S-expression queries, tag/symbol extraction |
| **Semgrep** | `1ddf676` | `develop` | **LGPL-2.1** | OCaml (`src/`, `libs/`) + Python CLI (`cli/src/semgrep/`, v1.190.0) | Pattern-based SAST, taint analysis, SCA dependency scanning, autofix, SARIF/JSON output |
| **SWE-agent** | `3ea751c` | `main` | **MIT** | Python `>=3.11` (`sweagent`, `swe-rex >= 1.4.0`, `litellm`, `unidiff`) | Research Agent-Computer Interface (ACI), YAML-configured benchmark runner, trajectory replay |

---

## 2. Deep-Dive Per-Project Analysis

### 2.1 OpenHands (`OpenHands`)
- **Internal Architecture:** Frontend-first monorepo (`src/api`, `src/components`, `src/stores`, `src/routes`, `src/services`, `electron/`, `helm/agent-canvas`). The CLI launcher (`bin/agent-canvas.mjs`) acts as a local orchestrator: it spawns `agent-server` and `automation` backends via `uvx` and serves pre-built static React 19 / Vite assets behind an ingress proxy (default ports: `8000` ingress, `18000` agent-server, `18001` automation, `3001` static).
- **Execution Model & Security Boundaries:**
  - Supports three modes (`README.windows.md`): (1) Host-direct via `uvx`, (2) Single Docker sandbox (`ghcr.io/openhands/agent-canvas:1.57.0`), and (3) Multi-sandbox per-conversation containers (Linux/WSL2 only; **unsupported on native Windows**).
  - Local auth auto-generates a session API key injected into HTML on loopback binds, or enforces `LOCAL_BACKEND_API_KEY` in `--public` mode.
- **Testing & Extension Mechanisms:** Playwright/e2e (`tests/e2e/`), Vitest/Jest unit tests (`__tests__/`), and `@openhands/extensions` + `canvas_extensions` bridge.
- **Performance & Compatibility:** Requires `node >= 24` (`package.json`), making it incompatible with older Node 22 hosts without upgrade/NVM.

### 2.2 OpenHands Software Agent SDK (`software-agent-sdk`)
- **Internal Architecture:** Clean 4-package `uv` workspace:
  1. `openhands-sdk` (`openhands.sdk.*`): `Agent`/`AgentBase`, `LLM`/`LLMRegistry` (via `litellm>=1.108.3,<1.109`), `LocalConversation`/`RemoteConversation`, immutable/versioned `Event` stream, `AgentContext` + `LLMSummarizingCondenser`, `SecurityAnalyzer` (`confirmation_policy.py`, `shell_parser.py`, `_shell_ast.py`, `defense_in_depth`, `toolshield_helpers.py`), `MCPClient` (`fastmcp>=4.2.0`), `Plugin`, `Skills`, and `Subagent`.
  2. `openhands-tools` (`openhands.tools.*`): Built-in tools including `file_editor`, `apply_patch`, `terminal`, `grep`, `glob`, `delegate`, `task_tracker`, `browser_use`, `workflow`.
  3. `openhands-workspace` (`openhands.workspace.*`): Isolation backends—`DockerWorkspace`, `DockerDevWorkspace`, `ApptainerWorkspace`, `AgentSandboxWorkspace`, `OpenHandsCloudWorkspace`, `APIRemoteWorkspace`.
  4. `openhands-agent-server` (`openhands.agent_server.*`): FastAPI + WebSocket server (`api.py`) with routers for conversations, events, files, git, bash, MCP, plugins, projects, workspaces, OpenTelemetry tracing (`opentelemetry.sdk.trace`), and secret redaction (`_secret_redaction.py`, `_secrets_exposure.py`).
- **Agent Lifecycle & Context Management:** Event-sourced conversation loop (`Event` -> `LLMConvertibleEvent` -> `Message`). Persisted events use permanent `_DEPRECATED_FIELDS` model validators (`AGENTS.md`) for forward-compatible deserialization. Context length is managed via `LLMSummarizingCondenser`.
- **Error Recovery & Security:** `tenacity` retries on LLM calls; shell commands are parsed via `tree-sitter-bash` (`_shell_ast.py` / `shell_parser.py`) for risk classification (`risk.py`) and confirmation policies before execution.
- **Testing Infrastructure:** `pytest` with `asyncio_mode = "auto"`, markers for `stress`, `acp_live`, `docker_live`, plus persisted-settings compatibility baseline tests.

### 2.3 Tree-sitter (`tree-sitter`)
- **Internal Architecture:** Pure C11 zero-dependency incremental parsing runtime (`lib/src/`, `lib/include/tree_sitter/api.h`, ABI v15 / min compatible v13) paired with Rust crates (`crates/cli`, `crates/generate`, `crates/highlight`, `crates/tags`, `crates/loader`, `crates/config`) and WASM bindings (`lib/binding_web/`).
- **Code Parsing & Navigation:**
  - Builds Concrete Syntax Trees (CSTs) in O(log n) incremental edits via `TSParser` and `TSTree`.
  - Error-tolerant: produces usable partial trees even with syntax errors.
  - `TSQuery` / `TSQueryCursor` execute declarative S-expression patterns; `crates/tags` provides standardized symbol definition/reference tagging.
- **Performance & Security:** Sub-millisecond incremental re-parsing in C; deterministic memory; zero network/filesystem execution in core parser (safe on untrusted source text, subject to memory/timeout guards on pathological inputs).

### 2.4 Semgrep (`semgrep`)
- **Internal Architecture:** Hybrid OCaml + Python architecture.
  - OCaml core (`src/core_scan`, `src/engine`, `src/ast_generic`, `src/tainting`, `src/il`, `src/matching`, `src/osemgrep`) converts 30+ languages (via `libs/ocaml-tree-sitter-semgrep` and `languages/`) into a unified `AST_generic` and Intermediate Language (`il`) for pattern matching and intraprocedural taint tracking.
  - Python CLI (`cli/src/semgrep/run_scan.py`, `core_runner.py`, `target_manager.py`, `rule.py`, `autofix.py`) orchestrates rule resolution, target discovery, subproject SCA (`resolve_subprojects.py`), and SARIF/JSON formatting.
- **Critical Limitation (from `semgrep/README.md`):** Semgrep Community Edition (OSS) **only analyzes within a single function or single file**. Cross-file, cross-function, and inter-procedural data-flow reachability are proprietary to the commercial Semgrep AppSec Platform.
- **License & Platform Constraints:** **LGPL-2.1** license; OCaml core targets Linux/macOS natively (Windows requires WSL2/Docker or process-isolated Linux container).

### 2.5 SWE-agent (`SWE-agent`)
- **Internal Architecture:** Python research framework (`sweagent/`) built around:
  - `sweagent/agent/agents.py`: `DefaultAgent` / `RetryAgent` driven by `TemplateConfig` (Jinja2 prompts, `max_observation_length = 100_000` clipping), `HistoryProcessor`, `AbstractActionSampler`, and `ReviewSubmission` (`ScoreRetryLoop` / `ChooserRetryLoop`).
  - `sweagent/environment/swe_env.py`: `SWEEnv` wrapping `swe-rex` (`AbstractDeployment`, `DockerDeploymentConfig`) for isolated container bash/file execution.
  - `sweagent/tools/tools.py`: `ToolHandler` + `ToolFilterConfig` (explicit blocklist of interactive/dangerous commands like `vim`, `less`, `python -m venv`), YAML/bundle-defined ACI tools (`tools/windowed/`, `tools/edit_anthropic/`, `tools/filemap/`, `tools/search/`).
- **Upstream Status:** `SWE-agent/README.md` explicitly states active development has moved to `mini-swe-agent`. Valuable as a **benchmarking baseline** and **ACI design reference** (windowed file viewer, lint-gated edits, `unidiff` patch validation), not as the primary production runtime.

---

## 3. Comparative Matrix

| Dimension | OpenHands | OpenHands SDK | Tree-sitter | Semgrep | SWE-agent |
|---|---|---|---|---|---|
| **Execution Model** | Node ingress + `uvx` backends | Event-sourced async Python + FastAPI | In-process C/Rust/FFI library | CLI -> OCaml `semgrep-core` subprocess | Synchronous/async step loop over `swe-rex` |
| **Repo Navigation** | UI file explorer + SDK | `grep`, `glob`, `file_editor` | CST + `TSQuery` + `tags` | File/target manager + `AST_generic` | Windowed viewer (`100` lines), `filemap`, `search` |
| **Context Management** | Delegated to SDK | `LLMSummarizingCondenser` | N/A (structural primitives) | N/A (rule-scoped) | `HistoryProcessor` + observation truncation |
| **Error Recovery** | Container healthcheck `/alive` | `tenacity` + event replay | Error-tolerant CST nodes | Partial parse fallback + `SemgrepCoreError` | `FormatError` reprompt + `RetryLoop` |
| **Security Boundary** | Docker / WSL2 sandbox | `SecurityAnalyzer` + `DockerWorkspace` + secret redaction | Pure parser (memory-safe boundary) | Local offline scan; LGPL-2.1 boundary | `DockerDeployment` + `ToolFilterConfig` blocklist |
| **Upstream Opportunity** | Windows Node/WSL2 docs & DX | Graph-aware context & verification hooks | Custom query packs | OSS SARIF rule contributions | Benchmark baseline comparison |

---

## 4. Existing Capabilities vs. CODEFORGE X Original Contributions

| Capability Area | Provided by Upstream | Genuinely New in CODEFORGE X |
|---|---|---|
| **Agent Loop & LLM Routing** | `software-agent-sdk` (`Agent`, `LLM`, LiteLLM, FastMCP) | Multi-agent role orchestration (Planner, Implementer, Verifier, Security Reviewer) with Groq/multi-provider routing |
| **Sandboxed Execution** | `openhands-workspace` (`DockerWorkspace`) | Policy-enforced verification runtime with resource quotas, network-off test runners, and untrusted-repo ingestion gates |
| **Syntax & Symbol Parsing** | `tree-sitter` (single-file CST & `tags`) | **Repository Knowledge Graph (RKG)**: cross-file symbol, import, call, and test-coverage graph persisted in PostgreSQL/graph store |
| **Static & Security Analysis** | `semgrep` OSS (single-file/function SAST) | **Cross-File Root Cause Intelligence**: combining RKG dependencies, Semgrep SARIF, and test failure traces |
| **Context Retrieval** | `LLMSummarizingCondenser` / `grep` / `glob` | **Adaptive Context Retrieval**: graph-guided + hybrid vector/BM25 (Qdrant + Postgres) context assembly |
| **Patch Validation** | `SWE-agent` `unidiff` + linted edit | **Change Impact Prediction** + **Patch Confidence Framework** (test selection, regression risk, static/security gates) |
| **Benchmarking** | `SWE-agent` trajectory format | **Engineering Experiment Framework**: controlled A/B ablations measuring pass@1, latency, token cost, and self-recovery rate |
