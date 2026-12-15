"""Tests for project.ingestion.detect."""

from pathlib import Path

import pytest

from project.ingestion.detect import detect_language
from project.ingestion.errors import UnsupportedLanguage
from project.languages.python.detector import PythonDetector


def write_lines(path: Path, count: int) -> Path:
    """Create a file with this many lines and return its path."""
    path.write_text("x = 1\n" * count, encoding="utf-8")
    return path


def test_python_project(tmp_path: Path) -> None:
    files = [write_lines(tmp_path / "app.py", 10)]
    assert isinstance(detect_language(files), PythonDetector)


def test_java_project(tmp_path: Path) -> None:
    files = [write_lines(tmp_path / "App.java", 10)]
    with pytest.raises(UnsupportedLanguage, match="python: 0%"):
        detect_language(files)


def test_mostly_javascript(tmp_path: Path) -> None:
    files = [write_lines(tmp_path / "app.py", 30), write_lines(tmp_path / "app.js", 70)]
    with pytest.raises(UnsupportedLanguage, match="python: 30%"):
        detect_language(files)
