# CODEFORGE X — Phase 1: Infrastructure Reconnaissance & Upstream Baseline Report

**Generated:** 2026-12-20  
**Workspace:** `c:\Users\Phanishree N\OneDrive\Pictures\Documents\Desktop\CODEFORGE X\CODEFORGE-X`

---

## 1. Local Environment & Runtime Audit

| Component | Observed Value | Status / Notes |
|---|---|---|
| **OS / Shell** | Windows / PowerShell 5.1 | Native Windows host; `core.longpaths` required for deep repos |
| **CPU / RAM** | 12 logical processors, 15.74 GB RAM | Adequate for local indexing, agent orchestration, and light containers |
| **Disk Space (C:)** | 304.99 GB used / 31.62 GB free | Workspace is on `C:` inside **OneDrive** (`Desktop\CODEFORGE X`) |
| **Disk Space (F:)** | 0.09 GB used / 99.91 GB free | Available if large datasets/Docker volumes need offloading |
| **Git** | `2.51.1.windows.1` | Installed and functional |
| **Python** | `3.14.0` (system), `uv` (`Python310\Scripts\uv.exe`) | `uv` can provision isolated Python 3.12/3.13 venvs |
| **Node.js / npm** | `v22.21.0` / `10.9.4` | **Below** OpenHands `package.json` requirement (`>=24`) |
| **Docker** | CLI `29.6.1` (build `8900f1d`) | **Daemon not running** (`dockerDesktopLinuxEngine` pipe missing) |
| **Rust / C** | `cargo`, `rustc`, `gcc` (MinGW64) | Available for native extensions / Tree-sitter builds |
| **Missing Tools** | `poetry`, `pnpm`, `go` | Not found on `PATH` |

### Environment Risks Identified
1. **OneDrive Sync Overhead & File Locking:** The workspace resides under `OneDrive\Pictures\Documents\Desktop\CODEFORGE X`. Syncing `.git`, `.venv`, and `node_modules` through OneDrive causes file-locking contention and consumes `C:` free space (currently 31.62 GB free).
2. **Windows `MAX_PATH` (260 chars):** Confirmed during cloning—`semgrep` and `SWE-agent` failed initial checkout until `git config core.longpaths true` was enabled.
3. **Sandbox / Container Availability:** Docker Desktop daemon is currently stopped. Untrusted code execution and OpenHands multi-sandbox mode (which requires WSL2 on Windows) cannot run until Docker Desktop + WSL2 are active.
4. **Python 3.14 vs 3.12/3.13:** `software-agent-sdk` targets `>=3.12` (configured for `py313` in Ruff/Pyright). Running on Python 3.14 may hit missing binary wheels; `uv` should be used to pin Python 3.12 or 3.13 per virtual environment.
5. **Node.js 22 vs 24:** `OpenHands` (`@openhands/agent-canvas`) specifies `"node": ">=24"`.

---

## 2. Upstream Repository Inventory & Integrity Verification

All five repositories were cloned into `CODEFORGE-X/upstream/` using `--depth 1` (total size: **733.59 MB**) and verified with `git fsck --no-dangling` and `git status --porcelain` (`0` dirty lines across all five repos).

| Repository | Branch | HEAD Commit | License | Primary Stack | Key Manifests |
|---|---|---|---|---|---|
| `OpenHands` | `main` | `eac4f8f` | **MIT** | TypeScript / React 19 / Vite (`@openhands/agent-canvas` v1.57.0) | `package.json`, `README.windows.md` |
| `software-agent-sdk` | `main` | `63e73d8` | **MIT** | Python `>=3.12` (`uv` workspace: `openhands-sdk` v1.73.1, `openhands-tools`, `openhands-workspace`, `openhands-agent-server`) | `pyproject.toml`, `openhands-sdk/pyproject.toml` |
| `tree-sitter` | `master` | `dd90945` | **MIT** | Pure C runtime + Rust CLI/crates (`v0.28.0`, edition 2024, `rust-version = "1.95"`) | `Cargo.toml`, `Makefile` |
| `semgrep` | `develop` | `1ddf676` | **LGPL-2.1** | OCaml (`dune-project`) + Python CLI (`v1.190.0`) | `dune-project`, `Makefile` |
| `SWE-agent` | `main` | `3ea751c` | **MIT** | Python `>=3.11` (`sweagent`, `swe-rex>=1.4.0`, `litellm`, `unidiff`, `ghapi`) | `pyproject.toml`, `README.md` |

---

## 3. Initial Compatibility & Architectural Findings

### 3.1 License Compatibility
- **MIT (4/5 repos):** `OpenHands`, `software-agent-sdk`, `tree-sitter`, and `SWE-agent` are all MIT-licensed and mutually compatible with a permissive or commercial core.
- **LGPL-2.1 (`semgrep`):** Semgrep is licensed under **LGPL-2.1**. To avoid copyleft obligations on CODEFORGE X's core platform, Semgrep **must** be integrated strictly across a **process/CLI or containerized service boundary** (subprocesses outputting SARIF/JSON), never statically linked or directly imported as an internal library into proprietary/non-LGPL modules.

### 3.2 Technical & Architectural Observations
1. **OpenHands `software-agent-sdk` is the strongest execution foundation:**
   - Already structured as a clean 4-package `uv` workspace (`openhands-sdk`, `openhands-tools`, `openhands-workspace`, `openhands-agent-server`) with Pydantic v2, FastMCP, LiteLLM (supports Groq and other providers), and `tree-sitter>=0.27.0` built in.
2. **Semgrep Community Edition Scope Gap:**
   - Per `semgrep/README.md`, Semgrep Community Edition is limited to **single-function / single-file** analysis (cross-file and cross-function data-flow reachability are proprietary to Semgrep AppSec Platform).
   - This directly validates CODEFORGE X's **Repository Knowledge Graph** and **Cross-File Root Cause Intelligence** as genuine, high-value original contributions.
3. **SWE-agent Upstream Status:**
   - `SWE-agent/README.md` notes that active development has shifted to `mini-swe-agent`. We should study `SWE-agent`'s Agent-Computer Interface (ACI), `unidiff` patch handling, and `swe-rex` execution abstractions for our comparative research (Phase 2), while building CODEFORGE X's runtime on `software-agent-sdk` + custom verification.

---

## 4. Proposed First Independently Testable Implementation Milestone

Before proceeding to Phase 2 (deep upstream analysis) and Phase 3 (architecture & threat modeling), we propose the following **first independently testable implementation milestone (Milestone 1 — Foundation & Repository Ingestion)**:

- **Scope:** A minimal, typed Python service (`codeforge-core`) managed by `uv` (pinned to Python 3.12/3.13) implementing:
  1. **Untrusted Repository Ingestion & Integrity Validator:** Clones/imports a target repo into an isolated workspace directory with `core.longpaths=true`, enforces size/file-count limits, strips/redacts secrets patterns, and records a SHA-pinned snapshot manifest.
  2. **Tree-sitter Structural Indexer (MVP):** Uses `tree-sitter` to parse source files (starting with Python and TypeScript/JavaScript) into a deterministic symbol & import table (files, classes, functions, imports) persisted in SQLite/PostgreSQL.
  3. **Health & Contract Verification Suite:** Automated `pytest` unit and integration tests verifying ingestion limits, symbol extraction accuracy, and deterministic re-indexing without requiring Docker or external LLM calls.

---

## 5. Immediate Next Steps (Pending Approval)

1. **Confirm workspace location:** Decide whether to keep `CODEFORGE-X` under OneDrive or move/junction it to a non-synced path (e.g., `F:\CODEFORGE-X`) to avoid OneDrive locking and `C:` space pressure.
2. **Start Docker Desktop** (with WSL2 backend) when ready for Phase 6/7 sandboxed execution.
3. **Approve transition to Phase 2:** Deep-dive codebase analysis of all five upstream projects to produce `REPOSITORY_ANALYSIS.md` and `INTEGRATION_STRATEGY.md`.
