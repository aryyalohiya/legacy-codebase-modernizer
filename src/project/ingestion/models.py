"""The shapes of manifest.json and findings.json.

Every later agent reads manifest.json, so this shape is fixed first.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from project.agents.base import Artifact


class ManifestFile(BaseModel):
    """One file kept in the workspace."""

    path: str  # relative to the workspace, with forward slashes
    language: Literal["python", "other"]
    lines: int
    sha256: str  # fingerprint of the content; Phase 4 skips unchanged files
    is_test: bool
    is_generated: bool


class SkippedFile(BaseModel):
    """One file left out of the workspace, and why."""

    path: str
    reason: str  # e.g. "binary", "minified", "secrets file", "too big"


class TestsInfo(BaseModel):
    """Whether the legacy code has tests, and what runs them."""

    __test__ = False  # tells pytest this is not a test class

    present: bool = False
    runner: str | None = None  # pytest, unittest or nose


class Manifest(Artifact):
    """The inventory of the workspace, saved as manifest.json."""

    source: str  # the GitHub URL or zip the code came from
    commit_sha: str | None = None  # empty for a zip
    language: str  # e.g. "python"
    language_version: str  # e.g. "2.7" or "3"
    tests: TestsInfo = TestsInfo()
    total_lines: int  # Python lines only
    files: list[ManifestFile] = []
    skipped: list[SkippedFile] = []


class Finding(BaseModel):
    """Where one secret was found. Never holds the secret itself."""

    path: str
    line: int
    kind: str  # the type of secret, e.g. "aws-access-token"


class Findings(Artifact):
    """All the secrets found in the code, saved as findings.json."""

    scanner: str = "gitleaks"
    findings: list[Finding] = []


class IngestionInput(BaseModel):
    """Empty: Ingestion works from ctx.source and reads no run files, so any field is a mistake."""

    model_config = ConfigDict(extra="forbid")


class IngestionOutput(BaseModel):
    """What the Ingestion agent returns: one field per file it writes."""

    manifest: Manifest
    findings: Findings
