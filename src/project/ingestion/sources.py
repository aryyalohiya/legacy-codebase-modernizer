"""Pick the Source plug-in for what the user typed."""

from project.ingestion.errors import SourceNotFound
from project.plugins.interfaces import Source
from project.plugins.registry import SOURCES, load_plugins
from project.settings import Settings


def pick_source(source: str, settings: Settings) -> Source:
    """Return the first registered source, in name order, that can handle the string."""
    load_plugins()
    for name in sorted(SOURCES):
        candidate = SOURCES[name](settings)
        if candidate.can_handle(source):
            return candidate
    raise SourceNotFound(f"not a GitHub link or a .zip file: {source}")
