"""Every way ingestion can fail has its own named error.

So `project status` shows the exact reason: the orchestrator records the error's class name
and message in run.json.
"""


class IngestionError(Exception):
    """Base class of all ingestion errors; only its subclasses are raised."""


class SourceNotFound(IngestionError):
    """Raised when the URL or zip is missing, unreachable, or not a GitHub link or a .zip."""


class UnsafeArchive(IngestionError):
    """Raised when a zip is a zip bomb, or has too many files, path traversal or a symlink."""


class TooLarge(IngestionError):
    """Raised when the repo is over the line limit, or the clone over its time or size limit."""


class UnsupportedLanguage(IngestionError):
    """Raised when the repo isn't mainly written in a supported language."""
