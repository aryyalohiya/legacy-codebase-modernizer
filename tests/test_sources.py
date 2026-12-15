"""Tests for the zip source, the links the GitHub source accepts, and pick_source."""

import zipfile
from pathlib import Path

import pytest

from project.ingestion.errors import SourceNotFound
from project.ingestion.settings import IngestionSettings
from project.ingestion.sources import pick_source
from project.plugins.github_source import GitHubSource
from project.plugins.zip_source import ZipSource
from project.settings import Settings

LIMITS = IngestionSettings(max_unzipped_mb=1, max_files=5)


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("x.zip", True),
        ("X.ZIP", True),
        ("x.tar.gz", False),
        ("https://github.com/a/b", False),
    ],
)
def test_zip_can_handle(source: str, expected: bool) -> None:
    assert ZipSource(LIMITS).can_handle(source) is expected


def test_zip_fetch_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SourceNotFound, match="zip file not found"):
        ZipSource(LIMITS).fetch(str(tmp_path / "nope.zip"), tmp_path / "out")


def test_zip_fetch(tmp_path: Path) -> None:
    zip_path = tmp_path / "old.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("a.py", "print 1\n")
    dest = tmp_path / "out"
    fetched = ZipSource(LIMITS).fetch(str(zip_path), dest)
    assert fetched.path == dest
    assert fetched.commit_sha is None
    assert (dest / "a.py").is_file()


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("https://github.com/a/b", True),
        ("https://github.com/a/b/", True),
        ("https://github.com/a/b.git", True),
        ("https://github.com/Python-Markdown/markdown/tree/2.0.3", True),
        ("https://gitlab.com/a/b", False),
        ("http://github.com/a/b", False),
        ("https://github.com/a", False),
        ("file:///x", False),
    ],
)
def test_github_can_handle(source: str, expected: bool) -> None:
    assert GitHubSource(LIMITS).can_handle(source) is expected


def test_github_can_handle_local_only_when_allowed() -> None:
    assert GitHubSource(LIMITS, allow_local=True).can_handle("file:///x") is True


@pytest.mark.parametrize(
    ("source", "url", "ref"),
    [
        ("https://github.com/a/b", "https://github.com/a/b.git", None),
        ("https://github.com/a/b.git", "https://github.com/a/b.git", None),
        ("https://github.com/a/b/tree/2.0.3/", "https://github.com/a/b.git", "2.0.3"),
    ],
)
def test_github_clone_target(source: str, url: str, ref: str | None) -> None:
    assert GitHubSource(LIMITS)._clone_target(source) == (url, ref)


def test_pick_source() -> None:
    settings = Settings()
    assert isinstance(pick_source("old.zip", settings), ZipSource)
    assert isinstance(pick_source("https://github.com/a/b", settings), GitHubSource)
    with pytest.raises(SourceNotFound, match="not a GitHub link or a .zip file"):
        pick_source("https://gitlab.com/a/b", settings)
