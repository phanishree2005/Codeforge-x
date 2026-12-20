# CODEFORGE X — Data Model & Storage Schema

**Status:** Phase 3 Specification (Pre-Implementation)  
**Date:** 2026-12-20

---

## 1. Storage Architecture

1. **PostgreSQL 16 (Primary System of Record):** Stores repositories, snapshots, tracked files, RKG nodes (`symbols`) and edges (`symbol_edges`), engineering tasks, immutable `engineering_events`, `static_findings`, `verification_runs`, and `audit_logs`.
2. **Qdrant (Vector Store):** Stores dense code-chunk embeddings (`code_chunks` collection) filtered by `repo_id` and `snapshot_id` for Hybrid Retrieval.
3. **Redis 7 (Ephemeral):** Async job queue (`arq`) and short-lived retrieval/parse caches.

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    REPOSITORIES ||--o{ SNAPSHOTS : has
    SNAPSHOTS ||--o{ REPO_FILES : contains
    REPO_FILES ||--o{ SYMBOLS : defines
    SYMBOLS ||--o{ SYMBOL_EDGES : source
    SYMBOLS ||--o{ SYMBOL_EDGES : target
    REPOSITORIES ||--o{ TASKS : tracks
    TASKS ||--o{ ENGINEERING_EVENTS : records
    TASKS ||--o{ VERIFICATION_RUNS : validates
    VERIFICATION_RUNS ||--o{ STATIC_FINDINGS : reports
    TASKS ||--o{ AUDIT_LOGS : logs
```

---

## 3. PostgreSQL Schema & Indexing Strategy

### 3.1 Repository & RKG Tables
- `repositories`: `id (UUID PK)`, `name (TEXT)`, `remote_url (TEXT)`, `default_branch (TEXT)`, `created_at (TIMESTAMPTZ)`
- `snapshots`: `id (UUID PK)`, `repo_id (UUID FK)`, `commit_sha (CHAR(40))`, `status (TEXT)`, `file_count (INT)`, `total_bytes (BIGINT)`, `created_at (TIMESTAMPTZ)`
  - *Index:* `UNIQUE (repo_id, commit_sha)`
- `repo_files`: `id (UUID PK)`, `snapshot_id (UUID FK)`, `path (TEXT)`, `language (TEXT)`, `sha256 (CHAR(64))`, `line_count (INT)`
  - *Index:* `UNIQUE (snapshot_id, path)`, `INDEX (sha256)` (for incremental re-indexing)
- `symbols`: `id (UUID PK)`, `snapshot_id (UUID FK)`, `file_id (UUID FK)`, `fqn (TEXT)`, `kind (TEXT)`, `start_line (INT)`, `end_line (INT)`, `signature_hash (CHAR(64))`, `fts_tsv (TSVECTOR)`
  - *Indexes:* `INDEX (snapshot_id, fqn)`, `GIN (fts_tsv)` (for BM25/FTS hybrid retrieval)
- `symbol_edges`: `id (UUID PK)`, `snapshot_id (UUID FK)`, `source_symbol_id (UUID FK)`, `target_symbol_id (UUID FK)`, `edge_type (TEXT)` (`IMPORTS|CALLS|INHERITS|TESTS`), `weight (REAL)`
  - *Indexes:* `INDEX (snapshot_id, source_symbol_id, edge_type)`, `INDEX (snapshot_id, target_symbol_id, edge_type)` (fast forward & reverse blast-radius traversal)

### 3.2 Engineering Tasks, Verification & Audit Tables
- `tasks`: `id (UUID PK)`, `repo_id (UUID FK)`, `snapshot_id (UUID FK)`, `idempotency_key (TEXT UNIQUE)`, `issue_title (TEXT)`, `issue_body (TEXT)`, `state (TEXT)`, `patch_diff (TEXT)`, `confidence_score (REAL)`, `created_at (TIMESTAMPTZ)`, `updated_at (TIMESTAMPTZ)`
- `engineering_events`: `id (UUID PK)`, `task_id (UUID FK)`, `seq (BIGINT)`, `schema_version (INT)`, `event_type (TEXT)`, `payload (JSONB)`, `created_at (TIMESTAMPTZ)`
  - *Index:* `UNIQUE (task_id, seq)`
- `verification_runs`: `id (UUID PK)`, `task_id (UUID FK)`, `tests_selected (INT)`, `tests_passed (INT)`, `tests_failed (INT)`, `semgrep_blocking_count (INT)`, `confidence_score (REAL)`, `duration_ms (INT)`, `created_at (TIMESTAMPTZ)`
- `static_findings`: `id (UUID PK)`, `verification_run_id (UUID FK)`, `rule_id (TEXT)`, `severity (TEXT)`, `file_path (TEXT)`, `start_line (INT)`, `cwe (TEXT)`, `message (TEXT)`
- `audit_logs`: `id (UUID PK)`, `actor_id (TEXT)`, `action (TEXT)`, `resource_type (TEXT)`, `resource_id (UUID)`, `metadata (JSONB)`, `created_at (TIMESTAMPTZ)`
  - *Index:* `INDEX (resource_id, created_at DESC)`

---

## 4. Qdrant Vector Collection (`code_chunks`)
- **Vector:** Dense embedding of symbol/chunk text (`1536` or `768` dims, Cosine distance).
- **Payload Fields (Indexed):** `repo_id (keyword)`, `snapshot_id (keyword)`, `file_path (keyword)`, `symbol_fqn (keyword)`, `language (keyword)`, `start_line (integer)`, `end_line (integer)`.

---

## 5. Migrations & Event Schema Compatibility
- **Schema Migrations:** Managed via **Alembic** (`alembic upgrade head` in CI and startup).
- **Event Backward Compatibility:** Following `openhands-sdk/AGENTS.md` policy, `engineering_events.payload` is versioned (`schema_version`) and deserialized with permanent `_DEPRECATED_FIELDS` handlers so historical task trajectories never fail to load.
