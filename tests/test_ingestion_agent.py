"""Tests for the Ingestion agent, run on its own on zips built in code."""

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

import pytest

from project.agents import ingestion
from project.agents.ingestion import IngestionAgent
from project.ingestion.errors import (
    IngestionError,
    SourceNotFound,
    TooLarge,
    UnsafeArchive,
    UnsupportedLanguage,
)
from project.ingestion.models import Finding, IngestionOutput, Manifest, ManifestFile
from project.ingestion.secrets import RawFinding
from project.plugins.local_storage import LocalStorage
from tests.agent_contract import RUN_ID, run_alone
from tests.test_gitleaks_scanner import all_text, fake_aws_key
from tests.test_redaction import FakeScanner

REAL_MAKE_SCANNER = ingestion.make_scanner  # kept before the fixture below replaces it

PYTHON_2_REPO: dict[str, str | bytes] = {
    "app/__init__.py": "",
    "app/main.py": 'import os\n\nprint "hello"\n',
    ".env": "NAME=value\n",
    "app/__pycache__/main.pyc": b"\0\1\2",
    "static/app.min.js": "var a=1;\n",
    "vendor/lib.py": "x = 1\n",
    "logs/debug.log": "started\n",
    ".gitignore": "logs/\n",
    "README.txt": "An old app.\n\nIt says hello.\n",
}
PYTHON_3_REPO: dict[str, str | bytes] = {
    "setup.py": 'from setuptools import setup\n\nsetup(name="pkg", python_requires=">=3.6")\n',
    "requirements.txt": "pytest\n",
    "pkg/core.py": "def add(a, b):\n    return a + b\n",
    "tests/test_core.py": "from pkg.core import add\n\n\ndef test_add():\n    assert add(1, 2)\n",
}


@pytest.fixture(autouse=True)
def fake_scanner_and_small_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Use a scanner that finds nothing, small limits, and a folder without a .env file."""
    use_scanner(monkeypatch)
    monkeypatch.setenv("MAX_LINES", "200")
    monkeypatch.setenv("MAX_UNZIPPED_MB", "5")
    monkeypatch.chdir(tmp_path)


def use_scanner(monkeypatch: pytest.MonkeyPatch, *findings: RawFinding) -> None:
    """Make the agent use a fake scanner that reports these findings."""
    monkeypatch.setattr(ingestion, "make_scanner", lambda path: FakeScanner(list(findings)))


def make_zip(path: Path, files: dict[str, str | bytes]) -> str:
    """Write a zip holding the files (name -> content) and return its path as a source."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return str(path)


def ingest(storage: LocalStorage, source: str) -> IngestionOutput:
    """Run the agent on the source and return its saved output."""
    output = run_alone(IngestionAgent, storage, {}, source=source)
    assert isinstance(output, IngestionOutput)
    return output


def workspace_of(storage: LocalStorage) -> Path:
    """Return the workspace folder of the test run."""
    return storage.local_path(f"{RUN_ID}/workspace")


def by_path(manifest: Manifest) -> dict[str, ManifestFile]:
    """Return the manifest's files by their path."""
    return {file.path: file for file in manifest.files}


def test_python_2_repo(storage: LocalStorage, tmp_path: Path) -> None:
    manifest = ingest(storage, make_zip(tmp_path / "old.zip", PYTHON_2_REPO)).manifest
    assert manifest.language == "python"
    assert manifest.language_version == "2.7"
    assert manifest.commit_sha is None
    assert {item.path: item.reason for item in manifest.skipped} == {
        ".env": "secrets file",
        "app/__pycache__": "cache",
        "logs": "gitignored",
        "static/app.min.js": "generated",
        "vendor": "vendored",
    }
    assert not (workspace_of(storage) / ".env").exists()
    files = by_path(manifest)
    assert list(files) == [".gitignore", "README.txt", "app/__init__.py", "app/main.py"]
    assert files["README.txt"].language == "other"
    assert files["README.txt"].lines == 3
    assert files["app/main.py"].language == "python"
    assert manifest.total_lines == 3  # only app/main.py has Python lines
    assert not manifest.tests.present


def test_python_3_repo_with_tests(storage: LocalStorage, tmp_path: Path) -> None:
    manifest = ingest(storage, make_zip(tmp_path / "new.zip", PYTHON_3_REPO)).manifest
    assert manifest.language_version == "3.6"
    assert manifest.tests.present
    assert manifest.tests.runner == "pytest"
    files = by_path(manifest)
    assert [path for path, file in files.items() if file.is_test] == ["tests/test_core.py"]
    assert manifest.total_lines == files["setup.py"].lines + files["pkg/core.py"].lines == 5


def test_tests_are_marked_when_all_kept_files_share_a_folder(
    storage: LocalStorage, tmp_path: Path
) -> None:
    files: dict[str, str | bytes] = {f"src/{name}": text for name, text in PYTHON_3_REPO.items()}
    files["logo.png"] = b"\0\1\2"  # cleanup removes it, which leaves only src
    manifest = ingest(storage, make_zip(tmp_path / "src.zip", files)).manifest
    assert by_path(manifest)["src/tests/test_core.py"].is_test
    assert manifest.total_lines == 5


def test_sha256_is_of_the_workspace_file(storage: LocalStorage, tmp_path: Path) -> None:
    manifest = ingest(storage, make_zip(tmp_path / "new.zip", PYTHON_3_REPO)).manifest
    data = (workspace_of(storage) / "pkg" / "core.py").read_bytes()
    assert by_path(manifest)["pkg/core.py"].sha256 == hashlib.sha256(data).hexdigest()


def test_same_zip_twice_gives_identical_manifests(tmp_path: Path) -> None:
    source = make_zip(tmp_path / "old.zip", PYTHON_2_REPO)
    first, second = LocalStorage(tmp_path / "first"), LocalStorage(tmp_path / "second")
    ingest(first, source)
    ingest(second, source)
    manifest = f"{RUN_ID}/manifest.json"
    assert first.load(manifest) == second.load(manifest)


def test_rerun_starts_with_a_clean_workspace(storage: LocalStorage, tmp_path: Path) -> None:
    ingest(storage, make_zip(tmp_path / "first.zip", PYTHON_2_REPO))
    assert (workspace_of(storage) / "app" / "main.py").exists()
    manifest = ingest(storage, make_zip(tmp_path / "second.zip", PYTHON_3_REPO)).manifest
    assert not (workspace_of(storage) / "app").exists()
    assert list(by_path(manifest)) == sorted(PYTHON_3_REPO)


def assert_refused(storage: LocalStorage, source: str, error: type[IngestionError]) -> None:
    """Check that the agent raises exactly this error and leaves no workspace behind."""
    with pytest.raises(error) as caught:
        ingest(storage, source)
    assert caught.type is error
    assert not workspace_of(storage).exists()


def test_zip_bomb(storage: LocalStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_UNZIPPED_MB", "1")
    bomb = make_zip(tmp_path / "bomb.zip", {"big.py": bytes(2 * 1024 * 1024)})
    assert_refused(storage, bomb, UnsafeArchive)


def test_path_traversal(storage: LocalStorage, tmp_path: Path) -> None:
    evil = make_zip(tmp_path / "evil.zip", {"main.py": "x = 1\n", "../evil.py": "x = 2\n"})
    assert_refused(storage, evil, UnsafeArchive)
    assert list(tmp_path.rglob("evil.py")) == []


def test_too_many_lines(
    storage: LocalStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MAX_LINES", "50")
    assert_refused(storage, make_zip(tmp_path / "big.zip", {"main.py": "x = 1\n" * 51}), TooLarge)


def test_unsupported_language(storage: LocalStorage, tmp_path: Path) -> None:
    java = make_zip(tmp_path / "java.zip", {"A.java": "class A {}\n", "B.java": "class B {}\n"})
    assert_refused(storage, java, UnsupportedLanguage)


@pytest.mark.parametrize("source", ["missing.zip", "https://gitlab.com/a/b"])
def test_source_not_found(storage: LocalStorage, no_network: None, source: str) -> None:
    assert_refused(storage, source, SourceNotFound)


def test_secret_is_redacted_before_hashing(
    storage: LocalStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    secret = fake_aws_key()
    use_scanner(monkeypatch, RawFinding("config.py", 2, "aws-access-token", secret))
    source = make_zip(tmp_path / "leaky.zip", {"config.py": f'import os\nKEY = "{secret}"\n'})
    output = ingest(storage, source)
    data = (workspace_of(storage) / "config.py").read_bytes()
    assert data == b'import os\nKEY = "<REDACTED:aws-access-token>"\n'
    assert output.findings.findings == [Finding(path="config.py", line=2, kind="aws-access-token")]
    assert by_path(output.manifest)["config.py"].sha256 == hashlib.sha256(data).hexdigest()


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks is not installed")
def test_secret_with_real_gitleaks(
    storage: LocalStorage, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ingestion, "make_scanner", REAL_MAKE_SCANNER)
    secret = fake_aws_key()
    files: dict[str, str | bytes] = {**PYTHON_3_REPO, "pkg/config.py": f'AWS_KEY = "{secret}"\n'}
    ingest(storage, make_zip(tmp_path / "leaky.zip", files))
    assert secret not in all_text(workspace_of(storage))
    findings = json.loads(storage.load(f"{RUN_ID}/findings.json"))
    assert findings["scanner"].startswith("gitleaks 8.")
    assert {"path": "pkg/config.py", "line": 1, "kind": "aws-access-token"} in findings["findings"]
