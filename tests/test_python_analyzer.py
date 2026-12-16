"""Tests for project.languages.python.analyzer, on a small project built in tmp_path."""

from pathlib import Path

import pytest

import project.languages.python  # noqa: F401  (registers the analyzer)
from project.analysis.capabilities import ReportsExternalImports
from project.languages.python.analyzer import PythonAnalyzer
from project.languages.registry import get_analyzer

ANALYZER = PythonAnalyzer()

FILES = {
    "main.py": "import datetime\nfrom app import db\n\ndb.load()\n",
    "app/__init__.py": "",
    "app/db.py": "def load():\n" + "    x = 1\n" * 60,
    "tests/test_db.py": "def test_load():\n    pass\n",
}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """Create the small project and return its folder."""
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_registered() -> None:
    analyzer = get_analyzer("python")
    assert isinstance(analyzer, PythonAnalyzer)
    assert isinstance(analyzer, ReportsExternalImports)


def test_extract_symbols(repo: Path) -> None:
    symbols = ANALYZER.extract_symbols(repo / "app/db.py")
    assert symbols.path == (repo / "app/db.py").as_posix()
    assert [function.name for function in symbols.functions] == ["load"]


def test_resolve_imports(repo: Path) -> None:
    expected = [repo / "app/__init__.py", repo / "app/db.py"]
    assert ANALYZER.resolve_imports(repo / "main.py", repo) == expected
    assert ANALYZER.resolve_imports(repo / "app/db.py", repo) == []


def test_external_imports(repo: Path) -> None:
    assert ANALYZER.external_imports(repo / "main.py", repo) == ["datetime"]


def test_find_smells(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_FUNCTION_LINES", "50")
    monkeypatch.setenv("MIN_DUPLICATE_LINES", "100")  # the 60 equal lines are not the point here
    (smell,) = ANALYZER.find_smells(sorted(repo.rglob("*.py")))  # test_load is not dead code
    assert smell.path == (repo / "app/db.py").as_posix()
    assert (smell.kind, smell.name) == ("long-function", "load")
    assert smell.message == "61 lines (limit 50)"


def test_find_smells_without_files() -> None:
    assert ANALYZER.find_smells([]) == []
