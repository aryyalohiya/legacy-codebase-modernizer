"""Tests for the real pipeline.yaml at the repo root, with the real dummy agents."""

import json
from pathlib import Path
from typing import Any

import yaml

from project.agents.registry import get_agents
from project.orchestrator.models import AgentStep, LoopStep, PauseStep
from project.orchestrator.pipeline import load_pipeline
from project.orchestrator.run_folder import run_path
from project.plugins.local_storage import LocalStorage
from tests.conftest import FIXTURES
from tests.helpers import make_orchestrator

PIPELINE_FILE = Path(__file__).parent.parent / "pipeline.yaml"


def test_repo_pipeline_loads() -> None:
    pipeline = load_pipeline(PIPELINE_FILE, get_agents())
    first, pause, second, loop = pipeline.steps  # exactly 4 steps
    assert isinstance(first, AgentStep)
    assert isinstance(pause, PauseStep)
    assert isinstance(second, AgentStep)
    assert isinstance(loop, LoopStep)


def test_full_run_with_repo_pipeline(storage: LocalStorage) -> None:
    steps: list[dict[str, Any]] = yaml.safe_load(PIPELINE_FILE.read_text(encoding="utf-8"))["steps"]
    orch = make_orchestrator(storage, steps, get_agents())
    state = orch.start(str(FIXTURES / "dummy_count"))
    assert state.status == "done"
    assert state.loop_round == 2
    loop = json.loads(storage.load(run_path(state.run_id, "loop.json")))
    assert loop["attempt"] == 3
