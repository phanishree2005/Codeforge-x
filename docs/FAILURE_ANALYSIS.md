# CODEFORGE X — Phase 11 Failure Analysis & Fixes

This document records every real failure encountered during Phase 11 live validation, its root cause, and the verified remediation.

---

## Failure 1: Groq Model `404 model_not_found` (`llama-3.3-70b-versatile`)
- **Subsystem:** `codeforge.config.Settings` / `LiteLLMClient`
- **Actual Error:** `GroqException - The model llama-3.3-70b-versatile does not exist or you do not have access to it.`
- **Root Cause:** The configured Groq account exposes `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b`, not `llama-3.3-70b-versatile`.
- **Fix Applied:** Queried `https://api.groq.com/openai/v1/models` (`200 OK`) and updated `Settings.default_llm_model` to `"groq/openai/gpt-oss-120b"`. Verified with live completion (`'OK'`, `114` tokens).

## Failure 2: Groq `8,000 TPM` RateLimitError + Missing `tenacity`
- **Subsystem:** `OrchestratorService` / `LiteLLMClient`
- **Actual Error:** `RateLimitError ... TPM: Limit 8000, Used 7782, Requested 2766` and `No module named 'tenacity'` when using `litellm` `num_retries=2`.
- **Root Cause:** Default `token_budget=12000` exceeded Groq's 8,000 TPM tier, and `tenacity` was not declared in `pyproject.toml`.
- **Fix Applied:** Added `tenacity>=9.0.0` to `pyproject.toml`, lowered default `token_budget` to `3000`, capped `diagnosis_summary` in implementer prompts to 800 chars, and added `8s`/`16s` `RateLimitError` backoff in `LiteLLMClient`.

## Failure 3: LLM Hand-Computed Unified Diff Hunk Mismatches
- **Subsystem:** `OrchestratorService` / `patch_validator.py`
- **Actual Error:** `git apply --check failed: error: No valid patches in input` and `Malformed unified diff: Hunk is shorter than expected`.
- **Root Cause:** LLMs frequently miscount `@@ -start,count +start,count @@` line offsets when generating raw unified diffs.
- **Fix Applied:** Added deterministic `<<<FILE>>> / <<<SEARCH>>> / <<<REPLACE>>> / <<<END>>>` -> `difflib.unified_diff` conversion in `extract_unified_diff()` (retaining raw unified diff support). Live run succeeded on **Attempt 1**.

## Failure 4: Silent Docker-Down Misreporting in Verification
- **Subsystem:** `DockerSandboxRunner` & `DockerSemgrepRunner`
- **Actual Error:** When Docker Desktop's Linux Engine pipe (`//./pipe/dockerDesktopLinuxEngine`) was unavailable, `docker run` exited with code `1`. `DockerSemgrepRunner` treated exit `1` as `0` Semgrep findings (`s_sast=1.0`), and `DockerSandboxRunner` reported `tests_failed=4` instead of an infrastructure error.
- **Root Cause:** Windows Docker CLI returns exit code `1` on daemon connection errors, colliding with Semgrep's exit code `1` ("findings found").
- **Fix Applied:** Updated `DockerSemgrepRunner.scan()` to raise `RuntimeError` when `returncode == 1` with empty stdout and non-empty stderr, and updated `DockerSandboxRunner.run_tests()` to raise `RuntimeError("Docker sandbox unavailable...")` on daemon connection errors. Verified against `e2e.db` and `25/25` `pytest` suite.

## Remaining Host Blocker
- **Docker Desktop Daemon:** `Start-Process "Docker Desktop.exe"` did not bring up `//./pipe/dockerDesktopLinuxEngine` within the session (requires interactive Docker Desktop / WSL2 initialization by the user).
