# CODEFORGE X — Benchmark & Research Evaluation Plan

**Status:** Phase 3 Specification (No experiments executed yet; no results claimed)  
**Date:** 2026-12-20

---

## 1. Research Hypotheses (To Be Tested Empirically)

1. **H1 (Adaptive Context Retrieval vs. Full-Repo / Naive Grep):** RKG-guided hybrid retrieval achieves higher file/symbol fault localization Recall@5 with lower prompt token usage than grep-only navigation.
2. **H2 (Cross-File Root Cause & Impact Prediction):** Incorporating RKG `CALLS` and `TESTS` edges reduces regression rate and test execution time compared to running full test suites blindly.
3. **H3 (Multi-Agent Verification & Patch Confidence):** Adding an independent Verifier + Semgrep gate improves precision (fewer broken or insecure patches reaching human review) at an acceptable latency/cost trade-off.
4. **H4 (Self-Recovery Infrastructure):** Diff validation + loop detection recovers a measurable fraction of syntax/hunk errors that otherwise terminate single-loop agents.

---

## 2. Benchmark Datasets & Baselines

### 2.1 Datasets
- **SWE-bench Lite / Verified (Python subset):** Standard real-world GitHub issue resolution benchmark.
- **Multi-Language Curated Suite (Phase 9):** TypeScript + Python repositories with known cross-file bugs and Semgrep-detectable security regressions.
- **Adversarial Security Suite:** Synthetic repositories containing prompt injections in comments/issues, malicious `.git/hooks`, and embedded secrets.

### 2.2 Baseline Systems
- **Baseline A:** `SWE-agent` (cloned at `3ea751c`) using identical LLM provider/model and token budget.
- **Baseline B:** Vanilla `openhands-sdk` (`63e73d8`) single-agent loop without RKG, Adaptive Context Retrieval, or Patch Confidence scoring.

---

## 3. Measurable Evaluation Metrics

| Metric | Definition | Target Collection Method |
|---|---|---|
| **Resolve Rate (`pass@1`)** | % of benchmark instances passing all hidden evaluation tests | Automated harness in `DockerWorkspace` |
| **Localization Recall@k** | % of ground-truth modified files/symbols in top-$k$ retrieved context ($k=1,5,10$) | RKG/Retrieval trace vs. gold patch |
| **Token Cost & USD/Task** | Prompt + completion tokens and provider cost per resolved task | LiteLLM usage callbacks + OTel |
| **End-to-End Latency** | Wall-clock time (p50, p95) from issue ingestion to verified patch | OpenTelemetry span durations |
| **Self-Recovery Rate** | % of tasks encountering a tool/diff error that subsequently pass verification | `engineering_events` state transitions |
| **Security / SAST Gate Rate** | % of candidate patches introducing new Semgrep CWE findings caught before approval | `static_findings` logs |

---

## 4. Experiment Protocol & Reproducibility
- Every experiment run records: `git_sha`, `model_id` (e.g., Groq model), `temperature=0`, `seed`, `token_budget`, and full `engineering_events` trajectory.
- Ablations toggle one capability at a time (`RKG_ENABLED=false`, `VERIFIER_ENABLED=false`, `SELF_RECOVERY_ENABLED=false`) on the same fixed dataset slice.
