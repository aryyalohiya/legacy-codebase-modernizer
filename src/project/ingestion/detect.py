"""Find which registered language a workspace is in."""

from pathlib import Path

from project.discovery import import_submodules
from project.ingestion.errors import UnsupportedLanguage
from project.languages.interfaces import LanguageDetector
from project.languages.python.detector import python_share
from project.languages.registry import all_detectors


def detect_language(files: list[Path]) -> LanguageDetector:
    """Return the first registered detector that matches, or raise UnsupportedLanguage."""
    import_submodules("project.languages")  # registers every language package
    for detector in all_detectors():
        if detector.matches(files):
            return detector
    share = round(python_share(files))
    raise UnsupportedLanguage(f"no supported language found (python: {share}% of code lines)")
