"""Tests for loading and checking pipeline.yaml."""

from pathlib import Path

import pytest

from project.orchestrator.models import AgentStep, LoopStep, PauseStep
from project.orchestrator.pipeline import PipelineError, load_pipeline, parse_pipeline

KNOWN = ["a", "b"]


def test_valid_pipeline() -> None:
    data = {
        "steps": [
            {"agent": "a"},
            {"pause": "p"},
            {"agent": "b"},
            {"loop": {"from": "b", "back_to": "a", "max": 2}},
        ]
    }
    pipeline = parse_pipeline(data, KNOWN)
    first, pause, second, loop = pipeline.steps
    assert isinstance(first, AgentStep)
    assert isinstance(pause, PauseStep)
    assert isinstance(second, AgentStep)
    assert isinstance(loop, LoopStep)
    assert pipeline.agent_names() == ["a", "b"]
    assert pipeline.index_of("b") == 2


def test_unknown_agent() -> None:
    with pytest.raises(PipelineError, match="Unknown agent 'c'"):
        parse_pipeline({"steps": [{"agent": "c"}]}, KNOWN)


@pytest.mark.parametrize(
    "step",
    [
        {"agnet": "a"},
        {"loop": {"from": "a", "back_to": "a"}},
        {"loop": {"from": "a", "back_to": "a", "max": 0}},
    ],
    ids=["typo-key", "loop-without-max", "loop-max-0"],
)
def test_badly_shaped_step(step: dict[str, object]) -> None:
    with pytest.raises(PipelineError, match="not valid"):
        parse_pipeline({"steps": [{"agent": "a"}, step]}, KNOWN)


def test_loop_to_agent_listed_after_it() -> None:
    data = {
        "steps": [{"agent": "a"}, {"loop": {"from": "a", "back_to": "b", "max": 1}}, {"agent": "b"}]
    }
    with pytest.raises(PipelineError, match="listed before the loop"):
        parse_pipeline(data, KNOWN)


def test_loop_back_to_comes_after_from() -> None:
    data = {
        "steps": [{"agent": "a"}, {"agent": "b"}, {"loop": {"from": "a", "back_to": "b", "max": 1}}]
    }
    with pytest.raises(PipelineError, match="comes after"):
        parse_pipeline(data, KNOWN)


def test_agent_listed_twice() -> None:
    with pytest.raises(PipelineError, match="listed twice"):
        parse_pipeline({"steps": [{"agent": "a"}, {"agent": "a"}]}, KNOWN)


def test_pause_listed_twice() -> None:
    data = {"steps": [{"agent": "a"}, {"pause": "p"}, {"agent": "b"}, {"pause": "p"}]}
    with pytest.raises(PipelineError, match="pause 'p' is listed twice"):
        parse_pipeline(data, KNOWN)


def test_load_missing_file(tmp_path: Path) -> None:
    with pytest.raises(PipelineError, match="not found"):
        load_pipeline(tmp_path / "pipeline.yaml", KNOWN)


def test_load_broken_yaml(tmp_path: Path) -> None:
    path = tmp_path / "pipeline.yaml"
    path.write_text("steps:\n  - agent: a\n   - agent: b\n", encoding="utf-8")
    with pytest.raises(PipelineError, match="not valid YAML"):
        load_pipeline(path, KNOWN)
