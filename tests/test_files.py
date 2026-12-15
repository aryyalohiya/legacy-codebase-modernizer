"""Tests for project.ingestion.files."""

import shutil
from pathlib import Path
from typing import Any

import pytest

from project.ingestion import files
from project.ingestion.files import remove_tree


def fail_first(monkeypatch: pytest.MonkeyPatch, failures: int, error: OSError) -> list[Path]:
    """Make the first deletes fail with the error; return the list of attempts."""
    attempts: list[Path] = []
    real_rmtree = shutil.rmtree

    def flaky_rmtree(folder: Path, **options: Any) -> None:
        """Fail while there are failures left, then delete for real."""
        attempts.append(folder)
        if len(attempts) <= failures:
            raise error
        real_rmtree(folder, **options)

    monkeypatch.setattr(shutil, "rmtree", flaky_rmtree)
    monkeypatch.setattr(files, "RETRY_SECONDS", 0)
    return attempts


@pytest.mark.parametrize(
    "error",
    [
        PermissionError("the file is being used by another process"),
        FileNotFoundError("git deleted the file first"),
        OSError("the directory is not empty"),
    ],
)
def test_remove_tree_retries(
    error: OSError, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "clone"
    folder.mkdir()
    (folder / "a.txt").write_bytes(b"a")
    attempts = fail_first(monkeypatch, failures=2, error=error)
    remove_tree(folder)
    assert not folder.exists()
    assert len(attempts) == 3


def test_remove_tree_gives_up_in_the_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "clone"
    folder.mkdir()
    attempts = fail_first(monkeypatch, failures=100, error=PermissionError("locked"))
    with pytest.raises(PermissionError):
        remove_tree(folder)
    assert len(attempts) == 10
