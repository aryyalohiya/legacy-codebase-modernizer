"""Tests for GitHubSource with real git, cloning a throwaway local repo (no network)."""

import shutil
import subprocess
from pathlib import Path

import pytest

from project.ingestion.errors import SourceNotFound, TooLarge
from project.ingestion.settings import IngestionSettings
from project.plugins import github_source
from project.plugins.github_source import GitHubSource

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def run_git(folder: Path, *args: str) -> str:
    """Run a git command in the folder and return what it printed."""
    command = ["git", "-C", str(folder), *args]
    return subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def origin(tmp_path: Path) -> tuple[str, str]:
    """A throwaway repo with one commit: its file:// URL and its HEAD SHA."""
    folder = tmp_path / "origin"
    folder.mkdir()
    (folder / "app.py").write_text("print 1\n")
    run_git(folder, "init")
    run_git(folder, "add", "app.py")
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    run_git(folder, *identity, "-c", "commit.gpgsign=false", "commit", "-m", "first")
    return folder.as_uri(), run_git(folder, "rev-parse", "HEAD")


def test_clone(origin: tuple[str, str], tmp_path: Path) -> None:
    url, sha = origin
    dest = tmp_path / "out"
    fetched = GitHubSource(IngestionSettings(), allow_local=True).fetch(url, dest)
    assert fetched.path == dest
    assert fetched.commit_sha == sha
    assert (dest / "app.py").is_file()
    assert not (dest / ".git").exists()


def test_not_a_repo(tmp_path: Path) -> None:
    folder = tmp_path / "plain"
    folder.mkdir()
    dest = tmp_path / "out"
    with pytest.raises(SourceNotFound, match="could not clone"):
        GitHubSource(IngestionSettings(), allow_local=True).fetch(folder.as_uri(), dest)
    assert not dest.exists()


def test_repo_without_commits(tmp_path: Path) -> None:
    folder = tmp_path / "empty"
    folder.mkdir()
    run_git(folder, "init")
    dest = tmp_path / "out"
    with pytest.raises(SourceNotFound, match="no commits found"):
        GitHubSource(IngestionSettings(), allow_local=True).fetch(folder.as_uri(), dest)
    assert not dest.exists()


def test_clone_too_slow(
    origin: tuple[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    times = iter([0.0, 10.0])  # the second look at the clock is 10 s later
    monkeypatch.setattr("project.plugins.github_source.time.monotonic", lambda: next(times, 10.0))
    dest = tmp_path / "out"
    source = GitHubSource(IngestionSettings(clone_timeout_s=1), allow_local=True)
    with pytest.raises(TooLarge, match="longer than 1 s"):
        source.fetch(origin[0], dest)
    assert not dest.exists()


def test_clone_too_big(
    origin: tuple[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(github_source, "folder_size", lambda folder: 2 * 1024 * 1024)
    dest = tmp_path / "out"
    source = GitHubSource(IngestionSettings(max_download_mb=1), allow_local=True)
    with pytest.raises(TooLarge, match="grew past 1 MB"):
        source.fetch(origin[0], dest)
    assert not dest.exists()
