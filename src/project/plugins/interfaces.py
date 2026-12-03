"""The plug-in interfaces. Each plug-in version just has to have these methods.

This file is not edited after Phase 1: new versions are new modules in this package.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class Storage(Protocol):
    """Where run files live. Paths are relative, e.g. "2026-12-02-001/count.json"."""

    def save(self, path: str, data: bytes) -> None: ...

    def load(self, path: str) -> bytes: ...

    def exists(self, path: str) -> bool: ...

    def local_path(self, path: str) -> Path:
        """A real path on disk for tools (git clone, gitleaks, pylint, Docker mounts).

        Its parent folders are created; the path itself is not.
        """
        ...


@dataclass(frozen=True)
class Fetched:
    """What a Source got: the folder with the code, and the commit if it came from git."""

    path: Path
    commit_sha: str | None = None


class Source(Protocol):
    """Gets the legacy code (GitHub link, zip...) into a local folder. Versions come in Phase 2."""

    def can_handle(self, source: str) -> bool: ...

    def fetch(self, source: str, dest: Path) -> Fetched: ...


class Approval(Protocol):
    """Decides whether a run may go past a pause step."""

    def approve(self, run_id: str, pause: str) -> bool: ...


class Delivery(Protocol):
    """Hands the finished result to the user. Returns where it went."""

    def deliver(self, run_id: str, storage: Storage) -> str: ...
