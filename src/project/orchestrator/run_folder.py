"""The run folder runs/<run-id>/ and its run.json, always read and written through Storage."""

import json
from datetime import date
from typing import Any

from pydantic import BaseModel, ValidationError

from project.orchestrator.models import RunState
from project.plugins.interfaces import Storage

RUN_FILE = "run.json"


class RunNotFoundError(Exception):
    """There is no run with this id."""


class RunStateError(Exception):
    """run.json exists but cannot be read, e.g. a damaged file."""


def run_path(run_id: str, file: str) -> str:
    """The storage path of a file in a run folder, e.g. "2026-12-02-001/count.json"."""
    return f"{run_id}/{file}"


def new_run_id(storage: Storage, today: date | None = None) -> str:
    """The next free run id for today, like 2026-12-02-001."""
    day = (today or date.today()).isoformat()
    number = 1
    while storage.exists(run_path(f"{day}-{number:03d}", RUN_FILE)):
        number += 1
    return f"{day}-{number:03d}"


def read_state(storage: Storage, run_id: str) -> RunState:
    """Read run.json of a run."""
    path = run_path(run_id, RUN_FILE)
    if not storage.exists(path):
        raise RunNotFoundError(f"No run '{run_id}' (missing {path})")
    try:
        return RunState.model_validate_json(storage.load(path))
    except ValidationError as error:
        raise RunStateError(f"run.json of run '{run_id}' is damaged: {error}") from error


def write_state(storage: Storage, state: RunState) -> None:
    """Save the state as run.json of its run."""
    save_model(storage, state.run_id, RUN_FILE, state)


def save_model(storage: Storage, run_id: str, file: str, model: BaseModel) -> None:
    """Save a model as indented JSON (UTF-8) in the run folder."""
    storage.save(run_path(run_id, file), model.model_dump_json(indent=2).encode("utf-8"))


def load_json(storage: Storage, run_id: str, file: str) -> Any:
    """Load a JSON file from the run folder."""
    return json.loads(storage.load(run_path(run_id, file)))
