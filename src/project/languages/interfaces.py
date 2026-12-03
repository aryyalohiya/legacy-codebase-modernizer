"""The 4 language interfaces.

This file is not edited after Phase 1: languages add modules matching these interfaces.
"""

from pathlib import Path
from typing import Protocol

from project.languages.models import FileSymbols, Smell, StylePack, TestCall, TestInfo, TestResult


class LanguageDetector(Protocol):
    """Tells whether a repo is in this language, which version, and where its tests are."""

    name: str

    def matches(self, files: list[Path]) -> bool: ...

    def detect_version(self, files: list[Path]) -> str: ...

    def find_tests(self, files: list[Path]) -> TestInfo: ...


class LanguageAnalyzer(Protocol):
    """Reads code in this language: symbols, imports and smells."""

    def extract_symbols(self, file: Path) -> FileSymbols: ...

    def resolve_imports(self, file: Path, repo: Path) -> list[Path]: ...

    def find_smells(self, files: list[Path]) -> list[Smell]: ...


class LegacyRuntime(Protocol):
    """Runs the old code in a container to record what it does."""

    def image(self, version: str, workspace: Path) -> str: ...

    def run_old_code(self, calls: list[TestCall]) -> list[TestResult]: ...


class TargetLanguage(Protocol):
    """The language the code is rebuilt in: its container image and style rules."""

    def image(self, project: Path) -> str: ...

    def style_pack(self) -> StylePack: ...
