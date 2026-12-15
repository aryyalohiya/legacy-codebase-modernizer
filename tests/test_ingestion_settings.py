"""Tests for project.ingestion.settings."""

from pathlib import Path

import pytest

from project.ingestion.settings import load_ingestion_settings
from project.settings import SettingsError

SETTING_NAMES = [
    "MAX_LINES",
    "MAX_FILE_KB",
    "MAX_DOWNLOAD_MB",
    "MAX_UNZIPPED_MB",
    "MAX_FILES",
    "CLONE_TIMEOUT_S",
    "GITLEAKS_PATH",
]


@pytest.fixture(autouse=True)
def clean_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run each test in an empty folder with no setting variables, so the real .env stays out."""
    monkeypatch.chdir(tmp_path)
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    settings = load_ingestion_settings()
    assert settings.max_lines == 20000
    assert settings.max_file_kb == 500
    assert settings.max_download_mb == 500
    assert settings.max_unzipped_mb == 500
    assert settings.max_files == 20000
    assert settings.clone_timeout_s == 120


def test_env_var_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_LINES", "100")
    settings = load_ingestion_settings()
    assert settings.max_lines == 100
    assert settings.max_files == 20000


def test_gitleaks_path_default_and_override(monkeypatch: pytest.MonkeyPatch) -> None:
    assert load_ingestion_settings().gitleaks_path == "gitleaks"
    monkeypatch.setenv("GITLEAKS_PATH", "C:/tools/gitleaks.exe")
    assert load_ingestion_settings().gitleaks_path == "C:/tools/gitleaks.exe"


def test_zero_limit_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_LINES", "0")
    with pytest.raises(SettingsError) as info:
        load_ingestion_settings()
    assert str(info.value).startswith("Invalid settings: max_lines")
