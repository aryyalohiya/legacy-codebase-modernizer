"""Tests for GitleaksScanner, run against the real gitleaks program."""

import base64
import random
import re
import shutil
import string
import tempfile
from pathlib import Path

import pytest

from project.ingestion.secrets import GitleaksScanner, SecretScanError, scan_and_redact

pytestmark = pytest.mark.skipif(
    shutil.which("gitleaks") is None, reason="gitleaks is not installed"
)


def fake_aws_key() -> str:
    """Build a random fake AWS key, so no real-looking secret is ever in this source file."""
    # gitleaks' rule only accepts A-Z and 2-7 after the prefix, as in real keys.
    return "AKIA" + "".join(random.choices(string.ascii_uppercase + "234567", k=16))


def fake_github_token() -> str:
    """Build a random fake GitHub token."""
    return "ghp_" + "".join(random.choices(string.ascii_letters + string.digits, k=36))


def all_text(folder: Path) -> str:
    """Return the text of every file under the folder, joined."""
    return "\n".join(file.read_text("utf-8") for file in folder.rglob("*") if file.is_file())


def test_version_and_name() -> None:
    scanner = GitleaksScanner()
    assert re.fullmatch(r"8\.\d+\.\d+", scanner.version())
    assert scanner.name.startswith("gitleaks 8.")


def test_finds_and_redacts_secrets(tmp_path: Path) -> None:
    aws, github = fake_aws_key(), fake_github_token()
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "settings.py").write_text(f'import os\n\nAWS_KEY = "{aws}"\n', "utf-8")
    (tmp_path / "deploy.sh").write_text(f"#!/bin/sh\nexport GITHUB_TOKEN={github}\n", "utf-8")
    scanner = GitleaksScanner()

    found = [(item.path, item.line, item.kind) for item in scanner.scan(tmp_path)]
    assert ("app/settings.py", 3, "aws-access-token") in found
    assert ("deploy.sh", 2, "github-pat") in found

    findings_json = scan_and_redact(tmp_path, scanner).model_dump_json()
    text = all_text(tmp_path)
    for secret in (aws, github):
        assert secret not in text
        assert secret not in findings_json
    assert "<REDACTED:aws-access-token>" in text
    assert "<REDACTED:github-pat>" in text


def test_base64_encoded_secret_is_redacted(tmp_path: Path) -> None:
    encoded = base64.b64encode(f'token = "{fake_github_token()}"'.encode()).decode()
    (tmp_path / "blob.py").write_text(f'x = 1\nblob = "{encoded}"\n', "utf-8")
    findings = scan_and_redact(tmp_path, GitleaksScanner())
    assert "github-pat" in [item.kind for item in findings.findings]
    assert encoded not in all_text(tmp_path)


def assert_found_and_redacted(workspace: Path, token: str) -> None:
    """Check that the token on line 1 of a.py is reported and then removed."""
    findings = scan_and_redact(workspace, GitleaksScanner()).findings
    assert ("a.py", 1, "github-pat") in [(item.path, item.line, item.kind) for item in findings]
    assert token not in all_text(workspace)


def test_allow_comment_does_not_hide_a_secret(tmp_path: Path) -> None:
    token = fake_github_token()
    (tmp_path / "a.py").write_text(f'token = "{token}"  # gitleaks:allow\n', "utf-8")
    assert_found_and_redacted(tmp_path, token)


def test_repo_config_does_not_hide_a_secret(tmp_path: Path) -> None:
    token = fake_github_token()
    (tmp_path / "a.py").write_text(f'token = "{token}"\n', "utf-8")
    (tmp_path / ".gitleaks.toml").write_text("[allowlist]\npaths = ['.*']\n", "utf-8")
    assert_found_and_redacted(tmp_path, token)


def test_repo_ignore_file_does_not_hide_a_secret(tmp_path: Path) -> None:
    token, other = fake_github_token(), fake_github_token()
    file = tmp_path / "a.py"
    file.write_text(f'token = "{token}"\n', "utf-8")
    # Both ways gitleaks may name the finding, plus a secret inside the ignore file itself.
    ignores = f"a.py:github-pat:1\n{file.as_posix()}:github-pat:1\n"
    (tmp_path / ".gitleaksignore").write_text(f"{ignores}# {other}\n", "utf-8")
    found = [(item.path, item.line) for item in GitleaksScanner().scan(tmp_path)]
    assert (".gitleaksignore", 3) in found
    assert_found_and_redacted(tmp_path, token)
    assert (tmp_path / ".gitleaksignore").read_text("utf-8") == (
        f"{ignores}# <REDACTED:github-pat>\n"
    )
    assert sorted(item.name for item in tmp_path.iterdir()) == [".gitleaksignore", "a.py"]


def test_clean_workspace_gives_no_findings(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("print('hello')\n", "utf-8")
    assert GitleaksScanner().scan(tmp_path) == []


def test_temporary_files_are_deleted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[Path] = []
    real_mkstemp, real_mkdtemp = tempfile.mkstemp, tempfile.mkdtemp

    def recording_mkstemp(suffix: str) -> tuple[int, str]:
        handle, name = real_mkstemp(suffix=suffix)
        created.append(Path(name))
        return handle, name

    def recording_mkdtemp() -> str:
        name = real_mkdtemp()
        created.append(Path(name))
        return name

    monkeypatch.setattr(tempfile, "mkstemp", recording_mkstemp)
    monkeypatch.setattr(tempfile, "mkdtemp", recording_mkdtemp)
    (tmp_path / "main.py").write_text("print('hello')\n", "utf-8")
    GitleaksScanner().scan(tmp_path)
    assert len(created) == 2  # the report, and the folder with our config
    assert not any(path.exists() for path in created)


def test_missing_executable_raises(tmp_path: Path) -> None:
    with pytest.raises(SecretScanError, match="GITLEAKS_PATH"):
        GitleaksScanner("no-such-gitleaks").scan(tmp_path)
