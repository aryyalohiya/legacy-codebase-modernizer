"""Test doubles for the orchestrator tests: test agents, plug-ins and a recording hook.

The test agents are not registered with @register_agent, so they never show up in the
real agent list.
"""

from typing import Any, ClassVar

from pydantic import BaseModel

from project.agents.base import Agent, Artifact, RunContext
from project.orchestrator.hooks import STAGE_STARTED, Event, Hook, HookBus
from project.orchestrator.pipeline import parse_pipeline
from project.orchestrator.runner import Orchestrator
from project.plugins.auto_approve import AutoApprove
from project.plugins.interfaces import Approval, Storage

# ---- hooks and plug-ins ----


class Recorder:
    """A hook that keeps every event it gets."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    def handle(self, event: Event) -> None:
        self.events.append(event)

    def names(self) -> list[str]:
        """The names of all events, in order."""
        return [event.name for event in self.events]

    def started_agents(self) -> list[str | None]:
        """The agents of all stage_started events, in order."""
        return [event.agent for event in self.events if event.name == STAGE_STARTED]


class NeverApprove:
    """An Approval that never approves a pause."""

    def approve(self, run_id: str, pause: str) -> bool:
        return False


# ---- models ----


class Empty(BaseModel):
    """An input with no fields."""


class Note(Artifact):
    """A small output artifact."""

    text: str = ""
    needs_rework: bool = False


class NoteOutput(BaseModel):
    """An output with one note."""

    note: Note


class SecondInput(BaseModel):
    """The input of SecondAgent: the note FirstAgent wrote."""

    first: Note


class ReworkInput(BaseModel):
    """The input of ReworkTwiceAgent: its own previous note, if any."""

    rework: Note | None = None


# ---- agents ----


class FirstAgent(Agent):
    """Writes first.json."""

    name: ClassVar[str] = "first"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"note": "first.json"}
    input_model: ClassVar[type[BaseModel]] = Empty
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        return NoteOutput(note=Note(text="first"))


class SecondAgent(Agent):
    """Reads first.json and writes second.json."""

    name: ClassVar[str] = "second"
    reads: ClassVar[list[str]] = ["first.json"]
    writes: ClassVar[dict[str, str]] = {"note": "second.json"}
    input_model: ClassVar[type[BaseModel]] = SecondInput
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        assert isinstance(input, SecondInput)
        return NoteOutput(note=Note(text=f"after {input.first.text}"))


class FlakyAgent(Agent):
    """Crashes while should_fail is True."""

    name: ClassVar[str] = "flaky"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"note": "flaky.json"}
    input_model: ClassVar[type[BaseModel]] = Empty
    output_model: ClassVar[type[BaseModel]] = NoteOutput
    should_fail: ClassVar[bool] = True

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        if FlakyAgent.should_fail:
            raise RuntimeError("simulated crash")
        return NoteOutput(note=Note(text="flaky"))


class ReworkTwiceAgent(Agent):
    """Counts its attempts in its own note and asks for rework on the first 2 only."""

    name: ClassVar[str] = "rework_twice"
    reads: ClassVar[list[str]] = []
    optional_reads: ClassVar[tuple[str, ...]] = ("rework.json",)
    writes: ClassVar[dict[str, str]] = {"note": "rework.json"}
    input_model: ClassVar[type[BaseModel]] = ReworkInput
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        assert isinstance(input, ReworkInput)
        attempt = int(input.rework.text) + 1 if input.rework else 1
        return NoteOutput(note=Note(text=str(attempt), needs_rework=attempt <= 2))


class AlwaysReworkAgent(Agent):
    """Always asks for rework."""

    name: ClassVar[str] = "always_rework"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"note": "always_rework.json"}
    input_model: ClassVar[type[BaseModel]] = Empty
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        return NoteOutput(note=Note(needs_rework=True))


class EventAgent(Agent):
    """Fires its own "llm_call" event without agent=."""

    name: ClassVar[str] = "event_agent"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"note": "event_agent.json"}
    input_model: ClassVar[type[BaseModel]] = Empty
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        ctx.fire("llm_call", tokens=5)
        return NoteOutput(note=Note())


class MetricsAgent(Agent):
    """Fires metrics twice for itself and once for an agent that does not exist."""

    name: ClassVar[str] = "metrics_agent"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"note": "metrics_agent.json"}
    input_model: ClassVar[type[BaseModel]] = Empty
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        ctx.fire("metrics", agent="metrics_agent", cost_usd=0.02, tokens=1200)
        ctx.fire("metrics", agent="metrics_agent", cost_usd=0.03, tokens=800, note="not a number")
        ctx.fire("metrics", agent="no_such_agent", tokens=99)
        return NoteOutput(note=Note())


class ContextMetricsAgent(Agent):
    """Fires metrics without agent= and writes ctx.agent into its note."""

    name: ClassVar[str] = "context_metrics_agent"
    reads: ClassVar[list[str]] = []
    writes: ClassVar[dict[str, str]] = {"note": "context_metrics_agent.json"}
    input_model: ClassVar[type[BaseModel]] = Empty
    output_model: ClassVar[type[BaseModel]] = NoteOutput

    def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
        ctx.fire("metrics", tokens=300, cost_usd=0.01)
        return NoteOutput(note=Note(text=ctx.agent))


# ---- building an orchestrator ----


def make_orchestrator(
    storage: Storage,
    steps: list[dict[str, Any]],
    agents: dict[str, type[Agent]],
    approval: Approval | None = None,
    hooks: list[Hook] | None = None,
) -> Orchestrator:
    """An Orchestrator with these steps and agents, AutoApprove by default, and these hooks."""
    pipeline = parse_pipeline({"steps": steps}, agents)
    return Orchestrator(storage, approval or AutoApprove(), pipeline, agents, HookBus(hooks or []))
