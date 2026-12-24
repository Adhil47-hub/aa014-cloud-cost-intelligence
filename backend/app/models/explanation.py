"""Explanation and evidence models for AA014."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.agent_outputs import EvidenceItem
from app.models.llm import LLMEnhancement


class Explanation(BaseModel):
    """Explanation built only from workflow state, agent outputs and rules.

    Phase 2.3 adds the optional ``llm`` field. It holds validated LLM-enhanced
    text and safe metadata only. The deterministic fields above stay unchanged.
    """

    headline: str
    narrative: list[str] = Field(default_factory=list)
    rule_reasons: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    guardrails: list[str] = Field(default_factory=list)
    llm: LLMEnhancement | None = None
