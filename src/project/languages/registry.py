"""One entry per language name. Empty in Phase 1."""

from dataclasses import dataclass

from project.languages.interfaces import (
    LanguageAnalyzer,
    LanguageDetector,
    LegacyRuntime,
    TargetLanguage,
)


class UnknownLanguageError(LookupError):
    """Raised when nothing of the wanted kind is registered for a language."""


@dataclass
class LanguageEntry:
    """What is registered for one language. Each slot may still be empty."""

    detector: LanguageDetector | None = None
    analyzer: LanguageAnalyzer | None = None
    runtime: LegacyRuntime | None = None
    target: TargetLanguage | None = None


LANGUAGES: dict[str, LanguageEntry] = {}


def register_detector(language: str, obj: LanguageDetector) -> None:
    LANGUAGES.setdefault(language, LanguageEntry()).detector = obj


def register_analyzer(language: str, obj: LanguageAnalyzer) -> None:
    LANGUAGES.setdefault(language, LanguageEntry()).analyzer = obj


def register_runtime(language: str, obj: LegacyRuntime) -> None:
    LANGUAGES.setdefault(language, LanguageEntry()).runtime = obj


def register_target(language: str, obj: TargetLanguage) -> None:
    LANGUAGES.setdefault(language, LanguageEntry()).target = obj


def _missing(kind: str, language: str) -> UnknownLanguageError:
    """The error for a language with no `kind` registered."""
    known = ", ".join(sorted(LANGUAGES)) or "(none registered)"
    return UnknownLanguageError(f"No {kind} registered for '{language}'. Known languages: {known}")


def get_detector(language: str) -> LanguageDetector:
    entry = LANGUAGES.get(language)
    if entry is None or entry.detector is None:
        raise _missing("detector", language)
    return entry.detector


def get_analyzer(language: str) -> LanguageAnalyzer:
    entry = LANGUAGES.get(language)
    if entry is None or entry.analyzer is None:
        raise _missing("analyzer", language)
    return entry.analyzer


def get_runtime(language: str) -> LegacyRuntime:
    entry = LANGUAGES.get(language)
    if entry is None or entry.runtime is None:
        raise _missing("runtime", language)
    return entry.runtime


def get_target(language: str) -> TargetLanguage:
    entry = LANGUAGES.get(language)
    if entry is None or entry.target is None:
        raise _missing("target", language)
    return entry.target


def all_detectors() -> list[LanguageDetector]:
    """Every registered detector."""
    return [entry.detector for entry in LANGUAGES.values() if entry.detector is not None]
