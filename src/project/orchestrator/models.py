"""Pydantic models for run.json and for pipeline.yaml."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# ---- run.json ----

AgentStatus = Literal["pending", "done", "failed"]

# created = made but not started yet (the web API creates runs before a worker starts them)
# paused  = waiting for approval at a pause step
# stopped = stopped on purpose after the agent named in --stage / until
RunStatus = Literal["created", "running", "paused", "stopped", "failed", "done"]


class AgentError(BaseModel):
    """Why an agent failed."""

    type: str  # e.g. "ValidationError"
    message: str


class AgentRecord(BaseModel):
    """What run.json records about one agent."""

    status: AgentStatus = "pending"
    metrics: dict[str, int | float] = {}  # summed from "metrics" events, by the orchestrator only
    error: AgentError | None = None


class RunState(BaseModel):
    """The contents of runs/<run-id>/run.json."""

    run_id: str
    source: str
    status: RunStatus = "running"
    paused_at: str | None = None  # the pause step waiting for approval; only while paused
    loop_round: int = 0
    agents: dict[str, AgentRecord] = {}
    pauses: dict[str, Literal["approved"]] = {}  # pauses already approved, so not asked again


# ---- pipeline.yaml ----


class AgentStep(BaseModel):
    """Run one agent, e.g. `- agent: count`."""

    model_config = ConfigDict(extra="forbid")

    agent: str


class PauseStep(BaseModel):
    """Wait for approval before going on, e.g. `- pause: review_plan`."""

    model_config = ConfigDict(extra="forbid")

    pause: str


class LoopSpec(BaseModel):
    """Go back from agent `from` to agent `back_to`, at most `max` times."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    back_to: str
    max: int = Field(ge=1)


class LoopStep(BaseModel):
    """A loop, e.g. `- loop: {from: test, back_to: fix, max: 3}`."""

    model_config = ConfigDict(extra="forbid")

    loop: LoopSpec


Step = AgentStep | PauseStep | LoopStep


class Pipeline(BaseModel):
    """The contents of pipeline.yaml: the steps, in order."""

    model_config = ConfigDict(extra="forbid")

    steps: list[Step]

    def agent_names(self) -> list[str]:
        """The agent names in step order."""
        return [step.agent for step in self.steps if isinstance(step, AgentStep)]

    def index_of(self, agent: str) -> int:
        """The position of that agent's step in steps. KeyError if it is not there."""
        for index, step in enumerate(self.steps):
            if isinstance(step, AgentStep) and step.agent == agent:
                return index
        raise KeyError(agent)
