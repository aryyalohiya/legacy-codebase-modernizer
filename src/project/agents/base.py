"""The base Agent class and what an agent receives while it runs.

This file is not edited after Phase 1.
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar

from pydantic import BaseModel

from project.plugins.interfaces import Storage


class Artifact(BaseModel):
    """One piece of agent output, saved as its own JSON file in the run folder.

    The orchestrator stamps the agent's schema_version on it before saving.
    """

    schema_version: str = "1"


@dataclass(frozen=True)
class RunContext:
    """What the orchestrator hands an agent besides its input."""

    run_id: str  # the id of this run, e.g. "2026-12-02-001"
    agent: str  # the name of the agent that is running
    loop_round: int  # which round of a loop this is
    storage: Storage  # for files outside the agent's writes, e.g. copied code folders
    source: str  # what the user passed on the command line: GitHub link, zip, folder...
    fire: Callable[..., None]  # fire(event_name, **data): send an event to all hooks;
    # without agent= the event belongs to this agent


class Agent(ABC):
    """One step of the pipeline: reads run files, returns its output model."""

    name: ClassVar[str]  # its name in pipeline.yaml
    reads: ClassVar[list[str]]  # run files it needs, e.g. ["manifest.json"]
    optional_reads: ClassVar[tuple[str, ...]] = ()  # files that may not exist yet
    writes: ClassVar[dict[str, str]]  # output field -> run file, e.g. {"symbols": "symbols.json"}
    input_model: ClassVar[type[BaseModel]]
    output_model: ClassVar[type[BaseModel]]
    schema_version: ClassVar[str] = "1"

    @abstractmethod
    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel: ...


def field_name(run_file: str) -> str:
    """The input-model field name for a run file: its name without the extension.

    "count.json" -> "count".
    """
    return run_file.rsplit(".", 1)[0]
