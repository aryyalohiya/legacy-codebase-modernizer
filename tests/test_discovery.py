"""Tests for project.discovery."""

from pathlib import Path

import pytest

from project.discovery import import_submodules


def test_imports_submodules_sorted_by_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "b_mod.py").write_text("", encoding="utf-8")
    (package / "a_mod.py").write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))

    modules = import_submodules("pkg")

    assert [module.__name__ for module in modules] == ["pkg.a_mod", "pkg.b_mod"]


def test_package_without_submodules_returns_empty_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = tmp_path / "empty_pkg"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(tmp_path))

    assert import_submodules("empty_pkg") == []
