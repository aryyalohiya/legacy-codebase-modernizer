"""Tests for the plug-in registry and the three Phase 1 plug-ins."""

import dataclasses
from pathlib import Path

import pytest

from project.plugins.auto_approve import AutoApprove
from project.plugins.folder_delivery import FolderDelivery
from project.plugins.interfaces import Fetched
from project.plugins.local_storage import LocalStorage
from project.plugins.registry import build_plugins
from project.settings import Settings, SettingsError


@pytest.fixture(autouse=True)
def _clean_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run in an empty folder (no .env) with none of the settings set."""
    monkeypatch.chdir(tmp_path)
    for name in ["RUNS_DIR", "PIPELINE_FILE", "STORAGE", "APPROVAL", "DELIVERY"]:
        monkeypatch.delenv(name, raising=False)


def test_build_plugins_defaults(tmp_path: Path) -> None:
    plugins = build_plugins(Settings(runs_dir=tmp_path / "runs"))
    assert isinstance(plugins.storage, LocalStorage)
    assert isinstance(plugins.approval, AutoApprove)
    assert isinstance(plugins.delivery, FolderDelivery)


@pytest.mark.parametrize("kind", ["storage", "approval", "delivery"])
def test_unknown_plugin_name(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(kind.upper(), "nope")
    with pytest.raises(SettingsError, match=f"Unknown {kind} 'nope'. Choose from: "):
        build_plugins(Settings())


def test_local_storage_save_and_load(storage: LocalStorage) -> None:
    path = "run/a/b.json"
    assert storage.exists(path) is False
    storage.save(path, b'{"x": 1}')
    assert storage.exists(path) is True
    assert storage.load(path) == b'{"x": 1}'


def test_local_storage_local_path(storage: LocalStorage) -> None:
    path = storage.local_path("run-1/code/repo")
    assert path.is_absolute()
    assert path == (storage.root / "run-1/code/repo").resolve()
    assert path.parent.is_dir()
    assert not path.exists()
    path.write_bytes(b"hello")
    assert storage.load("run-1/code/repo") == b"hello"


def test_auto_approve() -> None:
    assert AutoApprove().approve("run-1", "review") is True


def test_folder_delivery(tmp_path: Path, storage: LocalStorage) -> None:
    delivery = FolderDelivery(Settings(runs_dir=tmp_path))
    assert delivery.deliver("run-1", storage) == str(tmp_path / "run-1")


def test_fetched_defaults_and_frozen() -> None:
    fetched = Fetched(Path("x"))
    assert fetched.commit_sha is None
    with pytest.raises(dataclasses.FrozenInstanceError):
        fetched.commit_sha = "abc"  # type: ignore[misc]
