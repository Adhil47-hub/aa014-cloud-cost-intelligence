from app.models.cost_event import CostEvent
from app.models.agent_outputs import OwnershipOutput


REQUIRED_TAGS = ["environment", "team", "cost_center"]


def run_ownership_check(event: CostEvent) -> OwnershipOutput:

    owner_found = bool(event.owner and event.owner.strip())

    missing_tags = [
        tag for tag in REQUIRED_TAGS
        if not event.tags.get(tag)
    ]

    return OwnershipOutput(
        owner_found=owner_found,
        required_tags_present=len(missing_tags) == 0,
        missing_tags=missing_tags
    )