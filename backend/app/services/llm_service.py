"""Controlled LLM explanation adapter for AA014 (Phase 2.3).

This module is the only place that knows the LLM provider contract. It
receives a bounded evidence dictionary built from deterministic workflow
outputs, asks Google Gemini (model ``gemini-3.5-flash-lite``) through the
official ``google-genai`` Python SDK for a short JSON explanation, validates
the returned JSON with strict Pydantic models, and returns safe metadata plus
optional validated content.

The deterministic workflow is always the authority. Any failure (disabled,
missing key, timeout, provider error, rate limit, quota, empty response,
malformed JSON or invalid structure) returns metadata with
``fallback_used = True`` and no content, so the caller keeps the existing
deterministic explanation.

Security rules:
- the API key is read only from the backend process environment (or an
  injected ``LLMSettings`` value);
- the key is passed only to the SDK client, never to prompts or logs;
- logs contain status metadata only, never the key, headers, prompt or raw
  provider response.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from time import perf_counter
from typing import Any

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from app.models.llm import (
    ErrorCategory,
    LLMEnhancement,
    LLMExplanationContent,
    LLMStatus,
    LLMValidationStatus,
)

logger = logging.getLogger(__name__)

DEFAULT_PROVIDER = "gemini"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIMEOUT_SECONDS = 30.0
MAX_TIMEOUT_SECONDS = 120.0

MAX_OUTPUT_TOKENS = 900
TEMPERATURE = 0.2

# Raw JSON Schema is passed through as camelCase. The SDK converts a Pydantic
# model to its own Schema format, which rejects additionalProperties on this
# model, so the generated JSON Schema dictionary is used directly.
RESPONSE_JSON_SCHEMA: dict[str, Any] = LLMExplanationContent.model_json_schema()

SYSTEM_PROMPT = """ROLE:
Explain deterministic FinOps workflow findings in clear, short language.

RULES:
- Use only the facts in the supplied JSON evidence.
- Do not recalculate variance, budget, priority or score values.
- Do not add, remove or change rules, actions, priority, score, route or recommendations.
- Do not invent facts, causes or evidence.
- The deterministic workflow is the authority for all business decisions.
- Never claim to have executed a cloud or financial operation.
- If a fact is missing, say that it is not available.
- Return only one JSON object with exactly these keys:
  "summary" (string), "reasons" (array of 1 to 6 strings), "investigation_summary" (string).
- summary: a short explanation of the selected route and the recommendation.
- reasons: one short sentence per existing triggered rule or finding.
- investigation_summary: what the existing follow-up and evidence show, or that there is no follow-up.
- No markdown, no code fences, no extra keys.
"""


class LLMSettings(BaseModel):
    """Backend LLM configuration read from the process environment."""

    model_config = ConfigDict(frozen=True)

    enabled: bool = False
    provider: str = DEFAULT_PROVIDER
    model: str = DEFAULT_MODEL
    api_key: SecretStr | None = None
    timeout_seconds: float = Field(
        default=DEFAULT_TIMEOUT_SECONDS, gt=0, le=MAX_TIMEOUT_SECONDS
    )


def _parse_enabled(raw: str | None) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes", "on"}


def _parse_timeout(raw: str | None) -> float:
    if not raw or not raw.strip():
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = float(raw.strip())
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS
    if value <= 0 or value > MAX_TIMEOUT_SECONDS:
        return DEFAULT_TIMEOUT_SECONDS
    return value


def load_llm_settings(environ: Mapping[str, str] | None = None) -> LLMSettings:
    """Read LLM_* environment variables. Missing values use safe defaults."""
    env = os.environ if environ is None else environ
    raw_key = (env.get("LLM_API_KEY") or "").strip()
    return LLMSettings(
        enabled=_parse_enabled(env.get("LLM_ENABLED")),
        provider=(env.get("LLM_PROVIDER") or DEFAULT_PROVIDER).strip()
        or DEFAULT_PROVIDER,
        model=(env.get("LLM_MODEL") or DEFAULT_MODEL).strip() or DEFAULT_MODEL,
        api_key=SecretStr(raw_key) if raw_key else None,
        timeout_seconds=_parse_timeout(env.get("LLM_TIMEOUT")),
    )


def build_evidence_text(evidence: Mapping[str, Any]) -> str:
    """Serialise bounded deterministic evidence to one compact JSON string."""
    return json.dumps(evidence, sort_keys=True, separators=(",", ":"), default=str)


def _response_text(response: Any) -> str | None:
    """Safely read text from one SDK response object."""
    try:
        text = response.text
    except Exception:
        return None
    return text if isinstance(text, str) else None


def _generate_content(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    evidence_text: str,
    timeout_seconds: float,
) -> str | None:
    """Send one Gemini request with the official SDK. Isolated for tests.

    The request uses Gemini JSON output with the strict explanation JSON
    schema. Retries are disabled so one attempt stays inside the configured
    timeout. The SDK API key is passed only to the client constructor.
    """
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=int(timeout_seconds * 1000),
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    try:
        response = client.models.generate_content(
            model=model,
            contents=evidence_text,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=TEMPERATURE,
                max_output_tokens=MAX_OUTPUT_TOKENS,
                response_mime_type="application/json",
                response_json_schema=RESPONSE_JSON_SCHEMA,
            ),
        )
        return _response_text(response)
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # pragma: no cover - defensive cleanup
                pass


def _strip_code_fence(text: str) -> str:
    """Accept one optional markdown code fence around the JSON object."""
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        inner = stripped[3:-3]
        if "\n" in inner:
            first_line, rest = inner.split("\n", 1)
            if first_line.strip().lower() in {"", "json"}:
                return rest.strip()
        return inner.strip()
    return stripped


def _log_metadata(enhancement: LLMEnhancement) -> None:
    logger.info(
        "llm_explanation status=%s provider=%s model=%s fallback_used=%s "
        "validation_status=%s error_category=%s duration_ms=%s",
        enhancement.status,
        enhancement.provider,
        enhancement.model,
        enhancement.fallback_used,
        enhancement.validation_status,
        enhancement.error_category,
        enhancement.duration_ms,
    )


def fallback_llm_enhancement(
    settings: LLMSettings, *, error_category: ErrorCategory = "UNEXPECTED_ERROR"
) -> LLMEnhancement:
    """Safe fallback metadata used when a defensive unexpected error occurs."""
    enhancement = LLMEnhancement(
        llm_used=False,
        provider=settings.provider,
        model=settings.model,
        status="FAILED",
        fallback_used=True,
        validation_status="NOT_RUN",
        duration_ms=0.0,
        error_category=error_category,
        content=None,
    )
    _log_metadata(enhancement)
    return enhancement


def skipped_llm_enhancement(settings: LLMSettings) -> LLMEnhancement:
    """Safe metadata when the workflow has no recommendation to enhance."""
    enhancement = LLMEnhancement(
        llm_used=False,
        provider=settings.provider,
        model=settings.model,
        status="SKIPPED",
        fallback_used=False,
        validation_status="NOT_RUN",
        duration_ms=0.0,
        error_category=None,
        content=None,
    )
    _log_metadata(enhancement)
    return enhancement


def _api_error_reasons(exc: errors.APIError) -> list[str]:
    """Read safe error reason codes from the SDK error details only."""
    details = getattr(exc, "details", None)
    reasons: list[str] = []
    if isinstance(details, dict):
        error = details.get("error")
        if isinstance(error, dict):
            items = error.get("details")
            if isinstance(items, list):
                for item in items:
                    if isinstance(item, dict) and isinstance(item.get("reason"), str):
                        reasons.append(item["reason"].upper())
    return reasons


def _api_error_outcome(exc: errors.APIError) -> tuple[LLMStatus, ErrorCategory]:
    """Map a Gemini API error to the existing safe status and category."""
    raw_code = getattr(exc, "code", None)
    try:
        code = int(raw_code) if raw_code is not None else None
    except (TypeError, ValueError):
        code = None
    status_text = str(getattr(exc, "status", "") or "").upper()
    reasons = _api_error_reasons(exc)

    auth_reasons = {
        "API_KEY_INVALID",
        "API_KEY_SERVICE_BLOCKED",
        "API_KEY_EXPIRED",
        "PERMISSION_DENIED",
        "UNAUTHENTICATED",
        "CONSUMER_SUSPENDED",
    }
    if (
        code in (401, 403)
        or status_text in {"UNAUTHENTICATED", "PERMISSION_DENIED"}
        or any(reason in auth_reasons for reason in reasons)
    ):
        return "FAILED", "AUTH_ERROR"
    if code == 429 or status_text == "RESOURCE_EXHAUSTED":
        return "FAILED", "RATE_LIMITED"
    if code == 408 or status_text == "DEADLINE_EXCEEDED":
        return "UNAVAILABLE", "TIMEOUT"
    if code is not None and code >= 500:
        return "UNAVAILABLE", "PROVIDER_UNAVAILABLE"
    return "FAILED", "PROVIDER_ERROR"


def _unexpected_outcome(exc: Exception) -> tuple[LLMStatus, ErrorCategory]:
    """Classify non-API SDK or transport errors without reading raw text."""
    name = type(exc).__name__.lower()
    if isinstance(exc, TimeoutError) or "timeout" in name:
        return "UNAVAILABLE", "TIMEOUT"
    if isinstance(exc, (ConnectionError, OSError)) or any(
        marker in name for marker in ("connect", "network", "transport", "ssl", "protocol")
    ):
        return "UNAVAILABLE", "PROVIDER_UNAVAILABLE"
    return "FAILED", "PROVIDER_ERROR"


def enhance_explanation(
    evidence: Mapping[str, Any], settings: LLMSettings | None = None
) -> LLMEnhancement:
    """Call the controlled LLM and return validated content or fallback metadata.

    This function never raises for provider, transport, parsing or validation
    problems. It returns ``LLMEnhancement`` with ``content=None`` on every
    failure so the caller keeps the deterministic explanation.
    """
    started = perf_counter()
    settings = settings or load_llm_settings()

    def finish(
        status: LLMStatus,
        *,
        fallback_used: bool,
        validation_status: LLMValidationStatus,
        error_category: ErrorCategory | None = None,
        content: LLMExplanationContent | None = None,
    ) -> LLMEnhancement:
        enhancement = LLMEnhancement(
            llm_used=status == "SUCCESS",
            provider=settings.provider,
            model=settings.model,
            status=status,
            fallback_used=fallback_used,
            validation_status=validation_status,
            duration_ms=round((perf_counter() - started) * 1000, 3),
            error_category=error_category,
            content=content,
        )
        _log_metadata(enhancement)
        return enhancement

    if not settings.enabled:
        return finish("DISABLED", fallback_used=False, validation_status="NOT_RUN")

    if settings.provider.lower() != DEFAULT_PROVIDER:
        return finish(
            "FAILED",
            fallback_used=True,
            validation_status="NOT_RUN",
            error_category="UNSUPPORTED_PROVIDER",
        )

    if settings.api_key is None or not settings.api_key.get_secret_value():
        return finish(
            "FAILED",
            fallback_used=True,
            validation_status="NOT_RUN",
            error_category="MISSING_API_KEY",
        )

    if not settings.model:
        return finish(
            "FAILED",
            fallback_used=True,
            validation_status="NOT_RUN",
            error_category="MISSING_MODEL",
        )

    api_key = settings.api_key.get_secret_value()
    evidence_text = build_evidence_text(evidence)

    try:
        content = _generate_content(
            api_key=api_key,
            model=settings.model,
            system_instruction=SYSTEM_PROMPT,
            evidence_text=evidence_text,
            timeout_seconds=settings.timeout_seconds,
        )
    except errors.APIError as exc:
        status, category = _api_error_outcome(exc)
        return finish(
            status,
            fallback_used=True,
            validation_status="NOT_RUN",
            error_category=category,
        )
    except Exception as exc:
        status, category = _unexpected_outcome(exc)
        return finish(
            status,
            fallback_used=True,
            validation_status="NOT_RUN",
            error_category=category,
        )

    if content is None or not content.strip():
        return finish(
            "INVALID_OUTPUT",
            fallback_used=True,
            validation_status="FAILED",
            error_category="EMPTY_RESPONSE",
        )

    try:
        parsed = json.loads(_strip_code_fence(content))
    except (json.JSONDecodeError, ValueError):
        return finish(
            "INVALID_OUTPUT",
            fallback_used=True,
            validation_status="FAILED",
            error_category="MALFORMED_JSON",
        )

    try:
        validated = LLMExplanationContent.model_validate(parsed)
    except ValidationError:
        return finish(
            "INVALID_OUTPUT",
            fallback_used=True,
            validation_status="FAILED",
            error_category="INVALID_STRUCTURE",
        )

    return finish(
        "SUCCESS",
        fallback_used=False,
        validation_status="PASSED",
        content=validated,
    )
