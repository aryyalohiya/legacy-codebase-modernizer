"""Tests for project.settings."""

from pathlib import Path

import pytest

from project.settings import SettingsError, load_settings

SETTING_NAMES = ["RUNS_DIR", "PIPELINE_FILE", "STORAGE", "APPROVAL", "DELIVERY"]


@pytest.fixture(autouse=True)
def clean_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run each test in an empty folder with no setting variables, so the real .env stays out."""
    monkeypatch.chdir(tmp_path)
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    settings = load_settings()
    assert settings.runs_dir == Path("./runs")
    assert settings.pipeline_file == Path("pipeline.yaml")
    assert settings.storage == "local"
    assert settings.approval == "auto"
    assert settings.delivery == "folder"


def test_env_file_is_read_and_env_var_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("STORAGE=from_file\nAPPROVAL=from_file\n", encoding="utf-8")
    monkeypatch.setenv("APPROVAL", "from_env")
    settings = load_settings()
    assert settings.storage == "from_file"
    assert settings.approval == "from_env"


def test_empty_storage_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("STORAGE", "")
    with pytest.raises(SettingsError) as info:
        load_settings()
    assert str(info.value).startswith("Invalid settings: storage:")
