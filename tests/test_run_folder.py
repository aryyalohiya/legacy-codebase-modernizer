"""Tests for the run folder helpers."""

from datetime import date

import pytest

from project.orchestrator.models import AgentRecord, RunState
from project.orchestrator.run_folder import (
    RunNotFoundError,
    RunStateError,
    load_json,
    new_run_id,
    read_state,
    run_path,
    save_model,
    write_state,
)
from project.plugins.local_storage import LocalStorage


def test_run_path() -> None:
    assert run_path("r1", "a.json") == "r1/a.json"


def test_new_run_id_counts_up(storage: LocalStorage) -> None:
    today = date(2026, 12, 2)
    first = new_run_id(storage, today)
    assert first == "2026-12-02-001"
    write_state(storage, RunState(run_id=first, source="repo"))
    assert new_run_id(storage, today) == "2026-12-02-002"


def test_write_then_read_state(storage: LocalStorage) -> None:
    state = RunState(
        run_id="r1",
        source="https://example.com/repo.git",
        agents={"count": AgentRecord(status="done", metrics={"cost_usd": 0.02, "tokens": 1200})},
    )
    write_state(storage, state)
    assert read_state(storage, "r1") == state


def test_missing_run(storage: LocalStorage) -> None:
    with pytest.raises(RunNotFoundError, match="No run 'x'"):
        read_state(storage, "x")


def test_damaged_run_json(storage: LocalStorage) -> None:
    storage.save(run_path("r1", "run.json"), b"{not json")
    with pytest.raises(RunStateError, match="is damaged"):
        read_state(storage, "r1")


def test_save_model_then_load_json(storage: LocalStorage) -> None:
    save_model(storage, "r1", "rec.json", AgentRecord(status="failed"))
    assert load_json(storage, "r1", "rec.json") == {
        "status": "failed",
        "metrics": {},
        "error": None,
    }
