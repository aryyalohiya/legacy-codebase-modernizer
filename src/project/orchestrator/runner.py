"""The orchestrator: runs the pipeline steps in order and keeps run.json up to date.

Only this file knows the order of agents (from pipeline.yaml). Agents never call each other:
each one reads run files and returns its output, which the orchestrator saves as run files.

This file is not edited after Phase 1.
"""

import functools
import time
from typing import Any

from pydantic import BaseModel

from project.agents.base import Agent, Artifact, RunContext, field_name
from project.orchestrator.hooks import (
    METRICS,
    RUN_FAILED,
    RUN_FINISHED,
    RUN_PAUSED,
    RUN_RESUMED,
    RUN_STARTED,
    RUN_STOPPED,
    STAGE_FAILED,
    STAGE_FINISHED,
    STAGE_STARTED,
    HookBus,
)
from project.orchestrator.models import (
    AgentError,
    AgentRecord,
    AgentStep,
    LoopSpec,
    LoopStep,
    PauseStep,
    Pipeline,
    RunState,
)
from project.orchestrator.run_folder import load_json, new_run_id, read_state, run_path, write_state
from project.plugins.interfaces import Approval, Storage


class OrchestratorError(Exception):
    """A request the orchestrator cannot carry out, e.g. approving a run that is not paused."""


class MissingInputError(Exception):
    """An agent needs a run file that does not exist yet."""


# ---- one agent on its own (also used by the contract tests) ----


def build_input(
    agent: type[Agent], storage: Storage, run_id: str, extra: dict[str, Any] | None = None
) -> BaseModel:
    """Load the agent's run files and check them against its input model.

    A broken input raises pydantic.ValidationError here, before the agent does any work.
    """
    data: dict[str, Any] = {}
    for file in agent.reads:
        if not storage.exists(run_path(run_id, file)):
            raise MissingInputError(f"Agent '{agent.name}' needs {file}, which is not in the run")
        data[field_name(file)] = load_json(storage, run_id, file)
    for file in agent.optional_reads:
        if storage.exists(run_path(run_id, file)):
            data[field_name(file)] = load_json(storage, run_id, file)
    data.update(extra or {})
    return agent.input_model.model_validate(data)


def save_outputs(agent: Agent, output: BaseModel, storage: Storage, run_id: str) -> BaseModel:
    """Stamp each output artifact with the agent's schema_version and save it as its run file.

    Returns the output as it was actually saved.
    """
    if not isinstance(output, agent.output_model):
        raise TypeError(
            f"Agent '{agent.name}' returned {type(output).__name__}, "
            f"expected {agent.output_model.__name__}"
        )
    stamped: dict[str, Artifact] = {}
    for field, file in agent.writes.items():
        value = getattr(output, field)
        if not isinstance(value, Artifact):
            raise TypeError(f"Output field '{agent.name}.{field}' must be an Artifact")
        value = value.model_copy(update={"schema_version": agent.schema_version})
        storage.save(run_path(run_id, file), value.model_dump_json(indent=2).encode())
        stamped[field] = value
    return output.model_copy(update=stamped)


def run_agent_step(
    agent_cls: type[Agent], ctx: RunContext, extra: dict[str, Any] | None = None
) -> tuple[BaseModel, BaseModel]:
    """Build the input, create the agent, run it and save its outputs.

    Returns (input, output as saved).
    """
    agent_input = build_input(agent_cls, ctx.storage, ctx.run_id, extra)
    agent = agent_cls()
    output = agent.run(agent_input, ctx)
    saved = save_outputs(agent, output, ctx.storage, ctx.run_id)
    return agent_input, saved


def add_metrics(metrics: dict[str, int | float], values: dict[str, Any]) -> None:
    """Add every number in values to metrics, summing keys already there.

    Anything that is not an int or float (text, lists, and also True/False) is skipped.
    """
    for key, value in values.items():
        if isinstance(value, int | float) and not isinstance(value, bool):
            metrics[key] = metrics.get(key, 0) + value


# ---- the orchestrator ----


class Orchestrator:
    """Runs the pipeline for a run, one step at a time, and records everything in run.json."""

    def __init__(
        self,
        storage: Storage,
        approval: Approval,
        pipeline: Pipeline,
        agents: dict[str, type[Agent]],
        hook_bus: HookBus,
    ) -> None:
        self.storage = storage
        self.approval = approval
        self.pipeline = pipeline
        self.agents = agents
        self.hooks = hook_bus

    # ---- public methods ----

    def create(self, source: str) -> RunState:
        """Make a new run without running anything (the web API needs the id first)."""
        state = RunState(
            run_id=new_run_id(self.storage),
            source=source,
            status="created",
            agents={name: AgentRecord() for name in self.pipeline.agent_names()},
        )
        write_state(self.storage, state)
        return state

    def start(self, source: str, until: str | None = None) -> RunState:
        """Make a new run and run it (up to and including the agent `until`, if given)."""
        self._check_until(until)  # first, so a bad until creates no run
        return self.resume(self.create(source).run_id, until)

    def resume(self, run_id: str, until: str | None = None) -> RunState:
        """Run a new run, or continue a stopped, failed or approved one from its first
        unfinished step."""
        self._check_until(until)
        state = read_state(self.storage, run_id)
        if state.status == "done":
            return state
        self._add_missing_agents(state)
        is_new = state.status == "created"
        state.status = "running"
        state.paused_at = None
        write_state(self.storage, state)
        if is_new:
            self.hooks.fire(RUN_STARTED, run_id, source=state.source)
        else:
            self.hooks.fire(RUN_RESUMED, run_id)
        return self._run(state, until)

    def approve(self, run_id: str) -> RunState:
        """Approve the pause the run is waiting at. The caller then calls resume."""
        state = read_state(self.storage, run_id)
        if state.status != "paused" or state.paused_at is None:
            raise OrchestratorError(f"Run '{run_id}' is not waiting at a pause")
        state.pauses[state.paused_at] = "approved"
        write_state(self.storage, state)
        return state

    def rerun(self, run_id: str, stage: str, extra: dict[str, Any] | None = None) -> RunState:
        """Run one agent again, with optional extra input, without changing the run's status."""
        if stage not in self.pipeline.agent_names():
            raise OrchestratorError(f"'{stage}' is not an agent in the pipeline")
        state = read_state(self.storage, run_id)
        self._add_missing_agents(state)
        self._run_agent(state, stage, extra)
        return state

    def status(self, run_id: str) -> RunState:
        """The run's current state, as in run.json."""
        return read_state(self.storage, run_id)

    # ---- private helpers ----

    def _check_until(self, until: str | None) -> None:
        if until is not None and until not in self.pipeline.agent_names():
            raise OrchestratorError(f"--stage '{until}' is not an agent in the pipeline")

    def _add_missing_agents(self, state: RunState) -> None:
        # pipeline.yaml may have gained agents since this run was created, e.g. in a later phase
        for name in self.pipeline.agent_names():
            state.agents.setdefault(name, AgentRecord())

    def _run(self, state: RunState, until: str | None) -> RunState:
        steps = self.pipeline.steps
        index = 0
        while index < len(steps):
            step = steps[index]
            if isinstance(step, AgentStep):
                if state.agents[step.agent].status != "done":
                    if not self._run_agent(state, step.agent):
                        return self._fail(state)
                if step.agent == until:
                    return self._stop(state)
            elif isinstance(step, PauseStep):
                if not self._pause_passed(state, step.pause):
                    return self._pause(state, step.pause)
            elif isinstance(step, LoopStep):
                jump_to = self._loop_back(state, step.loop)
                if jump_to is not None:
                    index = jump_to
                    continue
            index += 1
        state.status = "done"
        state.paused_at = None
        write_state(self.storage, state)
        self.hooks.fire(RUN_FINISHED, state.run_id)
        return state

    def _fire(
        self,
        state: RunState,
        running_agent: str,
        name: str,
        agent: str | None = None,
        **data: Any,
    ) -> None:
        """What RunContext.fire calls: pass the event to the hooks, and sum metrics."""
        if agent is None:
            # every event fired through a context belongs to the running agent unless it says so
            agent = running_agent
        if name == METRICS and agent in state.agents:
            # saved with the next write of run.json; hooks never write it
            add_metrics(state.agents[agent].metrics, data)
        self.hooks.fire(name, state.run_id, agent=agent, **data)

    def _run_agent(self, state: RunState, name: str, extra: dict[str, Any] | None = None) -> bool:
        """Run one agent and record the result in run.json. True if it succeeded."""
        ctx = RunContext(
            run_id=state.run_id,
            agent=name,
            loop_round=state.loop_round,
            storage=self.storage,
            source=state.source,
            fire=functools.partial(self._fire, state, name),
        )
        record = state.agents[name]
        self.hooks.fire(STAGE_STARTED, state.run_id, agent=name)
        started = time.perf_counter()
        try:
            agent_input, output = run_agent_step(self.agents[name], ctx, extra)
        except Exception as error:
            duration_s = time.perf_counter() - started
            record.status = "failed"
            record.error = AgentError(type=type(error).__name__, message=str(error))
            write_state(self.storage, state)
            self.hooks.fire(
                STAGE_FAILED,
                state.run_id,
                agent=name,
                error=f"{record.error.type}: {record.error.message}",
                duration_s=duration_s,
            )
            return False
        duration_s = time.perf_counter() - started
        record.status = "done"
        record.error = None
        write_state(self.storage, state)
        self.hooks.fire(
            STAGE_FINISHED,
            state.run_id,
            agent=name,
            input=agent_input.model_dump(mode="json"),
            output=output.model_dump(mode="json"),
            duration_s=duration_s,
        )
        return True

    def _fail(self, state: RunState) -> RunState:
        state.status = "failed"
        write_state(self.storage, state)
        self.hooks.fire(RUN_FAILED, state.run_id)
        return state

    def _pause(self, state: RunState, pause: str) -> RunState:
        state.status = "paused"
        state.paused_at = pause
        write_state(self.storage, state)
        self.hooks.fire(RUN_PAUSED, state.run_id, paused_at=pause)
        return state

    def _stop(self, state: RunState) -> RunState:
        # resume carries on from the next step
        state.status = "stopped"
        state.paused_at = None
        write_state(self.storage, state)
        self.hooks.fire(RUN_STOPPED, state.run_id)
        return state

    def _pause_passed(self, state: RunState, pause: str) -> bool:
        """True if the pause was approved before, or the Approval plug-in approves it now."""
        if state.pauses.get(pause) == "approved":
            return True
        if self.approval.approve(state.run_id, pause):
            state.pauses[pause] = "approved"
            write_state(self.storage, state)
            return True
        return False

    def _loop_back(self, state: RunState, loop: LoopSpec) -> int | None:
        """The step index to jump back to, or None if the loop is over."""
        needs_rework = False
        for file in self.agents[loop.from_].writes.values():
            data = load_json(self.storage, state.run_id, file)
            if isinstance(data, dict) and data.get("needs_rework") is True:
                needs_rework = True
        if not needs_rework or state.loop_round >= loop.max:
            return None
        state.loop_round += 1
        start = self.pipeline.index_of(loop.back_to)
        end = self.pipeline.index_of(loop.from_)
        for step in self.pipeline.steps[start : end + 1]:
            if isinstance(step, AgentStep):
                # so the skip check runs them again
                state.agents[step.agent].status = "pending"
        write_state(self.storage, state)
        return start
