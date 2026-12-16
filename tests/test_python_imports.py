"""Tests for project.languages.python.imports."""

import pytest

from project.languages.models import ImportInfo
from project.languages.python.imports import (
    ResolvedImports,
    module_to_file,
    resolve_file_imports,
    resolve_import,
)

APP = {"main.py", "app/__init__.py", "app/db.py", "app/orders.py"}


def imp(module: str, *names: str, level: int = 0) -> ImportInfo:
    """Build one import; its line does not matter here."""
    return ImportInfo(module=module, names=list(names), level=level, line=1)


def test_module_to_file() -> None:
    assert module_to_file("app.db", APP) == "app/db.py"
    assert module_to_file("app", APP) == "app/__init__.py"
    assert module_to_file("db", APP, base="app") == "app/db.py"
    assert module_to_file("db", APP) is None


def test_module_file_wins_over_package() -> None:
    assert module_to_file("a", {"a.py", "a/__init__.py"}) == "a.py"


@pytest.mark.parametrize(
    ("statement", "expected"),
    [
        (imp("app.db"), ["app/db.py"]),
        (imp("app"), ["app/__init__.py"]),
        (imp("app", "db"), ["app/__init__.py", "app/db.py"]),
        (imp("app.db", "Session"), ["app/db.py"]),  # Session is not a file
        (imp("app", "*"), ["app/__init__.py"]),
        (imp("flask"), []),
    ],
)
def test_absolute_imports(statement: ImportInfo, expected: list[str]) -> None:
    assert resolve_import("main.py", statement, APP) == expected


@pytest.mark.parametrize(
    ("importer", "statement", "expected"),
    [
        ("app/orders.py", imp("", "db", level=1), ["app/db.py"]),
        ("app/orders.py", imp("db", "x", level=1), ["app/db.py"]),
        ("app/sub/a.py", imp("utils", "y", level=2), ["app/utils.py"]),
        ("app/orders.py", imp("", "main", level=2), ["main.py"]),  # up to the root itself
        ("app/orders.py", imp("", "z", level=3), []),  # above the workspace
        ("app/orders.py", imp("main", level=1), []),  # relative: the root is not searched
    ],
)
def test_relative_imports(importer: str, statement: ImportInfo, expected: list[str]) -> None:
    files = APP | {"app/utils.py", "app/sub/a.py", "z.py"}
    assert resolve_import(importer, statement, files) == expected


def test_python2_implicit_relative_import() -> None:
    utils = imp("utils")
    assert resolve_import("app/orders.py", utils, APP | {"app/utils.py"}) == ["app/utils.py"]
    assert resolve_import("app/orders.py", utils, APP | {"utils.py"}) == ["utils.py"]
    both = APP | {"app/utils.py", "utils.py"}
    assert resolve_import("app/orders.py", utils, both) == ["app/utils.py"]


def test_importer_itself_is_left_out() -> None:
    files = {"app/utils.py", "utils.py"}
    assert resolve_import("app/utils.py", imp("utils"), files) == ["utils.py"]


def test_resolve_file_imports() -> None:
    imports = [
        imp("__future__", "print_function"),
        imp("xml.etree.ElementTree"),
        imp("flask", "Flask"),
        imp("datetime"),
        imp("datetime", "date"),
        imp("app.orders"),
        imp("app.db"),
        imp("app.db", "Session"),
        imp("missing", "x", level=1),
    ]
    assert resolve_file_imports("main.py", imports, APP) == ResolvedImports(
        project=["app/db.py", "app/orders.py"],
        external=["datetime", "flask", "xml.etree.ElementTree"],
    )


def test_a_package_importing_itself_is_not_external() -> None:
    resolved = resolve_file_imports("app/__init__.py", [imp("app", "VERSION")], APP)
    assert resolved == ResolvedImports(project=[], external=[])


def test_a_file_named_like_an_outside_module_can_import_it() -> None:
    resolved = resolve_file_imports("app/json.py", [imp("json")], APP | {"app/json.py"})
    assert resolved == ResolvedImports(project=[], external=["json"])
