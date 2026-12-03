"""The agent contract: one set of tests every agent must pass.

It checks that an agent keeps its promises about input and output: it refuses broken or
missing input before doing any work, its output fits its output model, its run files load
back the same, they carry its schema_version, it runs alone without the network, and the
same input always gives the same output.

To use it for a new agent, subclass AgentContract in a test file (its name must start
with "Test" so pytest collects it):

    class TestMyAgentContract(AgentContract):
        agent_cls = MyAgent
        input_files = {"manifest.json": {...}}         # a valid input, as run files
        broken_inputs = [{"manifest": {}}]             # input data that must be refused

Set source as well if the agent reads ctx.source (it defaults to ".").
"""

import json
from pathlib import Path
from typing import Any, ClassVar

import pytest
from pydantic import BaseModel, ValidationError

from project.agents.base import Agent, RunContext
from project.orchestrator.run_folder import load_json, run_path
from project.orchestrator.runner import MissingInputError, build_input, run_agent_step
from project.plugins.local_storage import LocalStorage

RUN_ID = "contract-run"


def _ignore_event(*args: Any, **data: Any) -> None:
    """A fire function that does nothing: the contract does not check events."""


def prepare_run(
    storage: LocalStorage, input_files: dict[str, Any], source: str, agent_name: str
) -> RunContext:
    """Save only the given input files (as JSON) in the run folder.

    Returns a RunContext for the agent: loop_round 0 and a fire that does nothing.
    """
    for file, data in input_files.items():
        storage.save(run_path(RUN_ID, file), json.dumps(data, indent=2).encode("utf-8"))
    return RunContext(
        run_id=RUN_ID,
        agent=agent_name,
        loop_round=0,
        storage=storage,
        source=source,
        fire=_ignore_event,
    )


def run_alone(
    agent_cls: type[Agent],
    storage: LocalStorage,
    input_files: dict[str, Any],
    source: str = ".",
) -> BaseModel:
    """Run one agent with only its input files present; return its output as saved."""
    ctx = prepare_run(storage, input_files, source, agent_cls.name)
    _, saved = run_agent_step(agent_cls, ctx)
    return saved


class AgentContract:
    """The contract tests. Subclass it and set the class variables below."""

    agent_cls: ClassVar[type[Agent]]
    input_files: ClassVar[dict[str, Any]]  # run file name -> its JSON data
    broken_inputs: ClassVar[list[dict[str, Any]]]  # input field -> data that must be refused
    source: ClassVar[str] = "."

    # ---- helpers ----

    def prepare(self, storage: LocalStorage) -> RunContext:
        """Put this agent's input files in the run folder and return its context."""
        return prepare_run(storage, self.input_files, self.source, self.agent_cls.name)

    def run_once(self, storage: LocalStorage) -> BaseModel:
        """Run this agent alone on its input files and return its saved output."""
        return run_alone(self.agent_cls, storage, self.input_files, self.source)

    # ---- input ----

    def test_valid_input_loads_into_input_model(self, storage: LocalStorage) -> None:
        self.prepare(storage)
        agent_input = build_input(self.agent_cls, storage, RUN_ID)
        assert isinstance(agent_input, self.agent_cls.input_model)

    def test_broken_input_is_refused_before_any_work(
        self, storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        assert self.broken_inputs, "broken_inputs must list at least one broken input"
        calls: list[BaseModel] = []

        def recorder(agent: Agent, input: BaseModel, ctx: RunContext) -> BaseModel:
            calls.append(input)
            raise AssertionError("run must not be called with a broken input")

        monkeypatch.setattr(self.agent_cls, "run", recorder)
        ctx = self.prepare(storage)
        for broken in self.broken_inputs:
            with pytest.raises(ValidationError):
                run_agent_step(self.agent_cls, ctx, extra=broken)
        assert calls == []

    def test_missing_input_file_is_refused(self, tmp_path: Path) -> None:
        for file in self.agent_cls.reads:
            storage = LocalStorage(tmp_path / f"without-{file}")
            ctx = self.prepare(storage)
            storage.local_path(run_path(RUN_ID, file)).unlink()
            with pytest.raises(MissingInputError, match=file):
                run_agent_step(self.agent_cls, ctx)

    # ---- output ----

    def test_output_passes_output_model(self, storage: LocalStorage) -> None:
        output = self.run_once(storage)
        assert isinstance(output, self.agent_cls.output_model)
        self.agent_cls.output_model.model_validate(output.model_dump(mode="json"))

    def test_output_files_saved_and_load_back_the_same(self, storage: LocalStorage) -> None:
        output = self.run_once(storage)
        for field, file in self.agent_cls.writes.items():
            value: BaseModel = getattr(output, field)
            saved = load_json(storage, RUN_ID, file)
            assert saved == value.model_dump(mode="json")
            assert type(value).model_validate(saved) == value

    def test_output_carries_schema_version(self, storage: LocalStorage) -> None:
        self.run_once(storage)
        for file in self.agent_cls.writes.values():
            saved = load_json(storage, RUN_ID, file)
            assert saved["schema_version"] == self.agent_cls.schema_version

    # ---- running ----

    def test_runs_alone_without_network(self, no_network: None, tmp_path: Path) -> None:
        storage = LocalStorage(tmp_path / "fresh")
        self.run_once(storage)
        for file in self.agent_cls.writes.values():
            assert storage.exists(run_path(RUN_ID, file))

    def test_same_input_gives_same_output(self, tmp_path: Path) -> None:
        first = self.run_once(LocalStorage(tmp_path / "first"))
        second = self.run_once(LocalStorage(tmp_path / "second"))
        assert first == second
