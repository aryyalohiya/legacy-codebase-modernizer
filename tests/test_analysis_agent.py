"""Tests for the Analysis agent, on small projects written into the run's workspace."""

from pathlib import Path
from typing import Any

import pytest

from project.agents.analysis import AnalysisAgent, AnalysisError
from project.analysis.models import AnalysisOutput
from project.languages.registry import UnknownLanguageError
from project.orchestrator.run_folder import run_path
from project.plugins.local_storage import LocalStorage
from tests.agent_contract import RUN_ID, run_alone

PROJECT = {
    "app/__init__.py": "",
    "app/db.py": "def load():\n    return 1\n",
    "app/utils.py": "import app.db\n\n\ndef double():\n    return app.db.load() * 2\n",
    "app/orders.py": (
        "import datetime\n"
        "import app.db\n"
        "import app.utils\n"
        "\n"
        "def total():\n" + "".join(f"    x{n} = {n}\n" for n in range(10)) + "    return x1\n"
        "\n"
        "total()\n"
        "app.utils.double()\n"
    ),
    "README.txt": "A small project.\n",
}


@pytest.fixture(autouse=True)
def no_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run each test in a folder without a .env file, so the limits are the defaults."""
    monkeypatch.chdir(tmp_path)


def manifest_of(paths: list[str], language: str = "python") -> dict[str, Any]:
    """Return a manifest listing these files; only .py files are in the given language."""
    files = [
        {"path": path, "language": language if path.endswith(".py") else "other", "is_test": False}
        for path in paths
    ]
    return {"language": language, "language_version": "2.7", "files": files}


def analyse(storage: LocalStorage, files: dict[str, str]) -> AnalysisOutput:
    """Write the files into the workspace, run the agent on them and return its output."""
    for path, text in files.items():
        target = storage.local_path(f"{RUN_ID}/workspace/{path}")
        target.write_text(text, encoding="utf-8")
    output = run_alone(AnalysisAgent, storage, {"manifest.json": manifest_of(list(files))})
    assert isinstance(output, AnalysisOutput)
    return output


def test_small_project(storage: LocalStorage, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_FUNCTION_LINES", "10")
    output = analyse(storage, PROJECT)

    python_files = ["app/__init__.py", "app/db.py", "app/orders.py", "app/utils.py"]
    assert list(output.symbols.files) == python_files  # not README.txt
    assert [symbols.path for symbols in output.symbols.files.values()] == python_files

    graph = output.graph
    assert graph.nodes == python_files
    assert [(edge.source, edge.target) for edge in graph.edges] == [
        ("app/orders.py", "app/db.py"),
        ("app/orders.py", "app/utils.py"),
        ("app/utils.py", "app/db.py"),
    ]
    assert graph.external_imports == {"app/orders.py": ["datetime"]}
    assert graph.cycles == []
    assert graph.order.index(["app/db.py"]) < graph.order.index(["app/utils.py"])
    assert graph.order.index(["app/utils.py"]) < graph.order.index(["app/orders.py"])

    (smell,) = output.smells.smells
    assert (smell.path, smell.kind, smell.name) == ("app/orders.py", "long-function", "total")
    assert smell.message == "12 lines (limit 10)"


def test_duplicate_code_names_the_other_file_by_relative_path(storage: LocalStorage) -> None:
    block = "".join(f"x{n} = {n}\n" for n in range(8))
    output = analyse(storage, {"app/a.py": block, "app/b.py": block})
    (smell,) = output.smells.smells
    assert (smell.path, smell.kind) == ("app/b.py", "duplicate-code")
    assert smell.message == "8 lines repeated from app/a.py:1"

    saved = storage.load(run_path(RUN_ID, "smells.json")).decode("utf-8")
    assert storage.local_path(f"{RUN_ID}/workspace").as_posix() not in saved


def test_cycle_is_one_unit(storage: LocalStorage) -> None:
    graph = analyse(
        storage, {"a.py": "import b\n", "b.py": "import a\n", "c.py": "import a\n"}
    ).graph
    assert graph.cycles == [["a.py", "b.py"]]
    assert graph.order == [["a.py", "b.py"], ["c.py"]]


def test_python_2_file_has_no_parse_error(storage: LocalStorage) -> None:
    output = analyse(storage, {"old.py": 'print "x"\n'})
    assert output.symbols.files["old.py"].parse_error is None
    assert output.smells.smells == []


def test_file_missing_from_workspace(storage: LocalStorage) -> None:
    manifest = manifest_of(["app/gone.py"])
    with pytest.raises(AnalysisError, match=r"app/gone\.py is in manifest\.json but not in"):
        run_alone(AnalysisAgent, storage, {"manifest.json": manifest})


def test_language_without_analyzer(storage: LocalStorage) -> None:
    with pytest.raises(UnknownLanguageError, match="cobol"):
        run_alone(AnalysisAgent, storage, {"manifest.json": manifest_of([], "cobol")})


def test_same_workspace_gives_identical_files(tmp_path: Path) -> None:
    block = "".join(f"x{n} = {n}\n" for n in range(8))
    files = {**PROJECT, "copy_a.py": block, "copy_b.py": block}  # so smells.json is not empty
    first, second = LocalStorage(tmp_path / "first"), LocalStorage(tmp_path / "second")
    assert analyse(first, files).smells.smells
    analyse(second, files)
    for name in AnalysisAgent.writes.values():
        assert first.load(run_path(RUN_ID, name)) == second.load(run_path(RUN_ID, name))
