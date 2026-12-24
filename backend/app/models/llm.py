"""Controlled LLM enhancement models for AA014 (Phase 2.3).

The LLM is an explanation enhancement layer only. Its output is untrusted
text until it passes these strict Pydantic models. Deterministic workflow
fields never depend on these models.
"""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

LLMStatus = Literal[
    "SUCCESS",
    "DISABLED",
    "SKIPPED",
    "UNAVAILABLE",
    "FAILED",
    "INVALID_OUTPUT",
]
LLMValidationStatus = Literal["PASSED", "FAILED", "NOT_RUN"]

ErrorCategory = Literal[
    "TIMEOUT",
    "PROVIDER_UNAVAILABLE",
    "AUTH_ERROR",
    "RATE_LIMITED",
    "PROVIDER_ERROR",
    "MISSING_API_KEY",
    "UNSUPPORTED_PROVIDER",
    "MISSING_MODEL",
    "EMPTY_RESPONSE",
    "MALFORMED_JSON",
    "INVALID_STRUCTURE",
    "UNEXPECTED_ERROR",
]

SummaryText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1200),
]
ReasonText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=500),
]


class LLMExplanationContent(BaseModel):
    """Validated LLM text. Extra fields, empty text and overlong text fail."""

    model_config = ConfigDict(extra="forbid")

    summary: SummaryText
    reasons: list[ReasonText] = Field(min_length=1, max_length=6)
    investigation_summary: SummaryText


class LLMExecutionMetadata(BaseModel):
    """Safe, non-secret metadata about one LLM enhancement attempt."""

    llm_used: bool = False
    provider: str = "gemini"
    model: str = ""
    status: LLMStatus = "DISABLED"
    fallback_used: bool = False
    validation_status: LLMValidationStatus = "NOT_RUN"
    duration_ms: float = Field(default=0.0, ge=0)
    error_category: ErrorCategory | None = None

    @model_validator(mode="after")
    def _validate_status_consistency(self) -> Self:
        """Reject metadata that contradicts the recorded status."""
        if self.status == "SUCCESS":
            if not self.llm_used or self.fallback_used:
                raise ValueError("SUCCESS requires llm_used=True and fallback_used=False")
            if self.validation_status != "PASSED":
                raise ValueError("SUCCESS requires validation_status=PASSED")
            if self.error_category is not None:
                raise ValueError("SUCCESS requires error_category=None")
        elif self.status in ("DISABLED", "SKIPPED"):
            if self.llm_used or self.fallback_used:
                raise ValueError(
                    f"{self.status} requires llm_used=False and fallback_used=False"
                )
            if self.validation_status != "NOT_RUN":
                raise ValueError(f"{self.status} requires validation_status=NOT_RUN")
            if self.error_category is not None:
                raise ValueError(f"{self.status} requires error_category=None")
        else:
            if self.llm_used or not self.fallback_used:
                raise ValueError(
                    f"{self.status} requires llm_used=False and fallback_used=True"
                )
            if self.error_category is None:
                raise ValueError(f"{self.status} requires a safe error_category")
            if self.status == "INVALID_OUTPUT":
                if self.validation_status != "FAILED":
                    raise ValueError("INVALID_OUTPUT requires validation_status=FAILED")
            elif self.validation_status != "NOT_RUN":
                raise ValueError(f"{self.status} requires validation_status=NOT_RUN")
        return self


class LLMEnhancement(LLMExecutionMetadata):
    """LLM metadata plus validated content when the LLM output was accepted."""

    content: LLMExplanationContent | None = None

    @model_validator(mode="after")
    def _validate_content_consistency(self) -> Self:
        """Content exists only for successful, validated LLM output."""
        if self.status == "SUCCESS":
            if self.content is None:
                raise ValueError("SUCCESS requires validated content")
        elif self.content is not None:
            raise ValueError("Only SUCCESS metadata may include content")
        return self
