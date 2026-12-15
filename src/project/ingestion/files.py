"""Small file helpers shared by the sources and the cleanup."""

import os
import shutil
import stat
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

DELETE_ATTEMPTS = 10
RETRY_SECONDS = 0.2


def folder_size(folder: Path) -> int:
    """Return the total bytes of all files under the folder (0 if it doesn't exist)."""
    total = 0
    for parent, _, names in os.walk(folder):
        for name in names:
            try:
                total += os.lstat(os.path.join(parent, name)).st_size
            except FileNotFoundError:
                continue  # git deletes its temporary files while we are counting
    return total


def _clear_read_only(function: Callable[..., Any], path: str, error: BaseException) -> None:
    """Make the path writable and retry the delete that failed."""
    os.chmod(path, stat.S_IWRITE)
    function(path)


def remove_tree(folder: Path) -> None:
    """Delete a folder if it exists, including the read-only files git makes on Windows.

    On Windows a stopped git can hold, add or delete files for a moment longer. That shows up as
    "permission denied", "directory not empty" or "file not found" (all are OSError), so a failed
    delete is tried again a few times before its error is raised.
    """
    for attempt in range(1, DELETE_ATTEMPTS + 1):
        if not folder.exists():
            return
        try:
            shutil.rmtree(folder, onexc=_clear_read_only)
            return
        except OSError:
            if attempt == DELETE_ATTEMPTS and folder.exists():
                raise
            time.sleep(RETRY_SECONDS)
