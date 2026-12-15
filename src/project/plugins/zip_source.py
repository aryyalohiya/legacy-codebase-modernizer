"""Source version "zip": a .zip file on disk."""

from pathlib import Path

from project.ingestion.errors import SourceNotFound
from project.ingestion.safe_zip import extract_zip
from project.ingestion.settings import IngestionSettings, load_ingestion_settings
from project.plugins.interfaces import Fetched
from project.plugins.registry import register_source
from project.settings import Settings


class ZipSource:
    """Gets the legacy code out of a zip file."""

    def __init__(self, limits: IngestionSettings) -> None:
        """Keep the limits the zip must respect."""
        self.limits = limits

    def can_handle(self, source: str) -> bool:
        """Say whether the source is the path of a .zip file."""
        return source.lower().endswith(".zip")

    def fetch(self, source: str, dest: Path) -> Fetched:
        """Unpack the zip into dest. A zip has no commit SHA."""
        zip_path = Path(source)
        if not zip_path.is_file():
            raise SourceNotFound(f"zip file not found: {source}")
        extract_zip(zip_path, dest, self.limits)
        return Fetched(path=dest)


@register_source("zip")
def make_zip_source(settings: Settings) -> ZipSource:
    """Build the zip source with the limits from the settings."""
    return ZipSource(load_ingestion_settings())
