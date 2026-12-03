"""Dummy agent for Phase 1: asks for rework on its first 2 attempts, then is happy.

It finds out which attempt it is on from its own previous output (loop.json, an optional
read), so it never needs to know about the orchestrator's loop.
"""

from typing import ClassVar

from pydantic import BaseModel, ConfigDict

from project.agents.base import Agent, Artifact, RunContext
from project.agents.registry import register_agent

REWORK_ATTEMPTS = 2


class CountFile(BaseModel):
    """The part of count.json this agent needs.

    Its own model, because agents never import each other.
    """

    files: int


class LoopResult(Artifact):
    """loop.json: which attempt this was and whether it wants another one."""

    attempt: int
    needs_rework: bool


class LoopInput(BaseModel):
    """The input of DummyLoop."""

    model_config = ConfigDict(extra="forbid")

    count: CountFile  # from count.json
    loop: LoopResult | None = None  # from loop.json, if an earlier attempt wrote it


class LoopOutput(BaseModel):
    """The output of DummyLoop."""

    loop: LoopResult


@register_agent
class DummyLoop(Agent):
    """Asks for rework until it has made REWORK_ATTEMPTS attempts."""

    name: ClassVar[str] = "dummy_loop"
    reads: ClassVar[list[str]] = ["count.json"]
    optional_reads: ClassVar[tuple[str, ...]] = ("loop.json",)
    writes: ClassVar[dict[str, str]] = {"loop": "loop.json"}
    input_model: ClassVar[type[BaseModel]] = LoopInput
    output_model: ClassVar[type[BaseModel]] = LoopOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        assert isinstance(input, LoopInput)
        attempt = input.loop.attempt + 1 if input.loop else 1
        return LoopOutput(loop=LoopResult(attempt=attempt, needs_rework=attempt <= REWORK_ATTEMPTS))
