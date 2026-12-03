"""Delivery version "folder": the output simply stays in the run folder."""

from project.plugins.interfaces import Storage
from project.plugins.registry import register_delivery
from project.settings import Settings


class FolderDelivery:
    """Leaves the result where it is and says which folder that is."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def deliver(self, run_id: str, storage: Storage) -> str:
        return str(self.settings.runs_dir / run_id)


@register_delivery("folder")
def make_folder_delivery(settings: Settings) -> FolderDelivery:
    return FolderDelivery(settings)
