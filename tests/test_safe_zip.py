"""Tests for project.ingestion.safe_zip. Every zip is built here, in code."""

import zipfile
from pathlib import Path

import pytest

from project.ingestion.errors import SourceNotFound, UnsafeArchive
from project.ingestion.safe_zip import extract_zip
from project.ingestion.settings import IngestionSettings

LIMITS = IngestionSettings(max_unzipped_mb=1, max_files=5)


def make_zip(tmp_path: Path, files: dict[str, bytes]) -> Path:
    """Build a zip holding the given files."""
    zip_path = tmp_path / "old.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return zip_path


def test_normal_zip(tmp_path: Path) -> None:
    zip_path = make_zip(tmp_path, {"a.py": b"print 1\n", "pkg/b.py": b"print 2\n"})
    dest = tmp_path / "out"
    extract_zip(zip_path, dest, LIMITS)
    assert (dest / "a.py").read_bytes() == b"print 1\n"
    assert (dest / "pkg" / "b.py").read_bytes() == b"print 2\n"


def test_single_top_folder_is_stripped(tmp_path: Path) -> None:
    zip_path = make_zip(tmp_path, {"project-1.0/a.py": b"a", "project-1.0/pkg/b.py": b"b"})
    dest = tmp_path / "out"
    extract_zip(zip_path, dest, LIMITS)
    assert sorted(item.name for item in dest.iterdir()) == ["a.py", "pkg"]
    assert (dest / "pkg" / "b.py").read_bytes() == b"b"


def test_top_folder_holding_a_folder_of_the_same_name(tmp_path: Path) -> None:
    zip_path = make_zip(tmp_path, {"django/setup.py": b"s", "django/django/a.py": b"a"})
    dest = tmp_path / "out"
    extract_zip(zip_path, dest, LIMITS)
    assert sorted(item.name for item in dest.iterdir()) == ["django", "setup.py"]
    assert (dest / "django" / "a.py").read_bytes() == b"a"


def test_zip_bomb(tmp_path: Path) -> None:
    zip_path = make_zip(tmp_path, {"zeros.bin": bytes(3 * 1024 * 1024)})
    dest = tmp_path / "out"
    with pytest.raises(UnsafeArchive, match="unpacks to more than 1 MB"):
        extract_zip(zip_path, dest, LIMITS)
    assert not dest.exists()


@pytest.mark.parametrize("name", ["../evil.py", "/abs.py", "C:/x.py"])
def test_path_traversal(name: str, tmp_path: Path) -> None:
    zip_path = make_zip(tmp_path, {"ok.py": b"ok", name: b"evil"})
    dest = tmp_path / "out"
    with pytest.raises(UnsafeArchive, match="would write outside the workspace"):
        extract_zip(zip_path, dest, LIMITS)
    assert not dest.exists()
    assert not (tmp_path / "evil.py").exists()


def test_symlink(tmp_path: Path) -> None:
    link = zipfile.ZipInfo("link.py")
    link.external_attr = 0o120777 << 16
    zip_path = tmp_path / "old.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(link, "/etc/passwd")
    dest = tmp_path / "out"
    with pytest.raises(UnsafeArchive, match="entry 'link.py' is a symbolic link"):
        extract_zip(zip_path, dest, LIMITS)
    assert not dest.exists()


def test_too_many_files(tmp_path: Path) -> None:
    zip_path = make_zip(tmp_path, {f"{number}.py": b"" for number in range(6)})
    dest = tmp_path / "out"
    with pytest.raises(UnsafeArchive, match="more than 5 files"):
        extract_zip(zip_path, dest, LIMITS)
    assert not dest.exists()


def test_not_a_zip(tmp_path: Path) -> None:
    zip_path = tmp_path / "old.zip"
    zip_path.write_text("just text")
    dest = tmp_path / "out"
    with pytest.raises(SourceNotFound, match="not a valid zip file"):
        extract_zip(zip_path, dest, LIMITS)
    assert not dest.exists()


def test_files_already_in_dest_are_left_alone(tmp_path: Path) -> None:
    zip_path = make_zip(tmp_path, {"a.py": b"a"})
    dest = tmp_path / "out"
    dest.mkdir()
    (dest / "keep.py").write_text("keep")
    with pytest.raises(FileExistsError):
        extract_zip(zip_path, dest, LIMITS)
    assert (dest / "keep.py").read_text() == "keep"
