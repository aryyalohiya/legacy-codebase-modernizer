"""Tests for the real pipeline.yaml at the repo root, and for the dummy pipeline."""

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

REPO_PIPELINE = Path(__file__).parent.parent / "pipeline.yaml"
DUMMY_PIPELINE = FIXTURES / "pipelines" / "dummy.yaml"


def test_repo_pipeline_runs_ingestion_analysis_then_understanding() -> None:
    pipeline = load_pipeline(REPO_PIPELINE, get_agents())
    assert pipeline.steps == [
        AgentStep(agent="ingestion"),
        AgentStep(agent="analysis"),
        AgentStep(agent="understanding"),
    ]


def test_dummy_pipeline_loads() -> None:
    pipeline = load_pipeline(DUMMY_PIPELINE, get_agents())
    first, pause, second, loop = pipeline.steps  # exactly 4 steps
    assert isinstance(first, AgentStep)
    assert isinstance(pause, PauseStep)
    assert isinstance(second, AgentStep)
    assert isinstance(loop, LoopStep)


def test_full_run_with_dummy_pipeline(storage: LocalStorage) -> None:
    steps: list[dict[str, Any]] = yaml.safe_load(DUMMY_PIPELINE.read_text(encoding="utf-8"))[
        "steps"
    ]
    orch = make_orchestrator(storage, steps, get_agents())
    state = orch.start(str(FIXTURES / "dummy_count"))
    assert state.status == "done"
    assert state.loop_round == 2
    loop = json.loads(storage.load(run_path(state.run_id, "loop.json")))
    assert loop["attempt"] == 3
