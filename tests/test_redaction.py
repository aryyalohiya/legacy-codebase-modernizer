"""Tests for redaction in project.ingestion.secrets, with a fake scanner (no gitleaks needed)."""

import random
import string
from pathlib import Path

from project.ingestion.models import Finding
from project.ingestion.secrets import RawFinding, redact, scan_and_redact

AWS = "aws-access-token"


class FakeScanner:
    """Returns the findings it was given."""

    name = "fake 1.0"

    def __init__(self, findings: list[RawFinding]) -> None:
        self.findings = findings

    def scan(self, folder: Path) -> list[RawFinding]:
        """Ignore the folder and return the given findings."""
        return self.findings


def fake_aws_key() -> str:
    """Build a random fake key, so no real-looking secret is ever in this source file."""
    return "AKIA" + "".join(random.choices(string.ascii_uppercase + string.digits, k=16))


def write(file: Path, text: str) -> None:
    """Write text with \\n line endings, as cleanup leaves it."""
    file.write_bytes(text.encode("utf-8"))


def read(file: Path) -> str:
    """Read text without changing its line endings."""
    return file.read_bytes().decode("utf-8")


def test_secret_is_replaced_on_its_line(tmp_path: Path) -> None:
    secret = fake_aws_key()
    write(tmp_path / "config.py", f'import os\n\nKEY = "{secret}"\nNAME = "café"\n')
    result = redact(tmp_path, [RawFinding("config.py", 3, AWS, secret)])
    assert read(tmp_path / "config.py") == (
        'import os\n\nKEY = "<REDACTED:aws-access-token>"\nNAME = "café"\n'
    )
    assert result == [Finding(path="config.py", line=3, kind="aws-access-token")]


def test_findings_are_sorted_by_path_and_line(tmp_path: Path) -> None:
    first, second = fake_aws_key(), fake_aws_key()
    write(tmp_path / "a.py", f"\n{first}\n")
    write(tmp_path / "b.py", f"{second}\n")
    raw = [RawFinding("b.py", 1, AWS, second), RawFinding("a.py", 2, AWS, first)]
    assert [(item.path, item.line) for item in redact(tmp_path, raw)] == [("a.py", 2), ("b.py", 1)]
    assert read(tmp_path / "a.py") == "\n<REDACTED:aws-access-token>\n"
    assert read(tmp_path / "b.py") == "<REDACTED:aws-access-token>\n"


def test_duplicate_finding_appears_once(tmp_path: Path) -> None:
    secret = fake_aws_key()
    write(tmp_path / "a.py", f"{secret}\n")
    finding = RawFinding("a.py", 1, AWS, secret)
    assert redact(tmp_path, [finding, finding]) == [Finding(path="a.py", line=1, kind=AWS)]
    assert read(tmp_path / "a.py") == "<REDACTED:aws-access-token>\n"


def test_secret_not_on_the_reported_line_is_replaced_everywhere(tmp_path: Path) -> None:
    secret = fake_aws_key()
    write(tmp_path / "a.py", f"x = 1\n{secret}\ny = 2\n{secret}\n")
    redact(tmp_path, [RawFinding("a.py", 1, AWS, secret)])
    placeholder = "<REDACTED:aws-access-token>"
    assert read(tmp_path / "a.py") == f"x = 1\n{placeholder}\ny = 2\n{placeholder}\n"


def test_secret_reported_once_is_redacted_in_every_file(tmp_path: Path) -> None:
    secret = fake_aws_key()
    (tmp_path / "docs").mkdir()
    write(tmp_path / "a.py", f"{secret}\n")
    write(tmp_path / "docs" / "notes.txt", f"see {secret}\n")
    result = redact(tmp_path, [RawFinding("a.py", 1, AWS, secret)])
    assert read(tmp_path / "a.py") == "<REDACTED:aws-access-token>\n"
    assert read(tmp_path / "docs" / "notes.txt") == "see <REDACTED:aws-access-token>\n"
    assert result == [Finding(path="a.py", line=1, kind=AWS)]


def test_multi_line_secret_does_not_hide_a_later_one(tmp_path: Path) -> None:
    block, secret = f"{fake_aws_key()}\n{fake_aws_key()}", fake_aws_key()
    write(tmp_path / "a.py", f"{block}\n{secret}\n")
    redact(tmp_path, [RawFinding("a.py", 1, "key", block), RawFinding("a.py", 3, AWS, secret)])
    assert read(tmp_path / "a.py") == "<REDACTED:key>\n<REDACTED:aws-access-token>\n"


def test_longer_secret_is_replaced_whole(tmp_path: Path) -> None:
    short = fake_aws_key()
    long = f"{short}{fake_aws_key()}"
    write(tmp_path / "a.py", f"{long}\n")
    redact(tmp_path, [RawFinding("a.py", 1, AWS, short), RawFinding("a.py", 1, "long", long)])
    assert read(tmp_path / "a.py") == "<REDACTED:long>\n"


def test_secret_not_in_the_file_as_written_removes_the_whole_line(tmp_path: Path) -> None:
    write(tmp_path / "a.py", "x = 1\nblob = 'encoded'\ny = 2\n")
    redact(tmp_path, [RawFinding("a.py", 2, AWS, fake_aws_key())])
    assert read(tmp_path / "a.py") == "x = 1\n<REDACTED:aws-access-token>\ny = 2\n"


def test_repr_hides_the_secret() -> None:
    secret = fake_aws_key()
    assert secret not in repr(RawFinding("a.py", 1, AWS, secret))


def test_scan_and_redact_returns_findings_without_the_secret(tmp_path: Path) -> None:
    secret = fake_aws_key()
    write(tmp_path / "a.py", f"{secret}\n")
    findings = scan_and_redact(tmp_path, FakeScanner([RawFinding("a.py", 1, AWS, secret)]))
    assert findings.scanner == "fake 1.0"
    assert findings.findings == [Finding(path="a.py", line=1, kind=AWS)]
    assert secret not in findings.model_dump_json()
