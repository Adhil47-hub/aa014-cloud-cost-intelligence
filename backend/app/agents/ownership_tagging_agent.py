"""Ownership & Tagging Agent.

One responsibility: verify resource ownership and required cost-allocation
tags. It does not decide an action.
"""

from __future__ import annotations

from app.config import FinOpsPolicy
from app.models.agent_outputs import OwnershipOutput
from app.models.cost_event import CostEvent

AGENT_NAME = "Ownership & Tagging Agent"


def run_ownership_check(event: CostEvent, policy: FinOpsPolicy) -> OwnershipOutput:
    owner = event.owner.strip() if event.owner and event.owner.strip() else None
    owner_found = owner is not None

    missing_tags = [
        tag
        for tag in policy.required_tags
        if not str(event.tags.get(tag, "")).strip()
    ]

    missing_metadata: list[str] = []
    if not owner_found:
        missing_metadata.append("owner")
    missing_metadata.extend(f"tag:{tag}" for tag in missing_tags)

    return OwnershipOutput(
        owner=owner,
        owner_found=owner_found,
        required_tags=list(policy.required_tags),
        missing_tags=missing_tags,
        required_tags_present=not missing_tags,
        is_compliant=owner_found and not missing_tags,
        missing_metadata=missing_metadata,
    )
