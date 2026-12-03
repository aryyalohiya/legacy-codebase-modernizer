"""Tests for the language registry."""

from pathlib import Path

import pytest

from project.languages import registry
from project.languages.models import TestInfo


@pytest.fixture(autouse=True)
def _empty_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give each test its own empty registry, so the real one is untouched."""
    monkeypatch.setattr(registry, "LANGUAGES", {})


class FakeDetector:
    name = "fake"

    def matches(self, files: list[Path]) -> bool:
        return True

    def detect_version(self, files: list[Path]) -> str:
        return "1.0"

    def find_tests(self, files: list[Path]) -> TestInfo:
        return TestInfo()


def test_nothing_registered() -> None:
    assert registry.all_detectors() == []
    getters = [
        registry.get_detector,
        registry.get_analyzer,
        registry.get_runtime,
        registry.get_target,
    ]
    for get in getters:
        with pytest.raises(registry.UnknownLanguageError, match="none registered"):
            get("python2")


def test_register_detector() -> None:
    detector = FakeDetector()
    registry.register_detector("fake", detector)
    assert registry.get_detector("fake") is detector
    assert registry.all_detectors() == [detector]
    with pytest.raises(registry.UnknownLanguageError, match="No analyzer registered for 'fake'"):
        registry.get_analyzer("fake")
