"""Find secrets in the workspace with gitleaks and replace them with placeholders.

The secret values exist only in memory, never in a file, log or error message. The one exception
is gitleaks' own temporary report, which is deleted as soon as it has been read.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from typing import Protocol

from project.ingestion.errors import IngestionError
from project.ingestion.models import Finding, Findings

DIR_COMMAND_VERSION = (8, 19)  # the first gitleaks with "dir"; older ones use "detect --no-git"
DEFAULT_RULES = "[extend]\nuseDefault = true\n"  # gitleaks' own rules and nothing else
IGNORE_FILE = ".gitleaksignore"


class SecretScanError(IngestionError):
    """Raised when gitleaks is missing or failed."""


@dataclass(frozen=True)
class RawFinding:
    """One secret as the scanner reports it."""

    path: str  # relative to the scanned folder, with forward slashes
    line: int  # 1-based
    kind: str
    secret: str = field(repr=False)  # kept in memory only, long enough to redact it


class SecretScanner(Protocol):
    """Anything that can find secrets in a folder: gitleaks, or a fake one in tests."""

    @property
    def name(self) -> str:
        """The scanner's name and version, written into findings.json."""
        ...

    def scan(self, folder: Path) -> list[RawFinding]:
        """Return every secret found under the folder."""
        ...


class GitleaksScanner:
    """Finds secrets by running the gitleaks program."""

    def __init__(self, executable: str = "gitleaks") -> None:
        """Remember which program to run: a name on PATH or a full path."""
        self.executable = executable

    def version(self) -> str:
        """Return the installed gitleaks version, e.g. "8.30.1"."""
        return self._run([self.executable, "version"]).strip()

    @cached_property
    def name(self) -> str:
        """Return e.g. "gitleaks 8.30.1"; worked out once, then remembered."""
        return f"gitleaks {self.version()}"

    def scan(self, folder: Path) -> list[RawFinding]:
        """Run gitleaks over the folder and return its findings, sorted by path and line.

        Nothing in the folder can hide a secret: its gitleaks config, ignore file and
        "gitleaks:allow" comments are not used.
        """
        handle, report_name = tempfile.mkstemp(suffix=".json")
        os.close(handle)  # gitleaks opens the file itself
        report = Path(report_name)
        options = Path(tempfile.mkdtemp())  # holds our config and an empty folder
        # gitleaks always reads the scanned folder's own ignore file, whatever its options say, so
        # the file has another name during the scan. It is still scanned, under that name.
        ignore_file = folder / IGNORE_FILE
        renamed = folder / f"{uuid.uuid4().hex}.txt"
        try:
            if ignore_file.is_file():
                ignore_file.rename(renamed)
            config = options / "gitleaks.toml"
            config.write_text(DEFAULT_RULES, encoding="utf-8")
            no_ignores = options / "no-ignores"
            no_ignores.mkdir()
            self._run(self._scan_command(folder, report, config, no_ignores))
            findings = _read_report(report, folder)
        finally:
            report.unlink(missing_ok=True)  # it holds the secrets, so it must never stay behind
            shutil.rmtree(options, ignore_errors=True)
            if renamed.exists():
                renamed.rename(ignore_file)
        findings = [
            replace(item, path=IGNORE_FILE) if item.path == renamed.name else item
            for item in findings
        ]
        return sorted(findings, key=lambda item: (item.path, item.line))

    def _scan_command(
        self, folder: Path, report: Path, config: Path, no_ignores: Path
    ) -> list[str]:
        """Build the scan command that this gitleaks version understands."""
        numbers = re.search(r"(\d+)\.(\d+)", self.version())
        is_old = numbers and (int(numbers[1]), int(numbers[2])) < DIR_COMMAND_VERSION
        if is_old:
            command = [self.executable, "detect", "--no-git", "--source", str(folder)]
        else:
            command = [self.executable, "dir", str(folder)]
        options = ["--report-format", "json", "--report-path", str(report)]
        options += ["--exit-code", "0", "--no-banner", "--log-level", "error"]
        options += ["--ignore-gitleaks-allow", "--config", str(config)]
        options += ["--gitleaks-ignore-path", str(no_ignores)]
        return command + options

    def _run(self, command: list[str]) -> str:
        """Run gitleaks and return its stdout. Errors never quote it: it may hold a secret."""
        try:
            result = subprocess.run(
                command, capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
        except FileNotFoundError:
            raise SecretScanError(
                f"gitleaks not found: '{self.executable}'. Install it or set GITLEAKS_PATH."
            ) from None
        if result.returncode != 0:
            raise SecretScanError(f"gitleaks failed (exit {result.returncode})")
        return result.stdout


def _read_report(report: Path, folder: Path) -> list[RawFinding]:
    """Turn gitleaks' JSON report into RawFindings; an empty file means none."""
    text = report.read_text(encoding="utf-8")
    if not text.strip():
        return []
    try:
        entries = json.loads(text)
    except json.JSONDecodeError:
        # "from None" because the original error carries the whole report, secrets included.
        raise SecretScanError("gitleaks wrote a report that is not valid JSON") from None
    root = folder.resolve()
    return [
        RawFinding(
            path=Path(entry["File"]).resolve().relative_to(root).as_posix(),
            line=entry["StartLine"],
            kind=entry["RuleID"],
            secret=entry["Secret"],
        )
        for entry in entries
    ]


def redact(workspace: Path, raw: list[RawFinding]) -> list[Finding]:
    """Replace every secret in all workspace files; return where they were reported, no values."""
    _redact_encoded(workspace, raw)
    # Longest first, so a secret that contains a shorter one is replaced whole.
    longest_first = sorted(raw, key=lambda item: len(item.secret), reverse=True)
    for file in workspace.rglob("*"):
        if file.is_symlink() or not file.is_file():
            continue
        old = file.read_bytes()  # bytes, so line endings and odd characters stay as they are
        new = old
        for item in longest_first:
            if item.secret:  # replacing an empty text would put a placeholder everywhere
                new = new.replace(item.secret.encode("utf-8"), _placeholder(item))
        if new != old:
            file.write_bytes(new)
    places = sorted({(item.path, item.line, item.kind) for item in raw})  # a set: no duplicates
    return [Finding(path=path, line=line, kind=kind) for path, line, kind in places]


def _redact_encoded(workspace: Path, raw: list[RawFinding]) -> None:
    """Replace the whole line of each secret that is not in its file as written.

    gitleaks also decodes e.g. base64 and reports the decoded secret. This runs before the other
    replacements, while the line numbers are still right.
    """
    encoded = [
        item
        for item in raw
        if not item.secret
        or item.secret.encode("utf-8") not in (workspace / item.path).read_bytes()
    ]
    for item in encoded:
        file = workspace / item.path
        lines = file.read_bytes().split(b"\n")
        lines[item.line - 1] = _placeholder(item)
        file.write_bytes(b"\n".join(lines))


def _placeholder(item: RawFinding) -> bytes:
    """Return the text that stands in for a secret, e.g. "<REDACTED:aws-access-token>"."""
    return f"<REDACTED:{item.kind}>".encode()


def scan_and_redact(workspace: Path, scanner: SecretScanner) -> Findings:
    """Scan the workspace, redact what was found and return the content of findings.json."""
    return Findings(scanner=scanner.name, findings=redact(workspace, scanner.scan(workspace)))
