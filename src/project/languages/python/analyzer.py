"""The Python analyzer: the language registry's way to read Python code.

Paths in and out are absolute; the agent turns them into workspace-relative ones.
"""

import os
from pathlib import Path

from project.analysis.settings import load_analysis_settings
from project.languages.models import FileSymbols, Smell
from project.languages.python.detector import is_test_path
from project.languages.python.imports import ResolvedImports, resolve_file_imports
from project.languages.python.smells import project_smells
from project.languages.python.symbols import extract_symbols
from project.languages.registry import register_analyzer


class PythonAnalyzer:
    """Reads Python 2 and 3 code: symbols, imports and smells."""

    def extract_symbols(self, file: Path) -> FileSymbols:
        """List what a file imports and defines."""
        return extract_symbols(file.read_bytes(), file.as_posix())

    def resolve_imports(self, file: Path, repo: Path) -> list[Path]:
        """Return the project files a file imports."""
        return [repo / path for path in _resolve(file, repo).project]

    def external_imports(self, file: Path, repo: Path) -> list[str]:
        """Return the modules from outside the project that a file imports."""
        return _resolve(file, repo).external

    def find_smells(self, files: list[Path]) -> list[Smell]:
        """Return every smell in these files, which are treated as one whole project."""
        sources = {file.as_posix(): file.read_bytes() for file in files}
        symbols = {path: extract_symbols(source, path) for path, source in sources.items()}
        return project_smells(sources, symbols, _test_paths(files), load_analysis_settings())


def _resolve(file: Path, repo: Path) -> ResolvedImports:
    """Sort a file's imports into project files (relative to repo) and outside modules."""
    project_files = {path.relative_to(repo).as_posix() for path in repo.rglob("*.py")}
    importer = file.relative_to(repo).as_posix()
    imports = extract_symbols(file.read_bytes(), importer).imports
    return resolve_file_imports(importer, imports, project_files)


def _test_paths(files: list[Path]) -> set[str]:
    """Return the paths of the test files, judged from the deepest folder that holds all files."""
    if not files:
        return set()  # commonpath needs at least one path
    root = os.path.commonpath([file.parent for file in files])
    return {file.as_posix() for file in files if is_test_path(file.relative_to(root).as_posix())}


register_analyzer("python", PythonAnalyzer())
