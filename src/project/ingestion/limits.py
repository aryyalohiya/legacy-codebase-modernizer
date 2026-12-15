"""Counting lines and checking the repo size limit.

The limit is checked after cleanup on purpose, so a repo with 200k lines of dependencies but
8k lines of real code still passes.
"""

from project.ingestion.errors import TooLarge
from project.ingestion.settings import IngestionSettings


def count_lines(text: str) -> int:
    """Return how many lines the text has (a final newline doesn't start a new line)."""
    return len(text.splitlines())


def check_line_limit(python_lines: int, limits: IngestionSettings) -> None:
    """Raise TooLarge if there are more Python lines than max_lines."""
    if python_lines > limits.max_lines:
        raise TooLarge(f"{python_lines:,} Python lines, limit {limits.max_lines:,}")
