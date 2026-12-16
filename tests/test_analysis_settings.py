"""Tests for project.analysis.settings."""

from pathlib import Path

import pytest

from project.analysis.settings import load_analysis_settings
from project.settings import SettingsError

SETTING_NAMES = [
    "MAX_COMPLEXITY",
    "MAX_FUNCTION_LINES",
    "MAX_NESTING",
    "MAX_CLASS_METHODS",
    "MAX_CLASS_LINES",
    "MIN_DUPLICATE_LINES",
]


@pytest.fixture(autouse=True)
def clean_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run each test in an empty folder with no setting variables, so the real .env stays out."""
    monkeypatch.chdir(tmp_path)
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    settings = load_analysis_settings()
    assert settings.max_complexity == 10
    assert settings.max_function_lines == 50
    assert settings.max_nesting == 4
    assert settings.max_class_methods == 20
    assert settings.max_class_lines == 500
    assert settings.min_duplicate_lines == 6


def test_env_var_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_COMPLEXITY", "15")
    settings = load_analysis_settings()
    assert settings.max_complexity == 15
    assert settings.max_nesting == 4


def test_zero_limit_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_COMPLEXITY", "0")
    with pytest.raises(SettingsError) as info:
        load_analysis_settings()
    assert str(info.value).startswith("Invalid settings: max_complexity")
