"""Load pipeline.yaml and check it before anything runs."""

from collections.abc import Iterable
from pathlib import Path

import yaml
from pydantic import ValidationError

from project.orchestrator.models import AgentStep, LoopStep, PauseStep, Pipeline


class PipelineError(Exception):
    """pipeline.yaml is broken.

    Bad YAML or shape, unknown agent, or a loop or pause that makes no sense.
    """


def parse_pipeline(data: object, known_agents: Iterable[str]) -> Pipeline:
    """Turn the loaded YAML into a Pipeline and check that its steps make sense."""
    try:
        pipeline = Pipeline.model_validate(data)
    except ValidationError as error:
        raise PipelineError(f"pipeline.yaml is not valid:\n{error}") from error

    known = set(known_agents)
    seen_agents: list[str] = []  # agents listed so far, in order
    seen_pauses: set[str] = set()
    for step in pipeline.steps:
        if isinstance(step, AgentStep):
            if step.agent not in known:
                choices = ", ".join(sorted(known)) or "(none registered)"
                raise PipelineError(f"Unknown agent '{step.agent}'. Known agents: {choices}")
            if step.agent in seen_agents:
                raise PipelineError(f"Agent '{step.agent}' is listed twice")
            seen_agents.append(step.agent)
        elif isinstance(step, PauseStep):
            if step.pause in seen_pauses:
                raise PipelineError(f"The pause '{step.pause}' is listed twice")
            seen_pauses.add(step.pause)
        elif isinstance(step, LoopStep):
            loop = step.loop
            for name in (loop.from_, loop.back_to):
                if name not in seen_agents:
                    raise PipelineError(
                        f"Loop agent '{name}' must be an agent listed before the loop"
                    )
            if seen_agents.index(loop.back_to) > seen_agents.index(loop.from_):
                raise PipelineError(
                    f"Loop back_to '{loop.back_to}' comes after its from '{loop.from_}'"
                )
    return pipeline


def load_pipeline(path: Path, known_agents: Iterable[str]) -> Pipeline:
    """Read pipeline.yaml from disk and check it."""
    if not path.exists():
        raise PipelineError(f"Pipeline file not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise PipelineError(f"pipeline.yaml is not valid YAML:\n{error}") from error
    return parse_pipeline(data, known_agents)
