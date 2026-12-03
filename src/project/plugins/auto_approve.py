"""Approval version "auto": every pause is approved straight away."""

from project.plugins.registry import register_approval
from project.settings import Settings


class AutoApprove:
    """Approves every pause without asking anyone."""

    def approve(self, run_id: str, pause: str) -> bool:
        return True


@register_approval("auto")
def make_auto_approve(settings: Settings) -> AutoApprove:
    return AutoApprove()
