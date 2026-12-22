# CODEFORGE X — Phase 11 Validation Results

| Metric | Measured Value | Status |
|---|---|---|
| **Unit & Contract Test Suite** | `25 / 25` passed (`17.40s`), `ruff` & `pyright` (`0 errors`) | **PASS** |
| **Repository Ingestion (`pallets/itsdangerous`)** | `50 / 50` files (`286,932` bytes), `0` secrets, `5,172 ms` | **PASS** |
| **Tree-sitter RKG Indexing** | `150` symbols, `587` edges, `809 ms` | **PASS** |
| **RKG Context Retrieval** | Located `TimedSerializer.loads` & `URLSafeTimedSerializer` (`score=6.0`) + `16` impacted tests | **PASS** |
| **AI Diagnosis Accuracy** | Identified `TimestampSigner.unsign` missing `max_age < 0` check before `age > max_age` | **PASS** |
| **Patch Correctness (`git apply --check`)** | Surgical 2-line `ValueError("max_age cannot be negative")` guard on Attempt 1 | **PASS** |
| **Token Consumption & Latency (Successful Run)** | `3,142` tokens, `5,869 ms` (`groq/openai/gpt-oss-120b`) | **PASS** |
| **Sandboxed Test Execution (`DockerSandboxRunner`)** | Blocked — Docker Desktop Linux Engine pipe unavailable on host | **BLOCKED (Host Docker)** |
| **Static Security Scan (`DockerSemgrepRunner`)** | Blocked — Docker Desktop Linux Engine pipe unavailable on host | **BLOCKED (Host Docker)** |
| **GitHub Draft PR Creation** | Not executed (`GITHUB_TOKEN` not set; human approval gate preserved) | **SKIPPED (Safety/Config)** |
