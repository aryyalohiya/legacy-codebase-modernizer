"""Source version "github": a shallow clone of a public GitHub repo.

The clone is stopped early if it takes too long or grows too big, instead of downloading a huge
repo and rejecting it afterwards.
"""

import contextlib
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from project.ingestion.errors import SourceNotFound, TooLarge
from project.ingestion.files import folder_size, remove_tree
from project.ingestion.settings import IngestionSettings, load_ingestion_settings
from project.plugins.interfaces import Fetched
from project.plugins.registry import register_source
from project.settings import Settings

GITHUB_URL = re.compile(
    r"^https://github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?"
    r"(?:/tree/(?P<ref>[^/\s]+))?/?$"
)
POLL_SECONDS = 0.5


class GitHubSource:
    """Gets the legacy code from a public GitHub repo."""

    def __init__(self, limits: IngestionSettings, allow_local: bool = False) -> None:
        """Keep the limits. allow_local lets tests clone a local repo through a file:// URL."""
        self.limits = limits
        self.allow_local = allow_local

    def can_handle(self, source: str) -> bool:
        """Say whether the source is a GitHub repo link."""
        return GITHUB_URL.fullmatch(source) is not None or self._is_local(source)

    def fetch(self, source: str, dest: Path) -> Fetched:
        """Clone the repo into dest, without its git history, and record the commit SHA."""
        url, ref = self._clone_target(source)
        self._clone(source, url, ref, dest)
        sha = self._head_sha(source, dest)
        remove_tree(dest / ".git")  # git history is never part of the workspace
        return Fetched(path=dest, commit_sha=sha)

    def _is_local(self, source: str) -> bool:
        """Say whether the source is a file:// URL and those are allowed."""
        return self.allow_local and source.startswith("file://")

    def _clone_target(self, source: str) -> tuple[str, str | None]:
        """Return the URL to clone, and the branch or tag if the link names one."""
        if self._is_local(source):
            return source, None
        match = GITHUB_URL.fullmatch(source)
        if match is None:
            raise SourceNotFound(f"not a GitHub link: {source}")
        return f"https://github.com/{match['owner']}/{match['repo']}.git", match["ref"]

    def _clone(self, source: str, url: str, ref: str | None, dest: Path) -> None:
        """Run git clone, watching its time and size."""
        command = ["git", "clone", "--depth", "1", "--single-branch"]
        if ref is not None:
            command += ["--branch", ref]
        command += ["--", url, str(dest)]
        # stderr goes to a file, not a pipe: a full pipe would block a long clone.
        with tempfile.TemporaryFile() as stderr:
            try:
                process = subprocess.Popen(
                    command,
                    env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},  # never wait for a password
                    stdout=subprocess.DEVNULL,
                    stderr=stderr,
                    start_new_session=True,  # on Linux/macOS: its own group, for _kill_tree
                )
            except FileNotFoundError as error:
                raise SourceNotFound("git is not installed or not on PATH") from error
            self._watch(process, dest)
            if process.returncode != 0:
                remove_tree(dest)
                stderr.seek(0)
                reason = _last_line(stderr.read().decode("utf-8", errors="replace"))
                raise SourceNotFound(f"could not clone {source}: {reason}")

    def _watch(self, process: subprocess.Popen[bytes], dest: Path) -> None:
        """Wait for the clone to finish, stopping it if it passes a limit."""
        started = time.monotonic()
        try:
            while True:
                self._check_limits(started, dest)
                if process.poll() is not None:
                    return
                time.sleep(POLL_SECONDS)
        except BaseException:  # over a limit, or the user pressed Ctrl-C
            _kill_tree(process)
            remove_tree(dest)
            raise

    def _check_limits(self, started: float, dest: Path) -> None:
        """Raise TooLarge if the clone is over its time or size limit."""
        if time.monotonic() - started > self.limits.clone_timeout_s:
            raise TooLarge(f"clone took longer than {self.limits.clone_timeout_s} s")
        if folder_size(dest) > self.limits.max_download_mb * 1024 * 1024:
            raise TooLarge(f"clone grew past {self.limits.max_download_mb} MB")

    def _head_sha(self, source: str, dest: Path) -> str:
        """Return the SHA of the cloned commit."""
        try:
            result = subprocess.run(
                ["git", "-C", str(dest), "rev-parse", "HEAD"],
                capture_output=True,
                text=True,
                check=True,
            )
        except subprocess.CalledProcessError as error:  # an empty repo clones fine
            remove_tree(dest)
            raise SourceNotFound(f"no commits found in {source}") from error
        return result.stdout.strip()


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    """Kill git and the helper processes it started, and wait for it to end.

    Killing only git would leave its helpers downloading, and on Windows locking the files.
    """
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):  # already finished
            os.killpg(process.pid, signal.SIGKILL)
    process.kill()  # in case the above could not; does nothing if git has ended
    process.wait()


def _last_line(text: str) -> str:
    """Return the last non-empty line of the text, where git puts the real reason."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else "unknown error"


@register_source("github")
def make_github_source(settings: Settings) -> GitHubSource:
    """Build the GitHub source with the limits from the settings. Never allows file:// URLs."""
    return GitHubSource(load_ingestion_settings())
