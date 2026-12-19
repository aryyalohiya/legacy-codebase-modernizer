"""Tests for project.llm.settings."""

from pathlib import Path

import pytest
from pydantic import SecretStr

from project.llm.settings import load_llm_settings
from project.settings import SettingsError

SETTING_NAMES = [
    "ANTHROPIC_API_KEY",
    "MODEL_SMALL",
    "MODEL_LARGE",
    "PRICE_SMALL_INPUT",
    "PRICE_SMALL_OUTPUT",
    "PRICE_LARGE_INPUT",
    "PRICE_LARGE_OUTPUT",
    "MAX_RETRIES",
    "TIMEOUT_S",
    "MAX_TOKENS",
]


@pytest.fixture(autouse=True)
def clean_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run each test in an empty folder with no setting variables, so the real .env stays out."""
    monkeypatch.chdir(tmp_path)
    for name in SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)


def test_defaults() -> None:
    settings = load_llm_settings()
    assert settings.anthropic_api_key is None
    assert settings.model_small == "claude-haiku-5-5"
    assert settings.model_large == "claude-sonnet-5-5"
    assert settings.price_small_input == 0.10
    assert settings.price_small_output == 0.50
    assert settings.price_large_input == 2.0
    assert settings.price_large_output == 10.0
    assert settings.max_retries == 4
    assert settings.timeout_s == 120
    assert settings.max_tokens == 4096


def test_env_var_overrides_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_LARGE", "claude-opus-5-5")
    settings = load_llm_settings()
    assert settings.model_large == "claude-opus-5-5"
    assert settings.model_small == "claude-haiku-5-5"


def test_key_is_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-a-real-key")
    settings = load_llm_settings()
    assert isinstance(settings.anthropic_api_key, SecretStr)
    assert settings.anthropic_api_key.get_secret_value() == "sk-test-not-a-real-key"
    assert "sk-test-not-a-real-key" not in repr(settings)
    assert "sk-test-not-a-real-key" not in repr(settings.anthropic_api_key)


def test_negative_price_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PRICE_SMALL_INPUT", "-1")
    with pytest.raises(SettingsError) as info:
        load_llm_settings()
    assert str(info.value).startswith("Invalid settings: price_small_input")
