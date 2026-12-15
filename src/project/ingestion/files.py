"""Small file helpers shared by the sources."""

import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path
from typing import Any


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
    """Delete a folder if it exists, including the read-only files git makes on Windows."""
    if folder.exists():
        shutil.rmtree(folder, onexc=_clear_read_only)
