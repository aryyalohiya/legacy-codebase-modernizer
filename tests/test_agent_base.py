"""Tests for the base Agent class, RunContext and the agent registry."""

import dataclasses
from typing import ClassVar

import pytest
from pydantic import BaseModel

from project.agents import registry
from project.agents.base import Agent, RunContext, field_name
from project.plugins.local_storage import LocalStorage


class _Empty(BaseModel):
    pass


def _make_agent_class(agent_name: str) -> type[Agent]:
    class _Fake(Agent):
        name: ClassVar[str] = agent_name
        reads: ClassVar[list[str]] = []
        writes: ClassVar[dict[str, str]] = {}
        input_model: ClassVar[type[BaseModel]] = _Empty
        output_model: ClassVar[type[BaseModel]] = _Empty

        def run(self, input: BaseModel, ctx: RunContext) -> BaseModel:
            return _Empty()

    return _Fake


def test_agent_without_run_cannot_be_created() -> None:
    class NoRun(Agent):
        name = "no-run"

    with pytest.raises(TypeError):
        NoRun()  # type: ignore[abstract]


def test_field_name() -> None:
    assert field_name("count.json") == "count"
    assert field_name("a.b.json") == "a.b"


def test_run_context_is_frozen(storage: LocalStorage) -> None:
    ctx = RunContext(
        run_id="run-1",
        agent="fake",
        loop_round=0,
        storage=storage,
        source="folder",
        fire=lambda event, **data: None,
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.run_id = "other"  # type: ignore[misc]


def test_registering_same_name_twice_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(registry, "_AGENTS", {})
    registry.register_agent(_make_agent_class("dup"))
    with pytest.raises(ValueError, match="Agent 'dup' is registered twice"):
        registry.register_agent(_make_agent_class("dup"))


def test_get_agents_returns_a_dict() -> None:
    assert isinstance(registry.get_agents(), dict)
