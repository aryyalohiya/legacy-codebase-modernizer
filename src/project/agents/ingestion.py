"""The Ingestion agent: turns a GitHub link or a zip into code the other agents can work on.

It leaves a clean, safe, secret-free copy of the code in <run>/workspace/, and writes manifest.json
(what is in it) and findings.json (where secrets were found). No LLM is used.
"""

import hashlib
import os
from pathlib import Path
from typing import ClassVar

from pydantic import BaseModel

from project.agents.base import Agent, RunContext
from project.agents.registry import register_agent
from project.ingestion.cleanup import clean_workspace
from project.ingestion.detect import detect_language
from project.ingestion.files import remove_tree
from project.ingestion.limits import check_line_limit, count_lines
from project.ingestion.models import (
    IngestionInput,
    IngestionOutput,
    Manifest,
    ManifestFile,
    TestsInfo,
)
from project.ingestion.secrets import GitleaksScanner, SecretScanner, scan_and_redact
from project.ingestion.settings import IngestionSettings, load_ingestion_settings
from project.ingestion.sources import pick_source
from project.settings import load_settings


def make_scanner(gitleaks_path: str) -> SecretScanner:
    """Return the secret scanner to use. Tests replace this function to use a fake scanner."""
    return GitleaksScanner(gitleaks_path)


@register_agent
class IngestionAgent(Agent):
    """Fetches the legacy code, cleans it, redacts its secrets and lists what is left."""

    name: ClassVar[str] = "ingestion"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"manifest": "manifest.json", "findings": "findings.json"}
    input_model: ClassVar[type[BaseModel]] = IngestionInput
    output_model: ClassVar[type[BaseModel]] = IngestionOutput

    def run(self, input: BaseModel, ctx: RunContext) -> IngestionOutput:
        """Fetch the code into the workspace and process it; on any failure delete the copy."""
        settings = load_settings()
        limits = load_ingestion_settings()
        workspace = ctx.storage.local_path(f"{ctx.run_id}/workspace")
        remove_tree(workspace)  # a rerun starts clean
        fetched = pick_source(ctx.source, settings).fetch(ctx.source, workspace)
        try:
            return _process(workspace, ctx.source, fetched.commit_sha, limits)
        except BaseException:  # also Ctrl-C: the copy may still hold secrets, so it must not stay
            remove_tree(workspace)
            raise


def _process(
    workspace: Path, source: str, commit_sha: str | None, limits: IngestionSettings
) -> IngestionOutput:
    """Clean, inspect and redact the fetched code, and describe the result."""
    cleanup = clean_workspace(workspace, limits)
    files = [workspace / path for path in cleanup.kept]

    detector = detect_language(files)
    version = detector.detect_version(files)
    tests = detector.find_tests(files)
    test_paths = _from_workspace(tests.test_files, files, workspace)

    # Before hashing, so the hashes describe the final, redacted files.
    findings = scan_and_redact(workspace, make_scanner(limits.gitleaks_path))

    manifest_files = [_describe(workspace, path, path in test_paths) for path in cleanup.kept]
    total_lines = sum(
        file.lines for file in manifest_files if file.language == "python" and not file.is_test
    )
    check_line_limit(total_lines, limits)

    manifest = Manifest(
        source=source,
        commit_sha=commit_sha,
        language=detector.name,
        language_version=version,
        tests=TestsInfo(present=bool(test_paths), runner=tests.framework),
        total_lines=total_lines,
        files=manifest_files,
        skipped=cleanup.skipped,
    )
    return IngestionOutput(manifest=manifest, findings=findings)


def _from_workspace(test_files: list[str], files: list[Path], workspace: Path) -> set[str]:
    """Return the detector's test paths relative to the workspace.

    The detector gives them relative to the deepest folder that holds all files. That is usually
    the workspace itself, but it is e.g. workspace/src if everything kept is in src.
    """
    root = Path(os.path.commonpath([file.parent for file in files]))
    return {(root / path).relative_to(workspace).as_posix() for path in test_files}


def _describe(workspace: Path, path: str, is_test: bool) -> ManifestFile:
    """Build the manifest entry of one kept file."""
    data = (workspace / path).read_bytes()
    return ManifestFile(
        path=path,
        language="python" if path.endswith(".py") else "other",
        lines=count_lines(data.decode("utf-8")),  # cleanup made every file UTF-8
        sha256=hashlib.sha256(data).hexdigest(),
        is_test=is_test,
        is_generated=False,  # cleanup already removed generated files
    )
