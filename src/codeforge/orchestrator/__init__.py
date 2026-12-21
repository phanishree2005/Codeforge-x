"""Autonomous engineering orchestration, patch validation, and self-recovery."""

from codeforge.orchestrator.llm_client import LiteLLMClient, LLMClient, LLMResult
from codeforge.orchestrator.patch_validator import (
    PatchValidationError,
    extract_unified_diff,
    validate_unified_diff,
)
from codeforge.orchestrator.service import OrchestratorService

__all__ = [
    "LLMClient",
    "LLMResult",
    "LiteLLMClient",
    "OrchestratorService",
    "PatchValidationError",
    "extract_unified_diff",
    "validate_unified_diff",
]
