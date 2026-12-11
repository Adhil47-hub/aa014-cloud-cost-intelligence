"""Explanation and evidence models for AA014."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.models.agent_outputs import EvidenceItem


class Explanation(BaseModel):
    """Explanation built only from workflow state, agent outputs and rules."""

    headline: str
    narrative: list[str] = Field(default_factory=list)
    rule_reasons: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    guardrails: list[str] = Field(default_factory=list)
